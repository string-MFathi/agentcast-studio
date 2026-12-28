"""Pytest integration for the 30-case Critic & Brand Guardrails Golden Evaluation Suite."""
from __future__ import annotations

from evals.run_critic_eval import (
    DEFAULT_DATASET,
    compute_classification_metrics,
    load_golden_dataset,
    run_eval,
)


def test_golden_dataset_has_30_balanced_human_labeled_cases():
    cases = load_golden_dataset(DEFAULT_DATASET)
    assert len(cases) == 30
    ids = [c["id"] for c in cases]
    assert len(set(ids)) == 30
    verdicts = [c["expected_verdict"] for c in cases]
    assert verdicts.count("pass") >= 10
    assert verdicts.count("revise") >= 15
    categories = {c["category"] for c in cases}
    assert {"pass_clean", "fail_low_score", "fail_visual_audit", "fail_brand_guardrail", "edge_boundary"}.issubset(categories)


def test_offline_golden_eval_meets_production_gate():
    report = run_eval(DEFAULT_DATASET, mode="offline")
    m = report["metrics"]
    assert m["total"] == 30
    assert m["accuracy"] == 1.0
    assert m["precision"] == 1.0
    assert m["recall"] == 1.0
    assert m["f1"] == 1.0
    assert m["fpr"] == 0.0
    assert m["fnr"] == 0.0
    assert m["cohens_kappa"] == 1.0
    assert report["mismatches"] == []


def test_classification_metrics_handles_imperfect_predictions():
    pairs = [
        ("revise", "revise"),  # TP
        ("revise", "pass"),    # FN
        ("pass", "revise"),    # FP
        ("pass", "pass"),      # TN
    ]
    m = compute_classification_metrics(pairs, positive_label="revise")
    assert m["tp"] == 1 and m["fn"] == 1 and m["fp"] == 1 and m["tn"] == 1
    assert m["accuracy"] == 0.5
    assert m["precision"] == 0.5
    assert m["recall"] == 0.5
    assert m["f1"] == 0.5
    assert m["cohens_kappa"] == 0.0
