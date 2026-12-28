"""Offline unit tests for the real LangGraph orchestrator (src/orchestrator/daily_graph.py)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

import pytest
from langgraph.checkpoint.memory import MemorySaver

import src.orchestrator.daily_graph as dg


class _InMemoryPostgresSaver(MemorySaver):
    """Drop-in offline substitute for PostgresSaver that exposes a no-op setup()."""

    def __init__(self, _pool: Any = None) -> None:
        super().__init__()

    def setup(self) -> None:
        return None


@pytest.fixture()
def isolated_daily_graph(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Isolates daily_graph from PostgreSQL, disk outputs, and external news/video factories."""
    recorded: Dict[str, Any] = {
        "runs": [],
        "steps": [],
        "short1_called": 0,
        "suite_called": 0,
    }

    dg.reset_graph()
    monkeypatch.setattr(dg, "ROOT", tmp_path)
    monkeypatch.setattr(dg, "RELEASES_ROOT", tmp_path / "output" / "releases")
    monkeypatch.setattr(dg, "get_pool", lambda: object())
    monkeypatch.setattr(dg, "PostgresSaver", _InMemoryPostgresSaver)
    monkeypatch.setattr(
        dg,
        "_get_legend",
        lambda ep: {"episode": ep, "name_ar": "حسن شحاتة", "slug": "hassan_shehata"},
    )
    monkeypatch.setattr(
        dg,
        "upsert_daily_run",
        lambda *args, **kwargs: recorded["runs"].append((args, kwargs)),
    )
    monkeypatch.setattr(
        dg,
        "upsert_step",
        lambda *args, **kwargs: recorded["steps"].append((args, kwargs)),
    )
    monkeypatch.setattr(
        dg,
        "save_news_candidates",
        lambda run_id, items: list(items),
    )

    def _fake_short1(state: Dict[str, Any]) -> Dict[str, Any]:
        recorded["short1_called"] += 1
        assert Path(state["curated_brief_path"]).is_file()
        return {"completed_steps": list(state.get("completed_steps") or []) + ["short_01"]}

    def _fake_suite(state: Dict[str, Any]) -> Dict[str, Any]:
        recorded["suite_called"] += 1
        return {
            "completed_steps": list(state.get("completed_steps") or []) + ["autonomous_suite"],
            "status": "completed",
        }

    monkeypatch.setattr(dg, "produce_short1_node", _fake_short1)
    monkeypatch.setattr(dg, "produce_autonomous_suite_node", _fake_suite)

    try:
        yield recorded, tmp_path
    finally:
        dg.reset_graph()
        dg.clear_cancel_run()


def test_daily_graph_topology_compiles_with_expected_nodes(isolated_daily_graph):
    graph = dg.get_daily_graph()
    nodes = set(graph.get_graph().nodes.keys())
    for expected in (
        "collect_news",
        "human_news_approval",
        "produce_short1",
        "produce_autonomous_suite",
    ):
        assert expected in nodes


def test_daily_graph_pauses_at_hitl_interrupt_and_resumes_to_completion(
    isolated_daily_graph, monkeypatch: pytest.MonkeyPatch
):
    recorded, tmp_path = isolated_daily_graph
    sample_candidates: List[Dict[str, Any]] = [
        {"title": "غرفة الأخبار يبدأ الاستعداد للمباراة القادمة", "source": "local_test"},
        {"title": "تقرير فني عن خط الوسط", "source": "local_test"},
    ]
    monkeypatch.setattr(dg, "_fetch_newsroom_candidates_with_meta", lambda: (sample_candidates, []))

    # 1) Start run -> should collect news and pause at human_news_approval interrupt()
    run_id = dg.start_daily_graph_run(episode_num=9, include_longform=False)
    graph = dg.get_daily_graph()
    cfg = {"configurable": {"thread_id": run_id}}
    snap_paused = graph.get_state(cfg)

    assert "human_news_approval" in snap_paused.next
    assert recorded["short1_called"] == 0
    assert recorded["suite_called"] == 0
    assert snap_paused.values["status"] == "waiting_news_approval"

    # Verify interrupt payload carries stage & candidate count
    interrupts = [intr for task in snap_paused.tasks for intr in getattr(task, "interrupts", ())]
    assert interrupts, "Expected an active LangGraph HITL interrupt at human_news_approval"
    assert interrupts[0].value["stage"] == "news_approval"
    assert interrupts[0].value["run_id"] == run_id
    assert interrupts[0].value["candidates_count"] == 2

    # 2) Human approves 1 story -> resume graph to END
    approved = [sample_candidates[0]]
    dg.resume_daily_graph_with_news(run_id, approved)

    snap_done = graph.get_state(cfg)
    assert snap_done.next == ()
    assert snap_done.values["status"] == "completed"
    assert recorded["short1_called"] == 1
    assert recorded["suite_called"] == 1

    brief_path = tmp_path / "output" / "releases" / run_id / "approved_news_brief.json"
    assert brief_path.is_file()
    brief_data = json.loads(brief_path.read_text(encoding="utf-8"))
    assert brief_data["approved_by_human"] is True
    assert len(brief_data["stories"]) == 1


def test_collect_news_node_fails_cleanly_when_zero_candidates(
    isolated_daily_graph, monkeypatch: pytest.MonkeyPatch
):
    recorded, _ = isolated_daily_graph
    monkeypatch.setattr(dg, "_fetch_newsroom_candidates_with_meta", lambda: ([], ["RSS timeout"]))

    with pytest.raises(RuntimeError, match="RSS timeout"):
        dg.start_daily_graph_run(episode_num=10, include_longform=False)

    assert recorded["short1_called"] == 0
    assert any(kw.get("status") == "failed" for _, kw in recorded["runs"])


def test_cancel_run_flag_lifecycle():
    dg.clear_cancel_run()
    assert dg.is_cancel_requested() is False
    dg.request_cancel_run()
    assert dg.is_cancel_requested() is True
    dg.clear_cancel_run()
    assert dg.is_cancel_requested() is False
