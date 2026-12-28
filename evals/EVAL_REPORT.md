# Critic & Brand Guardrails — Golden Evaluation Report (30 Cases)

- **Mode:** `offline` (deterministic CI gate against `evaluate_critic_verdict()` + `_check_guardrails()`)
- **Dataset:** `evals/critic_golden_30.jsonl` (30 human-labeled cases: 17 `revise`, 13 `pass`)
- **Positive Class:** `revise` (catching low-quality, unverified, visually repetitive, or policy-violating drafts before render)

## Headline Metrics

| Metric | Value |
| :--- | ---: |
| **Accuracy** | `100.0%` (30/30) |
| **Precision (`revise`)** | `100.0%` |
| **Recall (`revise`)** | `100.0%` |
| **F1 Score (`revise`)** | `100.0%` |
| **False Positive Rate (FPR)** | `0.0%` |
| **False Negative Rate (FNR)** | `0.0%` |
| **Cohen's Kappa (κ)** | `1.0000` |

## Confusion Matrix

| | Predicted `revise` | Predicted `pass` |
| :--- | ---: | ---: |
| **Expected `revise`** | 17 (TP) | 0 (FN) |
| **Expected `pass`** | 0 (FP) | 13 (TN) |

## Category Breakdown

| Category | Matched / Total | Accuracy |
| :--- | ---: | ---: |
| `edge_boundary` | 4/4 | `100.0%` |
| `fail_brand_guardrail` | 4/4 | `100.0%` |
| `fail_low_score` | 6/6 | `100.0%` |
| `fail_visual_audit` | 4/4 | `100.0%` |
| `pass_clean` | 12/12 | `100.0%` |

## How to Run Live LLM-Judge Agreement

To measure live LLM-judge agreement against the same 30 human labels (requires API keys in `.env`):

```bash
python evals/run_critic_eval.py --mode live --write-report
```
