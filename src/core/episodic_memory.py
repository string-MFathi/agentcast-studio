"""Skill #8: Episodic & Long-Term Memory backed by PostgreSQL for cross-episode learning & deduplication."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from src.db.postgres_store import get_pool


def _rf(row: Any, key: str, idx: int = 0) -> Any:
    return row[key] if isinstance(row, dict) else row[idx]


def init_episodic_memory_schema() -> None:
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS agent_episodic_memory (
                    id SERIAL PRIMARY KEY,
                    channel_key TEXT NOT NULL,
                    episode_ref TEXT NOT NULL,
                    memory_type TEXT NOT NULL DEFAULT 'episode_outcome',
                    title TEXT NOT NULL DEFAULT '',
                    hook_text TEXT NOT NULL DEFAULT '',
                    motifs_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                    critic_score REAL NOT NULL DEFAULT 0,
                    metrics_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                    lesson_summary TEXT NOT NULL DEFAULT '',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    UNIQUE (channel_key, episode_ref, memory_type)
                );
                """
            )
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_ep_mem_channel_created ON agent_episodic_memory (channel_key, created_at DESC);"
            )
        conn.commit()


def record_episode_memory(
    channel_key: str,
    episode_ref: str,
    title: str = "",
    hook_text: str = "",
    motifs: Optional[List[str]] = None,
    critic_score: float = 0.0,
    metrics: Optional[Dict[str, Any]] = None,
    lesson_summary: str = "",
    memory_type: str = "episode_outcome",
) -> Dict[str, Any]:
    init_episodic_memory_schema()
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agent_episodic_memory
                    (channel_key, episode_ref, memory_type, title, hook_text, motifs_json, critic_score, metrics_json, lesson_summary)
                VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s::jsonb, %s)
                ON CONFLICT (channel_key, episode_ref, memory_type) DO UPDATE SET
                    title = EXCLUDED.title,
                    hook_text = EXCLUDED.hook_text,
                    motifs_json = EXCLUDED.motifs_json,
                    critic_score = EXCLUDED.critic_score,
                    metrics_json = EXCLUDED.metrics_json,
                    lesson_summary = EXCLUDED.lesson_summary,
                    created_at = NOW()
                RETURNING id
                """,
                (
                    channel_key,
                    episode_ref,
                    memory_type,
                    title[:240],
                    hook_text[:360],
                    json.dumps(motifs or [], ensure_ascii=False),
                    float(critic_score or 0.0),
                    json.dumps(metrics or {}, ensure_ascii=False),
                    lesson_summary[:500],
                ),
            )
            mid = int(_rf(cur.fetchone(), "id", 0))
        conn.commit()
    return {"ok": True, "id": mid, "channel_key": channel_key, "episode_ref": episode_ref}


def recall_channel_memory(channel_key: str, limit: int = 8) -> List[Dict[str, Any]]:
    init_episodic_memory_schema()
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, episode_ref, memory_type, title, hook_text, motifs_json, critic_score, metrics_json, lesson_summary
                FROM agent_episodic_memory
                WHERE channel_key = %s
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (channel_key, limit),
            )
            rows = cur.fetchall()
    out: List[Dict[str, Any]] = []
    for r in rows:
        motifs = _rf(r, "motifs_json", 5)
        metrics = _rf(r, "metrics_json", 7)
        out.append({
            "id": _rf(r, "id", 0),
            "episode_ref": _rf(r, "episode_ref", 1),
            "memory_type": _rf(r, "memory_type", 2),
            "title": _rf(r, "title", 3),
            "hook_text": _rf(r, "hook_text", 4),
            "motifs": motifs if isinstance(motifs, list) else json.loads(motifs or "[]"),
            "critic_score": float(_rf(r, "critic_score", 6) or 0.0),
            "metrics": metrics if isinstance(metrics, dict) else json.loads(metrics or "{}"),
            "lesson_summary": _rf(r, "lesson_summary", 8),
        })
    return out


def format_memory_prompt_context(channel_key: str, limit: int = 6) -> str:
    """Formats concise long-term episodic memory into a prompt block to prevent motif/hook repetition."""
    items = recall_channel_memory(channel_key, limit=limit)
    if not items:
        return ""
    lines = ["[Long-Term Episodic Memory — Avoid repeating recent hooks/motifs and build on high-scoring patterns:]"]
    for it in items:
        m_str = ", ".join(it["motifs"][:5]) if it["motifs"] else "-"
        lines.append(
            f"- {it['episode_ref']} (score={it['critic_score']:.0f}): {it['title']} | motifs=[{m_str}] | note={it['lesson_summary'][:100]}"
        )
    return "\n".join(lines)
