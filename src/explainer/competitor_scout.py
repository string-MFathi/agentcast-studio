"""Explainer Competitor Scout: Incremental yt-dlp indexing, Outlier Scoring, & PostgreSQL Window Analytics."""
from __future__ import annotations

import json
import shutil
import statistics
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.db.postgres_store import get_pool, init_schema

BLUEPRINT_PATH = ROOT / "config/presets/explainer.json"
VENDOR_DIR = ROOT / "vendor/explainer"
MANIFEST_PATH = ROOT / "config/explainer_vendor_repos.json"

COMPETITOR_SOURCES = [
    {
        "playlist_key": "what_if",
        "competitor_name": "KurzgesagtDE",
        "url": "https://www.youtube.com/c/KurzgesagtDE/videos",
    },
    {
        "playlist_key": "drawn_simply",
        "competitor_name": "100SekundenPhysik",
        "url": "https://www.youtube.com/user/100SekundenPhysik/videos",
    },
    {
        "playlist_key": "strange_but_true",
        "competitor_name": "CinematicExplainer",
        "url": "https://www.youtube.com/@example_cinematic_channel/videos",
    },
]


def _ytdlp_cmd() -> List[str]:
    for cand in (ROOT / "bin/yt-dlp", ROOT / ".venv/bin/yt-dlp"):
        if cand.exists():
            return [str(cand.resolve())]
    which = shutil.which("yt-dlp")
    return [which] if which else [sys.executable, "-m", "yt_dlp"]


def _fetch_channel_videos(url: str, max_items: int = 35) -> List[Dict[str, Any]]:
    cmd = _ytdlp_cmd() + [
        "--flat-playlist",
        "--dump-json",
        "--no-warnings",
        "--playlist-end",
        str(max_items),
        url,
    ]
    res = subprocess.run(cmd, text=True, capture_output=True, timeout=90)
    if res.returncode != 0 and not res.stdout.strip():
        raise RuntimeError((res.stderr or res.stdout or "yt-dlp failed").strip()[-240:])

    rows: List[Dict[str, Any]] = []
    for ln in res.stdout.splitlines():
        ln = ln.strip()
        if not ln.startswith("{"):
            continue
        try:
            obj = json.loads(ln)
        except Exception:
            continue
        vid = str(obj.get("id") or "").strip()
        title = str(obj.get("title") or "").strip()
        if not vid or not title or title.lower() in ("[private video]", "[deleted video]"):
            continue
        views = int(obj.get("view_count") or 0)
        dur = int(obj.get("duration") or 0)
        vurl = str(obj.get("webpage_url") or obj.get("url") or f"https://www.youtube.com/watch?v={vid}")
        if not vurl.startswith("http"):
            vurl = f"https://www.youtube.com/watch?v={vid}"
        rows.append({"video_id": vid, "title_orig": title, "video_url": vurl, "view_count": views, "duration_sec": dur})
    return rows


def scan_all_competitors(max_per_channel: int = 35) -> Dict[str, Any]:
    init_schema()
    summary: Dict[str, Any] = {"scanned": {}, "errors": []}

    with get_pool().connection() as conn:
        for src in COMPETITOR_SOURCES:
            pkey = src["playlist_key"]
            cname = src["competitor_name"]
            try:
                vids = _fetch_channel_videos(src["url"], max_items=max_per_channel)
                non_zero = [v["view_count"] for v in vids if v["view_count"] > 0]
                baseline = statistics.median(non_zero) if non_zero else 1.0
                if baseline <= 0:
                    baseline = 1.0

                saved = 0
                for v in vids:
                    outlier = round(v["view_count"] / baseline, 2) if v["view_count"] > 0 else 0.0
                    conn.execute(
                        """
                        INSERT INTO competitor_videos
                            (video_id, channel_id, playlist_key, competitor_name, title_orig, video_url, view_count, duration_sec, outlier_score)
                        VALUES (%s, 'explainer', %s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (video_id) DO UPDATE SET
                            title_orig = EXCLUDED.title_orig,
                            view_count = EXCLUDED.view_count,
                            duration_sec = EXCLUDED.duration_sec,
                            outlier_score = EXCLUDED.outlier_score,
                            updated_at = NOW()
                        """,
                        (v["video_id"], pkey, cname, v["title_orig"], v["video_url"], v["view_count"], v["duration_sec"], outlier),
                    )
                    saved += 1
                summary["scanned"][pkey] = {"competitor": cname, "videos": saved, "median_views": int(baseline)}
            except Exception as exc:
                summary["errors"].append(f"{cname}: {str(exc)[:180]}")

    return summary


def promote_competitor_to_episode(video_id: str, target_playlist: str = "") -> Dict[str, Any]:
    prefix_map = {"what_if": "WI", "drawn_simply": "DS", "strange_but_true": "ST"}
    with get_pool().connection() as conn:
        v = conn.execute("SELECT * FROM competitor_videos WHERE video_id = %s", (video_id,)).fetchone()
        if not v:
            raise ValueError("الفيديو المنافس غير موجود في قاعدة البيانات.")
        clean_tp = (target_playlist or "").strip()
        pkey = clean_tp if clean_tp in ("strange_but_true", "drawn_simply") else v["playlist_key"]
        if pkey == "what_if":
            pkey = "strange_but_true"
        cnt = conn.execute("SELECT COUNT(*) AS c FROM explainer_episodes WHERE playlist_key = %s", (pkey,)).fetchone()["c"]
        ep_code = f"CUR-{prefix_map.get(pkey, 'ST')}-{int(cnt) + 1:03d}"
        title_en = f"[Adapt] {v['title_orig']}"
        hook_en = f"Outlier {v['outlier_score']}x ({v['view_count']:,} views) from {v['competitor_name']} -> routed to {pkey}."
        row = conn.execute(
            """
            INSERT INTO explainer_episodes (episode_code, playlist_key, title_en, hook_en, source_video_id, source_title_orig, status)
            VALUES (%s, %s, %s, %s, %s, %s, 'planned')
            RETURNING *
            """,
            (ep_code, pkey, title_en, hook_en, video_id, v["title_orig"]),
        ).fetchone()
        conn.execute("UPDATE competitor_videos SET status = 'shortlisted', updated_at = NOW() WHERE video_id = %s", (video_id,))
    return dict(row)

def get_vendor_skills_inventory() -> List[Dict[str, Any]]:
    repos = json.loads(MANIFEST_PATH.read_text(encoding="utf-8")).get("repos") or {} if MANIFEST_PATH.exists() else {}
    out: List[Dict[str, Any]] = []
    for key, info in repos.items():
        rdir = VENDOR_DIR / key
        installed = rdir.exists() and any(rdir.iterdir())
        skills = [str(p.relative_to(rdir)) for p in rdir.rglob("SKILL.md")] if installed else []
        out.append({
            "key": key,
            "role": info.get("role", ""),
            "url": info.get("url", ""),
            "installed": installed,
            "skill_count": len(skills),
        })
    return out


def get_explainer_sql_analytics() -> Dict[str, Any]:
    init_schema()
    with get_pool().connection() as conn:
        kpi = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM competitor_videos) AS total_competitor_videos,
                (SELECT COUNT(*) FROM competitor_videos WHERE status = 'discovered') AS unused_ideas,
                (SELECT COUNT(*) FROM explainer_episodes) AS total_episodes,
                (SELECT COUNT(*) FROM explainer_episodes WHERE status = 'ready') AS ready_episodes,
                (SELECT COALESCE(MAX(outlier_score), 0) FROM competitor_videos) AS top_outlier_score
            """
        ).fetchone()

        ranked_outliers = conn.execute(
            """
            WITH ranked AS (
                SELECT
                    video_id,
                    playlist_key,
                    competitor_name,
                    title_orig,
                    video_url,
                    view_count,
                    duration_sec,
                    outlier_score,
                    status,
                    ROUND(AVG(view_count) OVER (PARTITION BY playlist_key)::numeric, 0) AS playlist_avg_views,
                    RANK() OVER (PARTITION BY playlist_key ORDER BY outlier_score DESC, view_count DESC) AS outlier_rank
                FROM competitor_videos
            )
            SELECT *
            FROM ranked
            WHERE outlier_rank <= 8
            ORDER BY playlist_key ASC, outlier_rank ASC
            """
        ).fetchall()

        episodes = conn.execute(
            """
            SELECT
                ce.*,
                cv.competitor_name,
                cv.outlier_score,
                cv.view_count AS source_views
            FROM explainer_episodes ce
            LEFT JOIN competitor_videos cv ON cv.video_id = ce.source_video_id
            ORDER BY ce.created_at DESC, ce.id DESC
            LIMIT 30
            """
        ).fetchall()

    return {
        "kpi": dict(kpi or {}),
        "ranked_outliers": [dict(r) for r in ranked_outliers],
        "episodes": [dict(e) for e in episodes],
    }
