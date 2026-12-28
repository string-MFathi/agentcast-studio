# AgentCast Studio (Open-Core Template)

[![CI](https://github.com/string-MFathi/agentcast-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/string-MFathi/agentcast-studio/actions/workflows/ci.yml)
[![Pages](https://github.com/string-MFathi/agentcast-studio/actions/workflows/pages.yml/badge.svg)](https://string-MFathi.github.io/agentcast-studio/)
[![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

**Self-hosted multi-channel AI media pipeline and operations control plane template** built with FastAPI, LangGraph, PostgreSQL (`pgvector`), LiteLLM, and FFmpeg.  
Clone this repository to launch your own automated YouTube channels (1080p long-form explainers, 9:16 Shorts, or HITL newsrooms) with durable checkpoints, human-in-the-loop approval gates, and automatic recovery from LLM/TTS quota limits.

- **Interactive Static Demo (Live):** [string-MFathi.github.io/agentcast-studio](https://string-MFathi.github.io/agentcast-studio/)
- **Engineering Case Study:** [docs/CASE_STUDY.md](docs/CASE_STUDY.md)
- **30-Case Critic & Guardrails Eval Report:** [evals/EVAL_REPORT.md](evals/EVAL_REPORT.md)
- **Release History:** [CHANGELOG.md](CHANGELOG.md)

### Live Control Plane Preview (`v2.0.0 Open-Core`)

![AgentCast Studio v2.0.0 Control Plane Preview](docs/assets/demo_render_preview.gif)

*Captured directly from the refactored **v2.0.0 Open-Core** control plane (`33/33` offline `pytest`, 30-case Golden Eval `F1 = 1.00`, `κ = 1.00`). See the [interactive live demo](https://string-MFathi.github.io/agentcast-studio/) for full-resolution views of every workspace.*

---

## Included Production Archetypes (`blueprints/`)

AgentCast Studio separates the **media pipeline engine** from **channel strategy**. Pick an archetype, customize its JSON blueprint, and run:

| Archetype | Format | Core Capabilities |
| :--- | :--- | :--- |
| **`explainer_1080p`** | 16:9 Long-Form + 9:16 Cut | Whiteboard/visual scene generation, Critic score gate (`>= 84.0`), visual variety audit. |
| **`shorts_studio`** | 9:16 Vertical Shorts | 1-call batched TTS + FFmpeg `silencedetect` splitting (**80% fewer TTS calls**), brand guardrails. |
| **`newsroom_hitl`** | 16:9 Daily Brief + Shorts | RSS ingestion + LangGraph `PostgresSaver` + `interrupt()` / `Command(resume=...)` human approval gate. |

### Create Your Own Channel in 10 Seconds

```bash
python scripts/create_channel.py --name "My Tech Brief" --archetype shorts_studio --language en-US
```

This scaffolds a ready-to-edit blueprint at `blueprints/my_tech_brief.json` with voice chains, LLM failover priority, critic thresholds, and guardrails.

---

## System Architecture

![AgentCast Studio System Architecture](docs/architecture.svg)

Core execution flow:
1. **Control Plane (`src/control_plane/app.py` + `src/core/command_center.py`):** FastAPI server with `lifespan` startup, signed `HMAC-SHA256` sessions, sliding-window rate limiting, Cost X-Ray telemetry, and an EN/AR (`LTR ↔ RTL`) web dashboard.
2. **Orchestrator (`src/orchestrator/daily_graph.py`):** LangGraph `StateGraph` backed by `PostgresSaver` with explicit `interrupt()` / `Command(resume=...)` human approval gates before rendering.
3. **Resilient Provider Gateway (`src/core/provider_gateway.py` + `src/core/quota_guard.py`):** Multi-provider LiteLLM failover chain, SHA-256 prompt disk cache, and `429 RPD` circuit breaking.
4. **Critic & Brand Guardrails (`evals/`):** Score threshold (`>= 84.0`), visual audit overrides, and blocked-brand checks verified against a 30-case human-labeled golden suite.
5. **Media & Voice Pipeline (`src/longform/`, `src/shorts/`, `blueprints/`):** Single-call batched TTS split via FFmpeg `silencedetect` midpoints, Pillow/Playwright frame generation, and 1080p / 9:16 FFmpeg assembly.

---

## Quickstart

### Option 1: Docker Compose (Recommended)

```bash
git clone https://github.com/string-MFathi/agentcast-studio.git
cd agentcast-studio
cp .env.example .env
# Edit .env: set POSTGRES_PASSWORD, AGENTCAST_ADMIN_PASSWORD, and a 64-char AGENTCAST_SESSION_SECRET
docker compose up -d --build
```

Verify health (bound to `127.0.0.1` only by default):

```bash
curl -fsS http://127.0.0.1:8080/health
```

Open `http://127.0.0.1:8080/login` to access the Command Center. For secure remote access over Tailscale or Cloudflare Tunnel, see [docs/REMOTE_ACCESS.md](docs/REMOTE_ACCESS.md).

### Option 2: Local Development (Python 3.11)

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.docker.txt
pytest -v
python evals/run_critic_eval.py --mode offline --min-f1 0.95
```

---

## Verification & Quality Gates

| Gate | Status | Details |
| :--- | :--- | :--- |
| **Automated Test Suite** | `33/33` passing | LangGraph HITL, 429 failover, FFmpeg silence split, security fail-closed/XFF, channel scaffolder, evals |
| **30-Case Golden Eval (Offline CI)** | `F1 1.00` · `κ 1.00` | `Accuracy 100%` · `Precision 100%` · `Recall 100%` ([evals/EVAL_REPORT.md](evals/EVAL_REPORT.md)) |
| **Container Smoke Test** | Live CI Green | Boots PostgreSQL + Control Plane in GitHub Actions, verifies `/health` (`db_alive: true`) and `401` auth gate |

---

<!-- GALLERY_START -->
## Control Plane & Workspace Screenshots (`v2.0.0`)

All captures below were taken directly from the refactored **v2.0.0 Open-Core** control plane running against PostgreSQL (`pgvector`).

| Command Center Overview | 24h Agent Topology & Orchestration |
| :---: | :---: |
| ![Command Center Overview](docs/assets/02_command_center_en.png) | ![24h Agent Topology](docs/assets/03_agent_topology_24h_en.png) |
| **Cost X-Ray & 6-Provider LiteLLM Gateway** | **HITL Approval Gate & Verified Backups** |
| ![Cost X-Ray & Gateway](docs/assets/04_cost_xray_gateway_en.png) | ![HITL Reviews & Backups](docs/assets/05_hitl_reviews_backups_en.png) |
| **Explainer 1080p Workspace** | **Shorts Studio 9:16 Workspace** |
| ![Explainer 1080p Workspace](docs/assets/06_explainer_workspace_en.png) | ![Shorts Studio Workspace](docs/assets/07_shorts_workspace_en.png) |
| **Newsroom HITL Workspace** | **Signed HMAC-SHA256 Login Gate** |
| ![Newsroom HITL Workspace](docs/assets/08_newsroom_workspace_en.png) | ![Signed HMAC Login Gate](docs/assets/01_login_gate.png) |
| **⌘K Quick Command Palette** | **Native Arabic RTL Mode (`AR \| EN`)** |
| ![Command Palette](docs/assets/09_command_palette_en.png) | ![Bilingual Arabic RTL](docs/assets/10_bilingual_rtl_ar.png) |
<!-- GALLERY_END -->

---

## Limitations & Risks

Being transparent about current trade-offs clarifies where AgentCast Studio fits out of the box and what requires additional hardening for multi-team production deployments:

* **Observability & Exception Hygiene (Partial Migration):** The 4 core control-plane/gateway modules (`app.py`, `provider_gateway.py`, `quota_guard.py`, `daily_graph.py`) and primary render engines now use Python's `logging` module with **`0`** silent `except: pass` blocks in the core 4 files (`61` `logging.*` calls added). Across the broader `src/` codebase (`35,159` lines), **`220`** legacy `print()` calls, **`356`** broad `except Exception` handlers, and **`113`** remaining `except: pass` blocks are still pending cleanup.
* **Automated Test Scope:** The offline CI suite (`33/33` passing tests) verifies LangGraph `interrupt()`/`resume` HITL gates, provider failover and `QuotaGuard`, HMAC auth and path-traversal security, dynamic newsroom RSS parsing, FastAPI workspace routes, the 30-case Golden Eval, and pure helper logic inside the whiteboard and cinematic render engines. Full end-to-end FFmpeg/Playwright media renders are **not** executed in CI.
* **Single-Node Control Plane:** Docker Compose targets a single-operator node (`PostgreSQL` + `FastAPI`). Multi-tenant RBAC, distributed job queues (Celery/Temporal), and external object storage (S3/R2) are out of scope for the Open-Core template.
* **External Provider & Feed Volatility:** Multi-provider failover and cooldown isolation absorb transient 429/5xx failures, but third-party free-tier LLM/TTS APIs, Google News RSS feeds, and stock media endpoints can change rate limits or schemas without notice.
* **Static Demo vs. Live Persistence:** The GitHub Pages demo runs client-side simulations for failover, Cost X-Ray, and HITL state; durable checkpoints require running PostgreSQL locally or via Docker Compose.

---

## License

MIT License — see [LICENSE](LICENSE).
