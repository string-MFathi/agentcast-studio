"""Shorts Studio Daily Short #2 Studio: Top 3 Free GitHub Repos + Daily AI GitHub Radar + Playwright Screenshots."""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)

import inspect
import json
import math
import os
import re
import subprocess
import time
from datetime import date, datetime, timedelta
from io import BytesIO
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from src.explainer.explainer_brain import call_explainer_llm
from src.explainer.voice_engine import find_ffmpeg, measure_media_duration
from src.db.postgres_store import get_pool
from src.shorts_studio.shorts_video_engine import (
    _ar,
    _build_ar_subtitles,
    _draw_shorts_studio_hero,
    _load_ar_font,
    _make_shorts_studio_brand_bg,
    _wrap_arabic,
    synthesize_batched_beats,
    synthesize_shorts_studio_line,
)
from src.shorts_studio.store import SHORTS_STUDIO_OUT_DIR, ROOT

GH_OUT_DIR = SHORTS_STUDIO_OUT_DIR / "github_shorts"
GH_SHOTS_DIR = GH_OUT_DIR / "_screenshots"

# 99 unique clean GitHub repos extracted from user's curated list (deduped & stripped of fbclid/personal links)
SEED_GITHUB_REPOS: List[str] = [
    "msitarzewski/agency-agents",
    "Panniantong/agent-reach",
    "tashfeenahmed/freellmapi",
    "clipy-recorder/clipy",
    "cathrynlavery/diagram-design",
    "thedotmack/claude-mem",
    "heygen-com/hyperframes",
    "anthropics/skills",
    "nutlope/hallmark",
    "milind-soni/OpenMausBot",
    "sherlock-project/sherlock",
    "cloudflare/security-audit-skill",
    "pbakaus/impeccable",
    "pingdotgg/t3code",
    "trimstray/the-book-of-secret-knowledge",
    "blacklanternsecurity/bbot",
    "arjun988/blender-skills",
    "openfilm/openfilm",
    "nextlevelbuilder/ui-ux-pro-max-skill",
    "debpalash/VoiceStudio",
    "vercel-labs/agent-desktop",
    "mohamedelaassal/youtubevideogenerator",
    "yt-dlp/yt-dlp",
    "krillinai/OpenCreator",
    "danielgatis/rembg",
    "biolend83/tubehaus",
    "spacesdrive/twiligent",
    "JuneYaooo/rea-video",
    "petergpt/cpp-3d-styles",
    "OmarSalah26/RAWI",
    "ppmpreetham/BUI",
    "xevrion/hatchzip",
    "VUILabsAI/Luna-Translator",
    "thtbee/nectarlink",
    "espocrm/espocrm",
    "nexu-io/openmotion",
    "ShounakPatra/Solus",
    "0x4m4/hexstrike-ai",
    "Augani/openreel-video",
    "ashishpatel26/500-AI-Agents-Projects",
    "opensetlabs/openset-llm",
    "qualixar/brief2mp4",
    "Remocn/remocn",
    "CloakHQ/CloakBrowser",
    "ersinkoc/phonebox",
    "kajisho5/ffmpeg-skill",
    "Koimsurai/Arke",
    "voyager-so/vork",
    "TencentCloud/CubeSandbox",
    "Moh4696/cinematic-skill",
    "multica-ai/multica",
    "tt-a1i/archify",
    "makevoid/claude-make-an-anime",
    "ag-ui-protocol/ag-ui",
    "JDhruv14/line-art-animation",
    "BerriAI/litellm",
    "anomalyco/blood",
    "yetone/alma",
    "tigerless-labs/agent-memory",
    "tigerless-labs/cost-xray",
    "NVlabs/nanolize",
    "LarryWg/freedive",
    "Mattboxx/RecoveryGateway",
    "GuangYiDing/OPPO-Pad-Mini-macOS-Release",
    "pmndre/snatch",
    "Atlas-OS/Atlas",
    "Moh4696/300-free-resource-websites",
    "aliumutidiz/frame-rust",
    "kevintngo/handcraft",
    "RyoShiori/RecognizeMe",
    "prash-p/anything",
    "margbug01/OpenBar",
    "nikhils4/github-unwrapped",
    "HuhDept/WinRust",
    "cloudspannerecosystem/spannercg",
    "EvoLinkAI/Awesome-Nano-Banana-3-use-cases-and-prompts-library",
    "ACE-Music/ACE-Music-V1-Flash",
    "tiann/iDroid",
    "cocktailpeanut/layergen",
    "dvar0/autochart",
    "tw93/Mole",
    "Leonxlnx/cinetic",
    "sai2fast/zword",
    "Ray-lea/Argus",
    "MervinPraison/PraisonAI",
    "walidboulanouar/freefall",
    "Dpro-at/Girru",
    "OpenQML-org/OpenQML",
    "aartiq/servicenow-mcp",
    "gofiber/fiber",
    "vllm-project/vllm-ascend",
    "jamwithai/production-agentic-rag-course",
    "microsoft/TokenEconomizer",
    "wrong-nebula/sculta",
    "mistqkw/cl0udly-mobile",
    "ruvnet/ruflo",
    "PurpleDoubleD/locally-uncensored",
    "dmtrKovalenko/fframes",
    "azakhary/humanoit",
]

_GH_URL_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", re.I)


def extract_clean_github_repos(raw_text: str) -> List[str]:
    """Extracts unique canonical owner/repo identifiers from any pasted URLs or lines."""
    seen: set[str] = set()
    out: List[str] = []
    for m in _GH_URL_RE.finditer(raw_text or ""):
        owner, repo = m.group(1), m.group(2)
        if repo.endswith(".git"):
            repo = repo[:-4]
        if owner.lower() in ("topics", "trending", "search", "explore", "settings", "orgs", "marketplace", "features"):
            continue
        full = f"{owner}/{repo}"
        key = full.lower()
        if key not in seen:
            seen.add(key)
            out.append(full)
    return out



def _rf(row: Any, key: str, idx: int = 0) -> Any:
    return row[key] if isinstance(row, dict) else row[idx]


def _gh_headers() -> Dict[str, str]:
    h = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ShortsStudioTech-GitHubRadar/1.0",
    }
    tok = (os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN") or "").strip()
    if tok:
        h["Authorization"] = f"Bearer {tok}"
    return h


def init_github_repos_schema() -> None:
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS shorts_studio (
                    id SERIAL PRIMARY KEY,
                    slug TEXT UNIQUE NOT NULL,
                    full_name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'seed',
                    status TEXT NOT NULL DEFAULT 'available',
                    stars INTEGER NOT NULL DEFAULT 0,
                    language TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    ai_summary_ar TEXT NOT NULL DEFAULT '',
                    ai_why_ar TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'AI & Open Source',
                    screenshot_path TEXT NOT NULL DEFAULT '',
                    used_in_episode_id INTEGER,
                    discovered_date TEXT NOT NULL DEFAULT '',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS shorts_studio_github_episodes (
                    id SERIAL PRIMARY KEY,
                    episode_num INTEGER UNIQUE NOT NULL,
                    title_ar TEXT NOT NULL DEFAULT '',
                    theme_ar TEXT NOT NULL DEFAULT '',
                    repo_ids_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                    repo_full_names_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                    status TEXT NOT NULL DEFAULT 'draft',
                    script_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                    social_posts_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                    video_path TEXT NOT NULL DEFAULT '',
                    duration_sec REAL NOT NULL DEFAULT 0,
                    notes TEXT NOT NULL DEFAULT '',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS shorts_studio_github_radar_runs (
                    run_date TEXT PRIMARY KEY,
                    scanned_count INTEGER NOT NULL DEFAULT 0,
                    suggested_count INTEGER NOT NULL DEFAULT 0,
                    summary_ar TEXT NOT NULL DEFAULT '',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                """
            )
            today_str = date.today().isoformat()
            for full in SEED_GITHUB_REPOS:
                cur.execute(
                    """
                    INSERT INTO shorts_studio (slug, full_name, url, source, status, discovered_date)
                    VALUES (%s, %s, %s, 'seed', 'available', %s)
                    ON CONFLICT (slug) DO NOTHING
                    """,
                    (full.lower(), full, f"https://github.com/{full}", today_str),
                )
        conn.commit()


def add_github_repos_bulk(raw_text: str, source: str = "manual") -> Dict[str, Any]:
    init_github_repos_schema()
    repos = extract_clean_github_repos(raw_text)
    if not repos:
        return {"ok": False, "added": 0, "total_parsed": 0, "message": "لم يتم العثور على روابط GitHub صالحة."}
    added = 0
    today_str = date.today().isoformat()
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for full in repos:
                cur.execute(
                    """
                    INSERT INTO shorts_studio (slug, full_name, url, source, status, discovered_date)
                    VALUES (%s, %s, %s, %s, 'available', %s)
                    ON CONFLICT (slug) DO NOTHING
                    RETURNING id
                    """,
                    (full.lower(), full, f"https://github.com/{full}", source, today_str),
                )
                if cur.fetchone():
                    added += 1
        conn.commit()
    return {
        "ok": True,
        "added": added,
        "total_parsed": len(repos),
        "skipped_duplicates": len(repos) - added,
        "message": f"تمت إضافة {added} ريبو جديد (وتجاهل {len(repos) - added} مكرر).",
    }


def update_repo_status(repo_id: int, new_status: str) -> Dict[str, Any]:
    if new_status not in ("available", "suggested", "used", "dismissed"):
        raise ValueError("حالة غير صالحة")
    init_github_repos_schema()
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE shorts_studio SET status=%s, updated_at=NOW() WHERE id=%s RETURNING id, full_name, status",
                (new_status, repo_id),
            )
            row = cur.fetchone()
        conn.commit()
    if not row:
        raise ValueError("الريبو غير موجود")
    return {"ok": True, "id": _rf(row, "id", 0), "full_name": _rf(row, "full_name", 1), "status": _rf(row, "status", 2)}


def fetch_github_repo_meta(full_name: str) -> Dict[str, Any]:
    """Fetches stars, description, language via GitHub API with HTML fallback if rate-limited."""
    url_api = f"https://api.github.com/repos/{full_name}"
    try:
        r = httpx.get(url_api, headers=_gh_headers(), timeout=12.0, follow_redirects=True)
        if r.status_code == 200:
            d = r.json()
            return {
                "full_name": d.get("full_name") or full_name,
                "stars": int(d.get("stargazers_count") or 0),
                "language": str(d.get("language") or ""),
                "description": str(d.get("description") or "")[:400],
                "topics": d.get("topics") or [],
            }
    except Exception:
        pass

    # Fallback: light HTML meta scrape (never rate-limited by GitHub API)
    try:
        r = httpx.get(f"https://github.com/{full_name}", headers={"User-Agent": "Mozilla/5.0"}, timeout=12.0, follow_redirects=True)
        if r.status_code == 200:
            html = r.text
            desc_m = re.search(r'<meta\s+name="description"\s+content="([^"]+)"', html, re.I)
            desc = desc_m.group(1) if desc_m else ""
            desc = re.sub(r"\s*-\s*GitHub\s*$", "", desc).strip()
            stars = 0
            st_m = re.search(r'id="repo-stars-counter-star"[^>]*title="([0-9,]+)"', html)
            if st_m:
                stars = int(st_m.group(1).replace(",", ""))
            return {"full_name": full_name, "stars": stars, "language": "", "description": desc[:400], "topics": []}
    except Exception:
        pass
    return {"full_name": full_name, "stars": 0, "language": "", "description": "", "topics": []}


def enrich_repo_in_db(repo_id: int) -> Dict[str, Any]:
    pool = get_pool()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, full_name, stars, description, language FROM shorts_studio WHERE id=%s", (repo_id,))
            row = cur.fetchone()
    if not row:
        raise ValueError("Repo not found")
    full_name, cur_stars, cur_desc, cur_lang = _rf(row, "full_name", 1), _rf(row, "stars", 2), _rf(row, "description", 3), _rf(row, "language", 4)
    if cur_stars > 0 and cur_desc:
        return {"id": repo_id, "full_name": full_name, "stars": cur_stars, "description": cur_desc, "language": cur_lang}
    meta = fetch_github_repo_meta(full_name)
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE shorts_studio
                SET stars = GREATEST(stars, %s),
                    language = CASE WHEN %s <> '' THEN %s ELSE language END,
                    description = CASE WHEN %s <> '' THEN %s ELSE description END,
                    updated_at = NOW()
                WHERE id = %s
                """,
                (meta["stars"], meta["language"], meta["language"], meta["description"], meta["description"], repo_id),
            )
        conn.commit()
    return {"id": repo_id, **meta}


def run_daily_github_radar(force: bool = False, log_cb: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Once-per-day AI GitHub Radar: scans trending high-star AI Agent repos & proposes top 10."""
    init_github_repos_schema()
    today_str = date.today().isoformat()
    pool = get_pool()

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        logger.info("%s", f'[GitHubRadar] {msg}')

    if not force:
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT run_date, scanned_count, suggested_count, summary_ar FROM shorts_studio_github_radar_runs WHERE run_date=%s", (today_str,))
                existing = cur.fetchone()
        if existing:
            return {
                "ok": True,
                "already_ran_today": True,
                "run_date": _rf(existing, "run_date", 0),
                "scanned_count": _rf(existing, "scanned_count", 1),
                "suggested_count": _rf(existing, "suggested_count", 2),
                "summary_ar": _rf(existing, "summary_ar", 3),
            }

    _log("📡 بدء المسح اليومي لرادار GitHub لأقوى ريبوهات الـ AI Agents والـ Open Source...")
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT slug FROM shorts_studio")
            known_slugs = {_rf(r, "slug", 0) for r in cur.fetchall()}

    since_60d = (date.today() - timedelta(days=60)).isoformat()
    since_30d = (date.today() - timedelta(days=30)).isoformat()
    queries = [
        f"topic:ai-agent pushed:>{since_30d} stars:>250",
        f"(\"ai agent\" OR \"agentic\" OR \"mcp server\") pushed:>{since_30d} stars:>300",
        f"(llm OR automation OR \"open source\") created:>{since_60d} stars:>400",
    ]

    candidates: Dict[str, Dict[str, Any]] = {}
    for q in queries:
        try:
            r = httpx.get(
                "https://api.github.com/search/repositories",
                params={"q": q, "sort": "stars", "order": "desc", "per_page": 18},
                headers=_gh_headers(),
                timeout=16.0,
            )
            if r.status_code == 200:
                for it in (r.json().get("items") or []):
                    fn = str(it.get("full_name") or "").strip()
                    if not fn or fn.lower() in known_slugs or fn.lower() in candidates:
                        continue
                    candidates[fn.lower()] = {
                        "full_name": fn,
                        "url": f"https://github.com/{fn}",
                        "stars": int(it.get("stargazers_count") or 0),
                        "language": str(it.get("language") or ""),
                        "description": str(it.get("description") or "")[:260],
                        "topics": (it.get("topics") or [])[:6],
                    }
            else:
                _log(f"⚠️ GitHub Search HTTP {r.status_code} لاستعلام: {q[:38]}")
            time.sleep(0.8)
        except Exception as exc:
            _log(f"⚠️ خطأ شبكة أثناء فحص GitHub: {str(exc)[:100]}")

    cand_list = sorted(candidates.values(), key=lambda x: x["stars"], reverse=True)[:28]
    if not cand_list:
        msg = "لم يتم العثور على مرشحين جدد حالياً (ربما حد طلبات GitHub API مؤقتاً — أضف GITHUB_TOKEN في .env لرفع الحد)."
        _log(f"⚠️ {msg}")
        return {"ok": False, "scanned_count": 0, "suggested_count": 0, "summary_ar": msg}

    _log(f"🧠 تحليل {len(cand_list)} ريبو مرشح لاختيار أقوى 10 ريبوهات AI Agents لجمهور فتحي تك...")
    lines = "\n".join(
        f"- {c['full_name']} | ★{c['stars']} | {c['language']} | {c['description']}"
        for c in cand_list
    )
    prompt = (
        "أنت «وكيل رادار GitHub الذكي» لقناة «فتحي تك» (محتوى تقني وAI Agents للجمهور السعودي والخليجي).\n"
        "أمامك قائمة بأقوى ريبوهات GitHub الصاعدة اليوم (غير موجودة في قائمتنا الأساسية بعد):\n"
        f"{lines}\n\n"
        "المهمة: اختَر أقوى 10 ريبوهات فقط (الأكثر فائدة وإبهاراً لمبرمجي ورواد الـ AI Agents وصناع المنتجات الرقمية) عشان نقترح إضافتهم لقائمتنا.\n"
        "أعد JSON صارم فقط:\n"
        '{"summary_ar":"ملخص سريع لموجة ريبوهات اليوم في جملة","top_10":[{"full_name":"owner/repo","category":"AI Agents|Automation|DevTools|Video/Media|RAG/Memory","ai_summary_ar":"شرح سريع جداً للريبو بالعربي في سطر واحد","ai_why_ar":"ليه يجيب حفظ ومشاهدات في شورت فتحي تك"}]}'
    )

    picked: List[Dict[str, Any]] = []
    summary_ar = f"تم فحص {len(cand_list)} ريبو وترشيح أقوى 10 ريبوهات AI Agents اليوم."
    by_slug = {c["full_name"].lower(): c for c in cand_list}
    try:
        res, _ = call_explainer_llm(prompt, agent_name="ShortsStudioGitHubRadar", expect_json=True, temperature=0.35, max_tokens=2000)
        if isinstance(res, dict):
            summary_ar = str(res.get("summary_ar") or summary_ar).strip()
            for item in (res.get("top_10") or []):
                fn = str(item.get("full_name") or "").strip()
                if fn.lower() in by_slug and not any(p["full_name"].lower() == fn.lower() for p in picked):
                    base = by_slug[fn.lower()]
                    picked.append({
                        **base,
                        "category": str(item.get("category") or "AI Agents")[:40],
                        "ai_summary_ar": str(item.get("ai_summary_ar") or base["description"])[:220],
                        "ai_why_ar": str(item.get("ai_why_ar") or "نجوم عالية وفائدة عملية فورية.")[:220],
                    })
    except Exception as exc:
        _log(f"⚠️ تم استخدام الترتيب التلقائي بالنجوم: {str(exc)[:90]}")

    for c in cand_list:
        if len(picked) >= 10:
            break
        if not any(p["full_name"].lower() == c["full_name"].lower() for p in picked):
            picked.append({
                **c,
                "category": "AI Agents",
                "ai_summary_ar": c["description"][:200] or "مشروع مفتوح المصدر عالي التقييم.",
                "ai_why_ar": f"مشروع صاعد بقوة ({c['stars']:,} نجمة على GitHub).",
            })
    picked = picked[:10]

    inserted = 0
    with pool.connection() as conn:
        with conn.cursor() as cur:
            for p in picked:
                cur.execute(
                    """
                    INSERT INTO shorts_studio
                        (slug, full_name, url, source, status, stars, language, description, ai_summary_ar, ai_why_ar, category, discovered_date)
                    VALUES (%s, %s, %s, 'daily_radar', 'suggested', %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (slug) DO NOTHING
                    RETURNING id
                    """,
                    (
                        p["full_name"].lower(),
                        p["full_name"],
                        p["url"],
                        p["stars"],
                        p["language"],
                        p["description"],
                        p["ai_summary_ar"],
                        p["ai_why_ar"],
                        p["category"],
                        today_str,
                    ),
                )
                if cur.fetchone():
                    inserted += 1
            cur.execute(
                """
                INSERT INTO shorts_studio_github_radar_runs (run_date, scanned_count, suggested_count, summary_ar)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (run_date) DO UPDATE
                SET scanned_count=EXCLUDED.scanned_count, suggested_count=EXCLUDED.suggested_count, summary_ar=EXCLUDED.summary_ar
                """,
                (today_str, len(cand_list), inserted, summary_ar),
            )
        conn.commit()

    _log(f"✅ اكتمل رادار اليوم: تم ترشيح {inserted} ريبو AI Agent جديد في صندوق الاقتراحات!")
    return {
        "ok": True,
        "already_ran_today": False,
        "run_date": today_str,
        "scanned_count": len(cand_list),
        "suggested_count": inserted,
        "summary_ar": summary_ar,
    }


def _safe_draw_shorts_studio(canvas: np.ndarray, cx: float, cy: float, scale: float, expression: str, t_sec: float, boil: int) -> None:
    try:
        sig = inspect.signature(_draw_shorts_studio_hero)
        params = list(sig.parameters.keys())
        if len(params) >= 7:
            _draw_shorts_studio_hero(canvas, cx, cy, scale, expression, t_sec, boil)
        else:
            _draw_shorts_studio_hero(canvas, cx, cy, scale, expression, t_sec)
    except Exception:
        pass


def capture_repo_screenshot(full_name: str, out_png: Path, force: bool = False) -> Path:
    """Captures a real GitHub page screenshot via Playwright (fallback to GitHub OpenGraph card)."""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    if not force and out_png.exists() and out_png.stat().st_size > 15000:
        return out_png

    url = f"https://github.com/{full_name}"
    # 1) Primary: Real live browser screenshot using Playwright Chromium
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1240, "height": 820}, device_scale_factor=1.5)
            page.goto(url, wait_until="domcontentloaded", timeout=22000)
            page.wait_for_timeout(1600)
            # Hide intrusive top login banners/cookie bars for a cleaner repo showcase
            page.evaluate(
                """() => {
                    document.querySelectorAll('header, .Header-old, .js-notice, [data-testid="cookie-banner"]').forEach(el => {
                        if (el && el.tagName === 'HEADER') el.style.display = 'none';
                    });
                }"""
            )
            page.screenshot(path=str(out_png), full_page=False)
            browser.close()
        if out_png.exists() and out_png.stat().st_size > 15000:
            return out_png
    except Exception as exc:
        logger.info("%s", f'[GitHubShot] Playwright fallback for {full_name}: {str(exc)[:90]}')

    # 2) Fallback: GitHub's official high-res OpenGraph preview card
    try:
        og_url = f"https://opengraph.githubassets.com/1/{full_name}"
        r = httpx.get(og_url, timeout=14.0, follow_redirects=True)
        if r.status_code == 200 and len(r.content) > 8000:
            Image.open(BytesIO(r.content)).convert("RGB").save(out_png, format="PNG")
            return out_png
    except Exception:
        pass

    # 3) Local clean card fallback
    img = Image.new("RGB", (1240, 820), (13, 17, 23))
    d = ImageDraw.Draw(img)
    f_big = _load_en_font(58, bold=True)
    f_sm = _load_en_font(34, bold=False)
    d.rounded_rectangle((44, 44, 1196, 776), radius=26, fill=(22, 27, 34), outline=(48, 54, 61), width=3)
    d.text((92, 270), "GitHub Open-Source Repository", font=f_sm, fill=(139, 148, 158))
    d.text((92, 340), full_name, font=f_big, fill=(255, 255, 255))
    d.text((92, 445), f"github.com/{full_name}", font=f_sm, fill=(228, 99, 43))
    img.save(out_png, format="PNG")
    return out_png


def _load_en_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    cands = (
        [
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Supplemental/Menlo.ttc",
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        ]
        if bold
        else [
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    )
    for fp in cands:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return _load_ar_font(size, bold=bold)


def _format_stars(n: int) -> str:
    if n >= 1000:
        return f"{n / 1000.0:.1f}k"
    return str(n) if n > 0 else "OSS"



def _parse_llm_json_flex(raw: Any) -> Dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, list) and raw and isinstance(raw[0], dict):
        return {"beats": raw}
    if isinstance(raw, str):
        s = raw.strip()
        s = re.sub(r"^```(?:json)?\s*", "", s, flags=re.I)
        s = re.sub(r"\s*```$", "", s)
        m = re.search(r"\{[\s\S]*\}", s)
        if m:
            try:
                return json.loads(m.group(0))
            except Exception:
                # Escape raw newlines inside quoted strings as a last-resort repair
                cleaned = re.sub(r'[\r\n]+', ' ', m.group(0))
                try:
                    return json.loads(cleaned)
                except Exception:
                    pass
    return {}


def _build_default_social_posts(title_ar: str, repos_info: List[Dict[str, Any]], beats: List[Dict[str, Any]]) -> Dict[str, str]:
    repo_lines = []
    for idx, rp in enumerate(repos_info[:3], 1):
        beat_note = ""
        for b in beats:
            if b.get("type") == "repo" and b.get("repo_index") == idx - 1:
                beat_note = str(b.get("on_screen") or b.get("badge_ar") or "").strip()
                break
        extra = f" — {beat_note}" if beat_note else ""
        repo_lines.append(f"{idx}) {rp['full_name']}{extra}\nhttps://github.com/{rp['full_name']}")
    links_block = "\n\n".join(repo_lines)
    return {
        "tiktok_caption": f"{title_ar} 🔥\n\nروابط الـ 3 ريبوهات المجانية:\n{links_block}\n\nتابع صفحتي عشان توصلك أقوى الريبوهات المجانية الجديدة أول بأول 👇\n#فتحي_تك #ذكاء_اصطناعي #برمجة #GitHub #AI",
        "x_post": f"{title_ar} 🚀\n\nأقوى 3 ريبوهات GitHub مجانية اليوم:\n\n{links_block}\n\nاحفظ التغريدة وتابعني لكل ريبو مجاني جديد 👇",
        "facebook_post": f"{title_ar}\n\nجمعتلك اليوم أقوى 3 ريبوهات مجانية ومفتوحة المصدر على GitHub تستاهل التجربة فوراً:\n\n{links_block}\n\nلو مهتم تستكشف كل الريبوهات المجانية الجديدة أول بأول، تابع الصفحة واحفظ البوست للرجوع له!",
    }


def _generate_github_script_payload(repos_info: List[Dict[str, Any]], custom_direction: str = "") -> Tuple[Dict[str, Any], Dict[str, Any]]:
    repos_brief = "\n".join(
        f"ريبو #{i+1}: {rp['full_name']} | الرابط: {rp['short_url']} | نجوم: {rp['stars']} | لغة: {rp['language']} | الوصف: {str(rp['description'] or '')[:180]}"
        for i, rp in enumerate(repos_info)
    )
    base_rules = (
        "أنت كاتب ومخرج شورتات «فتحي تك» باللهجة السعودية البيضاء الطبيعية والمحبوبة («وش»، «تبي»، «الحين»، «مو»، «أبشر»، «سوّ»).\n"
        "المهمة: اكتب سكريبت شورت تقني ذكي وممتع (48 إلى 56 ثانية — 110 إلى 140 كلمة) يشرح أقوى 3 ريبوهات جيتهاب مجانية:\n\n"
        f"{repos_brief}\n\n"
        f"توجيه إضافي: {custom_direction or 'خلي الشرح عملي ومبهر وسريع بدون كلام إنشائي.'}\n\n"
        "قواعد صارمة:\n"
        "- ممنوع نهائياً نطق الرابط أو حروف https داخل الكلام المنطوق (`spoken`) — بس قل اسم الريبو بشكل طبيعي ووضح إن الرابط قدامك على الشاشة.\n- اكتب أسماء الريبوهات الإنجليزية في `on_screen` بدقة تامة كما هي (لا تحرّف الاسم ولا تترجمه حرفياً)، وتجنب الترجمة الحرفية مثل «نقطة نهاية» (قل «واجهة واحدة» أو «رابط واحد»).\n"
        "- قسّم السكريبت إلى 5 لقطات (`beats`) بالضبط:\n"
        "  1) type='hook': جملة خطاف قوية عن 3 ريبوهات جيتهاب مجانية اليوم، on_screen 3-5 كلمات.\n"
        "  2) type='repo', repo_index=0: شرح ذكي وعملي للريبو الأول في 25-32 كلمة مع on_screen قصير جداً.\n"
        "  3) type='repo', repo_index=1: شرح ذكي للريبو الثاني في 25-32 كلمة.\n"
        "  4) type='repo', repo_index=2: شرح ذكي للريبو الثالث في 25-32 كلمة.\n"
        "  5) type='outro': خاتمة واضحة تدعو للمتابعة: «لو مهتم تستكشف كل الريبوهات المجانية الجديدة أول بأول، تابع صفحتي عشان ما يفوتك شي، وروابط الثلاث ريبوهات قدامك الحين وفي الوصف!».\n"
        "- مهم للـ JSON: اكتب كل قيمة نصية في سطر واحد فقط (استخدم \\n بدل السطر الجديد الحقيقي) ولا تضع أي نص خارج JSON.\n"
    )

    attempts = [
        (
            base_rules
            + 'أعد JSON صالح فقط بهذا الشكل:\n'
            + '{"title_ar":"عنوان الشورت الجذاب","theme_ar":"المحور","beats":['
            + '{"beat_id":1,"type":"hook","repo_index":null,"expression":"excited","on_screen":"...","spoken":"..."},'
            + '{"beat_id":2,"type":"repo","repo_index":0,"expression":"happy","on_screen":"...","badge_ar":"ميزة في كلمتين","spoken":"..."},'
            + '{"beat_id":3,"type":"repo","repo_index":1,"expression":"thinking","on_screen":"...","badge_ar":"...","spoken":"..."},'
            + '{"beat_id":4,"type":"repo","repo_index":2,"expression":"excited","on_screen":"...","badge_ar":"...","spoken":"..."},'
            + '{"beat_id":5,"type":"outro","repo_index":null,"expression":"happy","on_screen":"تابعني لكل ريبو مجاني جديد","spoken":"..."}'
            + '],"social_posts":{"tiktok_caption":"...","x_post":"...","facebook_post":"..."}}',
            4096,
            0.45,
        ),
        (
            base_rules
            + 'أعد JSON مختصر وصالح فقط للسكريبت بدون بوستات:\n'
            + '{"title_ar":"...","theme_ar":"...","beats":['
            + '{"beat_id":1,"type":"hook","repo_index":null,"expression":"excited","on_screen":"...","spoken":"..."},'
            + '{"beat_id":2,"type":"repo","repo_index":0,"expression":"happy","on_screen":"...","badge_ar":"مجاني 100%","spoken":"..."},'
            + '{"beat_id":3,"type":"repo","repo_index":1,"expression":"thinking","on_screen":"...","badge_ar":"مجاني 100%","spoken":"..."},'
            + '{"beat_id":4,"type":"repo","repo_index":2,"expression":"excited","on_screen":"...","badge_ar":"مجاني 100%","spoken":"..."},'
            + '{"beat_id":5,"type":"outro","repo_index":null,"expression":"happy","on_screen":"تابعني لكل ريبو مجاني جديد","spoken":"..."}'
            + ']}',
            3200,
            0.35,
        ),
    ]

    last_diag = ""
    parsed: Dict[str, Any] = {}
    beats: List[Dict[str, Any]] = []
    for idx_a, (prompt, max_tok, temp) in enumerate(attempts, 1):
        try:
            res, mod = call_explainer_llm(
                prompt,
                agent_name=f"ShortsStudioGitHubScript_A{idx_a}",
                expect_json=True,
                temperature=temp,
                max_tokens=max_tok,
            )
            cand = _parse_llm_json_flex(res)
            cand_beats = cand.get("beats") or (cand.get("script") or {}).get("beats") or cand.get("scenes") or []
            if isinstance(cand_beats, list) and len(cand_beats) >= 3:
                parsed = cand
                beats = cand_beats
                break
            last_diag = f"attempt={idx_a} model={mod} type={type(res).__name__} keys={list(cand.keys())[:6]} raw={str(res)[:160]}"
            logger.info("%s", f'[GitHubScriptWarn] {last_diag}')
        except Exception as exc:
            last_diag = f"attempt={idx_a} exc={str(exc)[:180]}"
            logger.info("%s", f'[GitHubScriptWarn] {last_diag}')

    if not beats:
        raise RuntimeError(f"تعذر توليد سكريبت شورت الريبوهات من الـ LLM ({last_diag}).")

    # Normalize beats so repo_index 0,1,2 and types are always guaranteed
    norm_beats: List[Dict[str, Any]] = []
    repo_cursor = 0
    for idx_b, b in enumerate(beats, 1):
        if not isinstance(b, dict):
            continue
        btype = str(b.get("type") or "").strip().lower()
        if btype not in ("hook", "repo", "outro"):
            btype = "hook" if idx_b == 1 else ("outro" if idx_b == len(beats) else "repo")
        ridx = b.get("repo_index")
        if btype == "repo":
            if ridx is None or not str(ridx).isdigit():
                ridx = min(2, repo_cursor)
            else:
                ridx = max(0, min(2, int(ridx)))
            repo_cursor += 1
        else:
            ridx = None
        norm_beats.append({
            "beat_id": idx_b,
            "type": btype,
            "repo_index": ridx,
            "expression": str(b.get("expression") or "happy"),
            "on_screen": str(b.get("on_screen") or "").strip(),
            "badge_ar": str(b.get("badge_ar") or "مجاني 100%").strip(),
            "spoken": str(b.get("spoken") or "").strip(),
        })

    title_ar = str(parsed.get("title_ar") or "أقوى 3 ريبوهات جيتهاب مجانية اليوم").strip()
    theme_ar = str(parsed.get("theme_ar") or "أدوات AI وOpen-Source مجانية").strip()
    script_payload = {
        "title_ar": title_ar,
        "theme_ar": theme_ar,
        "repos": repos_info,
        "beats": norm_beats,
    }
    raw_posts = parsed.get("social_posts") if isinstance(parsed.get("social_posts"), dict) else {}
    def_posts = _build_default_social_posts(title_ar, repos_info, norm_beats)
    social_posts = {
        "tiktok_caption": str(raw_posts.get("tiktok_caption") or def_posts["tiktok_caption"]).strip(),
        "x_post": str(raw_posts.get("x_post") or def_posts["x_post"]).strip(),
        "facebook_post": str(raw_posts.get("facebook_post") or def_posts["facebook_post"]).strip(),
    }
    return script_payload, social_posts


def create_and_generate_github_short(
    repo_ids: Optional[List[int]] = None,
    custom_direction: str = "",
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    """Picks 3 unused GitHub repos (AI-curated or user-selected), enriches metadata, and writes Saudi script + posts."""
    init_github_repos_schema()
    pool = get_pool()

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        logger.info("%s", f'[GitHubShortGen] {msg}')

    with pool.connection() as conn:
        with conn.cursor() as cur:
            if repo_ids and len(repo_ids) == 3:
                cur.execute(
                    "SELECT id, full_name, url, stars, language, description, ai_summary_ar, category FROM shorts_studio WHERE id = ANY(%s)",
                    (repo_ids,),
                )
                rows = cur.fetchall()
                id_map = {_rf(r, "id", 0): r for r in rows}
                chosen_rows = [id_map[rid] for rid in repo_ids if rid in id_map]
            else:
                cur.execute(
                    """
                    SELECT id, full_name, url, stars, language, description, ai_summary_ar, category
                    FROM shorts_studio
                    WHERE status = 'available'
                    ORDER BY stars DESC, id ASC
                    LIMIT 45
                    """
                )
                avail = cur.fetchall()
                if len(avail) < 3:
                    raise ValueError("أنت بحاجة لـ 3 ريبوهات متاحة على الأقل في البنك لإنشاء شورت جديد.")
                # AI picks the 3 most exciting cohesive repos for today's Short
                _log(f"🧠 الذكاء الاصطناعي يختار أقوى 3 ريبوهات متكاملة من بين {len(avail)} ريبو متاح...")
                cand_txt = "\n".join(
                    f"- id={_rf(r, 'id', 0)} | {_rf(r, 'full_name', 1)} | ★{_rf(r, 'stars', 3)} | {_rf(r, 'description', 5) or _rf(r, 'ai_summary_ar', 6) or 'GitHub Repo'}"
                    for r in avail
                )
                pick_prompt = (
                    "أنت المخرج الاستراتيجي لقناة «فتحي تك». اختر أفضل 3 ريبوهات متكاملة ومثيرة للاهتمام من القائمة التالية "
                    "لنعمل عنها شورت يومي واحد بعنوان «أقوى 3 ريبوهات جيتهاب مجانية بتوفر عليك وقت/فلوس اليوم».\n"
                    f"توجيه إضافي: {custom_direction or 'ركز على أدوات AI Agents أو الأتمتة أو الإنتاجية التي يسهل فهم فائدتها في 10 ثوانٍ.'}\n\n"
                    f"{cand_txt}\n\n"
                    'أعد JSON صارم فقط: {"ids":[1,2,3],"theme_ar":"عنوان المحور الذي يجمع الـ 3 ريبوهات"}'
                )
                chosen_ids: List[int] = []
                try:
                    pres, _ = call_explainer_llm(pick_prompt, agent_name="ShortsStudioRepoPicker", expect_json=True, temperature=0.45, max_tokens=300)
                    raw_ids = pres.get("ids") if isinstance(pres, dict) else []
                    valid_set = {_rf(r, "id", 0) for r in avail}
                    for x in (raw_ids or []):
                        xi = int(x)
                        if xi in valid_set and xi not in chosen_ids:
                            chosen_ids.append(xi)
                except Exception:
                    pass
                for r in avail:
                    if len(chosen_ids) >= 3:
                        break
                    rid = _rf(r, "id", 0)
                    if rid not in chosen_ids:
                        chosen_ids.append(rid)
                id_map = {_rf(r, "id", 0): r for r in avail}
                chosen_rows = [id_map[i] for i in chosen_ids[:3]]

    if len(chosen_rows) < 3:
        raise ValueError("يجب توفر 3 ريبوهات صالحة لإنتاج الشورت.")

    # Enrich all 3 repos with live GitHub stars & descriptions
    repos_info: List[Dict[str, Any]] = []
    for r in chosen_rows:
        rid = _rf(r, "id", 0)
        rfn = _rf(r, "full_name", 1)
        _log(f"🔎 جلب بيانات GitHub الحية للريبو: {rfn}...")
        meta = enrich_repo_in_db(rid)
        repos_info.append({
            "id": rid,
            "full_name": rfn,
            "short_url": f"github.com/{rfn}",
            "url": f"https://github.com/{rfn}",
            "stars": meta.get("stars") or _rf(r, "stars", 3) or 0,
            "language": meta.get("language") or _rf(r, "language", 4) or "",
            "description": meta.get("description") or _rf(r, "description", 5) or _rf(r, "ai_summary_ar", 6) or "",
        })

    _log("✍️ كتابة سكريبت الشورت السعودي (أقوى 3 ريبوهات مجانية) + بوستات X وTikTok وFacebook...")
    script_payload, social_posts = _generate_github_script_payload(repos_info, custom_direction=custom_direction)

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT COALESCE(MAX(episode_num), 0) + 1 AS next_num FROM shorts_studio_github_episodes")
            next_num = int(_rf(cur.fetchone(), "next_num", 0))
            cur.execute(
                """
                INSERT INTO shorts_studio_github_episodes
                    (episode_num, title_ar, theme_ar, repo_ids_json, repo_full_names_json, status, script_json, social_posts_json)
                VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, 'script_ready', %s::jsonb, %s::jsonb)
                RETURNING id
                """,
                (
                    next_num,
                    script_payload["title_ar"],
                    script_payload["theme_ar"],
                    json.dumps([r["id"] for r in repos_info]),
                    json.dumps([r["full_name"] for r in repos_info]),
                    json.dumps(script_payload, ensure_ascii=False),
                    json.dumps(social_posts, ensure_ascii=False),
                ),
            )
            ep_id = int(_rf(cur.fetchone(), "id", 0))
            # Reserve the 3 repos so future shorts never repeat them
            cur.execute(
                "UPDATE shorts_studio SET status='used', used_in_episode_id=%s, updated_at=NOW() WHERE id = ANY(%s)",
                (ep_id, [r["id"] for r in repos_info]),
            )
        conn.commit()

    _log(f"✅ تم تجهيز سكريبت شورت الريبوهات #{next_num} وحجز الـ 3 ريبوهات لمنع التكرار!")
    return {"ok": True, "episode_id": ep_id, "episode_num": next_num, "title_ar": script_payload["title_ar"], "repos": repos_info}


def _draw_ar_centered(draw: ImageDraw.ImageDraw, text: str, cx: float, y: float, font: ImageFont.FreeTypeFont, max_w: int, fill: Tuple[int, int, int], line_gap: int = 12) -> int:
    lines = _wrap_arabic(text, font, max_w)
    cur_y = int(y)
    for ln in lines:
        shaped = _ar(ln)
        bb = draw.textbbox((0, 0), shaped, font=font)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        draw.text((int(cx - tw / 2), cur_y - bb[1]), shaped, font=font, fill=fill)
        cur_y += th + line_gap
    return cur_y


def _build_synced_ar_captions(spoken: str, dur: float) -> List[Dict[str, Any]]:
    """Builds reliable proportional 4-6 word Arabic captions so captions ALWAYS appear synced to speech."""
    clean = re.sub(r"\s+", " ", str(spoken or "").replace("*", "").strip())
    words = [w for w in clean.split() if w.strip()]
    if not words:
        return []
    chunks: List[str] = []
    cur: List[str] = []
    for w in words:
        cur.append(w)
        if len(cur) >= 5 or (len(cur) >= 3 and w.endswith((".", "!", "؟", "،", ","))):
            chunks.append(" ".join(cur))
            cur = []
    if cur:
        chunks.append(" ".join(cur))

    weights = [max(4, len(c)) for c in chunks]
    tot = float(sum(weights)) or 1.0
    t = 0.0
    out: List[Dict[str, Any]] = []
    for c, wt in zip(chunks, weights):
        cd = max(0.6, dur * (wt / tot))
        out.append({"start": round(t, 3), "end": round(min(dur, t + cd), 3), "text": c})
        t += cd
    return out


def _draw_vector_star(draw: ImageDraw.ImageDraw, cx: float, cy: float, r_outer: float, fill: Tuple[int, int, int] = (255, 210, 63)) -> None:
    """Draws a crisp 5-point vector star (zero broken Unicode □ boxes!)."""
    r_inner = r_outer * 0.44
    pts: List[Tuple[float, float]] = []
    for i in range(10):
        ang = math.radians(-90 + i * 36)
        r = r_outer if i % 2 == 0 else r_inner
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    draw.polygon(pts, fill=fill)


def _render_github_beat_frame(
    w: int,
    h: int,
    beat: Dict[str, Any],
    all_repos: List[Dict[str, Any]],
    shot_imgs: Dict[int, Optional[Image.Image]],
    subs: List[Dict[str, Any]],
    t_local: float,
    dur: float,
    ep_num: int,
) -> np.ndarray:
    canvas = _make_shorts_studio_brand_bg(w, h)
    btype = str(beat.get("type") or "hook")
    expr = str(beat.get("expression") or "happy")
    boil = int(t_local * 6) % 2
    sx = w / 1080.0
    sy = h / 1920.0

    # Place ShortsStudio character with balanced Reels proportions
    if btype == "hook":
        _safe_draw_shorts_studio(canvas, w * 0.50, h * 0.48, 1.38 * sx, expr, t_local, boil)
    elif btype == "outro":
        _safe_draw_shorts_studio(canvas, w * 0.50, h * 0.25, 0.96 * sx, "happy", t_local, boil)
    else:
        # Larger presenter in bottom-right alongside the 3-repo progress card on the left
        _safe_draw_shorts_studio(canvas, w * 0.80, h * 0.835, 0.90 * sx, expr, t_local, boil)

    pil = Image.fromarray(canvas, mode="RGB")
    draw = ImageDraw.Draw(pil)

    f_tag = _load_ar_font(int(34 * sx), bold=True)
    f_title = _load_ar_font(int(54 * sx), bold=True)
    f_sub = _load_ar_font(int(48 * sx), bold=True)
    f_label = _load_ar_font(int(28 * sx), bold=True)
    f_en_md = _load_en_font(int(30 * sx), bold=True)
    f_en_sm = _load_en_font(int(24 * sx), bold=True)

    # Top Brand Bar (respects Reels top safe margin)
    draw.rounded_rectangle((int(44 * sx), int(86 * sy), int(w - 44 * sx), int(156 * sy)), radius=int(24 * sx), fill=(14, 58, 64))
    top_label = f"فتحي تك  •  أقوى 3 ريبوهات جيتهاب مجانية (حلقة {ep_num})"
    _draw_ar_centered(draw, top_label, w * 0.50, int(102 * sy), f_tag, int(w - 120 * sx), (255, 255, 255))

    if btype == "hook":
        draw.rounded_rectangle((int(50 * sx), int(190 * sy), int(w - 50 * sx), int(395 * sy)), radius=int(30 * sx), fill=(255, 255, 255), outline=(228, 99, 43), width=max(3, int(6 * sx)))
        _draw_ar_centered(draw, str(beat.get("on_screen") or "3 كنوز مجانية على GitHub بتوفر وقتك!"), w * 0.50, int(232 * sy), f_title, int(w - 140 * sx), (14, 58, 64))
        py = int(1165 * sy)
        for idx_r, rp in enumerate(all_repos[:3]):
            rx0, rx1 = int(64 * sx), int(w - 64 * sx)
            draw.rounded_rectangle((rx0, py, rx1, py + int(74 * sy)), radius=int(20 * sx), fill=(14, 58, 64))
            draw.text((rx0 + int(26 * sx), py + int(18 * sy)), f"{idx_r+1}.  {rp['full_name']}"[:34], font=f_en_md, fill=(255, 255, 255))
            st_txt = _format_stars(int(rp.get('stars') or 0))
            stb = draw.textbbox((0, 0), st_txt, font=f_en_md)
            st_w = stb[2] - stb[0]
            draw.text((rx1 - st_w - int(26 * sx), py + int(18 * sy)), st_txt, font=f_en_md, fill=(255, 210, 63))
            _draw_vector_star(draw, rx1 - st_w - int(46 * sx), py + int(37 * sy), int(12 * sx))
            py += int(88 * sy)

    elif btype == "repo":
        ridx = max(0, min(len(all_repos) - 1, int(beat.get("repo_index") or 0)))
        rp = all_repos[ridx]

        # Orange Repo Badge
        badge_txt = f"الريبو {ridx + 1} من 3  •  {beat.get('badge_ar') or 'مجاني 100%'}"
        draw.rounded_rectangle((int(50 * sx), int(178 * sy), int(w - 50 * sx), int(248 * sy)), radius=int(22 * sx), fill=(228, 99, 43))
        _draw_ar_centered(draw, badge_txt, w * 0.50, int(193 * sy), f_tag, int(w - 130 * sx), (255, 255, 255))

        # Big Arabic Takeaway Title
        _draw_ar_centered(draw, str(beat.get("on_screen") or rp["full_name"]), w * 0.50, int(268 * sy), _load_ar_font(int(50 * sx), bold=True), int(w - 100 * sx), (14, 58, 64))

        # Tight Browser Window matching 2:1 GitHub Card Aspect Ratio (ZERO black bars!)
        bx0, by0, bx1, by1 = int(42 * sx), int(405 * sy), int(w - 42 * sx), int(955 * sy)
        bar_h = int(52 * sy)
        draw.rounded_rectangle((bx0 - int(6 * sx), by0 - int(6 * sx), bx1 + int(6 * sx), by1 + int(6 * sx)), radius=int(26 * sx), fill=(14, 58, 64))
        draw.rounded_rectangle((bx0, by0, bx1, by1), radius=int(22 * sx), fill=(13, 17, 23))
        for di, dcol in enumerate(((255, 95, 86), (255, 189, 46), (39, 201, 63))):
            cx_d = bx0 + int((28 + di * 26) * sx)
            cy_d = by0 + bar_h // 2
            r_d = int(8 * sx)
            draw.ellipse((cx_d - r_d, cy_d - r_d, cx_d + r_d, cy_d + r_d), fill=dcol)
        draw.text((bx0 + int(115 * sx), by0 + int(11 * sy)), f"github.com/{rp['full_name']}"[:42], font=_load_en_font(int(24 * sx), bold=False), fill=(201, 209, 217))
        st_lbl = _format_stars(int(rp.get('stars') or 0))
        f_st = _load_en_font(int(26 * sx), bold=True)
        stb = draw.textbbox((0, 0), st_lbl, font=f_st)
        st_w = stb[2] - stb[0]
        draw.text((bx1 - st_w - int(22 * sx), by0 + int(11 * sy)), st_lbl, font=f_st, fill=(255, 210, 63))
        _draw_vector_star(draw, bx1 - st_w - int(40 * sx), by0 + bar_h // 2, int(10 * sx))

        vp_x0, vp_y0 = bx0 + int(6 * sx), by0 + bar_h + int(2 * sy)
        vp_w = (bx1 - int(6 * sx)) - vp_x0
        vp_h = (by1 - int(8 * sx)) - vp_y0
        shot = shot_imgs.get(ridx)
        if shot is not None and vp_w > 40 and vp_h > 40:
            sw, sh = shot.size
            prog = min(1.0, max(0.0, t_local / max(1.0, dur)))
            pad_scale = 0.97 + 0.025 * prog
            scale = min((vp_w * pad_scale) / max(1, sw), (vp_h * pad_scale) / max(1, sh))
            nw = max(1, int(round(sw * scale)))
            nh = max(1, int(round(sh * scale)))
            resized = shot.resize((nw, nh), Image.Resampling.LANCZOS)
            px = vp_x0 + (vp_w - nw) // 2
            py = vp_y0 + (vp_h - nh) // 2
            pil.paste(resized, (px, py))

        # Persistent High-Contrast GitHub Link Bar
        ux0, uy0, ux1, uy1 = int(42 * sx), int(982 * sy), int(w - 42 * sx), int(1142 * sy)
        draw.rounded_rectangle((ux0, uy0, ux1, uy1), radius=int(24 * sx), fill=(14, 58, 64), outline=(228, 99, 43), width=max(3, int(6 * sx)))
        _draw_ar_centered(draw, "رابط الريبو المجاني على GitHub (احفظ الشاشة الآن)", w * 0.50, uy0 + int(18 * sy), f_label, int(w - 130 * sx), (255, 214, 153))
        link_txt = f"github.com/{rp['full_name']}"
        fsize = int(44 * sx)
        f_link = _load_en_font(fsize, bold=True)
        while fsize > int(22 * sx):
            lb = draw.textbbox((0, 0), link_txt, font=f_link)
            if (lb[2] - lb[0]) <= (ux1 - ux0 - int(44 * sx)):
                break
            fsize -= 2
            f_link = _load_en_font(fsize, bold=True)
        lb = draw.textbbox((0, 0), link_txt, font=f_link)
        draw.text((int(w * 0.50 - (lb[2] - lb[0]) / 2), uy0 + int(78 * sy) - lb[1]), link_txt, font=f_link, fill=(255, 255, 255))

        # Bottom-Left 3-Repo Live Progress Checklist Card (fills lower stage & boosts retention!)
        px0, py0, px1, py1 = int(42 * sx), int(1410 * sy), int(620 * sx), int(1735 * sy)
        draw.rounded_rectangle((px0, py0, px1, py1), radius=int(26 * sx), fill=(255, 255, 255), outline=(14, 58, 64), width=max(3, int(4 * sx)))
        _draw_ar_centered(draw, "قائمة ريبوهات اليوم", (px0 + px1) * 0.5, py0 + int(16 * sy), _load_ar_font(int(30 * sx), bold=True), int(px1 - px0 - 30 * sx), (14, 58, 64))
        iy = py0 + int(72 * sy)
        for j, item_rp in enumerate(all_repos[:3]):
            is_cur = (j == ridx)
            is_done = (j < ridx)
            bg_c = (228, 99, 43) if is_cur else ((232, 245, 241) if is_done else (243, 239, 233))
            fg_c = (255, 255, 255) if is_cur else (14, 58, 64)
            draw.rounded_rectangle((px0 + int(18 * sx), iy, px1 - int(18 * sx), iy + int(70 * sy)), radius=int(16 * sx), fill=bg_c)
            short_nm = item_rp["full_name"].split("/")[-1][:22]
            lbl = f"{j+1}. {short_nm}"
            draw.text((px0 + int(34 * sx), iy + int(20 * sy)), lbl, font=f_en_sm, fill=fg_c)
            st_badge = "NOW" if is_cur else ("DONE" if is_done else "NEXT")
            sb = draw.textbbox((0, 0), st_badge, font=_load_en_font(int(20 * sx), bold=True))
            draw.text((px1 - (sb[2] - sb[0]) - int(32 * sx), iy + int(22 * sy)), st_badge, font=_load_en_font(int(20 * sx), bold=True), fill=(255, 240, 210) if is_cur else (94, 107, 128))
            iy += int(82 * sy)

    else:
        draw.rounded_rectangle((int(48 * sx), int(660 * sy), int(w - 48 * sx), int(845 * sy)), radius=int(28 * sx), fill=(228, 99, 43))
        _draw_ar_centered(draw, str(beat.get("on_screen") or "تابع صفحتي لكل ريبو مجاني جديد!"), w * 0.50, int(698 * sy), f_title, int(w - 140 * sx), (255, 255, 255))

        cx0, cy0, cx1, cy1 = int(48 * sx), int(880 * sy), int(w - 48 * sx), int(1285 * sy)
        draw.rounded_rectangle((cx0, cy0, cx1, cy1), radius=int(26 * sx), fill=(14, 58, 64), outline=(228, 99, 43), width=max(3, int(5 * sx)))
        _draw_ar_centered(draw, "روابط الـ 3 ريبوهات اليوم (اعمل سكرين شوت)", w * 0.50, cy0 + int(18 * sy), f_tag, int(w - 140 * sx), (255, 214, 153))
        ry = cy0 + int(90 * sy)
        for idx_r, rp in enumerate(all_repos[:3]):
            line_url = f"{idx_r+1}. github.com/{rp['full_name']}"
            fs = int(34 * sx)
            fl = _load_en_font(fs, bold=True)
            while fs > int(20 * sx) and draw.textbbox((0, 0), line_url, font=fl)[2] > (cx1 - cx0 - int(56 * sx)):
                fs -= 2
                fl = _load_en_font(fs, bold=True)
            draw.rounded_rectangle((cx0 + int(24 * sx), ry, cx1 - int(24 * sx), ry + int(76 * sy)), radius=int(16 * sx), fill=(20, 78, 86))
            draw.text((cx0 + int(42 * sx), ry + int(18 * sy)), line_url, font=fl, fill=(255, 255, 255))
            ry += int(94 * sy)

    # Full-Width Centered Dynamic Arabic Captions Pill (ZERO awkward left shift!)
    active_sub = ""
    for sb in subs:
        if float(sb.get("start", 0)) <= t_local <= float(sb.get("end", 0)) + 0.12:
            active_sub = str(sb.get("text") or "").strip()
            break
    if not active_sub and subs and t_local <= dur:
        active_sub = str(subs[-1].get("text") or "").strip()
    if active_sub:
        sub_y0 = int(1465 * sy) if btype == "hook" else (int(1340 * sy) if btype == "outro" else int(1182 * sy))
        sub_max_w = int(w - 110 * sx)
        s_lines = _wrap_arabic(active_sub, f_sub, sub_max_w)[:2]
        line_h = int(66 * sy)
        box_h = len(s_lines) * line_h + int(42 * sy)
        draw.rounded_rectangle(
            (int(42 * sx), sub_y0, int(w - 42 * sx), sub_y0 + box_h),
            radius=int(26 * sx),
            fill=(14, 58, 64),
            outline=(228, 99, 43),
            width=max(3, int(5 * sx)),
        )
        _draw_ar_centered(draw, " ".join(s_lines), w * 0.50, sub_y0 + int(20 * sy), f_sub, sub_max_w, (255, 255, 255), line_gap=int(8 * sy))

    return np.array(pil, dtype=np.uint8)


def render_github_short_video(
    episode_id: int,
    resolution: str = "1080p",
    log_cb: Optional[Callable[[str], None]] = None,
    allow_edge_fallback: bool = False,
) -> Dict[str, Any]:
    """Renders 9:16 Shorts Studio GitHub Repos Short with real Playwright screenshots + persistent URLs + locked Saudi TTS."""
    init_github_repos_schema()
    pool = get_pool()

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        logger.info("%s", f'[GitHubShortRender:#{episode_id}] {msg}')

    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id, episode_num, title_ar, script_json FROM shorts_studio_github_episodes WHERE id=%s", (episode_id,))
            row = cur.fetchone()
    if not row:
        raise ValueError(f"حلقة الريبوهات #{episode_id} غير موجودة.")

    ep_num, title_ar, script_json = _rf(row, "episode_num", 1), _rf(row, "title_ar", 2), _rf(row, "script_json", 3)
    if isinstance(script_json, str):
        script_json = json.loads(script_json)
    repos = script_json.get("repos") or []
    beats = script_json.get("beats") or []
    if not repos or not beats:
        raise ValueError("السكريبت غير مكتمل لهذه الحلقة.")

    w, h = (1080, 1920) if resolution == "1080p" else (720, 1280)
    fps = 24
    ep_dir = GH_OUT_DIR / f"ep_{ep_num:03d}"
    audio_dir = ep_dir / "audio"
    ep_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    # 1) Capture real GitHub screenshots for all 3 repos
    shot_imgs: Dict[int, Optional[Image.Image]] = {}
    for idx_r, rp in enumerate(repos[:3]):
        safe_slug = rp["full_name"].replace("/", "__")
        shot_p = GH_SHOTS_DIR / f"{safe_slug}.png"
        _log(f"📸 التقاط سكرين شوت حقيقي لصفحة GitHub ({idx_r+1}/3): {rp['full_name']}...")
        capture_repo_screenshot(rp["full_name"], shot_p)
        try:
            shot_imgs[idx_r] = Image.open(shot_p).convert("RGB")
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE shorts_studio SET screenshot_path=%s, updated_at=NOW() WHERE slug=%s",
                        (str(shot_p.relative_to(ROOT)), rp["full_name"].lower()),
                    )
                conn.commit()
        except Exception:
            shot_imgs[idx_r] = None

    # 2) Synthesize ALL beats in ONE batched Gemini Saudi TTS call (saves 80% daily quota!)
    _log(f"🎙️ توليد الصوت السعودي الموحّد في طلب واحد مجمّع لـ {len(beats)} لقطات (توفير 80% من حصة Gemini)...")
    spoken_list = [str(b.get("spoken") or "").strip() for b in beats]
    audio_items, used_engine = synthesize_batched_beats(
        spoken_list, "shorts_studio", audio_dir, allow_edge_fallback=allow_edge_fallback
    )
    eng_lbl = "Gemini Saudi TTS (طلب واحد مجمّع)" if "gemini" in used_engine else "Edge-TTS (صوت عربي موحّد لكل اللقطات)"
    _log(f"✅ تم تجهيز وتقسيم الصوت عبر: {eng_lbl}")
    beat_tracks: List[Dict[str, Any]] = []
    for b, (mp3_out, dur, timings) in zip(beats, audio_items):
        spoken = str(b.get("spoken") or "").strip()
        min_d = 9.0 if b.get("type") == "repo" else (5.5 if b.get("type") == "outro" else 3.5)
        pad_d = max(dur + 0.35, min_d)
        subs = _build_synced_ar_captions(spoken, dur)
        beat_tracks.append({"beat": b, "mp3": mp3_out, "audio_dur": dur, "dur": pad_d, "subs": subs})

    # 3) Concat Audio cleanly with matching padding per beat
    ffmpeg_bin = find_ffmpeg()
    padded_wavs: List[Path] = []
    for idx_t, tr in enumerate(beat_tracks, 1):
        pad_mp3 = audio_dir / f"beat_{idx_t:02d}_pad.mp3"
        subprocess.run(
            [
                ffmpeg_bin, "-y",
                "-i", str(tr["mp3"]),
                "-af", f"apad=whole_dur={tr['dur']:.3f}",
                "-c:a", "libmp3lame", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(pad_mp3),
            ],
            check=True,
            capture_output=True,
        )
        padded_wavs.append(pad_mp3)

    concat_txt = audio_dir / "concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in padded_wavs) + "\n", encoding="utf-8")
    raw_narration = ep_dir / "raw_narration.mp3"
    subprocess.run(
        [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c:a", "libmp3lame", "-b:a", "192k", str(raw_narration)],
        check=True,
        capture_output=True,
    )
    total_dur_tmp = sum(tr["dur"] for tr in beat_tracks)
    full_audio = ep_dir / "full_narration.mp3"
    # Mix ultra-soft Tech ambient synth pad (~8% volume) behind Saudi narration for polished pacing
    bgm_expr = (
        "0.16*sin(2*PI*130.81*t)*(0.7+0.3*sin(2*PI*0.25*t))"
        "+0.12*sin(2*PI*196.00*t)*(0.65+0.35*sin(2*PI*0.18*t))"
        "+0.08*sin(2*PI*261.63*t)*(0.6+0.4*sin(2*PI*0.12*t))"
    )
    fade_out_t = max(1.0, total_dur_tmp - 2.0)
    mix_res = subprocess.run(
        [
            ffmpeg_bin, "-y",
            "-i", str(raw_narration),
            "-f", "lavfi", "-i", f"aevalsrc={bgm_expr}:s=44100:d={total_dur_tmp + 0.5:.2f}",
            "-filter_complex",
            f"[1:a]aformat=channel_layouts=stereo,lowpass=f=480,volume=0.08,afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out_t:.2f}:d=1.8[bgm];"
            f"[0:a][bgm]amix=inputs=2:duration=first:dropout_transition=2[aout]",
            "-map", "[aout]",
            "-c:a", "libmp3lame", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            str(full_audio),
        ],
        capture_output=True,
    )
    if mix_res.returncode != 0 or not full_audio.exists():
        raw_narration.replace(full_audio)

    total_dur = sum(tr["dur"] for tr in beat_tracks)
    out_mp4 = ep_dir / f"shorts_studio_gh_ep_{ep_num:03d}_9x16_{resolution}.mp4"
    _log(f"🎬 رندر الفيديو العمودي 9:16 ({w}x{h} • {total_dur:.1f} ثانية) بسكرين شوت الريبوهات والروابط الثابتة...")

    cmd = [
        ffmpeg_bin, "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(fps), "-i", "pipe:0",
        "-i", str(full_audio),
        "-map", "0:v:0", "-map", "1:a:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-shortest", "-movflags", "+faststart",
        str(out_mp4),
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    assert proc.stdin is not None
    try:
        for tr in beat_tracks:
            n_frames = max(1, int(round(tr["dur"] * fps)))
            for fi in range(n_frames):
                t_local = fi / float(fps)
                frame = _render_github_beat_frame(w, h, tr["beat"], repos, shot_imgs, tr["subs"], t_local, tr["dur"], ep_num)
                proc.stdin.write(frame.tobytes())
        proc.stdin.close()
        stderr_out = (proc.stderr.read() or b"").decode("utf-8", errors="replace") if proc.stderr else ""
        ret = proc.wait()
        if ret != 0 or not out_mp4.exists():
            raise RuntimeError(f"FFmpeg render failed: {stderr_out[-260:]}")
    except Exception:
        proc.kill()
        raise

    final_dur = round(measure_media_duration(out_mp4), 1)
    rel_path = str(out_mp4.relative_to(ROOT))
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE shorts_studio_github_episodes SET status='ready', video_path=%s, duration_sec=%s, updated_at=NOW() WHERE id=%s",
                (rel_path, final_dur, episode_id),
            )
        conn.commit()

    _log(f"🎉 اكتمل شورت الريبوهات #{ep_num} بنجاح ({final_dur}ث) وجاهز للنشر!")
    return {"ok": True, "episode_id": episode_id, "episode_num": ep_num, "video_path": rel_path, "duration_sec": final_dur}


def get_github_studio_overview() -> Dict[str, Any]:
    init_github_repos_schema()
    pool = get_pool()
    today_str = date.today().isoformat()
    with pool.connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, full_name, url, source, status, stars, language, description, ai_summary_ar, ai_why_ar, category, discovered_date
                FROM shorts_studio
                ORDER BY
                    CASE status WHEN 'suggested' THEN 0 WHEN 'available' THEN 1 WHEN 'used' THEN 2 ELSE 3 END,
                    stars DESC, id ASC
                """
            )
            repos = [
                {
                    "id": _rf(r, "id", 0), "full_name": _rf(r, "full_name", 1), "url": _rf(r, "url", 2),
                    "source": _rf(r, "source", 3), "status": _rf(r, "status", 4),
                    "stars": _rf(r, "stars", 5), "language": _rf(r, "language", 6),
                    "description": _rf(r, "description", 7), "ai_summary_ar": _rf(r, "ai_summary_ar", 8),
                    "ai_why_ar": _rf(r, "ai_why_ar", 9), "category": _rf(r, "category", 10),
                    "discovered_date": _rf(r, "discovered_date", 11),
                }
                for r in cur.fetchall()
            ]
            cur.execute(
                """
                SELECT id, episode_num, title_ar, theme_ar, repo_full_names_json, status, script_json, social_posts_json, video_path, duration_sec
                FROM shorts_studio_github_episodes
                ORDER BY episode_num DESC
                LIMIT 30
                """
            )
            episodes = [
                {
                    "id": _rf(r, "id", 0), "episode_num": _rf(r, "episode_num", 1),
                    "title_ar": _rf(r, "title_ar", 2), "theme_ar": _rf(r, "theme_ar", 3),
                    "repos": _rf(r, "repo_full_names_json", 4) if isinstance(_rf(r, "repo_full_names_json", 4), list) else json.loads(_rf(r, "repo_full_names_json", 4) or "[]"),
                    "status": _rf(r, "status", 5),
                    "script": _rf(r, "script_json", 6) if isinstance(_rf(r, "script_json", 6), dict) else json.loads(_rf(r, "script_json", 6) or "{}"),
                    "social_posts": _rf(r, "social_posts_json", 7) if isinstance(_rf(r, "social_posts_json", 7), dict) else json.loads(_rf(r, "social_posts_json", 7) or "{}"),
                    "video_path": _rf(r, "video_path", 8), "duration_sec": _rf(r, "duration_sec", 9),
                }
                for r in cur.fetchall()
            ]
            cur.execute("SELECT run_date, scanned_count, suggested_count, summary_ar FROM shorts_studio_github_radar_runs ORDER BY run_date DESC LIMIT 1")
            lr = cur.fetchone()

    last_radar = {"run_date": _rf(lr, "run_date", 0), "scanned_count": _rf(lr, "scanned_count", 1), "suggested_count": _rf(lr, "suggested_count", 2), "summary_ar": _rf(lr, "summary_ar", 3)} if lr else None
    counts = {
        "available": sum(1 for r in repos if r["status"] == "available"),
        "suggested": sum(1 for r in repos if r["status"] == "suggested"),
        "used": sum(1 for r in repos if r["status"] == "used"),
        "total_episodes": len(episodes),
        "ready_episodes": sum(1 for e in episodes if e["status"] == "ready"),
        "radar_ran_today": bool(last_radar and last_radar["run_date"] == today_str),
    }
    return {"counts": counts, "last_radar": last_radar, "repos": repos, "episodes": episodes}
