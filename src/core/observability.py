"""AgentCast Studio Observability & Cost X-Ray: Per-Episode Tokens, USD Cost, Render Time & Provider Breakdown."""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent.parent
OBS_FALLBACK_FILE = ROOT / "output" / ".cache" / "cost_xray_ledger.json"

_LOCK = threading.Lock()
_SCHEMA_READY = False
_BOOT_MONOTONIC = time.monotonic()


def get_uptime_sec() -> int:
    return int(max(0.0, time.monotonic() - _BOOT_MONOTONIC))


def _try_pg_pool():
    if os.getenv("AGENTCAST_OBS_OFFLINE", "0") == "1":
        return None
    try:
        from src.db.postgres_store import check_db_alive, get_pool
        if not check_db_alive(timeout_sec=1):
            return None
        return get_pool()
    except Exception:
        return None


def _load_ledger() -> Dict[str, Any]:
    if not OBS_FALLBACK_FILE.exists():
        return {"episodes": [], "llm_events": []}
    try:
        data = json.loads(OBS_FALLBACK_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("episodes", [])
            data.setdefault("llm_events", [])
            return data
    except Exception:
        pass
    return {"episodes": [], "llm_events": []}


def _save_ledger(data: Dict[str, Any]) -> None:
    OBS_FALLBACK_FILE.parent.mkdir(parents=True, exist_ok=True)
    # Keep ledger bounded on disk
    data["episodes"] = (data.get("episodes") or [])[-300:]
    data["llm_events"] = (data.get("llm_events") or [])[-1000:]
    OBS_FALLBACK_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def init_observability_schema() -> bool:
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return True
    pool = _try_pg_pool()
    if pool is None:
        return False
    try:
        with pool.connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS episode_production_metrics (
                    id SERIAL PRIMARY KEY,
                    channel TEXT NOT NULL,
                    episode_ref TEXT NOT NULL,
                    provider_llm TEXT NOT NULL DEFAULT '',
                    provider_tts TEXT NOT NULL DEFAULT '',
                    provider_image TEXT NOT NULL DEFAULT '',
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    completion_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                    render_sec DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                    status TEXT NOT NULL DEFAULT 'ok',
                    meta_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            conn.commit()
        _SCHEMA_READY = True
        return True
    except Exception:
        return False


def record_llm_event_local(
    agent_name: str,
    model_name: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: int,
    cost_usd: float,
    status: str = "ok",
) -> None:
    """Appends lightweight Cost X-Ray LLM telemetry to local JSON ledger (mirrors Postgres llm_telemetry)."""
    evt = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "date": date.today().isoformat(),
        "agent_name": agent_name,
        "model_name": model_name,
        "prompt_tokens": int(prompt_tokens),
        "completion_tokens": int(completion_tokens),
        "total_tokens": int(prompt_tokens) + int(completion_tokens),
        "latency_ms": int(latency_ms),
        "cost_usd": round(float(cost_usd), 6),
        "status": status,
    }
    with _LOCK:
        ledger = _load_ledger()
        ledger["llm_events"].append(evt)
        _save_ledger(ledger)


def record_episode_metric(
    channel: str,
    episode_ref: str,
    *,
    provider_llm: str = "",
    provider_tts: str = "",
    provider_image: str = "",
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    cost_usd: float = 0.0,
    render_sec: float = 0.0,
    status: str = "ok",
    meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Records per-episode production cost, tokens, render time, and providers used."""
    total_tokens = int(prompt_tokens) + int(completion_tokens)
    record = {
        "channel": channel,
        "episode_ref": episode_ref,
        "provider_llm": provider_llm,
        "provider_tts": provider_tts,
        "provider_image": provider_image,
        "prompt_tokens": int(prompt_tokens),
        "completion_tokens": int(completion_tokens),
        "total_tokens": total_tokens,
        "cost_usd": round(float(cost_usd), 6),
        "render_sec": round(float(render_sec), 2),
        "status": status,
        "meta": meta or {},
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    pool = _try_pg_pool()
    if pool is not None and init_observability_schema():
        try:
            with pool.connection() as conn:
                conn.execute(
                    """
                    INSERT INTO episode_production_metrics (
                        channel, episode_ref, provider_llm, provider_tts, provider_image,
                        prompt_tokens, completion_tokens, total_tokens, cost_usd, render_sec, status, meta_json
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                    """,
                    (
                        channel, episode_ref, provider_llm, provider_tts, provider_image,
                        int(prompt_tokens), int(completion_tokens), total_tokens,
                        float(cost_usd), float(render_sec), status,
                        json.dumps(meta or {}, ensure_ascii=False),
                    ),
                )
                conn.commit()
        except Exception:
            pass

    with _LOCK:
        ledger = _load_ledger()
        ledger["episodes"].append(record)
        _save_ledger(ledger)
    return record


class EpisodeCostTracker:
    """Context manager to time an episode/render step and persist Cost X-Ray metrics automatically."""

    def __init__(self, channel: str, episode_ref: str) -> None:
        self.channel = channel
        self.episode_ref = episode_ref
        self.provider_llm = ""
        self.provider_tts = ""
        self.provider_image = ""
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.cost_usd = 0.0
        self.meta: Dict[str, Any] = {}
        self._t0 = 0.0
        self.last_record: Optional[Dict[str, Any]] = None

    def add_llm(self, model_name: str, prompt_tokens: int, completion_tokens: int, cost_usd: float) -> None:
        self.provider_llm = model_name
        self.prompt_tokens += int(prompt_tokens)
        self.completion_tokens += int(completion_tokens)
        self.cost_usd += float(cost_usd)

    def __enter__(self) -> "EpisodeCostTracker":
        self._t0 = time.monotonic()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        elapsed = time.monotonic() - self._t0
        status = "error" if exc_type is not None else "ok"
        if exc_val is not None:
            self.meta["error"] = str(exc_val)[:200]
        self.last_record = record_episode_metric(
            self.channel,
            self.episode_ref,
            provider_llm=self.provider_llm,
            provider_tts=self.provider_tts,
            provider_image=self.provider_image,
            prompt_tokens=self.prompt_tokens,
            completion_tokens=self.completion_tokens,
            cost_usd=self.cost_usd,
            render_sec=elapsed,
            status=status,
            meta=self.meta,
        )
        return False


def get_cost_xray_report(limit_recent: int = 25) -> Dict[str, Any]:
    """Builds the unified Cost X-Ray payload from PostgreSQL (live) or local JSON ledger (offline/CI)."""
    from src.core.quota_guard import quota_guard

    by_model: List[Dict[str, Any]] = []
    by_agent: List[Dict[str, Any]] = []
    recent_episodes: List[Dict[str, Any]] = []
    recent_render_steps: List[Dict[str, Any]] = []
    totals = {
        "llm_calls": 0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "total_cost_usd": 0.0,
        "avg_latency_ms": 0.0,
        "avg_render_sec": 0.0,
    }
    source = "local_ledger"

    pool = _try_pg_pool()
    if pool is not None:
        try:
            init_observability_schema()
            with pool.connection() as conn:
                # 1) Totals from llm_telemetry
                row = conn.execute(
                    """
                    SELECT COUNT(*) AS calls,
                           COALESCE(SUM(prompt_tokens), 0) AS p_tok,
                           COALESCE(SUM(completion_tokens), 0) AS c_tok,
                           COALESCE(SUM(cost_usd), 0.0) AS cost_usd,
                           COALESCE(AVG(latency_ms), 0.0) AS avg_lat
                    FROM llm_telemetry
                    """
                ).fetchone()
                if row:
                    r = dict(row) if isinstance(row, dict) else {
                        "calls": row[0], "p_tok": row[1], "c_tok": row[2], "cost_usd": row[3], "avg_lat": row[4]
                    }
                    totals["llm_calls"] = int(r["calls"] or 0)
                    totals["prompt_tokens"] = int(r["p_tok"] or 0)
                    totals["completion_tokens"] = int(r["c_tok"] or 0)
                    totals["total_tokens"] = totals["prompt_tokens"] + totals["completion_tokens"]
                    totals["total_cost_usd"] = round(float(r["cost_usd"] or 0.0), 6)
                    totals["avg_latency_ms"] = round(float(r["avg_lat"] or 0.0), 1)

                # 2) Breakdown by model/provider
                rows_m = conn.execute(
                    """
                    SELECT model_name,
                           COUNT(*) AS calls,
                           COALESCE(SUM(prompt_tokens + completion_tokens), 0) AS tokens,
                           COALESCE(SUM(cost_usd), 0.0) AS cost_usd,
                           COALESCE(AVG(latency_ms), 0.0) AS avg_latency_ms
                    FROM llm_telemetry
                    GROUP BY model_name
                    ORDER BY calls DESC
                    LIMIT 20
                    """
                ).fetchall()
                for rm in rows_m:
                    d = dict(rm) if isinstance(rm, dict) else {
                        "model_name": rm[0], "calls": rm[1], "tokens": rm[2], "cost_usd": rm[3], "avg_latency_ms": rm[4]
                    }
                    by_model.append({
                        "model": d["model_name"],
                        "calls": int(d["calls"]),
                        "tokens": int(d["tokens"]),
                        "cost_usd": round(float(d["cost_usd"]), 6),
                        "avg_latency_ms": round(float(d["avg_latency_ms"]), 1),
                    })

                # 3) Breakdown by agent
                rows_a = conn.execute(
                    """
                    SELECT agent_name,
                           COUNT(*) AS calls,
                           COALESCE(SUM(prompt_tokens + completion_tokens), 0) AS tokens,
                           COALESCE(SUM(cost_usd), 0.0) AS cost_usd
                    FROM llm_telemetry
                    GROUP BY agent_name
                    ORDER BY tokens DESC
                    LIMIT 20
                    """
                ).fetchall()
                for ra in rows_a:
                    d = dict(ra) if isinstance(ra, dict) else {
                        "agent_name": ra[0], "calls": ra[1], "tokens": ra[2], "cost_usd": ra[3]
                    }
                    by_agent.append({
                        "agent": d["agent_name"],
                        "calls": int(d["calls"]),
                        "tokens": int(d["tokens"]),
                        "cost_usd": round(float(d["cost_usd"]), 6),
                    })

                # 4) Explicit episode_production_metrics
                rows_e = conn.execute(
                    """
                    SELECT channel, episode_ref, provider_llm, provider_tts, provider_image,
                           total_tokens, cost_usd, render_sec, status, created_at
                    FROM episode_production_metrics
                    ORDER BY id DESC
                    LIMIT %s
                    """,
                    (int(limit_recent),),
                ).fetchall()
                for re_row in rows_e:
                    d = dict(re_row) if isinstance(re_row, dict) else {
                        "channel": re_row[0], "episode_ref": re_row[1], "provider_llm": re_row[2],
                        "provider_tts": re_row[3], "provider_image": re_row[4], "total_tokens": re_row[5],
                        "cost_usd": re_row[6], "render_sec": re_row[7], "status": re_row[8], "created_at": re_row[9],
                    }
                    d["created_at"] = str(d["created_at"])
                    d["cost_usd"] = round(float(d["cost_usd"]), 6)
                    d["render_sec"] = round(float(d["render_sec"]), 2)
                    recent_episodes.append(d)

                # 5) Historical render durations from step_executions
                rows_s = conn.execute(
                    """
                    SELECT run_id, step_key, agent_name, status, duration_sec
                    FROM step_executions
                    WHERE duration_sec > 0
                    ORDER BY id DESC
                    LIMIT %s
                    """,
                    (int(limit_recent),),
                ).fetchall()
                for rs in rows_s:
                    d = dict(rs) if isinstance(rs, dict) else {
                        "run_id": rs[0], "step_key": rs[1], "agent_name": rs[2], "status": rs[3], "duration_sec": rs[4]
                    }
                    d["duration_sec"] = round(float(d["duration_sec"]), 2)
                    recent_render_steps.append(d)

                if recent_render_steps:
                    totals["avg_render_sec"] = round(
                        sum(x["duration_sec"] for x in recent_render_steps) / len(recent_render_steps), 2
                    )
                elif recent_episodes:
                    totals["avg_render_sec"] = round(
                        sum(x["render_sec"] for x in recent_episodes) / len(recent_episodes), 2
                    )
            source = "postgresql"
        except Exception:
            pass

    if source == "local_ledger":
        ledger = _load_ledger()
        evts = ledger.get("llm_events") or []
        eps = ledger.get("episodes") or []
        totals["llm_calls"] = len(evts)
        totals["prompt_tokens"] = sum(int(e.get("prompt_tokens", 0)) for e in evts)
        totals["completion_tokens"] = sum(int(e.get("completion_tokens", 0)) for e in evts)
        totals["total_tokens"] = totals["prompt_tokens"] + totals["completion_tokens"]
        totals["total_cost_usd"] = round(sum(float(e.get("cost_usd", 0.0)) for e in evts), 6)
        totals["avg_latency_ms"] = round(
            (sum(int(e.get("latency_ms", 0)) for e in evts) / len(evts)) if evts else 0.0, 1
        )
        model_agg: Dict[str, Dict[str, Any]] = {}
        agent_agg: Dict[str, Dict[str, Any]] = {}
        for e in evts:
            m = str(e.get("model_name") or "unknown")
            ma = model_agg.setdefault(m, {"model": m, "calls": 0, "tokens": 0, "cost_usd": 0.0, "lat_sum": 0})
            ma["calls"] += 1
            ma["tokens"] += int(e.get("total_tokens", 0))
            ma["cost_usd"] = round(ma["cost_usd"] + float(e.get("cost_usd", 0.0)), 6)
            ma["lat_sum"] += int(e.get("latency_ms", 0))

            ag = str(e.get("agent_name") or "unknown")
            aa = agent_agg.setdefault(ag, {"agent": ag, "calls": 0, "tokens": 0, "cost_usd": 0.0})
            aa["calls"] += 1
            aa["tokens"] += int(e.get("total_tokens", 0))
            aa["cost_usd"] = round(aa["cost_usd"] + float(e.get("cost_usd", 0.0)), 6)

        by_model = [
            {
                "model": v["model"],
                "calls": v["calls"],
                "tokens": v["tokens"],
                "cost_usd": v["cost_usd"],
                "avg_latency_ms": round(v["lat_sum"] / max(1, v["calls"]), 1),
            }
            for v in sorted(model_agg.values(), key=lambda x: x["calls"], reverse=True)
        ]
        by_agent = sorted(agent_agg.values(), key=lambda x: x["tokens"], reverse=True)
        recent_episodes = list(reversed(eps[-limit_recent:]))
        if recent_episodes:
            totals["avg_render_sec"] = round(
                sum(float(x.get("render_sec", 0.0)) for x in recent_episodes) / len(recent_episodes), 2
            )

    quota_snap = quota_guard.get_daily_snapshot()
    today_cost = round(sum(float(p.get("cost_usd", 0.0)) for p in quota_snap["providers"].values()), 6)
    today_calls = sum(int(p.get("calls", 0)) for p in quota_snap["providers"].values())

    return {
        "source": source,
        "uptime_sec": get_uptime_sec(),
        "totals": totals,
        "today": {
            "date": quota_snap["date"],
            "api_calls": today_calls,
            "cost_usd": today_cost,
        },
        "by_model": by_model,
        "by_agent": by_agent,
        "recent_episodes": recent_episodes,
        "recent_render_steps": recent_render_steps,
        "quota_daily": quota_snap,
    }
