"""Golden Evaluation Suite (30 human-labeled cases) for AgentCast Studio Critic & Brand Guardrails.

Usage:
    python evals/run_critic_eval.py --mode offline --write-report --min-f1 0.95
    python evals/run_critic_eval.py --mode live --write-report
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.explainer.explainer_brain import evaluate_critic_verdict
from src.shorts_studio.brand_director import _check_guardrails

DEFAULT_DATASET = ROOT / "evals" / "critic_golden_30.jsonl"
DEFAULT_REPORT_MD = ROOT / "evals" / "EVAL_REPORT.md"
DEFAULT_REPORT_JSON = ROOT / "evals" / "latest_report.json"


def load_golden_dataset(path: Path = DEFAULT_DATASET) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        rows.append(json.loads(line))
    return rows


def compute_classification_metrics(pairs: List[Tuple[str, str]], positive_label: str = "revise") -> Dict[str, Any]:
    """Computes Accuracy, Precision, Recall, F1, FPR, FNR, and Cohen's Kappa."""
    tp = fp = tn = fn = 0
    for expected, predicted in pairs:
        exp_pos = expected == positive_label
        pred_pos = predicted == positive_label
        if exp_pos and pred_pos:
            tp += 1
        elif not exp_pos and pred_pos:
            fp += 1
        elif not exp_pos and not pred_pos:
            tn += 1
        else:
            fn += 1

    total = tp + fp + tn + fn
    accuracy = (tp + tn) / total if total else 0.0
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0
    fpr = fp / (fp + tn) if (fp + tn) else 0.0
    fnr = fn / (fn + tp) if (fn + tp) else 0.0

    # Cohen's Kappa
    if total:
        p_yes = ((tp + fp) / total) * ((tp + fn) / total)
        p_no = ((tn + fn) / total) * ((tn + fp) / total)
        pe = p_yes + p_no
        kappa = (accuracy - pe) / (1.0 - pe) if abs(1.0 - pe) > 1e-12 else 1.0
    else:
        kappa = 0.0

    return {
        "total": total,
        "positive_label": positive_label,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "accuracy": round(accuracy, 4),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "fpr": round(fpr, 4),
        "fnr": round(fnr, 4),
        "cohens_kappa": round(kappa, 4),
    }


def _evaluate_case_offline(case: Dict[str, Any]) -> Dict[str, Any]:
    prev_blocked = os.environ.get("BLOCKED_BRANDS")
    try:
        os.environ["BLOCKED_BRANDS"] = str(case.get("blocked_brands") or "")
        brand_warnings = _check_guardrails(str(case.get("text") or ""))
    finally:
        if prev_blocked is None:
            os.environ.pop("BLOCKED_BRANDS", None)
        else:
            os.environ["BLOCKED_BRANDS"] = prev_blocked

    all_warnings = list(case.get("audit_warnings") or []) + brand_warnings
    decision = evaluate_critic_verdict(
        case.get("critique") or {},
        audit_warnings=all_warnings,
        min_pass_score=float(case.get("min_pass_score", 84.0)),
    )
    return {
        "id": case["id"],
        "category": case["category"],
        "expected": case["expected_verdict"],
        "predicted": decision["verdict"],
        "score": decision["overall_score"],
        "warnings_count": len(all_warnings),
        "match": decision["verdict"] == case["expected_verdict"],
    }


def _evaluate_case_live(case: Dict[str, Any]) -> Dict[str, Any]:
    """Optional live LLM-Judge evaluation against human labels (requires configured LLM API key)."""
    from src.core.provider_gateway import parse_json_resilient
    from src.explainer.explainer_brain import call_explainer_llm

    prompt = (
        "You are a strict YouTube script critic. Score the following draft from 0 to 100 "
        "on hook strength, originality, factual grounding, and anti-AI-slop. "
        'Return ONLY JSON: {"overall_score": <0-100>, "issues_to_fix": [<strings>]}.\n\n'
        f"Channel: {case.get('channel')}\nDraft:\n{case.get('text')}\n"
    )
    raw = call_explainer_llm(prompt)
    parsed = parse_json_resilient(raw) if isinstance(raw, str) else {}
    live_case = dict(case)
    live_case["critique"] = parsed if isinstance(parsed, dict) and "overall_score" in parsed else {"overall_score": 0}
    return _evaluate_case_offline(live_case)


def run_eval(dataset_path: Path = DEFAULT_DATASET, mode: str = "offline") -> Dict[str, Any]:
    cases = load_golden_dataset(dataset_path)
    results: List[Dict[str, Any]] = []
    for case in cases:
        if mode == "live":
            results.append(_evaluate_case_live(case))
        else:
            results.append(_evaluate_case_offline(case))

    pairs = [(r["expected"], r["predicted"]) for r in results]
    metrics = compute_classification_metrics(pairs, positive_label="revise")

    by_cat_raw: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in results:
        by_cat_raw[r["category"]].append(r)

    by_category: Dict[str, Dict[str, Any]] = {}
    for cat, items in sorted(by_cat_raw.items()):
        passed = sum(1 for x in items if x["match"])
        by_category[cat] = {
            "total": len(items),
            "matched": passed,
            "accuracy": round(passed / len(items), 4) if items else 0.0,
        }

    return {
        "mode": mode,
        "dataset": str(dataset_path.relative_to(ROOT)) if dataset_path.is_relative_to(ROOT) else str(dataset_path),
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "metrics": metrics,
        "by_category": by_category,
        "mismatches": [r for r in results if not r["match"]],
        "results": results,
    }


def render_markdown_report(report: Dict[str, Any]) -> str:
    m = report["metrics"]
    lines = [
        "# Critic & Brand Guardrails — Golden Evaluation Report (30 Cases)",
        "",
        f"- **Mode:** `{report['mode']}` (deterministic CI gate against `evaluate_critic_verdict()` + `_check_guardrails()`)",
        f"- **Dataset:** `{report['dataset']}` ({m['total']} human-labeled cases: {m['tp'] + m['fn']} `revise`, {m['tn'] + m['fp']} `pass`)",
        f"- **Positive Class:** `revise` (catching low-quality, unverified, visually repetitive, or policy-violating drafts before render)",
        "",
        "## Headline Metrics",
        "",
        "| Metric | Value |",
        "| :--- | ---: |",
        f"| **Accuracy** | `{m['accuracy'] * 100:.1f}%` ({m['tp'] + m['tn']}/{m['total']}) |",
        f"| **Precision (`revise`)** | `{m['precision'] * 100:.1f}%` |",
        f"| **Recall (`revise`)** | `{m['recall'] * 100:.1f}%` |",
        f"| **F1 Score (`revise`)** | `{m['f1'] * 100:.1f}%` |",
        f"| **False Positive Rate (FPR)** | `{m['fpr'] * 100:.1f}%` |",
        f"| **False Negative Rate (FNR)** | `{m['fnr'] * 100:.1f}%` |",
        f"| **Cohen's Kappa (κ)** | `{m['cohens_kappa']:.4f}` |",
        "",
        "## Confusion Matrix",
        "",
        "| | Predicted `revise` | Predicted `pass` |",
        "| :--- | ---: | ---: |",
        f"| **Expected `revise`** | {m['tp']} (TP) | {m['fn']} (FN) |",
        f"| **Expected `pass`** | {m['fp']} (FP) | {m['tn']} (TN) |",
        "",
        "## Category Breakdown",
        "",
        "| Category | Matched / Total | Accuracy |",
        "| :--- | ---: | ---: |",
    ]
    for cat, stats in report["by_category"].items():
        lines.append(f"| `{cat}` | {stats['matched']}/{stats['total']} | `{stats['accuracy'] * 100:.1f}%` |")

    lines += [
        "",
        "## How to Run Live LLM-Judge Agreement",
        "",
        "To measure live LLM-judge agreement against the same 30 human labels (requires API keys in `.env`):",
        "",
        "```bash",
        "python evals/run_critic_eval.py --mode live --write-report",
        "```",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run 30-case Golden Eval for Critic & Guardrails.")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--mode", choices=("offline", "live"), default="offline")
    parser.add_argument("--min-f1", type=float, default=0.95)
    parser.add_argument("--write-report", action="store_true")
    args = parser.parse_args()

    report = run_eval(dataset_path=args.dataset, mode=args.mode)
    m = report["metrics"]
    print(
        f"[Golden Eval | {args.mode}] total={m['total']} "
        f"acc={m['accuracy']:.4f} prec={m['precision']:.4f} rec={m['recall']:.4f} "
        f"f1={m['f1']:.4f} fpr={m['fpr']:.4f} fnr={m['fnr']:.4f} kappa={m['cohens_kappa']:.4f}"
    )
    if args.write_report:
        DEFAULT_REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        DEFAULT_REPORT_MD.write_text(render_markdown_report(report), encoding="utf-8")
        print(f"Wrote {DEFAULT_REPORT_MD} and {DEFAULT_REPORT_JSON}")

    if m["f1"] < args.min_f1:
        print(f"FAILED: F1 {m['f1']:.4f} < required {args.min_f1:.4f}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
