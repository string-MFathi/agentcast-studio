"""Tests for FastAPI Auth, Rate Limiting, Path Traversal Guard, Upgraded /health & Cost X-Ray."""
from __future__ import annotations

from fastapi.testclient import TestClient

from src.control_plane.app import app
from src.core.observability import EpisodeCostTracker, get_cost_xray_report
from src.core.security import rate_limiter


def test_health_public_and_security_headers(monkeypatch):
    monkeypatch.setenv("AGENTCAST_AUTH_ENABLED", "true")
    client = TestClient(app)
    r = client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "uptime_sec" in body
    assert "today_cost_usd" in body
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "SAMEORIGIN"


def test_auth_login_path_traversal_and_rate_limit(monkeypatch):
    monkeypatch.setenv("AGENTCAST_AUTH_ENABLED", "true")
    monkeypatch.setenv("AGENTCAST_ADMIN_USER", "testadmin")
    monkeypatch.setenv("AGENTCAST_ADMIN_PASSWORD", "StrongPass!123")
    monkeypatch.setenv("AGENTCAST_SESSION_SECRET", "a" * 64)
    monkeypatch.setenv("AGENTCAST_GEN_RATE_LIMIT_PER_MIN", "3")
    rate_limiter.reset()

    client = TestClient(app)

    # Blocked before login
    assert client.get("/api/system/cost-xray").status_code == 401
    r_ui = client.get("/explainer", follow_redirects=False)
    assert r_ui.status_code == 302 and "/login" in r_ui.headers.get("location", "")

    # Login with open-redirect attempt sanitized
    r_login = client.post(
        "/api/auth/login",
        json={"username": "testadmin", "password": "StrongPass!123", "next": "//evil.example"},
    )
    assert r_login.status_code == 200
    assert r_login.json()["next"] == "/"

    # Authenticated Cost X-Ray works
    r_cx = client.get("/api/system/cost-xray")
    assert r_cx.status_code == 200
    assert "totals" in r_cx.json() and "by_model" in r_cx.json()

    # Path traversal blocked across all 3 media endpoints
    for payload in ("../.env", "../../etc/passwd", "../shorts_studio_sibling/secret.txt"):
        assert client.get("/api/shorts/media", params={"path": payload}).status_code in (400, 404)
        assert client.get("/api/explainer/media", params={"path": payload}).status_code in (400, 404)
        assert client.get("/api/files/stream", params={"path": payload}).status_code in (400, 404)

    # Rate limit triggers 429 on 4th rapid POST
    rate_limiter.reset()
    statuses = [client.post("/api/shorts/chat", json={"message": ""}).status_code for _ in range(4)]
    assert statuses[-1] == 429


def test_episode_cost_tracker_and_cost_xray_aggregation():
    with EpisodeCostTracker("explainer", "CUR-TEST-01") as tr:
        tr.add_llm("Gemini/gemini-2.5-flash-lite", prompt_tokens=1200, completion_tokens=450, cost_usd=0.000225)
        tr.provider_tts = "edge_tts(en)"
        tr.provider_image = "cloudflare_flux"

    assert tr.last_record is not None
    assert tr.last_record["total_tokens"] == 1650
    assert tr.last_record["status"] == "ok"

    report = get_cost_xray_report(limit_recent=10)
    assert report["source"] == "local_ledger"
    assert len(report["recent_episodes"]) >= 1
    assert report["recent_episodes"][0]["episode_ref"] == "CUR-TEST-01"


def test_unified_studio_chrome_renders_across_all_three_channels(monkeypatch):
    monkeypatch.setenv("AGENTCAST_AUTH_ENABLED", "false")
    client = TestClient(app)
    for route in ("/", "/explainer", "/shorts"):
        r = client.get(route)
        assert r.status_code == 200, f"{route} returned {r.status_code}"
        html = r.text
        assert 'id="agentcastStudioBar"' in html
        assert 'id="acXrayOverlay"' in html
        assert 'href="/logout"' in html


def test_command_center_api_and_all_four_routes(monkeypatch):
    monkeypatch.setenv("AGENTCAST_AUTH_ENABLED", "false")
    client = TestClient(app)

    for route in ("/", "/newsroom", "/explainer", "/shorts"):
        r = client.get(route)
        assert r.status_code == 200, f"{route} returned {r.status_code}"
        assert 'id="agentcastStudioBar"' in r.text
        assert 'id="agentcastSidebar"' in r.text
        assert 'id="acLangEn"' in r.text and 'id="acLangAr"' in r.text

    r_root = client.get("/")
    assert 'id="view-topology"' in r_root.text
    assert 'id="ccChart24h"' in r_root.text

    r_api = client.get("/api/system/command-center")
    assert r_api.status_code == 200
    body = r_api.json()
    assert len(body.get("fleet") or []) == 3
    assert len(body.get("timeline_24h") or []) == 24
    assert body.get("tts_quota_savings_pct") == 80


def test_missing_session_secret_fails_closed_with_503(monkeypatch):
    monkeypatch.setenv("AGENTCAST_AUTH_ENABLED", "true")
    monkeypatch.setenv("AGENTCAST_ADMIN_USER", "testadmin")
    monkeypatch.setenv("AGENTCAST_ADMIN_PASSWORD", "StrongPass!123")
    monkeypatch.setenv("AGENTCAST_SESSION_SECRET", "")
    monkeypatch.setenv("AGENTCAST_API_KEY", "")
    rate_limiter.reset()

    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/api/system/cost-xray").status_code == 503
    r_login = client.post(
        "/api/auth/login",
        json={"username": "testadmin", "password": "StrongPass!123"},
    )
    assert r_login.status_code == 503


def test_rate_limiter_ignores_spoofed_xff_unless_trust_proxy_enabled(monkeypatch):
    monkeypatch.setenv("AGENTCAST_AUTH_ENABLED", "false")
    monkeypatch.setenv("AGENTCAST_TRUST_PROXY", "false")
    monkeypatch.setenv("AGENTCAST_GEN_RATE_LIMIT_PER_MIN", "2")
    rate_limiter.reset()

    client = TestClient(app)
    statuses = [
        client.post(
            "/api/shorts/chat",
            json={"message": ""},
            headers={"X-Forwarded-For": f"10.0.0.{i}"},
        ).status_code
        for i in range(1, 4)
    ]
    assert statuses[-1] == 429
