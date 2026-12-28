"""FastAPI Router & Arabic-Managed Dashboard UI for Explainer (Phase 3: Brain + VIDEO.md + Script Critic)."""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)
from src.core.ui_kit import inject_studio_chrome

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse

from src.explainer.competitor_scout import (
    BLUEPRINT_PATH,
    get_explainer_sql_analytics,
    get_vendor_skills_inventory,
    promote_competitor_to_episode,
    scan_all_competitors,
)
from src.explainer.explainer_brain import EPISODES_OUT_DIR, ROOT as PROJECT_ROOT, run_explainer_brain, set_episode_format_mode
from src.explainer.render_engine import render_explainer_episode
from src.db.postgres_store import check_db_alive

router = APIRouter()

EXPLAINER_WORKER: Dict[str, Any] = {
    "busy": False,
    "task": "جاهز (Idle)",
    "active_episode": "",
    "logs": [],
    "last_summary": "",
    "last_error": "",
}


def _wlog(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    EXPLAINER_WORKER["logs"] = (EXPLAINER_WORKER["logs"] + [f"[{ts}] {msg}"])[-35:]


@router.get("/api/explainer/overview")
def api_explainer_overview() -> Dict[str, Any]:
    db_ok = check_db_alive(timeout_sec=2)
    bp = json.loads(BLUEPRINT_PATH.read_text(encoding="utf-8")) if BLUEPRINT_PATH.exists() else {}
    inv = get_vendor_skills_inventory()
    if not db_ok:
        return {"db_ready": False, "worker": EXPLAINER_WORKER, "blueprint": bp, "inventory": inv}
    return {
        "db_ready": True,
        "worker": EXPLAINER_WORKER,
        "blueprint": bp,
        "inventory": inv,
        "analytics": get_explainer_sql_analytics(),
        "daily_plan": EXPLAINER_DAILY_PLAN,
    }


@router.post("/api/explainer/scout")
def api_explainer_scout() -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون. اضغط «بدء التهيئة» من الشاشة الرئيسية أولاً.")
    if EXPLAINER_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً في: {EXPLAINER_WORKER['task']}")

    def _run():
        EXPLAINER_WORKER["busy"] = True
        EXPLAINER_WORKER["active_episode"] = ""
        EXPLAINER_WORKER["task"] = "جاري مسح القنوات المنافسة الـ 3 عبر yt-dlp..."
        EXPLAINER_WORKER["last_error"] = ""
        EXPLAINER_WORKER["logs"] = []
        _wlog("📡 بدء مسح القنوات المنافسة الـ 3 (KurzgesagtDE / 100SekundenPhysik / CinematicExplainer)...")
        try:
            res = scan_all_competitors(max_per_channel=35)
            EXPLAINER_WORKER["last_summary"] = json.dumps(res, ensure_ascii=False)
            _wlog("✅ اكتمل تحديث رادار المنافسين في PostgreSQL.")
            if res.get("errors"):
                EXPLAINER_WORKER["last_error"] = " | ".join(res["errors"])
        except Exception as exc:
            EXPLAINER_WORKER["last_error"] = str(exc)[:260]
            _wlog(f"❌ خطأ في الرادار: {EXPLAINER_WORKER['last_error']}")
        finally:
            EXPLAINER_WORKER["busy"] = False
            EXPLAINER_WORKER["task"] = "جاهز (Idle)"

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "message": "بدأ مسح القنوات المنافسة الـ 3 في الخلفية — ستتحدث القائمة تلقائياً."}



EXPLAINER_DAILY_PLAN: Dict[str, Any] = {
    "generated_at": "",
    "picks": [],
    "source": "",
}


def _pick_daily_two_episodes_ai(exclude_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """AI Daily Director: scans all 3 competitor pools (100Sek, Cinematic, Kurzgesagt bank)
    and picks the 2 highest-potential complementary episodes for today:
      1) Drawn Simply (10-13m whiteboard/hand-drawn)
      2) Strange but True (8-10m cinematic deep-dive)
    """
    from src.explainer.explainer_brain import call_explainer_llm

    an = get_explainer_sql_analytics()
    excl = set(exclude_ids or [])
    discovered = [
        v for v in (an.get("ranked_outliers") or [])
        if v.get("status") == "discovered" and v.get("video_id") not in excl
    ]
    if len(discovered) < 2:
        discovered = [v for v in (an.get("ranked_outliers") or []) if v.get("status") == "discovered"]
    if not discovered:
        raise RuntimeError("لا توجد أفكار جديدة متاحة في رادار المنافسين. اضغط «مسح وتحديث القنوات المنافسة» أولاً.")

    # Build top candidate shortlist across all 3 competitor channels
    ds_pool = [v for v in discovered if v.get("playlist_key") == "drawn_simply"][:10]
    st_pool = [v for v in discovered if v.get("playlist_key") == "strange_but_true"][:10]
    kz_pool = [v for v in discovered if v.get("playlist_key") not in ("drawn_simply", "strange_but_true")][:10]
    shortlist = ds_pool + st_pool + kz_pool
    by_id = {v["video_id"]: v for v in shortlist}

    pool_lines = "\n".join(
        f"- id={v['video_id']} | src={v['competitor_name']} | orig_pl={v['playlist_key']} | score={v['outlier_score']}x | views={v['view_count']} | title={v['title_orig']}"
        for v in shortlist
    )

    prompt = (
        "You are the Chief Content Strategist for the English science YouTube channel 'Explainer'.\n"
        "We monitor 3 German competitor channels (100SekundenPhysik, CinematicExplainer, KurzgesagtDE) as an idea radar, "
        "but Explainer produces ONLY 2 video formats per day:\n"
        "  1) target_playlist='drawn_simply' (format_mode='standard', 10-13 min hand-drawn whiteboard explainer on warm cream paper — best for paradoxes, physics puzzles, counterintuitive math/science concepts; can come from 100SekundenPhysik OR adapted from KurzgesagtDE).\n"
        "  2) target_playlist='strange_but_true' (format_mode='single_deep', 8-10 min cinematic dark-navy mystery/cosmos/nature deep-dive — best for mind-blowing space, Earth, biology, or 'what if' spectacles; can come from CinematicExplainer OR adapted from KurzgesagtDE).\n\n"
        "Here are today's top unused viral competitor videos:\n"
        f"{pool_lines}\n\n"
        "TASK: Pick the BEST 2 distinct video IDs from the list above (one for drawn_simply, one for strange_but_true) so today's 2 uploads have maximum CTR, zero topic overlap, and strong visual contrast.\n"
        "Return strict JSON only:\n"
        '{"picks":['
        '{"video_id":"EXACT_ID_FROM_LIST","target_playlist":"drawn_simply","format_mode":"standard","suggested_en_title":"Punchy English YouTube title","hook_en":"1-sentence curiosity hook in English","reason_ar":"سبب اختيار هذه الفكرة لليوم بالعربي في جملة واحدة واضحة"},'
        '{"video_id":"EXACT_ID_FROM_LIST","target_playlist":"strange_but_true","format_mode":"single_deep","suggested_en_title":"Punchy English YouTube title","hook_en":"1-sentence curiosity hook in English","reason_ar":"سبب اختيار هذه الفكرة لليوم بالعربي في جملة واحدة واضحة"}'
        ']}'
    )

    picks: List[Dict[str, Any]] = []
    source_tag = "AI Director (Gemini)"
    try:
        res, _ = call_explainer_llm(prompt, agent_name="ExplainerDailyDirector", expect_json=True, temperature=0.45, max_tokens=1100)
        raw_picks = res.get("picks") if isinstance(res, dict) else []
        seen_ids = set()
        seen_pls = set()
        for item in (raw_picks or []):
            vid = str(item.get("video_id") or "").strip()
            tpl = str(item.get("target_playlist") or "").strip()
            if vid not in by_id or vid in seen_ids or tpl not in ("drawn_simply", "strange_but_true") or tpl in seen_pls:
                continue
            v = by_id[vid]
            fmode = "standard" if tpl == "drawn_simply" else (str(item.get("format_mode") or "single_deep") if item.get("format_mode") in ("single_deep", "compilation") else "single_deep")
            picks.append({
                "video_id": vid,
                "target_playlist": tpl,
                "format_mode": fmode,
                "competitor_name": v["competitor_name"],
                "title_orig": v["title_orig"],
                "video_url": v.get("video_url") or "",
                "view_count": v.get("view_count") or 0,
                "outlier_score": v.get("outlier_score") or 0,
                "suggested_en_title": str(item.get("suggested_en_title") or v["title_orig"]).strip(),
                "hook_en": str(item.get("hook_en") or "").strip(),
                "reason_ar": str(item.get("reason_ar") or "أعلى مضاعف انتشار وتوافق مع هوية البلايليست.").strip(),
            })
            seen_ids.add(vid)
            seen_pls.add(tpl)
    except Exception:
        source_tag = "Smart Outlier Fallback"

    # Deterministic guarantee: always return 1 drawn_simply + 1 strange_but_true
    chosen_ids = {p["video_id"] for p in picks}
    chosen_pls = {p["target_playlist"] for p in picks}
    for tpl, fmode, pref_pool in (
        ("drawn_simply", "standard", ds_pool + kz_pool + discovered),
        ("strange_but_true", "single_deep", st_pool + kz_pool + discovered),
    ):
        if tpl in chosen_pls:
            continue
        cand = next((v for v in pref_pool if v["video_id"] not in chosen_ids), None)
        if cand:
            picks.append({
                "video_id": cand["video_id"],
                "target_playlist": tpl,
                "format_mode": fmode,
                "competitor_name": cand["competitor_name"],
                "title_orig": cand["title_orig"],
                "video_url": cand.get("video_url") or "",
                "view_count": cand.get("view_count") or 0,
                "outlier_score": cand.get("outlier_score") or 0,
                "suggested_en_title": cand["title_orig"],
                "hook_en": "High-performing outlier selected from competitor radar.",
                "reason_ar": f"أعلى فكرة فيرال متاحة ({cand['outlier_score']}x) ومناسبة مباشرة لهذا النوع.",
            })
            chosen_ids.add(cand["video_id"])
            chosen_pls.add(tpl)

    picks.sort(key=lambda x: 0 if x["target_playlist"] == "drawn_simply" else 1)
    EXPLAINER_DAILY_PLAN["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M")
    EXPLAINER_DAILY_PLAN["picks"] = picks
    EXPLAINER_DAILY_PLAN["source"] = source_tag
    return {"ok": True, **EXPLAINER_DAILY_PLAN}


@router.post("/api/explainer/daily-plan/suggest")
async def api_explainer_suggest_daily(request: Request) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون. اضغط «بدء التهيئة» من الشاشة الرئيسية أولاً.")
    try:
        body = await request.json()
    except Exception:
        body = {}
    exclude_ids = body.get("exclude_ids") if isinstance(body, dict) else []
    try:
        return _pick_daily_two_episodes_ai(exclude_ids=exclude_ids)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/explainer/daily-plan/produce")
async def api_explainer_produce_daily(request: Request) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    if EXPLAINER_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً في: {EXPLAINER_WORKER['task']}")

    try:
        body = await request.json()
    except Exception:
        body = {}
    mode = str((body or {}).get("mode") or "scripts_only").strip()  # scripts_only | full_day
    picks = (body or {}).get("picks") or EXPLAINER_DAILY_PLAN.get("picks") or []
    if not picks:
        plan = _pick_daily_two_episodes_ai()
        picks = plan["picks"]

    promoted_eps: List[Dict[str, Any]] = []
    for p in picks[:2]:
        ep = promote_competitor_to_episode(p["video_id"], target_playlist=p["target_playlist"])
        if p.get("format_mode"):
            set_episode_format_mode(ep["episode_code"], p["format_mode"])
        promoted_eps.append({"episode_code": ep["episode_code"], "format_mode": p.get("format_mode") or "", "playlist_key": ep["playlist_key"]})

    def _run_day():
        EXPLAINER_WORKER["busy"] = True
        EXPLAINER_WORKER["last_error"] = ""
        EXPLAINER_WORKER["logs"] = []
        codes_str = " + ".join(x["episode_code"] for x in promoted_eps)
        try:
            for idx, item in enumerate(promoted_eps, 1):
                code = item["episode_code"]
                fmode = item["format_mode"] or None
                EXPLAINER_WORKER["active_episode"] = code
                EXPLAINER_WORKER["task"] = f"اليوم ({idx}/{len(promoted_eps)}): كتابة ونقد سكريبت {code}"
                _wlog(f"🧠 [{idx}/{len(promoted_eps)}] بدء تفكيك وكتابة ونقد السكريبت الإنجليزي لـ {code}...")
                run_explainer_brain(code, log_cb=_wlog, format_mode=fmode)

                if mode == "full_day":
                    EXPLAINER_WORKER["task"] = f"اليوم ({idx}/{len(promoted_eps)}): رندر 1080p لـ {code}"
                    _wlog(f"🎬 [{idx}/{len(promoted_eps)}] بدء رندر الحلقة {code} بدقة 1080p مع الصوت الإنجليزي...")
                    render_explainer_episode(code, log_cb=_wlog)
                    _wlog(f"🖼️ [{idx}/{len(promoted_eps)}] توليد 2 ثمنيل احترافي (A/B) بنمط المنافسين لـ {code}...")
                    EXPLAINER_WORKER["task"] = f"اليوم ({idx}/{len(promoted_eps)}): 2 ثمنيل (A/B) لـ {code}"
                    from src.explainer.thumbnail_studio import generate_explainer_episode_thumbnails
                    generate_explainer_episode_thumbnails(code, force=False)
                    _wlog(f"📱 [{idx}/{len(promoted_eps)}] استخراج وتجميع أقوى 1 شورت فيرال لـ {code}...")
                    EXPLAINER_WORKER["task"] = f"اليوم ({idx}/{len(promoted_eps)}): الشورت الفيرال لـ {code}"
                    from src.explainer.viral_shorts_agent import generate_explainer_viral_shorts
                    generate_explainer_viral_shorts(code, log_cb=_wlog, force=False, max_shorts=1)
                    _wlog(f"✅ اكتمل {code} (فيديو 1080p + 2 ثمنيل A/B + 1 شورت فيرال)!")
            _wlog(f"🎉 اكتملت دورة اليوم لـ Explainer بنجاح ({codes_str})!")
        except Exception as exc:
            EXPLAINER_WORKER["last_error"] = str(exc)[:280]
            _wlog(f"❌ توقفت الدورة بسبب خطأ: {EXPLAINER_WORKER['last_error']}")
        finally:
            EXPLAINER_WORKER["busy"] = False
            EXPLAINER_WORKER["task"] = "جاهز (Idle)"
            EXPLAINER_WORKER["active_episode"] = ""

    threading.Thread(target=_run_day, daemon=True).start()
    EXPLAINER_DAILY_PLAN["picks"] = []
    lbl = "إنتاج اليوم كامل (سكريبت + رندر 1080p)" if mode == "full_day" else "كتابة ونقد سكريبت الحلقتين"
    return {
        "ok": True,
        "episodes": promoted_eps,
        "message": f"تم اعتماد الحلقتين ({', '.join(x['episode_code'] for x in promoted_eps)}) وبدأ {lbl} — تابع اللوج الحي بالأسفل.",
    }


@router.post("/api/explainer/episodes/from-competitor/{video_id}")
def api_explainer_promote(
    video_id: str,
    format_mode: Optional[str] = None,
    target_playlist: Optional[str] = None,
) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    try:
        ep = promote_competitor_to_episode(video_id, target_playlist=(target_playlist or "").strip())
        if format_mode and format_mode.strip():
            set_episode_format_mode(ep["episode_code"], format_mode.strip())
        pl_lbl = "غريب لكن حقيقي (سينمائي)" if ep["playlist_key"] == "strange_but_true" else "مرسومة ببساطة (مرسوم)"
        return {
            "ok": True,
            "episode": ep,
            "format_mode": format_mode,
            "message": f"تم إنشاء {ep['episode_code']} داخل بلاي ليست «{pl_lbl}» وحجز الفكرة لمنع التكرار.",
        }
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/explainer/episodes/{episode_code}/generate-script")
def api_explainer_generate_script(episode_code: str, format_mode: Optional[str] = None) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    if EXPLAINER_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً في: {EXPLAINER_WORKER['task']}")

    clean_fmt = (format_mode or "").strip() or None
    if clean_fmt:
        set_episode_format_mode(episode_code, clean_fmt)

    def _run():
        EXPLAINER_WORKER["busy"] = True
        EXPLAINER_WORKER["active_episode"] = episode_code
        fmt_tag = f" [{clean_fmt}]" if clean_fmt else ""
        EXPLAINER_WORKER["task"] = f"عقل Explainer V2: تفكيك وكتابة ونقد {episode_code}{fmt_tag}"
        EXPLAINER_WORKER["last_error"] = ""
        EXPLAINER_WORKER["logs"] = []
        try:
            run_explainer_brain(episode_code, log_cb=_wlog, format_mode=clean_fmt)
        except Exception as exc:
            EXPLAINER_WORKER["last_error"] = str(exc)[:280]
        finally:
            EXPLAINER_WORKER["busy"] = False
            EXPLAINER_WORKER["task"] = "جاهز (Idle)"
            EXPLAINER_WORKER["active_episode"] = ""

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "episode_code": episode_code, "format_mode": clean_fmt, "message": f"بدأ عقل Explainer V2 في تفكيك وكتابة السكريبت الطويل لـ {episode_code} — تابع اللوج الحي بالأسفل."}


@router.get("/api/explainer/episodes/{episode_code}/script")
def api_explainer_get_script(episode_code: str) -> Dict[str, Any]:
    ep_dir = (EPISODES_OUT_DIR / episode_code).resolve()
    if not ep_dir.is_relative_to(EPISODES_OUT_DIR.resolve()) or not ep_dir.exists():
        raise HTTPException(status_code=404, detail="لم يتم توليد سكريبت لهذه الحلقة بعد.")
    sp = ep_dir / "episode_script.json"
    cp = ep_dir / "critique_report.json"
    vp = ep_dir / "VIDEO.md"
    if not sp.exists():
        raise HTTPException(status_code=404, detail="ملف السكريبت غير موجود بعد.")
    return {
        "episode_code": episode_code,
        "script": json.loads(sp.read_text(encoding="utf-8")),
        "critique": json.loads(cp.read_text(encoding="utf-8")) if cp.exists() else {},
        "video_md": vp.read_text(encoding="utf-8") if vp.exists() else "",
    }




@router.post("/api/explainer/episodes/{episode_code}/render")
def api_explainer_render(episode_code: str) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    if EXPLAINER_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً في: {EXPLAINER_WORKER['task']}")

    def _run():
        EXPLAINER_WORKER["busy"] = True
        EXPLAINER_WORKER["active_episode"] = episode_code
        EXPLAINER_WORKER["task"] = f"رندر 1080p + صوت إنجليزي ({episode_code})"
        EXPLAINER_WORKER["last_error"] = ""
        EXPLAINER_WORKER["logs"] = []
        try:
            render_explainer_episode(episode_code, log_cb=_wlog)
            EXPLAINER_WORKER["task"] = f"توليد 2 ثمنيل (A/B) لـ {episode_code}"
            _wlog(f"🖼️ توليد 2 ثمنيل احترافي (A/B) بنمط المنافسين لـ {episode_code}...")
            from src.explainer.thumbnail_studio import generate_explainer_episode_thumbnails
            generate_explainer_episode_thumbnails(episode_code, force=False)
            EXPLAINER_WORKER["task"] = f"استخراج الشورت الفيرال (9:16) لـ {episode_code}"
            _wlog(f"📱 استخراج وتجميع أقوى 1 شورت فيرال لـ {episode_code}...")
            from src.explainer.viral_shorts_agent import generate_explainer_viral_shorts
            generate_explainer_viral_shorts(episode_code, log_cb=_wlog, force=False, max_shorts=1)
            _wlog(f"🎉 اكتمل {episode_code}: فيديو 1080p + 2 ثمنيل A/B + 1 شورت فيرال!")
        except Exception as exc:
            EXPLAINER_WORKER["last_error"] = str(exc)[:280]
        finally:
            EXPLAINER_WORKER["busy"] = False
            EXPLAINER_WORKER["task"] = "جاهز (Idle)"
            EXPLAINER_WORKER["active_episode"] = ""

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "episode_code": episode_code, "message": f"بدأ رندر الحلقة {episode_code} بدقة 1080p مع الصوت الإنجليزي — تابع اللوج الحي."}


@router.get("/api/explainer/media")
def api_explainer_media(path: str, request: Request, download: int = 0):
    from src.core.security import safe_resolve_under
    target = safe_resolve_under(PROJECT_ROOT / "output/explainer", path)
    if download:
        return FileResponse(str(target), filename=target.name, media_type="application/octet-stream")

    file_size = target.stat().st_size
    media_type = "video/mp4" if target.suffix.lower() == ".mp4" else "image/png"
    range_hdr = request.headers.get("range")
    if not range_hdr:
        return FileResponse(str(target), media_type=media_type)

    try:
        start_s, _, end_s = range_hdr.replace("bytes=", "").strip().partition("-")
        start = max(0, int(start_s)) if start_s.strip() else 0
        end = int(end_s) if end_s.strip() else min(start + 1024 * 1024 * 2, file_size - 1)
    except ValueError:
        raise HTTPException(status_code=416, detail="Invalid Range header.")
    if start >= file_size:
        raise HTTPException(status_code=416, detail="Range start out of bounds.")
    end = max(start, min(end, file_size - 1))
    length = end - start + 1

    def _iter():
        with target.open("rb") as f:
            f.seek(start)
            rem = length
            while rem > 0:
                chunk = f.read(min(65536, rem))
                if not chunk:
                    break
                rem -= len(chunk)
                yield chunk

    headers = {
        "Content-Range": f"bytes {start}-{end}/{file_size}",
        "Accept-Ranges": "bytes",
        "Content-Length": str(length),
    }
    return StreamingResponse(_iter(), status_code=206, headers=headers, media_type=media_type)


EXPLAINER_HTML = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>Explainer — استوديو الإنتاج الذكي (إدارة عربية • محتوى إنجليزي)</title>
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@600;700;800;900&family=Space+Grotesk:wght@700&display=swap" rel="stylesheet">
<style>
  :root {
    --bg: #120B29; --card: #1E1442; --card2: #281B57; --orange: #FF7A3D;
    --cream: #FFF6E5; --navy: #071B2C; --teal: #2EE6C5; --text: #F8FAFC; --muted: #A5B4FC;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: 'Cairo', sans-serif; background: var(--bg); color: var(--text); }
  .en { direction: ltr; unicode-bidi: isolate; font-family: 'Space Grotesk', 'Cairo', sans-serif; text-align: left; }
  .topbar {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 14px;
    padding: 16px 28px; background: linear-gradient(135deg, #1E1442 0%, #071B2C 100%);
    border-bottom: 2px solid var(--orange); position: sticky; top: 0; z-index: 40;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .dot { width: 36px; height: 36px; border-radius: 10px; background: linear-gradient(135deg, var(--orange), var(--teal)); display: flex; align-items: center; justify-content: center; font-weight: 900; color: #120B29; font-family: 'Space Grotesk', sans-serif; font-size: 20px; }
  .brand h1 { margin: 0; font-size: 21px; }
  .brand small { color: var(--teal); display: block; font-size: 13px; }
  .switcher { display: flex; gap: 8px; background: rgba(7,27,44,0.85); padding: 5px; border-radius: 14px; border: 1.5px solid rgba(46,230,197,0.35); }
  .sw-btn { padding: 8px 14px; border-radius: 10px; text-decoration: none; font-weight: 800; font-size: 13px; color: #CBD5E1; }
  .sw-btn.active { background: var(--orange); color: #120B29; }
  .pill { padding: 8px 16px; border-radius: 999px; background: rgba(7,27,44,0.85); border: 1.5px solid var(--teal); font-weight: 800; font-size: 13px; color: var(--teal); }
  .pill.busy { border-color: var(--orange); color: var(--orange); }
  .tabs { display: flex; gap: 10px; padding: 14px 28px 0; flex-wrap: wrap; border-bottom: 1px solid rgba(165,180,252,0.2); }
  .tab { padding: 10px 20px; border-radius: 12px 12px 0 0; cursor: pointer; font-weight: 800; background: transparent; border: 1.5px solid transparent; color: var(--muted); font-family: inherit; font-size: 15px; }
  .tab.active { background: var(--card); border-color: rgba(255,122,61,0.5); border-bottom-color: var(--card); color: #FFF; }
  .container { padding: 24px 28px 60px; max-width: 1440px; margin: 0 auto; }
  .pane { display: none; }
  .pane.active { display: block; }
  .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin-bottom: 22px; }
  .kpi { background: var(--card); border: 1.5px solid rgba(165,180,252,0.25); border-radius: 16px; padding: 16px 18px; }
  .kpi .lbl { color: var(--muted); font-size: 13px; font-weight: 700; }
  .kpi .val { font-size: 28px; font-weight: 900; color: #FFF; margin-top: 4px; font-family: 'Space Grotesk', 'Cairo', sans-serif; }
  .kpi .sub { color: var(--teal); font-size: 12px; font-weight: 700; }
  .panel { background: var(--card); border: 1.5px solid rgba(165,180,252,0.25); border-radius: 18px; padding: 20px 22px; margin-bottom: 20px; }
  .panel h2 { margin: 0 0 14px; font-size: 19px; color: #FFF; border-right: 5px solid var(--orange); padding-right: 12px; }
  .btn { padding: 8px 14px; border-radius: 10px; border: none; cursor: pointer; font-family: inherit; font-weight: 900; font-size: 12px; background: linear-gradient(90deg, var(--orange), #F97316); color: #120B29; white-space: nowrap; }
  .btn.teal { background: linear-gradient(90deg, var(--teal), #14B8A6); color: #04201C; }
  .btn.sec { background: #281B57; color: #E2E8F0; border: 1px solid rgba(165,180,252,0.4); }
  .btn.fbtn { background: #281B57; color: #E2E8F0; border: 1px solid rgba(165,180,252,0.35); }
  .btn.fbtn.active { background: var(--orange); color: #120B29; border-color: var(--orange); }
  .btn:disabled { opacity: 0.45; cursor: not-allowed; }
  .playlist-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(320px, 1fr)); gap: 16px; }
  .pcard { border-radius: 18px; padding: 20px; border: 2px solid transparent; display: flex; flex-direction: column; gap: 10px; }
  .pcard.what_if { background: #1E1442; border-color: #FF7A3D; color: #FFF; }
  .pcard.drawn_simply { background: #FFF6E5; border-color: #FF7A3D; color: #1E1442; }
  .pcard.strange_but_true { background: #071B2C; border-color: #2EE6C5; color: #ECFDF5; }
  .badge { display: inline-block; padding: 3px 10px; border-radius: 999px; font-size: 12px; font-weight: 800; background: rgba(255,122,61,0.2); color: var(--orange); }
  .badge.ok { background: rgba(46,230,197,0.2); color: var(--teal); }
  .badge.err { background: rgba(239,68,68,0.25); color: #FCA5A5; }
  .pcard.drawn_simply .badge { background: rgba(255,122,61,0.18); color: #C2410C; }
  table { width: 100%; border-collapse: collapse; font-size: 14px; }
  th, td { padding: 11px 12px; border-bottom: 1px solid rgba(165,180,252,0.16); text-align: right; vertical-align: middle; }
  th { color: var(--teal); background: rgba(7,27,44,0.55); }
  a.link { color: var(--teal); text-decoration: none; font-weight: 700; }
  .inv-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; }
  .icard { background: var(--card2); border: 1px solid rgba(165,180,252,0.22); border-radius: 14px; padding: 14px; }
  pre.log { background: #0B061B; color: #A7F3D0; padding: 12px 14px; border-radius: 12px; font-size: 12px; max-height: 170px; overflow: auto; white-space: pre-wrap; margin: 10px 0 0; border: 1px solid rgba(46,230,197,0.25); }
  .modal-bg { position: fixed; inset: 0; background: rgba(5,3,15,0.82); display: none; align-items: center; justify-content: center; z-index: 90; padding: 20px; }
  .modal-bg.open { display: flex; }
  .modal { background: #1A1038; border: 2px solid var(--teal); border-radius: 20px; max-width: 980px; width: 100%; max-height: 88vh; overflow: auto; padding: 24px 26px; }
  .scene-box { background: #24184E; border: 1px solid rgba(165,180,252,0.28); border-radius: 14px; padding: 14px 16px; margin-bottom: 12px; }
</style>
</head>
<body>
  <div class="topbar">
    <div class="brand">
      <div class="dot">C</div>
      <div>
        <h1>استوديو قناة <span class="en">Explainer</span> الذكي</h1>
        <small>لوحة إدارة عربية • عقل التفكيك والكتابة والنقد (محتوى إنجليزي بالكامل)</small>
      </div>
    </div>
    <div class="switcher">
      <a class="sw-btn" href="/shorts" style="margin-left:8px;color:#FF9F43;text-decoration:none;font-weight:800;">⚡ استوديو الشورتس</a> <a href="/">⚽ استوديو الأخبار (عربي)</a>
      <a class="sw-btn active" href="/explainer">✨ Explainer (إنجليزي)</a>
    </div>
    <div id="workerPill" class="pill">⏳ جاري الاتصال...</div>
  </div>

  <div id="standbyBanner" style="display:none;max-width:720px;margin:60px auto;text-align:center;background:#1E1442;border:2px solid #FF7A3D;border-radius:20px;padding:32px;">
    <h2>😴 قاعدة البيانات في وضع السكون الآمن</h2>
    <p style="color:#A5B4FC;">اضغط «بدء التهيئة» مرة واحدة من شاشة البداية، وبعدها ارجع مباشرة لاستوديو Explainer.</p>
    <a class="btn" style="text-decoration:none;display:inline-block;margin-top:8px;" href="/">⚡ الذهاب لشاشة التهيئة</a>
  </div>

  <div id="mainApp" style="display:none;">
    <div class="tabs">
      <button class="tab active" onclick="openTab('playlists', this)">🎨 البلاليست وطابور الإنتاج</button>
      <button class="tab" onclick="openTab('radar', this)">📡 رادار المنافسين (الأفكار الفيرال)</button>
      <button class="tab" onclick="openTab('outputs', this)">🎬 الفيديوهات الجاهزة (1080p)</button>
      <button class="tab" onclick="openTab('skills', this)">🧰 أدوات ومهارات الـ Agents (11 ريبو)</button>
    </div>

    <div class="container">
      <div class="kpi-grid" id="kpiGrid"></div>

      <div id="liveLogPanel" class="panel" style="display:none;">
        <h2>⚡ اللوج الحي لعقل <span class="en">Explainer</span></h2>
        <div id="workerErrBox" style="color:#FCA5A5;font-weight:800;font-size:13px;"></div>
        <pre id="liveLogPre" class="log"></pre>
      </div>

      <div id="tab-playlists" class="pane active">
              <div class="panel" style="border:1px solid rgba(255,122,0,0.45);background:linear-gradient(135deg,rgba(255,122,0,0.09),rgba(46,230,197,0.06));">
        <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;">
          <div>
            <h2 style="margin:0 0 4px 0;">🧠 مدير اليوم الذكي — اقتراح وإنتاج حلقتين اليوم (AI Director)</h2>
            <div style="color:var(--muted);font-size:13px;">يحلّل الـ 3 منافسين (100Sek + Cinematic + بنك Kurzgesagt) ويقترحلك أفضل حلقتين متكاملتين لليوم: <strong>1 مرسومة ببساطة (Drawn Simply)</strong> + <strong>1 غريب لكن حقيقي (Strange but True)</strong>.</div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;">
            <button id="btnSuggestDay" class="btn" onclick="suggestDailyPair(false)">🧠 اقترح لي حلقتين اليوم</button>
            <button id="btnSwapDay" class="btn sec" style="display:none;" onclick="suggestDailyPair(true)">🔄 بدّل الاقتراحين</button>
          </div>
        </div>
        <div id="dailyPlanArea" style="margin-top:14px;"></div>
      </div>

<div class="panel">
          <h2>طابور إنتاج الحلقات الإنجليزية (اضغط 🧠 لتشغيل التفكيك والكتابة والنقد الذاتي)</h2>
          <div id="episodesTable"></div>
        </div>
        <div class="panel">
          <h2>الهوية البصرية الموحّدة للبلاليست الـ 3 (شخصية <span class="en">Explainer</span> + خط موحّد)</h2>
          <div class="playlist-grid" id="playlistGrid"></div>
        </div>
      </div>

      <div id="tab-radar" class="pane">
        <div class="panel">
          <h2>رادار الأفكار الفيرال من المنافسين (<span class="en">KurzgesagtDE • 100SekundenPhysik • CinematicExplainer</span>)</h2>
          <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin-bottom:14px;">
            <button id="btnScout" class="btn teal" onclick="runScout()">🔍 مسح وتحديث القنوات المنافسة الـ 3</button>
            <div style="display:flex;gap:6px;flex-wrap:wrap;margin-right:auto;">
              <button class="btn fbtn active" onclick="setFilter('all', this)">الكل</button>
              <button class="btn fbtn" onclick="setFilter('what_if', this)">بنك أفكار Kurzgesagt</button>
              <button class="btn fbtn" onclick="setFilter('drawn_simply', this)">Drawn Simply (100Sek)</button>
              <button class="btn fbtn" onclick="setFilter('strange_but_true', this)">Strange but True (Cinematic)</button>
            </div>
          </div>
          <div id="scoutMsg" style="color:var(--orange);font-weight:800;font-size:13px;margin-bottom:10px;"></div>
          <p style="color:var(--muted);margin-top:0;font-size:13px;">اضغط <strong>«✨ اقتباس وتطوير»</strong> لحجز الفكرة في طابور الإنتاج، ثم اضغط <strong>«🧠 تفكيك وكتابة السكريبت»</strong> لبناء <code class="en">VIDEO.md</code> والسكريبت الإنجليزي الأصلي.</p>
          <div id="radarTable"></div>
        </div>
      </div>

      <div id="tab-outputs" class="pane">
        <div class="panel">
          <h2>🎬 حلقات <span class="en">Explainer</span> المكتملة (معاينة 1080p وتحميل مباشر)</h2>
          <div id="outputsGrid" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:18px;"></div>
        </div>
      </div>

      <div id="tab-skills" class="pane">
        <div class="panel">
          <h2>الريبوز والمهارات المثبّتة لمحركات <span class="en">Explainer</span> (<code class="en">vendor/explainer/</code>)</h2>
          <div class="inv-grid" id="invGrid"></div>
        </div>
      </div>
    </div>
  </div>

  <!-- SCRIPT & VIDEO.MD MODAL -->
  <div id="scriptModal" class="modal-bg" onclick="if(event.target===this) closeModal()">
    <div class="modal">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:14px;">
        <h2 id="modalTitle" style="margin:0;color:var(--teal);border:none;padding:0;">معاينة السكريبت</h2>
        <button class="btn sec" onclick="closeModal()">✖ إغلاق</button>
      </div>
      <div style="display:flex;gap:8px;margin-bottom:14px;">
        <button class="btn fbtn active" id="mTabScript" onclick="switchModalTab('script')">🎬 السكريبت الإنجليزي والنقد</button>
        <button class="btn fbtn" id="mTabVideoMd" onclick="switchModalTab('videomd')">🧩 مخطط التفكيك (VIDEO.md)</button>
      </div>
      <div id="modalScriptBody"></div>
      <pre id="modalVideoMdBody" class="log en" style="display:none;max-height:60vh;font-size:13px;color:#E2E8F0;"></pre>
    </div>
  </div>

<script>
let DATA = null;
let ACTIVE_FILTER = 'all';
let LAST_OUTPUTS_SIG = '';

const PL_AR = {
  what_if: { name: 'ماذا لو…؟ (What If…?)', style: 'رسوم Flat Vector بأشكال هندسية وألوان زاهية على خلفية غامقة وحركة سلسة.', narrative: 'سؤال صادم ← عواقب متدرجة ← نهاية فيها أمل أو تأمل.' },
  drawn_simply: { name: 'مرسومة ببساطة (Drawn Simply)', style: 'رسم يدوي خطوة بخطوة قدام المشاهد على خلفية ورق كريمي فاتح.', narrative: 'أسلوب مباشر وخفيف: فكرة علمية واحدة ومثال قريب من الحياة.' },
  strange_but_true: { name: 'غريب لكن حقيقي (Strange but True)', style: 'مشاهد سينمائية (فضاء/طبيعة/3D) وإضاءة درامية غامضة.', narrative: 'غموض وتشويق مستمر مع فتح سؤال جديد كل دقيقة.' }
};

const ROLE_AR = {
  thumbnails_mcp: 'استوديو الثمنيلات الاحترافية (MCP + طبقات)',
  what_if_video: 'محرك فيديو Flat Vector (What If)',
  motion_transitions: '935 مكوّن حركة وانتقالات Remotion',
  drawn_simply_video: 'محرك الرسم اليدوي خطوة بخطوة (Drawn Simply)',
  brand_diagrams: '54 نوع مخطط ورسوم توضيحية بهوية القناة',
  strange_but_true_scenes: 'مخرج المشاهد السينمائية المتماسكة (Strange but True)',
  '3d_hero_shots': '95 مهارة لقطات 3D وإضاءة في Blender',
  english_voice: 'محرك الصوت الإنجليزي الموحّد والموسيقى',
  competitor_deconstructor: 'تفكيك فيديوهات المنافسين لقطة بلقطة (VIDEO.md)',
  anti_ai_slop_critic: 'مراجع الجودة لمنع مظهر «المعمول بالـ AI»',
  design_reviewer: 'بوابة نقد وتدقيق التصميم قبل التصدير'
};

const STATUS_AR = {
  planned: 'مخطط لها',
  deconstructing: 'جاري التفكيك (VIDEO.md)',
  scripting: 'كتابة السكريبت الإنجليزي',
  critiquing: 'مراجعة ونقد ذاتي',
  script_ready: 'السكريبت جاهز للرندر',
  rendering: 'جاري الرندر',
  ready: 'جاهز للرفع',
  failed: 'توقف بخطأ',
  discovered: 'فكرة جديدة',
  shortlisted: 'محجوزة للإنتاج',
  adapted: 'تم كتابة السكريبت',
  skipped: 'متجاهلة'
};

function esc(s) {
  return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function openTab(id, btn) {
  document.querySelectorAll('.pane').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.getElementById('tab-' + id).classList.add('active');
  btn.classList.add('active');
}

function setFilter(f, btn) {
  ACTIVE_FILTER = f;
  document.querySelectorAll('.fbtn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  renderRadarTable();
}

function switchModalTab(which) {
  document.getElementById('modalScriptBody').style.display = which === 'script' ? 'block' : 'none';
  document.getElementById('modalVideoMdBody').style.display = which === 'videomd' ? 'block' : 'none';
  document.getElementById('mTabScript').classList.toggle('active', which === 'script');
  document.getElementById('mTabVideoMd').classList.toggle('active', which === 'videomd');
}

function closeModal() {
  document.getElementById('scriptModal').classList.remove('open');
}

async function poll() {
  try {
    const r = await fetch('/api/explainer/overview');
    DATA = await r.json();
    render();
  } catch (e) { console.error(e); }
}

function renderRadarTable() {
  if (!DATA || !DATA.analytics) return;
  let ro = DATA.analytics.ranked_outliers || [];
  if (ACTIVE_FILTER !== 'all') {
    ro = ro.filter(v => v.playlist_key === ACTIVE_FILTER);
  }
  document.getElementById('radarTable').innerHTML = ro.length
    ? `<table><thead><tr><th>البلاليست</th><th>الترتيب</th><th>القناة المنافسة</th><th>عنوان الفيديو الأصلي</th><th>المشاهدات</th><th>مضاعف الانتشار</th><th>الحالة</th><th>إجراء</th></tr></thead><tbody>` +
      ro.map(v => `<tr>
        <td><strong>${esc((PL_AR[v.playlist_key] && PL_AR[v.playlist_key].name) || v.playlist_key)}</strong></td>
        <td>#${v.outlier_rank}</td>
        <td class="en">${esc(v.competitor_name)}</td>
        <td class="en"><a class="link" target="_blank" href="${esc(v.video_url)}">${esc(v.title_orig)}</a></td>
        <td class="en">${Number(v.view_count).toLocaleString()}</td>
        <td class="en"><strong style="color:var(--orange);">${v.outlier_score}x</strong></td>
        <td><span class="badge ${v.status !== 'discovered' ? 'ok' : ''}">${esc(STATUS_AR[v.status] || v.status)}</span></td>
        <td>${v.status === 'discovered' ? (v.playlist_key === 'strange_but_true' ? `<div style="display:flex;gap:5px;flex-wrap:wrap;"><button class="btn" onclick="promote('${esc(v.video_id)}','single_deep','strange_but_true')">🎬 عميق 8–10 د</button><button class="btn sec" onclick="promote('${esc(v.video_id)}','compilation','strange_but_true')">📚 مجمّع 12–16 د</button></div>` : (v.playlist_key === 'drawn_simply' ? `<button class="btn" onclick="promote('${esc(v.video_id)}','standard','drawn_simply')">✏️ مرسوم 10–13 د</button>` : `<div style="display:flex;gap:5px;flex-wrap:wrap;"><button class="btn" onclick="promote('${esc(v.video_id)}','single_deep','strange_but_true')">🎬 دمج سينمائي</button><button class="btn teal" onclick="promote('${esc(v.video_id)}','standard','drawn_simply')">✏️ دمج مرسوم</button></div>`)) : 'محجوزة'}</td>
      </tr>`).join('') + `</tbody></table>`
    : '<p style="color:var(--muted);">لا توجد فيديوهات في هذا القسم بعد.</p>';
}

function render() {
  if (!DATA) return;
  const pill = document.getElementById('workerPill');
  const w = DATA.worker || {};
  if (!DATA.db_ready) {
    document.getElementById('standbyBanner').style.display = 'block';
    document.getElementById('mainApp').style.display = 'none';
    pill.textContent = '😴 وضع السكون';
    return;
  }
  document.getElementById('standbyBanner').style.display = 'none';
  document.getElementById('mainApp').style.display = 'block';
  pill.textContent = w.busy ? ('⚡ ' + w.task) : '🟢 استوديو Explainer جاهز';
  pill.className = 'pill' + (w.busy ? ' busy' : '');
  document.getElementById('btnScout').disabled = !!w.busy;
  if (!DAILY_PICKS.length && DATA.daily_plan && DATA.daily_plan.picks && DATA.daily_plan.picks.length) renderDailyPlan(DATA.daily_plan.picks, DATA.daily_plan.source || ''); else if (!DAILY_PICKS.length && document.getElementById('dailyPlanArea') && !document.getElementById('dailyPlanArea').innerHTML.trim()) renderDailyPlan([], '');
  document.getElementById('scoutMsg').textContent = w.last_error ? ('⚠️ تنبيه: ' + w.last_error) : '';

  const logPanel = document.getElementById('liveLogPanel');
  if (w.busy || (w.logs && w.logs.length) || w.last_error) {
    logPanel.style.display = 'block';
    document.getElementById('workerErrBox').textContent = w.last_error ? ('⚠️ ' + w.last_error) : '';
    document.getElementById('liveLogPre').textContent = (w.logs || []).join('\n');
  } else {
    logPanel.style.display = 'none';
  }

  const an = DATA.analytics || {};
  const k = an.kpi || {};
  const inv = DATA.inventory || [];
  const installedCnt = inv.filter(x => x.installed).length;
  const totalSkills = inv.reduce((s, x) => s + (x.skill_count || 0), 0);
  const eps = an.episodes || [];
  const scriptedCnt = eps.filter(e => e.status === 'script_ready' || e.status === 'ready').length;

  document.getElementById('kpiGrid').innerHTML = `
    <div class="kpi"><div class="lbl">فيديوهات المنافسين المفهرسة</div><div class="val">${k.total_competitor_videos || 0}</div><div class="sub">${k.unused_ideas || 0} فكرة متاحة بدون تكرار</div></div>
    <div class="kpi"><div class="lbl">أعلى مضاعف انتشار (Outlier)</div><div class="val">${k.top_outlier_score || 0}x</div><div class="sub">مشاهدات أعلى من متوسط القناة</div></div>
    <div class="kpi"><div class="lbl">السكريبتات الجاهزة (بنقد ذاتي)</div><div class="val">${scriptedCnt}/${k.total_episodes || 0}</div><div class="sub">${k.ready_episodes || 0} فيديو مكتمل (1080p)</div></div>
    <div class="kpi"><div class="lbl">الريبوز والمهارات المفعّلة</div><div class="val">${installedCnt}/${inv.length}</div><div class="sub">تم رصد ${totalSkills} ملف مهارة SKILL.md</div></div>
  `;

  document.getElementById('episodesTable').innerHTML = `<table><thead><tr><th>الكود</th><th>البلاليست</th><th>عنوان الحلقة (إنجليزي)</th><th>الحالة</th><th>تقييم النقد</th><th>الملاحظات</th><th>التحكم</th></tr></thead><tbody>` +
    eps.map(e => {
      const hasScript = !!e.script_path;
      const stCls = e.status === 'failed' ? 'err' : (e.status === 'script_ready' || e.status === 'ready' ? 'ok' : '');
      return `<tr>
        <td class="en"><strong>${esc(e.episode_code)}</strong></td>
        <td>${esc((PL_AR[e.playlist_key] && PL_AR[e.playlist_key].name) || e.playlist_key)}</td>
        <td class="en"><strong>${esc(e.title_en)}</strong></td>
        <td><span class="badge ${stCls}">${esc(STATUS_AR[e.status] || e.status)}</span></td>
        <td class="en"><strong>${e.critic_score ? (e.critic_score + '/100') : '—'}</strong></td>
        <td style="max-width:260px;font-size:12px;color:var(--muted);">${esc(e.notes || e.hook_en || '')}</td>
        <td>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            ${e.playlist_key === 'strange_but_true' ? `<button class="btn" ${w.busy ? 'disabled' : ''} onclick="generateScript('${esc(e.episode_code)}','single_deep')">${hasScript ? '🔄 8–10 د' : '🧠 سكريبت 8–10 د'}</button><button class="btn sec" ${w.busy ? 'disabled' : ''} onclick="generateScript('${esc(e.episode_code)}','compilation')">${hasScript ? '🔄 12–16 د' : '📚 سكريبت 12–16 د'}</button>` : `<button class="btn" ${w.busy ? 'disabled' : ''} onclick="generateScript('${esc(e.episode_code)}','standard')">${hasScript ? '🔄 إعادة الكتابة' : '🧠 تفكيك وكتابة السكريبت'}</button>`}
            ${hasScript ? `<button class="btn sec" onclick="viewScript('${esc(e.episode_code)}')">📄 السكريبت</button>` : ''}
            ${hasScript ? `<button class="btn teal" ${w.busy ? 'disabled' : ''} onclick="renderEpisode('${esc(e.episode_code)}')">${e.video_path ? '🔁 إعادة رندر 1080p' : '🎬 رندر الفيديو 1080p'}</button>` : ''}
          </div>
        </td>
      </tr>`;
    }).join('') + `</tbody></table>`;

  const pls = (DATA.blueprint && DATA.blueprint.playlists) || {};
  document.getElementById('playlistGrid').innerHTML = Object.entries(pls).map(([key, p]) => {
    const ar = PL_AR[key] || { name: p.display_name, style: p.visual_style, narrative: '' };
    return `
    <div class="pcard ${key}">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <strong style="font-size:18px;">${esc(ar.name)}</strong>
        <span class="badge en">${esc(p.inspired_by)}</span>
      </div>
      <div style="font-size:13px;"><strong>أول حلقة إنجليزية:</strong> <span class="en">${esc(p.pilot_episode_title)}</span></div>
      <div style="font-size:13px;opacity:0.92;">${esc(ar.style)}</div>
      <div style="font-size:12px;opacity:0.88;"><strong>الأسلوب:</strong> ${esc(ar.narrative)}</div>
      <div style="font-size:12px;font-weight:800;">الخلفية: <code class="en">${esc(p.background_hex)}</code> • لون التمييز: <code class="en">${esc(p.accent_hex)}</code></div>
      <div style="font-size:12px;opacity:0.9;">المحركات: <strong class="en">${esc((p.primary_engines || []).join(' + '))}</strong></div>
    </div>`;
  }).join('');

  renderRadarTable();

  const readyVids = eps.filter(e => e.video_path);
  const assetsMap = window.CUR_ASSETS_MAP || {};
  const outSig = JSON.stringify(readyVids.map(e => [e.episode_code, e.video_path, e.notes, e.title_en, assetsMap[e.episode_code] || null]));
  if (outSig !== LAST_OUTPUTS_SIG) {
    LAST_OUTPUTS_SIG = outSig;
    document.getElementById('outputsGrid').innerHTML = readyVids.length
      ? readyVids.map(e => {
        const ax = assetsMap[e.episode_code] || { thumbnails: [], shorts: [], busy: '' };
        const thumbsHtml = (ax.thumbnails && ax.thumbnails.length)
          ? `<div style="margin-top:14px;border-top:1px solid rgba(255,255,255,0.12);padding-top:12px;">
               <div style="font-size:13px;font-weight:800;color:var(--orange);margin-bottom:8px;">🖼️ 2 ثمنيل احترافي (أسلوب المنافس — A/B)</div>
               <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;">
                 ${ax.thumbnails.map(t => `
                   <div style="background:rgba(0,0,0,0.28);border:1px solid rgba(255,255,255,0.12);border-radius:10px;padding:8px;">
                     <img src="/api/explainer/media?path=${encodeURIComponent(t.path)}" style="width:100%;border-radius:8px;display:block;margin-bottom:6px;" />
                     <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
                       <span class="en" style="font-size:11px;color:var(--muted);">Variant ${esc(t.variant)}: ${esc(t.hook || '')}</span>
                       <a class="btn sec" style="padding:4px 8px;font-size:11px;text-decoration:none;" href="/api/explainer/media?path=${encodeURIComponent(t.path)}&download=1">⬇️ JPG</a>
                     </div>
                   </div>`).join('')}
               </div>
             </div>`
          : '';
        const shortsHtml = (ax.shorts && ax.shorts.length)
          ? `<div style="margin-top:14px;border-top:1px solid rgba(255,255,255,0.12);padding-top:12px;">
               <div style="font-size:13px;font-weight:800;color:var(--teal);margin-bottom:8px;">✂️ 2 شورت فيرال عمودي (9:16 + خاتمة ثانيتين للقناة)</div>
               <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:12px;">
                 ${ax.shorts.map(sh => `
                   <div style="background:rgba(0,0,0,0.28);border:1px solid rgba(46,230,197,0.3);border-radius:12px;padding:10px;">
                     <div class="en" style="font-size:13px;font-weight:800;margin-bottom:4px;color:#FFF;">${esc(sh.short_title || sh.short_id)}</div>
                     <div style="font-size:11px;color:var(--muted);margin-bottom:6px;">${esc(sh.duration_sec || 0)}s • ${esc(sh.size_mb || 0)} MB • ${(sh.clips || []).length} مقاطع مدمجة</div>
                     <video controls preload="metadata" style="width:100%;max-height:320px;border-radius:10px;background:#000;margin-bottom:8px;" src="/api/explainer/media?path=${encodeURIComponent(sh.path)}"></video>
                     <div style="display:flex;gap:6px;flex-wrap:wrap;">
                       <a class="btn teal" style="padding:6px 10px;font-size:12px;text-decoration:none;" href="/api/explainer/media?path=${encodeURIComponent(sh.path)}&download=1">⬇️ تحميل Short</a>
                       <button class="btn" style="padding:6px 10px;font-size:12px;" onclick="openExplainerSeo('${esc(e.episode_code)}','${esc(sh.short_id)}',false)">📋 Shorts SEO (EN)</button>
                     </div>
                   </div>`).join('')}
               </div>
             </div>`
          : '';
        return `
        <div class="scene-box" style="border-color:var(--teal);">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;gap:8px;flex-wrap:wrap;">
            <strong class="en" style="color:var(--orange);">${esc(e.episode_code)}</strong>
            <span class="badge ok">${esc((PL_AR[e.playlist_key] && PL_AR[e.playlist_key].name) || e.playlist_key)}</span>
          </div>
          <div class="en" style="font-size:16px;font-weight:800;margin-bottom:10px;">${esc(e.title_en)}</div>
          <video controls preload="metadata" style="width:100%;border-radius:12px;background:#000;margin-bottom:10px;" src="/api/explainer/media?path=${encodeURIComponent(e.video_path)}"></video>
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
            <span style="font-size:12px;color:var(--muted);">${esc(e.notes || '')}</span>
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              <a class="btn teal" style="text-decoration:none;" href="/api/explainer/media?path=${encodeURIComponent(e.video_path)}&download=1">⬇️ تحميل MP4 (1080p)</a>
              <button class="btn" onclick="openExplainerSeo('${esc(e.episode_code)}','longform',false)">📋 YouTube SEO (EN)</button>
              <button class="btn sec" ${ax.busy ? 'disabled' : ''} onclick="generateExtras('${esc(e.episode_code)}', ${ax.thumbnails && ax.thumbnails.length ? 'true' : 'false'})">${ax.busy ? ('⏳ ' + esc(ax.busy)) : '✨ توليد/تحديث الثمنيلين والشورتين'}</button>
            </div>
          </div>
          ${thumbsHtml}
          ${shortsHtml}
        </div>`;
      }).join('')
      : '<p style="color:var(--muted);">لم يتم رندر أي حلقة بعد. اضغط <strong>«🎬 رندر الفيديو 1080p»</strong> أمام أي حلقة جاهزة في طابور الإنتاج.</p>';
  }

  document.getElementById('invGrid').innerHTML = inv.map(x => `
    <div class="icard">
      <div style="display:flex;justify-content:space-between;align-items:center;">
        <strong class="en">${esc(x.key)}</strong>
        <span class="badge ${x.installed ? 'ok' : ''}">${x.installed ? 'مثبّت وجاهز' : 'غير مثبّت'}</span>
      </div>
      <div style="font-size:13px;color:var(--muted);margin-top:6px;">${esc(ROLE_AR[x.role] || x.role)}</div>
      <div style="font-size:12px;color:var(--teal);margin-top:4px;">ملفات المهارات (SKILL.md): <strong>${x.skill_count}</strong></div>
    </div>
  `).join('');
}

async function runScout() {
  document.getElementById('btnScout').disabled = true;
  const r = await fetch('/api/explainer/scout', {method: 'POST'});
  const d = await r.json();
  alert(d.message || d.detail);
  poll();
}

let DAILY_PICKS = [];

function renderDailyPlan(picks, sourceTag) {
  DAILY_PICKS = picks || [];
  const box = document.getElementById('dailyPlanArea');
  const swapBtn = document.getElementById('btnSwapDay');
  if (!box) return;
  if (!DAILY_PICKS.length) {
    if (swapBtn) swapBtn.style.display = 'none';
    box.innerHTML = '<div style="color:var(--muted);font-size:13px;">اضغط <strong>«🧠 اقترح لي حلقتين اليوم»</strong> عشان الذكاء الاصطناعي يرشّحلك أفضل حلقتين من الـ 105 فكرة وتعتمدهم بضغطة واحدة.</div>';
    return;
  }
  if (swapBtn) swapBtn.style.display = 'inline-flex';
  const busy = !!(DATA && DATA.worker && DATA.worker.busy);
  box.innerHTML = `
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:12px;">
      ${DAILY_PICKS.map((p, i) => {
        const isDS = p.target_playlist === 'drawn_simply';
        const badgeBg = isDS ? '#FF7A00' : '#0EA5E9';
        const plName = isDS ? '✏️ مرسومة ببساطة (Drawn Simply • 10–13 د)' : '🎬 غريب لكن حقيقي (Strange but True • 8–10 د)';
        return `<div style="background:rgba(15,23,42,0.72);border:1px solid ${badgeBg};border-radius:12px;padding:14px;">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:8px;">
            <span style="background:${badgeBg};color:#0B1120;font-weight:800;font-size:12px;padding:3px 10px;border-radius:99px;">الحلقة #${i+1} • ${plName}</span>
            <span class="en" style="color:var(--orange);font-weight:800;">${p.outlier_score}x • ${Number(p.view_count||0).toLocaleString()}</span>
          </div>
          <div class="en" style="font-size:15px;font-weight:800;color:#FFF;margin-bottom:4px;">${esc(p.suggested_en_title || p.title_orig)}</div>
          <div class="en" style="font-size:12px;color:#94A3B8;margin-bottom:6px;">المصدر: ${esc(p.competitor_name)} — ${esc(p.title_orig)}</div>
          ${p.hook_en ? `<div class="en" style="font-size:12px;color:#2EE6C5;margin-bottom:6px;">Hook: "${esc(p.hook_en)}"</div>` : ''}
          <div style="font-size:13px;color:#E2E8F0;line-height:1.5;">💡 ${esc(p.reason_ar || '')}</div>
        </div>`;
      }).join('')}
    </div>
    <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:12px;align-items:center;">
      <button class="btn" ${busy ? 'disabled' : ''} onclick="produceDailyPair('scripts_only')">📝 اعتماد وكتابة سكريبت الحلقتين (للمراجعة)</button>
      <button class="btn" style="background:#10B981;color:#052E16;" ${busy ? 'disabled' : ''} onclick="produceDailyPair('full_day')">🚀 اعتماد وإنتاج اليوم كامل (2 فيديو 1080p + 2 شورت + 4 ثمنيل A/B)</button>
      <span style="color:var(--muted);font-size:12px;">${sourceTag ? 'بواسطة: ' + esc(sourceTag) : ''}</span>
    </div>
  `;
}

async function suggestDailyPair(excludeCurrent = false) {
  const btn = document.getElementById('btnSuggestDay');
  const box = document.getElementById('dailyPlanArea');
  if (btn) btn.disabled = true;
  if (box) box.innerHTML = '<div style="color:#FFD166;font-weight:700;">⏳ جاري تحليل الـ 105 فكرة واختيار أفضل حلقتين لليوم عبر AI Director...</div>';
  try {
    const exclude_ids = excludeCurrent ? DAILY_PICKS.map(p => p.video_id) : [];
    const r = await fetch('/api/explainer/daily-plan/suggest', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({exclude_ids}),
    });
    const text = await r.text();
    let d = {};
    try { d = JSON.parse(text); } catch { d = {detail: text.slice(0, 200)}; }
    if (!r.ok) { alert(d.detail || 'تعذر اقتراح الحلقتين'); return; }
    renderDailyPlan(d.picks || [], d.source || '');
  } catch (err) {
    alert('خطأ في الاتصال: ' + err.message);
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function produceDailyPair(mode) {
  if (!DAILY_PICKS.length) { alert('اضغط «اقترح لي حلقتين اليوم» أولاً.'); return; }
  const msg = mode === 'full_day'
    ? 'اعتماد الحلقتين وبدء الإنتاج الكامل (سكريبت + رندر 1080p للحلقتين بالتتالي)؟'
    : 'اعتماد الحلقتين وإضافتهما للطابور وبدء كتابة ونقد السكريبت الإنجليزي لهما؟';
  if (!confirm(msg)) return;
  try {
    const r = await fetch('/api/explainer/daily-plan/produce', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({mode, picks: DAILY_PICKS}),
    });
    const text = await r.text();
    let d = {};
    try { d = JSON.parse(text); } catch { d = {detail: text.slice(0, 200)}; }
    alert(d.message || d.detail || 'تم البدء');
    if (r.ok) {
      DAILY_PICKS = [];
      renderDailyPlan([], '');
      poll();
    }
  } catch (err) {
    alert('خطأ أثناء بدء الإنتاج: ' + err.message);
  }
}

async function promote(vid, fmt = '', targetPl = '') {
  try {
    const params = new URLSearchParams();
    if (fmt) params.set('format_mode', fmt);
    if (targetPl) params.set('target_playlist', targetPl);
    const qs = params.toString() ? `?${params.toString()}` : '';
    const r = await fetch(`/api/explainer/episodes/from-competitor/${encodeURIComponent(vid)}${qs}`, {method: 'POST'});
    const text = await r.text();
    let d = {};
    try { d = JSON.parse(text); } catch { d = {detail: text.slice(0, 200)}; }
    alert(d.message || d.detail || (r.ok ? 'تمت الإضافة للطابور' : 'تعذرت الإضافة'));
    if (r.ok) {
      await poll();
      const firstTabBtn = document.querySelector('.tabs button');
      if (firstTabBtn) openTab('tab-plan', firstTabBtn);
    }
  } catch (err) {
    alert('خطأ أثناء إضافة الحلقة: ' + err.message);
  }
}

async function renderEpisode(code) {
  const r = await fetch(`/api/explainer/episodes/${encodeURIComponent(code)}/render`, {method: 'POST'});
  const d = await r.json();
  if (!r.ok) { alert(d.detail || 'تعذر بدء الرندر'); return; }
  poll();
}

async function generateScript(code, fmt = '') {
    const qs = fmt ? `?format_mode=${encodeURIComponent(fmt)}` : '';
    const r = await fetch(`/api/explainer/episodes/${encodeURIComponent(code)}/generate-script${qs}`, {method: 'POST'});
    const d = await r.json();
    if (!r.ok) { alert(d.detail || 'تعذر البدء'); return; }
    poll();
  }

async function viewScript(code) {
  const r = await fetch(`/api/explainer/episodes/${encodeURIComponent(code)}/script`);
  if (!r.ok) { alert('تعذر تحميل السكريبت'); return; }
  const d = await r.json();
  const s = d.script || {};
  const c = d.critique || {};
  const wmInfo = s.actual_word_count ? ` • ${s.actual_word_count} كلمة (~${s.estimated_total_min || 0} د)` : ''; document.getElementById('modalTitle').textContent = `معاينة ${code}${wmInfo} — النقد: ${c.overall_score || 0}/100`;

  const thumbs = (s.thumbnail_concepts || []).map((th, i) => `
    <div style="margin-bottom:6px;" class="en"><strong>#${i+1} [${esc(th.overlay_text || '')}]:</strong> ${esc(th.visual_brief || th)}</div>
  `).join('');

  const scenes = (s.scenes || []).map(sc => `
    <div class="scene-box">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;flex-wrap:wrap;gap:6px;">
        <strong class="en" style="color:var(--orange);">Scene ${sc.scene_id}: ${esc(sc.chapter_label || '')} (~${sc.duration_est_sec || 18}s)</strong>
        <span class="badge ok en">${esc(sc.engine_hint || '')} • ${esc(sc.mascot_expression || '')}</span>
      </div>
      <div class="en" style="font-size:14px;line-height:1.65;margin-bottom:8px;color:#FFF;">${esc(sc.narration_en || '')}</div>
      <div class="en" style="font-size:12px;color:#A5B4FC;"><strong>Visual:</strong> ${esc(sc.visual_direction || '')}</div>
      <div class="en" style="font-size:12px;color:#6EE7B7;margin-top:4px;"><strong>On-Screen:</strong> ${esc(sc.on_screen_text || '—')} | <strong>SFX:</strong> ${esc(sc.sfx_cue || '—')}</div>
    </div>
  `).join('');

  document.getElementById('modalScriptBody').innerHTML = `
    <div class="scene-box" style="border-color:var(--teal);">
      <div style="color:var(--teal);font-weight:800;margin-bottom:6px;">العنوان الإنجليزي المعتمد + العناوين البديلة (A/B)</div>
      <div class="en" style="font-size:18px;font-weight:800;margin-bottom:8px;">${esc(s.final_title_en || '')}</div>
      <div class="en" style="font-size:12px;color:var(--muted);">Alt: ${(s.alt_titles_en || []).map(esc).join(' • ')}</div>
      <div style="margin-top:10px;color:var(--orange);font-weight:800;">أفكار الثمنيلات لـ NanoThumbnail:</div>
      ${thumbs}
      <div style="margin-top:10px;font-size:13px;color:#A7F3D0;">
        <strong>نقاط قوة النقد الذاتي:</strong> ${(c.strengths || []).map(esc).join(' | ') || '—'}
      </div>
    </div>
    ${scenes}
  `;
  document.getElementById('modalVideoMdBody').textContent = d.video_md || 'لا يوجد ملف VIDEO.md';
  switchModalTab('script');
  document.getElementById('scriptModal').classList.add('open');
}

  async function pollCurAssets() {
    try {
      const r = await fetch('/api/explainer/assets-map');
      if (r.ok) {
        const d = await r.json();
        window.CUR_ASSETS_MAP = d.assets || {};
      }
    } catch (e) {}
  }
  async function generateExtras(code, force) {
    const r = await fetch(`/api/explainer/episodes/${encodeURIComponent(code)}/generate-extras?force=${force ? 'true' : 'false'}`, {method:'POST'});
    const d = await r.json();
    alert(d.message || d.detail);
    await pollCurAssets();
    poll();
  }
  function copyCurBox(elId, btn) {
    const el = document.getElementById(elId);
    const val = el ? (el.value !== undefined ? el.value : el.innerText) : '';
    navigator.clipboard.writeText(val).then(() => {
      const old = btn.textContent;
      btn.textContent = '✅ Copied';
      setTimeout(() => { btn.textContent = old; }, 1400);
    });
  }
  async function openExplainerSeo(code, assetKey, force) {
    const modal = document.getElementById('curSeoModal');
    const body = document.getElementById('curSeoBody');
    document.getElementById('curSeoTitle').textContent = `📋 Generating YouTube SEO Package (${code} • ${assetKey})...`;
    body.innerHTML = '<div style="padding:28px;text-align:center;color:var(--teal);">⏳ Analyzing best 3 titles, description, tags & pinned comment in English...</div>';
    modal.style.display = 'flex';
    const r = await fetch(`/api/explainer/episodes/${encodeURIComponent(code)}/seo?asset_key=${encodeURIComponent(assetKey)}&force=${force ? 'true' : 'false'}`);
    const d = await r.json();
    if (!r.ok) {
      body.innerHTML = `<div style="color:#FCA5A5;padding:16px;">⚠️ ${esc(d.detail || 'SEO analysis failed')}</div>`;
      return;
    }
    document.getElementById('curSeoTitle').textContent = `📋 YouTube Publishing SEO (EN) — ${code} (${assetKey === 'longform' ? 'Full Video' : assetKey})`;
    const titlesHtml = (d.titles || []).map((t, i) => `
      <div class="en" style="background:rgba(0,0,0,0.32);border:1px solid rgba(46,230,197,0.28);border-radius:12px;padding:12px;margin-bottom:8px;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
          <span class="badge ok">#${i+1} • ${esc(t.angle)} • CTR Score ${t.score || 92}/100</span>
          <button class="btn sec" style="padding:4px 10px;font-size:12px;" onclick="copyCurBox('cTitle_${i}', this)">📋 Copy Title</button>
        </div>
        <div id="cTitle_${i}" style="font-size:16px;font-weight:800;color:#FFF;margin-bottom:4px;">${esc(t.title)}</div>
        <div style="font-size:12px;color:#A5B4FC;">${esc(t.ctr_reason)}</div>
      </div>`).join('');
    body.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px;">
        <span style="font-size:12px;color:var(--muted);">${d.cached ? '⚡ Loaded from cache' : '✨ Freshly generated'}</span>
        <button class="btn" style="padding:6px 12px;font-size:12px;" onclick="openExplainerSeo('${esc(code)}','${esc(assetKey)}',true)">🔄 Regenerate SEO</button>
      </div>
      <h4 class="en" style="margin:8px 0;color:var(--orange);">🏆 Top 3 English Titles</h4>
      ${titlesHtml}
      <div class="en" style="margin-top:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
          <h4 style="margin:0;color:var(--orange);">📝 YouTube Description (Copy-Paste Ready)</h4>
          <button class="btn sec" style="padding:4px 10px;font-size:12px;" onclick="copyCurBox('cSeoDesc', this)">📋 Copy Description</button>
        </div>
        <textarea id="cSeoDesc" readonly style="width:100%;min-height:155px;background:#071220;color:#F8FAFC;border:1px solid rgba(255,255,255,0.16);border-radius:10px;padding:10px;font-family:inherit;line-height:1.55;">${esc(d.description)}</textarea>
      </div>
      <div class="en" style="margin-top:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
          <h4 style="margin:0;color:var(--orange);">🏷️ YouTube Tags</h4>
          <button class="btn sec" style="padding:4px 10px;font-size:12px;" onclick="copyCurBox('cSeoTags', this)">📋 Copy All Tags</button>
        </div>
        <textarea id="cSeoTags" readonly style="width:100%;min-height:68px;background:#071220;color:#6EE7B7;border:1px solid rgba(255,255,255,0.16);border-radius:10px;padding:10px;font-family:inherit;">${esc(d.tags_csv)}</textarea>
      </div>
      <div class="en" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;margin-top:14px;">
        <div style="background:rgba(0,0,0,0.28);border:1px solid rgba(255,255,255,0.12);border-radius:10px;padding:10px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;"><strong style="color:var(--teal);">📌 Pinned Comment</strong><button class="btn sec" style="padding:3px 8px;font-size:11px;" onclick="copyCurBox('cSeoPin', this)">Copy</button></div>
          <div id="cSeoPin" style="font-size:13px;color:#FFF;">${esc(d.pinned_comment)}</div>
        </div>
        <div style="background:rgba(0,0,0,0.28);border:1px solid rgba(255,255,255,0.12);border-radius:10px;padding:10px;">
          <strong style="color:var(--orange);display:block;margin-bottom:6px;">🎨 Thumbnail Hook & Publish Tip</strong>
          <div style="font-size:13px;color:#FFF;margin-bottom:6px;"><strong>Thumbnail Text:</strong> ${esc(d.thumbnail_text_tip)}</div>
          <div style="font-size:12px;color:#A5B4FC;">${esc(d.best_publish_note)}</div>
        </div>
      </div>`;
  }
  pollCurAssets();
  setInterval(pollCurAssets, 4000);
  poll();
  setInterval(poll, 3500);
  </script>
  <div id="curSeoModal" onclick="if(event.target===this)this.style.display='none'" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,0.80);z-index:9999;align-items:center;justify-content:center;padding:18px;">
    <div style="background:#0B1628;border:1px solid var(--teal);border-radius:18px;max-width:880px;width:100%;max-height:88vh;overflow-y:auto;padding:20px;box-shadow:0 24px 60px rgba(0,0,0,0.65);">
      <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid rgba(255,255,255,0.12);padding-bottom:10px;margin-bottom:12px;">
        <strong id="curSeoTitle" class="en" style="font-size:17px;color:#FFF;">📋 YouTube SEO</strong>
        <button class="btn sec" onclick="document.getElementById('curSeoModal').style.display='none'">✖ إغلاق</button>
      </div>
      <div id="curSeoBody"></div>
    </div>
  </div>
  </body></html>"""



_EXTRAS_RUNNING: Dict[str, str] = {}


@router.get("/api/explainer/assets-map")
def api_explainer_assets_map() -> Dict[str, Any]:
    from src.explainer.explainer_brain import EPISODES_OUT_DIR
    out: Dict[str, Any] = {}
    if EPISODES_OUT_DIR.exists():
        for ep_dir in sorted(EPISODES_OUT_DIR.iterdir()):
            if not ep_dir.is_dir():
                continue
            code = ep_dir.name
            thumbs: List[Dict[str, Any]] = []
            shorts: List[Dict[str, Any]] = []
            tm = ep_dir / "thumbnails" / "thumbnails_manifest.json"
            if tm.exists():
                try:
                    thumbs = json.loads(tm.read_text(encoding="utf-8")).get("thumbnails") or []
                except Exception:
                    pass
            sm = ep_dir / "shorts" / "shorts_manifest.json"
            if sm.exists():
                try:
                    shorts = json.loads(sm.read_text(encoding="utf-8")).get("shorts") or []
                except Exception:
                    pass
            out[code] = {
                "thumbnails": thumbs,
                "shorts": shorts,
                "busy": _EXTRAS_RUNNING.get(code, ""),
            }
    return {"assets": out, "running": dict(_EXTRAS_RUNNING)}


@router.get("/api/explainer/episodes/{episode_code}/seo")
def api_explainer_seo(episode_code: str, asset_key: str = "longform", force: bool = False) -> Dict[str, Any]:
    try:
        from src.explainer.youtube_seo_agent import get_explainer_asset_seo
        return get_explainer_asset_seo(episode_code, asset_key=asset_key, force=force)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/explainer/episodes/{episode_code}/generate-extras")
def api_explainer_generate_extras(episode_code: str, force: bool = False) -> Dict[str, Any]:
    if _EXTRAS_RUNNING.get(episode_code):
        return {"ok": True, "message": f"جاري بالفعل توليد الثمنيلين والشورت الفيرال للحلقة {episode_code}..."}

    def _run_extras() -> None:
        try:
            _EXTRAS_RUNNING[episode_code] = "جاري توليد الثمنيلين (A/B)..."
            from src.explainer.thumbnail_studio import generate_explainer_episode_thumbnails
            generate_explainer_episode_thumbnails(episode_code, force=force)
            _EXTRAS_RUNNING[episode_code] = "جاري استخراج وتجميع الشورت الفيرال (أقوى لحظات الحلقة)..."
            from src.explainer.viral_shorts_agent import generate_explainer_viral_shorts
            generate_explainer_viral_shorts(episode_code, force=force, max_shorts=1)
        except Exception as exc:
            logger.info("%s", f'[ExplainerExtras:{episode_code}] Error: {exc}')
        finally:
            _EXTRAS_RUNNING.pop(episode_code, None)

    threading.Thread(target=_run_extras, daemon=True).start()
    return {"ok": True, "message": f"بدأ توليد 2 ثمنيل احترافي (A/B) + 1 شورت فيرال للحلقة {episode_code} في الخلفية."}


@router.get("/explainer", response_class=HTMLResponse)
def explainer_home() -> HTMLResponse:
    return HTMLResponse(inject_studio_chrome(EXPLAINER_HTML, "explainer"))
