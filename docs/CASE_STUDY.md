# AgentCast Studio — Engineering Case Study

## 1. Problem & Constraints

Running multiple automated YouTube channels (English explainers, Arabic technical Shorts, and sports documentary briefs) on a solo budget breaks quickly if built as naive LLM scripts:

1. **Quota Exhaustion Mid-Render:** Synthesizing 5–8 voice beats per Short individually burns daily Gemini TTS quotas (`429 RPD`) and leaves half-rendered episodes on disk.
2. **Silent Provider Outages:** Free and low-cost LLM tiers frequently return `429` or `503` errors; retrying the same vendor blocks background workers indefinitely.
3. **Unchecked Publishing Risk:** Automated news scraping or brand scripts without human approval or deterministic guardrails risk factual errors or confidential client leaks.
4. **Zero Cost & Failure Visibility:** Without structured telemetry, it is impossible to tell which channel, model, or prompt is burning tokens or failing silently.

**Operating Constraint:** Single-operator, self-hosted execution on local hardware (Docker Compose + PostgreSQL 16 + FFmpeg) with near-zero monthly API spend and safe remote access over Tailscale.

---

## 2. Architecture & Key Engineering Trade-offs

### A. Durable LangGraph Orchestration with HITL (`src/orchestrator/daily_graph.py`)
Instead of a linear cron script, the daily newsroom pipeline runs as a compiled LangGraph `StateGraph` backed by `PostgresSaver`:
- `collect_news` gathers candidate stories and persists them in PostgreSQL.
- `human_news_approval` calls `interrupt()`, pausing the graph durably until the operator reviews and selects verified stories in the dashboard.
- `Command(resume={"approved_items": ...})` writes `approved_news_brief.json` and resumes into `produce_short1` and `produce_autonomous_suite`.

**Trade-off:** Adds PostgreSQL checkpointing complexity, but eliminates unattended publishing of unverified news and allows crash-safe recovery across 43+ recorded checkpoints.

### B. 80% TTS Quota Reduction via Batched Synthesis + FFmpeg Silence Split
Rather than calling TTS once per scene (5 calls per Short), scenes are concatenated with explicit pause markers, synthesized in **1 API call**, and split locally using FFmpeg's `silencedetect` filter midpoints (`tests/test_audio_silence_split.py`).
- **Result:** 80% fewer TTS calls and uniform narrator pacing/tone across all beats, with automatic fallback to `Edge-TTS` and local offline TTS when cloud keys are exhausted.

### C. 6-Provider Resilient Gateway (`LiteLLM` + `QuotaGuard`)
Every LLM call passes through `src/core/provider_gateway.py`:
- SHA-256 prompt-hash disk caching prevents duplicate spend on retries.
- `QuotaGuard` circuit-breaks providers hitting daily limits (`429 RPD`) and routes across `FreeLLMAPI → Gemini → Mistral → Groq → OpenRouter → Ollama`.
- Local Ollama TCP probing times out in `< 0.6s` so offline local models never stall the chain.

### D. Fail-Closed Security & Localhost Isolation (`src/core/security.py`, `docker-compose.yml`)
- Docker ports (`8080`, `5433`) bind strictly to `127.0.0.1` so the control plane is never exposed on public LAN/WAN interfaces.
- `POSTGRES_PASSWORD` is mandatory (no hardcoded default in Compose).
- When `AGENTCAST_AUTH_ENABLED=true`, missing or placeholder `AGENTCAST_SESSION_SECRET` values fail closed with `HTTP 503` instead of falling back to predictable runtime values.
- Sliding-window rate limiting ignores spoofed `X-Forwarded-For` headers unless `AGENTCAST_TRUST_PROXY=true`.
- All three media streaming endpoints enforce `Path.resolve()` + `Path.is_relative_to()` to block path traversal.

---

## 3. Verification & 30-Case Golden Evaluation

To move beyond "LLM-as-a-judge vibes," the Critic and Brand Guardrails decision layer is evaluated against a 30-case human-labeled dataset (`evals/critic_golden_30.jsonl`) covering:
- Clean high-scoring scripts (`pass_clean`)
- AI-slop, vague hype, and hallucinated claims (`fail_low_score`)
- High LLM scores (`87–91`) overridden by automated visual/copyright warnings (`fail_visual_audit`)
- English and Arabic confidential client name leaks (`fail_brand_guardrail`)
- Threshold and fallback-sum boundary cases (`edge_boundary`: `84.0` pass vs `83.9` revise)

**Verified Snapshot (Release `v2.0.0`):**
- **Live Single-Operator Telemetry:** `161` logged LLM calls (`~400.7K` tokens), `51` calls in a 24h window across 3 agents, `58` published outputs, `936` rendered MP4 artifacts on disk, `43` LangGraph checkpoints.
- **Automated Test Suite:** `33/33` offline `pytest` tests passing in CI (including LangGraph `interrupt()`/`resume` tests, 429 failover, FFmpeg silence split, security fail-closed/XFF tests, and golden eval tests).
- **Golden Eval (Offline Deterministic CI Gate):** `Accuracy 100%`, `Precision 100%`, `Recall 100%`, `F1 1.00`, `Cohen's κ 1.00` (see `evals/EVAL_REPORT.md`).
- **Live Container Smoke Test:** GitHub Actions boots PostgreSQL + Control Plane via `docker compose up -d`, asserts `/health` returns `db_alive: true`, and verifies unauthenticated `/api/system/cost-xray` returns `HTTP 401`.

---

## 4. Lessons Learned & Next Engineering Steps

1. **Deterministic Gates Beat Pure LLM Judges:** Enforcing visual-variety audits and regex brand guardrails *after* the LLM critic caught high-scoring drafts (`88–95`) that would otherwise leak private client names or repeat static scenes.
2. **Security Defaults Must Fail Closed:** Early prototypes fell back to PID-derived secrets and default Compose passwords; hard-failing with `503` and required env vars prevents accidental insecure deployments.
3. **Next Refactoring Targets:** Break down large legacy channel render modules into smaller testable units, replace remaining `print()` calls in channel scripts with structured `logging`, and run periodic `--mode live` golden eval snapshots to track LLM-judge drift across model updates.
