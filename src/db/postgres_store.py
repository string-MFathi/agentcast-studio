"""PostgreSQL Data Layer, Advanced SQL Analytics (JOINs/CTEs/Window Functions), & Real Artifact Sync."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT / ".env", override=True)

DEFAULT_DB_URL = "postgresql://newsroom:newsroom_prod_2026@127.0.0.1:5433/newsroom_control_plane"
DATABASE_URL = os.getenv("DATABASE_URL", DEFAULT_DB_URL).strip() or DEFAULT_DB_URL

_POOL: Optional[ConnectionPool] = None


def get_pool() -> ConnectionPool:
    global _POOL
    if _POOL is None:
        _POOL = ConnectionPool(
            conninfo=DATABASE_URL,
            min_size=1,
            max_size=8,
            kwargs={"autocommit": True, "row_factory": dict_row},
            open=True,
        )
    return _POOL




def close_pool() -> None:
    global _POOL
    if _POOL is not None:
        try:
            _POOL.close()
        except Exception:
            pass
        _POOL = None


def check_db_alive(timeout_sec: int = 2) -> bool:
    try:
        with psycopg.connect(DATABASE_URL, connect_timeout=timeout_sec) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


def init_schema() -> None:
    sql_txt = (ROOT / "src/db/schema.sql").read_text(encoding="utf-8")
    with get_pool().connection() as conn:
        with conn.cursor() as cur:
            cur.execute(sql_txt)


def _bin(name: str) -> str:
    lb = ROOT / "bin" / name
    return str(lb.resolve()) if lb.exists() else (shutil.which(name) or name)


def _probe_mp4_quick(path: Path) -> Dict[str, Any]:
    size_mb = round(path.stat().st_size / (1024 * 1024), 2) if path.exists() else 0.0
    try:
        raw = subprocess.check_output(
            [_bin("ffprobe"), "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", str(path)],
            text=True, stderr=subprocess.DEVNULL, timeout=10,
        )
        d = json.loads(raw)
        dur = round(float((d.get("format") or {}).get("duration") or 0.0), 1)
        w, h = 0, 0
        for s in (d.get("streams") or []):
            if s.get("codec_type") == "video" and not w:
                w, h = int(s.get("width") or 0), int(s.get("height") or 0)
        return {"duration_sec": dur, "resolution": f"{w}x{h}" if w else "", "size_mb": size_mb}
    except Exception:
        return {"duration_sec": 0.0, "resolution": "", "size_mb": size_mb}


# ---------------------------------------------------------------------------
# CRUD HELPERS FOR RUNS, STEPS, NEWS HITL, OUTPUTS, TELEMETRY
# ---------------------------------------------------------------------------
def upsert_daily_run(
    run_id: str,
    episode_num: int,
    legend_name: str,
    status: str = "queued",
    current_step: str = "init",
    release_dir: str = "",
    run_date_str: Optional[str] = None,
    auto_triggered: bool = False,
) -> None:
    rdate = run_date_str or date.today().isoformat()
    with get_pool().connection() as conn:
        conn.execute(
            """
            INSERT INTO daily_runs (run_id, run_date, episode_num, legend_name, status, current_step, thread_id, release_dir, auto_triggered)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (run_id) DO UPDATE SET
                status = EXCLUDED.status,
                current_step = EXCLUDED.current_step,
                release_dir = COALESCE(NULLIF(EXCLUDED.release_dir, ''), daily_runs.release_dir),
                finished_at = CASE WHEN EXCLUDED.status IN ('completed','partial','failed') THEN NOW() ELSE daily_runs.finished_at END
            """,
            (run_id, rdate, episode_num, legend_name, status, current_step, run_id, release_dir, auto_triggered),
        )


def upsert_step(
    run_id: str,
    step_key: str,
    agent_name: str,
    status: str,
    attempt_count: int = 1,
    recovered: bool = False,
    duration_sec: float = 0.0,
    output_path: str = "",
    error_message: str = "",
    append_log: str = "",
) -> None:
    with get_pool().connection() as conn:
        conn.execute(
            """
            INSERT INTO step_executions (run_id, step_key, agent_name, status, attempt_count, recovered_from_error, duration_sec, output_path, error_message, logs, finished_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, CASE WHEN %s IN ('completed','recovered','failed','skipped') THEN NOW() ELSE NULL END)
            ON CONFLICT (run_id, step_key) DO UPDATE SET
                status = EXCLUDED.status,
                attempt_count = GREATEST(step_executions.attempt_count, EXCLUDED.attempt_count),
                recovered_from_error = step_executions.recovered_from_error OR EXCLUDED.recovered_from_error,
                duration_sec = CASE WHEN EXCLUDED.duration_sec > 0 THEN EXCLUDED.duration_sec ELSE step_executions.duration_sec END,
                output_path = COALESCE(NULLIF(EXCLUDED.output_path, ''), step_executions.output_path),
                error_message = EXCLUDED.error_message,
                logs = CASE WHEN EXCLUDED.logs <> '' THEN CONCAT(step_executions.logs, E'\\n', EXCLUDED.logs) ELSE step_executions.logs END,
                finished_at = CASE WHEN EXCLUDED.status IN ('completed','recovered','failed','skipped') THEN NOW() ELSE step_executions.finished_at END
            """,
            (run_id, step_key, agent_name, status, attempt_count, recovered, duration_sec, output_path, error_message, append_log, status),
        )


def save_news_candidates(run_id: str, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    with get_pool().connection() as conn:
        for it in items:
            title = str(it.get("title") or "").strip()[:240]
            summary = str(it.get("summary") or title).strip()[:600]
            source = str(it.get("source_name") or it.get("source") or "مصدر متابع").strip()[:120]
            url = str(it.get("source_url") or it.get("url") or "").strip()[:400]
            pub = str(it.get("published_at") or "").strip()[:64]
            if not title:
                continue
            nh = hashlib.md5(f"{title}|{source}".encode("utf-8")).hexdigest()[:16]
            conn.execute(
                """
                INSERT INTO news_candidates (run_id, news_hash, title, summary, source_name, source_url, published_at, selected)
                VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE)
                ON CONFLICT (run_id, news_hash) DO NOTHING
                """,
                (run_id, nh, title, summary, source, url, pub),
            )
        rows = conn.execute("SELECT * FROM news_candidates WHERE run_id = %s ORDER BY id ASC", (run_id,)).fetchall()
    return list(rows)


def record_output(
    run_id: str,
    slot_key: str,
    title: str,
    media_kind: str,
    file_path: Path,
    duration_sec: Optional[float] = None,
    resolution: str = "",
) -> None:
    if not file_path.exists():
        return
    rel_path = str(file_path.resolve().relative_to(ROOT.resolve())) if file_path.resolve().is_relative_to(ROOT.resolve()) else str(file_path.resolve())
    size_mb = round(file_path.stat().st_size / (1024 * 1024), 2)
    dur = duration_sec if duration_sec is not None else 0.0
    res = resolution
    if media_kind == "video" and (dur == 0.0 or not res):
        meta = _probe_mp4_quick(file_path)
        dur = meta["duration_sec"]
        res = meta["resolution"]
        size_mb = meta["size_mb"]
    elif media_kind == "image" and not res:
        try:
            from PIL import Image
            with Image.open(file_path) as im:
                res = f"{im.width}x{im.height}"
        except Exception:
            pass

    with get_pool().connection() as conn:
        conn.execute(
            """
            INSERT INTO published_outputs (run_id, slot_key, title, media_kind, file_path, duration_sec, resolution, size_mb)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (run_id, slot_key) DO UPDATE SET
                title = EXCLUDED.title,
                file_path = EXCLUDED.file_path,
                duration_sec = EXCLUDED.duration_sec,
                resolution = EXCLUDED.resolution,
                size_mb = EXCLUDED.size_mb,
                created_at = NOW()
            """,
            (run_id, slot_key, title, media_kind, rel_path, dur, res, size_mb),
        )


def log_llm_telemetry(
    run_id: Optional[str],
    agent_name: str,
    model_name: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    latency_ms: int = 0,
    cost_usd: float = 0.0,
    status: str = "ok",
) -> None:
    with get_pool().connection() as conn:
        conn.execute(
            """
            INSERT INTO llm_telemetry (run_id, agent_name, model_name, prompt_tokens, completion_tokens, latency_ms, cost_usd, status)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (run_id, agent_name, model_name, prompt_tokens, completion_tokens, latency_ms, cost_usd, status),
        )


# ---------------------------------------------------------------------------
# SYNC 100% REAL ARTIFACTS ALREADY PRODUCED ON DISK (ZERO SYNTHETIC DATA)
# ---------------------------------------------------------------------------
def sync_real_disk_artifacts() -> Dict[str, int]:
    """Scans output/production_releases & output/longform and ingests real runs, outputs, Vision & Shield audits."""
    roster_p = ROOT / "config/series_roster.json"
    legends_by_ep: Dict[int, Dict[str, Any]] = {}
    if roster_p.exists():
        for leg in (json.loads(roster_p.read_text(encoding="utf-8")).get("legends") or []):
            legends_by_ep[int(leg["ep"])] = leg

    counts = {"runs": 0, "outputs": 0, "media_assets": 0, "shield_events": 0}
    rel_root = ROOT / "output/production_releases"
    if not rel_root.exists():
        return counts

    for rel_dir in sorted(rel_root.glob("day_*")):
        if not rel_dir.is_dir():
            continue
        m = re.match(r"day_(\d+)_(\d{4}-\d{2}-\d{2})", rel_dir.name)
        if not m:
            continue
        ep_num = int(m.group(1))
        rdate = m.group(2)
        run_id = rel_dir.name
        leg = legends_by_ep.get(ep_num) or {"name_ar": f"أسطورة #{ep_num}", "slug": f"{ep_num:02d}_legend"}

        upsert_daily_run(
            run_id=run_id,
            episode_num=ep_num,
            legend_name=leg["name_ar"],
            status="completed",
            current_step="completed",
            release_dir=str(rel_dir.relative_to(ROOT)),
            run_date_str=rdate,
        )
        counts["runs"] += 1

        # 1) Full Episode Video
        for mp4 in sorted(rel_dir.glob("EP*_PRODUCTION_FINAL.mp4")):
            record_output(run_id, "longform", f"الفيديو الكامل #{ep_num} — {leg['name_ar']} (1080p)", "video", mp4)
            upsert_step(run_id, "longform", "LongformRenderer+CopyrightShield", "completed", output_path=str(mp4.relative_to(ROOT)))
            counts["outputs"] += 1

        # 2) Shorts #1..#5
        sdir = rel_dir / "shorts"
        if sdir.exists():
            short_labels = {
                1: ("short_01", "الشورت #1 — نشرة الأخبار اليومية", "NewsAnchorAgent"),
                2: ("short_02", "الشورت #2 — أهم 5 لحظات تاريخية", "Top5ArchiveAgent"),
                3: ("short_03", "الشورت #3 — صوت المدرج والجمهور", "CrowdChantsAgent"),
                4: ("short_04", "الشورت #4 — اختبر معلوماتك", "QuizBuilderAgent"),
                5: ("short_05", f"الشورت #5 — ترويجي للحلقة #{ep_num}", "PromoHighlightAgent"),
            }
            for s_num, (skey, stitle, agent) in short_labels.items():
                hits = sorted(sdir.glob(f"0{s_num}_*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
                if hits:
                    record_output(run_id, skey, stitle, "video", hits[0])
                    upsert_step(run_id, skey, agent, "completed", output_path=str(hits[0].relative_to(ROOT)))
                    counts["outputs"] += 1

        # 3) Thumbnails (A/B 16:9 + 5 Vertical Covers)
        tdir = rel_dir / "thumbnails"
        if tdir.exists():
            for jpg in sorted(tdir.glob("*.jpg")):
                name = jpg.name
                if "THUMB_A" in name:
                    record_output(run_id, "thumb_a", f"ثمنيل الفيديو الكامل (نسخة A — Split-Screen)", "image", jpg)
                elif "THUMB_B" in name:
                    record_output(run_id, "thumb_b", f"ثمنيل الفيديو الكامل (نسخة B — Hero Portrait)", "image", jpg)
                else:
                    sm = re.search(r"SHORT_0(\d)", name)
                    if sm:
                        n = sm.group(1)
                        record_output(run_id, f"short_cover_0{n}", f"غلاف الشورت #{n} العمودي (9:16)", "image", jpg)
                counts["outputs"] += 1
            upsert_step(run_id, "thumbnails", "ThumbnailStudio", "completed", output_path=str(tdir.relative_to(ROOT)))

        # 4) Publish Pack & Shield Audit HTML
        for md in sorted(rel_dir.glob("PUBLISH_PACK_*.md")):
            record_output(run_id, "publish_pack", f"دليل النشر والمواعيد — اليوم #{ep_num}", "markdown", md)
            counts["outputs"] += 1

        # 5) Real Vision Curator Approved & Rejected Media Assets
        ep_dir = ROOT / "output/longform" / leg["slug"]
        cat_p = ep_dir / "verified_media_catalog.json"
        rej_p = ep_dir / "_curated_media/_rejected/rejected_report.json"

        with get_pool().connection() as conn:
            if cat_p.exists():
                cat = json.loads(cat_p.read_text(encoding="utf-8"))
                for c in (cat.get("verified_clips") or []):
                    conn.execute(
                        """
                        INSERT INTO media_assets (run_id, episode_num, asset_id, media_type, source_name, semantic_tag, verdict, confidence, file_path)
                        VALUES (%s, %s, %s, 'video', %s, %s, 'approved', %s, %s)
                        ON CONFLICT (episode_num, asset_id) DO NOTHING
                        """,
                        (run_id, ep_num, str(c.get("clip_id")), str(c.get("source_title") or "")[:120], str(c.get("semantic_tag") or ""), float(c.get("confidence") or 0), str(c.get("path") or "")),
                    )
                    counts["media_assets"] += 1
                for ph in (cat.get("verified_photos") or []):
                    conn.execute(
                        """
                        INSERT INTO media_assets (run_id, episode_num, asset_id, media_type, source_name, semantic_tag, verdict, confidence, file_path)
                        VALUES (%s, %s, %s, 'photo', %s, %s, 'approved', %s, %s)
                        ON CONFLICT (episode_num, asset_id) DO NOTHING
                        """,
                        (run_id, ep_num, str(ph.get("photo_id")), str(ph.get("source_title") or "")[:120], str(ph.get("semantic_tag") or ""), float(ph.get("confidence") or 0), str(ph.get("path") or "")),
                    )
                    counts["media_assets"] += 1

            if rej_p.exists():
                rejs = json.loads(rej_p.read_text(encoding="utf-8"))
                for r in (rejs or []):
                    reason = str(r.get("rejection_reason") or r.get("arabic_description") or "")[:240]
                    is_p = ("تسميم" in reason) or ("wrong person" in reason.lower()) or ("شخص آخر" in reason)
                    conn.execute(
                        """
                        INSERT INTO media_assets (run_id, episode_num, asset_id, media_type, source_name, semantic_tag, verdict, confidence, rejection_reason, is_poisoned_source)
                        VALUES (%s, %s, %s, %s, %s, 'rejected', 'rejected', %s, %s, %s)
                        ON CONFLICT (episode_num, asset_id) DO NOTHING
                        """,
                        (run_id, ep_num, str(r.get("id") or "rej"), str(r.get("media_type") or "video"), str(r.get("id") or "")[:40], float(r.get("confidence") or 0), reason, is_p),
                    )
                    counts["media_assets"] += 1

            # 6) Parse Real Copyright Shield Audit HTML if present
            sh_html = rel_dir / "shield_audit_report.html"
            if not sh_html.exists():
                sh_html = ep_dir / "shield_audit_report.html"
            if sh_html.exists():
                raw_h = sh_html.read_text(encoding="utf-8", errors="ignore")
                for row_m in re.finditer(r"<td><strong>([0-9.]+)s ← ([0-9.]+)s</strong>.*?</td>\s*<td>(.*?)</td>\s*<td>(.*?)</td>", raw_h, re.S):
                    st_s, en_s = float(row_m.group(1)), float(row_m.group(2))
                    box_d = re.sub(r"<[^>]+>", "", row_m.group(3)).strip()[:120]
                    lbl = re.sub(r"<[^>]+>", "", row_m.group(4)).strip()[:160]
                    kind = "ticker" if "ticker" in box_d else "badge"
                    conn.execute(
                        """
                        INSERT INTO shield_audit_events (run_id, episode_num, start_sec, end_sec, shield_kind, detected_label, box_desc)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT (episode_num, start_sec, end_sec, detected_label) DO NOTHING
                        """,
                        (run_id, ep_num, st_s, en_s, kind, lbl, box_d),
                    )
                    counts["shield_events"] += 1

    return counts


# ---------------------------------------------------------------------------
# PRODUCTION SQL ANALYTICS (JOINs + CTEs + WINDOW FUNCTIONS)
# ---------------------------------------------------------------------------
def get_sql_analytics() -> Dict[str, Any]:
    with get_pool().connection() as conn:
        # 1) Rolling 7-day production & output metrics with CTE + JOIN + Window Functions
        rolling_runs = conn.execute(
            """
            WITH run_agg AS (
                SELECT
                    dr.run_id,
                    dr.run_date,
                    dr.episode_num,
                    dr.legend_name,
                    dr.status,
                    COUNT(DISTINCT po.id) AS outputs_count,
                    COALESCE(SUM(se.duration_sec), 0) AS total_step_sec,
                    COALESCE(SUM(CASE WHEN se.recovered_from_error THEN 1 ELSE 0 END), 0) AS auto_recoveries
                FROM daily_runs dr
                LEFT JOIN published_outputs po ON po.run_id = dr.run_id
                LEFT JOIN step_executions se ON se.run_id = dr.run_id
                GROUP BY dr.run_id, dr.run_date, dr.episode_num, dr.legend_name, dr.status
            )
            SELECT
                run_id,
                run_date::text AS run_date,
                episode_num,
                legend_name,
                status,
                outputs_count,
                ROUND(total_step_sec::numeric, 1) AS total_step_sec,
                auto_recoveries,
                ROUND(AVG(outputs_count) OVER (ORDER BY run_date, run_id ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)::numeric, 2) AS rolling_7d_avg_outputs,
                SUM(outputs_count) OVER (ORDER BY run_date, run_id) AS cumulative_outputs
            FROM run_agg
            ORDER BY run_date DESC, run_id DESC
            LIMIT 14
            """
        ).fetchall()

        # 2) Vision Curator Gate Evals per Episode with Window Function RANK()
        vision_evals = conn.execute(
            """
            WITH ep_stats AS (
                SELECT
                    ma.episode_num,
                    COALESCE(MAX(dr.legend_name), 'حلقة #' || ma.episode_num::text) AS legend_name,
                    COUNT(*) AS total_checked,
                    SUM(CASE WHEN ma.verdict = 'approved' THEN 1 ELSE 0 END) AS approved_cnt,
                    SUM(CASE WHEN ma.verdict = 'rejected' THEN 1 ELSE 0 END) AS rejected_cnt,
                    SUM(CASE WHEN ma.is_poisoned_source THEN 1 ELSE 0 END) AS poisoned_cnt,
                    ROUND(AVG(CASE WHEN ma.verdict = 'approved' THEN ma.confidence END)::numeric * 100, 1) AS avg_approved_conf_pct
                FROM media_assets ma
                LEFT JOIN daily_runs dr ON dr.episode_num = ma.episode_num
                GROUP BY ma.episode_num
            )
            SELECT
                *,
                ROUND((rejected_cnt::numeric / NULLIF(total_checked, 0)) * 100, 1) AS rejection_rate_pct,
                RANK() OVER (ORDER BY (rejected_cnt::numeric / NULLIF(total_checked, 0)) DESC NULLS LAST) AS strictness_rank
            FROM ep_stats
            ORDER BY episode_num DESC
            """
        ).fetchall()

        # 3) Per-Agent Reliability & Auto-Recovery Summary
        agent_stats = conn.execute(
            """
            SELECT
                agent_name,
                COUNT(*) AS total_runs,
                SUM(CASE WHEN status IN ('completed', 'recovered') THEN 1 ELSE 0 END) AS succeeded,
                SUM(CASE WHEN recovered_from_error THEN 1 ELSE 0 END) AS recovered,
                ROUND(AVG(duration_sec)::numeric, 1) AS avg_sec,
                ROUND((SUM(CASE WHEN status IN ('completed', 'recovered') THEN 1 ELSE 0 END)::numeric / NULLIF(COUNT(*), 0)) * 100, 1) AS success_rate_pct
            FROM step_executions
            GROUP BY agent_name
            ORDER BY total_runs DESC, agent_name ASC
            """
        ).fetchall()

        # 4) Global KPI Counters
        kpi = conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM daily_runs) AS total_runs,
                (SELECT COUNT(*) FROM published_outputs WHERE media_kind = 'video') AS total_videos,
                (SELECT COUNT(*) FROM published_outputs WHERE media_kind = 'image') AS total_thumbnails,
                (SELECT COUNT(*) FROM media_assets) AS total_vision_checked,
                (SELECT COUNT(*) FROM media_assets WHERE verdict = 'rejected') AS total_vision_rejected,
                (SELECT COUNT(*) FROM shield_audit_events) AS total_shield_events,
                (SELECT COALESCE(ROUND(SUM(cost_usd)::numeric, 4), 0) FROM llm_telemetry) AS total_cost_usd
            """
        ).fetchone()

    return {
        "kpi": dict(kpi or {}),
        "rolling_runs": [dict(r) for r in rolling_runs],
        "vision_evals": [dict(r) for r in vision_evals],
        "agent_stats": [dict(r) for r in agent_stats],
    }
