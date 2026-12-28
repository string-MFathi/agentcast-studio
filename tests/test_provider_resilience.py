"""Tests for LiteLLM Provider Failover, QuotaGuard, Disk Cache, Image Fallback & Tool Recovery."""
from __future__ import annotations

import pytest

from src.core.provider_gateway import call_llm_resilient, generate_image_resilient
from src.core.quota_guard import QuotaGuard
from src.core.tool_recovery import run_tool_with_recovery


def test_llm_failover_on_429_and_quota_auto_skip():
    qg = QuotaGuard(limits={"primary_down": 10, "backup_ok": 10})
    calls: list[str] = []

    def fake_invoker(provider, messages, expect_json, temperature, max_tokens):
        calls.append(provider)
        if provider == "primary_down":
            raise RuntimeError("429_RPD_EXHAUSTED: simulated daily limit reached")
        return '{"ok": true, "via": "backup_ok"}', f"Stub/{provider}", 100, 40, 0.0002

    res1, model1 = call_llm_resilient(
        "Explain quantum tunneling simply",
        agent_name="Test:Failover",
        expect_json=True,
        provider_chain=["primary_down", "backup_ok"],
        use_cache=False,
        guard=qg,
        custom_invoker=fake_invoker,
    )
    assert res1 == {"ok": True, "via": "backup_ok"}
    assert model1 == "Stub/backup_ok"
    assert calls == ["primary_down", "backup_ok"]

    # Next call must skip primary_down immediately because QuotaGuard marked it exhausted
    res2, model2 = call_llm_resilient(
        "Second distinct prompt",
        agent_name="Test:AutoSkip",
        expect_json=True,
        provider_chain=["primary_down", "backup_ok"],
        use_cache=False,
        guard=qg,
        custom_invoker=fake_invoker,
    )
    assert res2["via"] == "backup_ok"
    assert model2 == "Stub/backup_ok"
    assert calls == ["primary_down", "backup_ok", "backup_ok"]


def test_llm_disk_cache_avoids_duplicate_api_calls():
    qg = QuotaGuard(limits={"fast_mock": 10})
    count = {"n": 0}

    def fake_invoker(provider, messages, expect_json, temperature, max_tokens):
        count["n"] += 1
        return '{"cached": "yes", "score": 91}', "Stub/fast_mock", 50, 20, 0.0001

    r1, m1 = call_llm_resilient(
        "Deterministic cache prompt",
        agent_name="Test:Cache1",
        expect_json=True,
        provider_chain=["fast_mock"],
        use_cache=True,
        guard=qg,
        custom_invoker=fake_invoker,
    )
    r2, m2 = call_llm_resilient(
        "Deterministic cache prompt",
        agent_name="Test:Cache2",
        expect_json=True,
        provider_chain=["fast_mock"],
        use_cache=True,
        guard=qg,
        custom_invoker=fake_invoker,
    )
    assert r1 == r2
    assert m1 == "Stub/fast_mock"
    assert m2.startswith("cache(")
    assert count["n"] == 1


def test_all_providers_down_fails_fast_with_clear_error():
    qg = QuotaGuard(limits={"p1": 5, "p2": 5})

    def always_down(provider, messages, expect_json, temperature, max_tokens):
        raise ConnectionError(f"{provider} offline")

    with pytest.raises(RuntimeError, match="All LLM providers in fallback chain failed"):
        call_llm_resilient(
            "Will fail cleanly",
            agent_name="Test:AllDown",
            expect_json=True,
            provider_chain=["p1", "p2"],
            guard=qg,
            custom_invoker=always_down,
        )


def test_image_fallback_produces_valid_1080p_graphic_when_flux_exhausted(tmp_path):
    qg = QuotaGuard(limits={"cloudflare_flux": 0, "local_image": 10})
    out_img = tmp_path / "scene_fallback.jpg"
    p, prov = generate_image_resilient(
        "Deep space pulsar energy waves",
        out_img,
        size=(1920, 1080),
        use_cache=False,
        allow_local_fallback=True,
        guard=qg,
    )
    assert p is not None and p.exists()
    assert p.stat().st_size > 8000
    assert prov == "local:procedural_graphic"


def test_tool_recovery_recovers_via_fallback():
    attempts = {"n": 0}

    def flaky_primary():
        attempts["n"] += 1
        raise TimeoutError("upstream timeout")

    res = run_tool_with_recovery(
        "MediaFetcher",
        primary_fn=flaky_primary,
        fallback_fn=lambda err: f"fallback_asset_after:{err[:12]}",
        max_retries=2,
        backoff_sec=0.01,
    )
    assert res.ok is True
    assert res.recovered is True
    assert res.attempts == 2
    assert res.provider == "MediaFetcher:fallback"
    assert attempts["n"] == 2
