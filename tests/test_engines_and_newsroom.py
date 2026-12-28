"""Unit & integration tests for config-driven newsroom RSS, FastAPI route wiring, and render engine helpers."""
from __future__ import annotations

from unittest.mock import MagicMock

import httpx
from fastapi.testclient import TestClient


def test_newsroom_rss_dynamic_parsing_and_dedup(monkeypatch):
    import src.orchestrator.daily_graph as dg

    rss_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Open-Source Orchestrator v2 Released - TechWire</title>
        <link>https://example.com/1</link>
        <pubDate>Mon, 28 Dec 2026 10:00:00 GMT</pubDate>
        <source>TechWire</source>
      </item>
      <item>
        <title>Open-Source Orchestrator v2 Released - Mirror</title>
        <link>https://example.com/1b</link>
        <pubDate>Mon, 28 Dec 2026 10:05:00 GMT</pubDate>
        <source>Mirror</source>
      </item>
      <item>
        <title>SQLite vs Postgres Checkpointers in Production - DevDigest</title>
        <link>https://example.com/2</link>
        <pubDate>Mon, 28 Dec 2026 11:00:00 GMT</pubDate>
        <source>DevDigest</source>
      </item>
    </channel></rss>"""

    resp = MagicMock()
    resp.status_code = 200
    resp.text = rss_xml

    monkeypatch.setattr(dg, "_load_sources_cfg", lambda: {
        "channel": {"name_en": "Test Newsroom"},
        "news_sources": {"rss_feeds": ["https://example.com/feed.xml"], "queries": []},
    })
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: resp)

    items, errs = dg._fetch_newsroom_candidates_with_meta()
    assert len(items) == 2  # duplicate title prefix deduplicated
    assert items[0]["source_name"] == "TechWire"
    assert items[0]["source_url"] == "https://example.com/1"
    assert errs == []


def test_newsroom_rss_surfaces_http_errors_without_crashing(monkeypatch):
    import src.orchestrator.daily_graph as dg

    bad_resp = MagicMock()
    bad_resp.status_code = 503
    bad_resp.text = "Service Unavailable"

    monkeypatch.setattr(dg, "_load_sources_cfg", lambda: {
        "channel": {"name_en": "Test Newsroom"},
        "news_sources": {"rss_feeds": ["https://example.com/down.xml"], "queries": []},
    })
    monkeypatch.setattr(dg.time, "sleep", lambda _s: None)
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: bad_resp)

    items, errs = dg._fetch_newsroom_candidates_with_meta()
    assert isinstance(items, list)
    assert any("HTTP_503" in e for e in errs)


def _collect_all_paths(routes) -> set[str]:
    found: set[str] = set()
    for r in routes:
        if hasattr(r, "path"):
            found.add(r.path)
        orig = getattr(r, "original_router", None)
        if orig is not None and hasattr(orig, "routes"):
            found.update(_collect_all_paths(orig.routes))
    return found


def test_app_import_and_core_routes_registered(monkeypatch):
    monkeypatch.setenv("AGENTCAST_AUTH_ENABLED", "false")
    from src.control_plane.app import app

    paths = _collect_all_paths(app.routes)
    assert "/health" in paths
    assert "/explainer" in paths
    assert "/shorts" in paths
    assert "/newsroom" in paths
    client = TestClient(app)
    assert client.get("/explainer").status_code == 200
    assert client.get("/shorts").status_code == 200
    assert client.get("/newsroom").status_code == 200


def test_whiteboard_engine_pure_helpers():
    from src.explainer.whiteboard_explainer_engine import _ease_in_out, _ease_out, _resample_polyline

    assert _ease_out(0.0) == 0.0
    assert _ease_out(1.0) == 1.0
    assert 0.5 < _ease_out(0.5) < 1.0
    assert _ease_in_out(0.0) == 0.0
    assert _ease_in_out(1.0) == 1.0
    pts = _resample_polyline([(0, 0), (100, 0)], step_px=20.0)
    assert len(pts) >= 5
    assert pts[0][0] == 0 and round(pts[-1][0]) == 100


def test_cinematic_engine_pure_helpers():
    from src.explainer.cinematic_explainer_engine import _extract_json_value, _is_valid_image, _norm_tok

    assert _norm_tok("Hello, World!") == "helloworld" or "hello" in _norm_tok("Hello, World!")
    parsed = _extract_json_value('Sure! Here is JSON: {"score": 92, "pass": true}')
    assert isinstance(parsed, dict) and parsed["score"] == 92 and parsed["pass"] is True
    assert _is_valid_image(b"not-a-real-image-bytes") is False
