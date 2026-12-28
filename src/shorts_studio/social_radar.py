"""Daily 3-Platform Social Radar (X, TikTok, Facebook) for ShortsStudio Personal Brand."""
from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any, Dict, List

import httpx

from src.explainer.explainer_brain import call_explainer_llm
from src.db.postgres_store import get_pool
from src.shorts_studio.store import init_shorts_studio_schema


def init_social_radar_schema() -> None:
    init_shorts_studio_schema()
    with get_pool().connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shorts_studio_social_accounts (
                id INTEGER PRIMARY KEY DEFAULT 1,
                x_url TEXT NOT NULL DEFAULT '',
                tiktok_url TEXT NOT NULL DEFAULT '',
                facebook_url TEXT NOT NULL DEFAULT '',
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shorts_studio_social_snapshots (
                id SERIAL PRIMARY KEY,
                snapshot_date DATE NOT NULL DEFAULT CURRENT_DATE,
                raw_data_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                manual_notes TEXT NOT NULL DEFAULT '',
                ai_analysis_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        cnt = conn.execute("SELECT COUNT(*) AS c FROM shorts_studio_social_accounts").fetchone()["c"]
        if int(cnt) == 0:
            conn.execute("INSERT INTO shorts_studio_social_accounts (id) VALUES (1);")


def get_social_accounts() -> Dict[str, str]:
    init_social_radar_schema()
    with get_pool().connection() as conn:
        r = conn.execute("SELECT x_url, tiktok_url, facebook_url, updated_at::text AS updated_at FROM shorts_studio_social_accounts WHERE id = 1").fetchone()
    return dict(r) if r else {"x_url": "", "tiktok_url": "", "facebook_url": "", "updated_at": ""}


def save_social_accounts(x_url: str = "", tiktok_url: str = "", facebook_url: str = "") -> Dict[str, str]:
    init_social_radar_schema()
    with get_pool().connection() as conn:
        r = conn.execute(
            """
            UPDATE shorts_studio_social_accounts
            SET x_url = %s, tiktok_url = %s, facebook_url = %s, updated_at = NOW()
            WHERE id = 1
            RETURNING x_url, tiktok_url, facebook_url, updated_at::text AS updated_at
            """,
            (x_url.strip(), tiktok_url.strip(), facebook_url.strip()),
        ).fetchone()
    return dict(r) if r else {}


def _probe_tiktok_ytdlp(tiktok_url: str, max_items: int = 12) -> Dict[str, Any]:
    if not tiktok_url:
        return {"status": "not_configured", "items": []}
    ytdlp = shutil.which("yt-dlp")
    if not ytdlp:
        return {"status": "yt_dlp_missing", "items": []}
    try:
        res = subprocess.run(
            [ytdlp, "--flat-playlist", "--dump-single-json", "--playlist-end", str(max_items), tiktok_url],
            text=True, encoding="utf-8", errors="replace", capture_output=True, timeout=35,
        )
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            entries = data.get("entries") or []
            items = []
            for e in entries[:max_items]:
                items.append({
                    "title": str(e.get("title") or e.get("description") or "")[:140],
                    "views": int(e.get("view_count") or 0),
                    "likes": int(e.get("like_count") or 0),
                    "comments": int(e.get("comment_count") or 0),
                    "url": str(e.get("url") or e.get("webpage_url") or ""),
                })
            return {"status": "ok", "count": len(items), "items": items}
        return {"status": "blocked_or_empty", "note": (res.stderr or "")[-180:], "items": []}
    except Exception as exc:
        return {"status": "error", "note": str(exc)[:140], "items": []}


def _probe_public_meta(url: str, platform: str) -> Dict[str, Any]:
    if not url:
        return {"status": "not_configured"}
    try:
        r = httpx.get(url, follow_redirects=True, timeout=12.0, headers={"User-Agent": "Mozilla/5.0"})
        title_m = ""
        if "<title>" in r.text.lower():
            low = r.text.lower()
            i0 = low.find("<title>") + 7
            i1 = low.find("</title>", i0)
            if i1 > i0:
                title_m = r.text[i0:i1].strip()[:140]
        return {"status": "reachable" if r.status_code < 400 else f"http_{r.status_code}", "page_title": title_m, "platform": platform}
    except Exception as exc:
        return {"status": "login_wall_or_unreachable", "note": str(exc)[:120], "platform": platform}


def run_daily_social_radar(manual_notes: str = "") -> Dict[str, Any]:
    init_social_radar_schema()
    acc = get_social_accounts()

    raw_data = {
        "accounts": acc,
        "tiktok": _probe_tiktok_ytdlp(acc.get("tiktok_url", "")),
        "x": _probe_public_meta(acc.get("x_url", ""), "X"),
        "facebook": _probe_public_meta(acc.get("facebook_url", ""), "Facebook"),
    }

    prompt = (
        "أنت محلل النمو الفيرال لمنصات التواصل لعلامة «فتحي | استوديو الشورتس» (X وTikTok وFacebook للجمهور الخليجي والسعودي).\n"
        f"بيانات المسح التلقائي للحسابات اليوم:\n{json.dumps(raw_data, ensure_ascii=False)[:2600]}\n\n"
        f"ملاحظات/أرقام التفاعل والتعليقات التي لاحظها فتحي اليوم:\n{manual_notes or 'لا توجد ملاحظات يدوية بعد — قدّم تحليلاً أولياً وتوصيات بناءً على حالة الحسابات.'}\n\n"
        "المطلوب تحليل عملي لتوجيه المحتوى اليومي والـ 3 أشهر القادمة:\n"
        'أرجع JSON صالح فقط بهذه المفاتيح:\n'
        '{"audience_preferences":["...","...","..."],"top_performing_angles":["...","..."],"weak_spots_to_fix":["...","..."],"recommended_tone_tweaks":"...","next_3_topics_to_test":["...","...","..."]}'
    )

    try:
        ai_res, mod = call_explainer_llm(prompt, agent_name="ShortsStudioSocialRadar", expect_json=True, temperature=0.4, max_tokens=1400)
        if not isinstance(ai_res, dict):
            ai_res = {"audience_preferences": [], "recommended_tone_tweaks": str(ai_res)[:400]}
        ai_res["model_used"] = mod
    except Exception as exc:
        ai_res = {
            "audience_preferences": ["بيانات الحسابات محفوظة — أضف ملاحظات التفاعل أو التعليقات القوية من X وFacebook ليحللها الإيجنت بعمق."],
            "top_performing_angles": [],
            "weak_spots_to_fix": [],
            "recommended_tone_tweaks": f"fallback: {str(exc)[:90]}",
            "next_3_topics_to_test": [],
        }

    with get_pool().connection() as conn:
        row = conn.execute(
            """
            INSERT INTO shorts_studio_social_snapshots (raw_data_json, manual_notes, ai_analysis_json)
            VALUES (%s::jsonb, %s, %s::jsonb)
            RETURNING id, snapshot_date::text AS snapshot_date, raw_data_json, manual_notes, ai_analysis_json, created_at::text AS created_at
            """,
            (json.dumps(raw_data, ensure_ascii=False), manual_notes.strip(), json.dumps(ai_res, ensure_ascii=False)),
        ).fetchone()
    return {"ok": True, "snapshot": dict(row)}


def get_social_radar_state() -> Dict[str, Any]:
    init_social_radar_schema()
    acc = get_social_accounts()
    with get_pool().connection() as conn:
        snaps = [
            dict(r)
            for r in conn.execute(
                "SELECT id, snapshot_date::text AS snapshot_date, raw_data_json, manual_notes, ai_analysis_json, created_at::text AS created_at FROM shorts_studio_social_snapshots ORDER BY id DESC LIMIT 10"
            ).fetchall()
        ]
    return {"accounts": acc, "latest": snaps[0] if snaps else None, "history": snaps}


def get_latest_social_context_summary() -> str:
    st = get_social_radar_state()
    lat = st.get("latest")
    if not lat:
        return ""
    ai = lat.get("ai_analysis_json") or {}
    prefs = " | ".join(ai.get("audience_preferences") or [])
    angles = " | ".join(ai.get("top_performing_angles") or [])
    return f"تفضيلات الجمهور من رادار المنصات ({lat.get('snapshot_date')}): {prefs}. أقوى الزوايا: {angles}."
