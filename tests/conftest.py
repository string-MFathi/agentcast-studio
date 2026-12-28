"""Shared pytest fixtures: isolates disk caches, quota guard & observability ledger from production files."""
from __future__ import annotations

import pytest


@pytest.fixture(autouse=True)
def isolate_runtime_artifacts(tmp_path, monkeypatch):
    import src.core.observability as obs_mod
    import src.core.provider_gateway as gw_mod
    import src.core.quota_guard as qg_mod

    monkeypatch.setenv("AGENTCAST_QUOTA_OFFLINE", "1")
    monkeypatch.setenv("AGENTCAST_OBS_OFFLINE", "1")
    monkeypatch.setattr(qg_mod, "FALLBACK_QUOTA_FILE", tmp_path / "quota_guard.json")
    monkeypatch.setattr(obs_mod, "OBS_FALLBACK_FILE", tmp_path / "cost_xray_ledger.json")
    monkeypatch.setattr(gw_mod, "LLM_CACHE_DIR", tmp_path / "llm_cache")
    monkeypatch.setattr(gw_mod, "IMAGE_CACHE_DIR", tmp_path / "img_cache")
    yield
