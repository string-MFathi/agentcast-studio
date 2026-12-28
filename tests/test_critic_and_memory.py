"""Tests for Critic Agent Scoring/Verdict Gate, Blueprints, JSON Recovery & Brand Guardrails."""
from __future__ import annotations
import json

from src.core.blueprints import list_blueprints, load_blueprint
from src.core.provider_gateway import enrich_prompt_with_memory_and_blueprint, parse_json_resilient
from src.explainer.explainer_brain import evaluate_critic_verdict
from src.shorts_studio.brand_director import _check_guardrails


def test_critic_passes_high_score_without_warnings():
    critique = {
        "overall_score": 91,
        "breakdown": {
            "hook_strength": 19,
            "originality": 18,
            "playlist_fidelity": 18,
            "anti_ai_slop": 18,
            "visual_renderability": 18,
        },
        "issues_to_fix": [],
        "weak_chapter_ids": [],
    }
    decision = evaluate_critic_verdict(critique, audit_warnings=[], min_pass_score=84.0)
    assert decision["verdict"] == "pass"
    assert decision["needs_revision"] is False
    assert decision["overall_score"] == 91.0


def test_critic_triggers_revision_when_below_threshold_or_audit_warns():
    low_score = evaluate_critic_verdict(
        {"overall_score": 76, "issues_to_fix": ["Hook feels generic"], "weak_chapter_ids": [1, 3, 5]},
        audit_warnings=[],
        min_pass_score=84.0,
    )
    assert low_score["verdict"] == "revise"
    assert low_score["needs_revision"] is True
    assert low_score["weak_chapter_ids"] == [1, 3]

    # Even a 90 score must revise if automated visual/cliche audit raised a warning
    warn_case = evaluate_critic_verdict(
        {"overall_score": 90, "issues_to_fix": []},
        audit_warnings=["Repeated visual motif detected in chapter 2"],
        min_pass_score=84.0,
    )
    assert warn_case["verdict"] == "revise"
    assert "Repeated visual motif" in warn_case["issues"][0]


def test_resilient_json_parser_handles_fences_and_trailing_commas():
    messy = 'Sure! Here is the JSON:\n```json\n{"overall_score": 88, "verdict": "pass",}\n```'
    parsed = parse_json_resilient(messy)
    assert parsed == {"overall_score": 88, "verdict": "pass"}


def test_blueprints_registry_and_prompt_enrichment():
    bps = list_blueprints()
    ids = {b["blueprint_id"] for b in bps}
    assert {"explainer_1080p", "shorts_studio", "newsroom_hitl"}.issubset(ids)

    bp = load_blueprint("explainer_1080p")
    assert bp["critic_min_score"] >= 80

    enriched = enrich_prompt_with_memory_and_blueprint(
        "Write an intro about rogue planets.",
        blueprint_id="explainer_1080p",
    )
    assert "[Channel Blueprint: explainer_1080p" in enriched
    assert "Write an intro about rogue planets." in enriched


def test_shorts_studio_brand_guardrails_block_forbidden_mentions(monkeypatch):
    monkeypatch.setenv("BLOCKED_BRANDS", "ConfidentialClientX,SecretPartnerY")
    assert _check_guardrails("نص نظيف عن بناء وكلاء الذكاء الاصطناعي.") == []
    warns = _check_guardrails("تجربة على منصة ConfidentialClientX بدون إذن")
    assert len(warns) == 1


def test_create_channel_scaffolder_generates_valid_blueprint(tmp_path):
    from scripts.create_channel import create_channel

    out = create_channel("My Finance Brief", "shorts_studio", language="en-US", out_dir=tmp_path)
    assert out.exists()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["blueprint_id"] == "my_finance_brief"
    assert data["archetype"] == "shorts_studio"
    assert data["language"] == "en-US"
