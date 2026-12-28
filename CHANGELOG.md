# Changelog

All notable changes to **AgentCast Studio (Open-Core Template)** are documented in this file.

## [2.0.0] — 2026-12-28

### Added
- **Open-Core Template Architecture:** Decoupled reusable media pipeline engine from proprietary channel configurations.
- **3 Reusable Production Archetypes (`blueprints/`):** `explainer_1080p.json`, `shorts_studio.json`, and `newsroom_hitl.json`.
- **CLI Channel Scaffolder (`scripts/create_channel.py`):** Generate new channel blueprints from any archetype in one command.
- **33/33 Automated Tests & 30-Case Golden Eval (`F1 1.00`, `κ 1.00`):** Full offline verification plus live Docker Compose CI smoke test.
- **Hardened Control Plane:** Fail-closed `HMAC-SHA256` sessions (`503` if secret unset), proxy-aware rate limiting, localhost-only Docker bindings, and EN/AR (`LTR ↔ RTL`) Command Center.
