"""FastAPI Router & Complete Dashboard for Channel #3: Shorts Studio | Before You Build (/shorts_studio)."""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)
from src.core.ui_kit import inject_studio_chrome

import threading
from typing import Any, Dict, Optional

from fastapi import Request, APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from src.db.postgres_store import check_db_alive
from src.shorts_studio.brand_director import (
    chat_with_shorts_studio_director,
    evolve_next90_strategy,
    generate_daily_script_and_post, generate_daily_posts_only,
)
from src.shorts_studio.shorts_video_engine import render_shorts_studio_day_video
from src.shorts_studio.github_repos_studio import (
    add_github_repos_bulk,
    create_and_generate_github_short,
    get_github_studio_overview,
    render_github_short_video,
    run_daily_github_radar,
    update_repo_status,
)
from src.shorts_studio.social_radar import (
    get_social_radar_state,
    run_daily_social_radar,
    save_social_accounts,
)
from src.shorts_studio.store import (
    ROOT,
    get_shorts_studio_overview,
    save_weekly_metric,
    update_shorts_studio_day,
)
from src.shorts_studio.portfolio_studio import (
    add_portfolio_media_file,
    create_portfolio_project,
    generate_portfolio_script_and_posts,
    list_portfolio_projects,
    remove_portfolio_media_file,
    render_portfolio_video,
)
from src.shorts_studio.topic_brain import (
    add_manual_topics,
    curate_first_90_plan,
    get_topic_brain_snapshot,
)

router = APIRouter()

_SHORTS_STUDIO_WORKER: Dict[str, Any] = {
    "busy": False,
    "task": "",
    "logs": [],
    "last_error": "",
}


def _wlog(msg: str) -> None:
    _SHORTS_STUDIO_WORKER["logs"].append(msg)
    _SHORTS_STUDIO_WORKER["logs"] = _SHORTS_STUDIO_WORKER["logs"][-80:]


class ChatReq(BaseModel):
    message: str
    active_day: Optional[int] = None


class GenScriptReq(BaseModel):
    direction: str = ""


class SaveDayReq(BaseModel):
    title_ar: Optional[str] = None
    hook_text: Optional[str] = None
    post_text: Optional[str] = None
    status: Optional[str] = None
    is_experimental: Optional[bool] = None


class EvolveReq(BaseModel):
    focus: str = ""


class WeekMetricReq(BaseModel):
    week_num: int
    private_dms: int = 0
    diagnostic_calls: int = 0
    written_proposals: int = 0
    paid_wins: int = 0
    hold_3s_pct: float = 0.0
    shares_saves: int = 0
    top_video_day: Optional[int] = None
    learnings: str = ""


class AddTopicsReq(BaseModel):
    lines_text: str
    pillar: str = "before_you_build"


class SocialAccountsReq(BaseModel):
    x_url: str = ""
    tiktok_url: str = ""
    facebook_url: str = ""


class SocialAnalyzeReq(BaseModel):
    manual_notes: str = ""


@router.get("/api/shorts/overview")
def api_shorts_studio_overview() -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        return {"db_alive": False, "worker": _SHORTS_STUDIO_WORKER}
    ov = get_shorts_studio_overview()
    ov["topic_brain"] = get_topic_brain_snapshot()
    ov["social_radar"] = get_social_radar_state()
    ov["portfolio_projects"] = list_portfolio_projects()
    ov["db_alive"] = True
    ov["worker"] = _SHORTS_STUDIO_WORKER
    return ov


@router.post("/api/shorts/days/{day_num}/generate")
def api_shorts_studio_generate(day_num: int, req: GenScriptReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    if _SHORTS_STUDIO_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً: {_SHORTS_STUDIO_WORKER['task']}")

    def _run() -> None:
        _SHORTS_STUDIO_WORKER.update({"busy": True, "task": f"توليد سكريبت + بوستات اليوم #{day_num}", "logs": [], "last_error": ""})
        try:
            _wlog(f"🧠 المشرف الذكي يكتب سكريبت الفيديو + بوستات X وFacebook وTikTok لليوم #{day_num} باللهجة السعودية البيضاء...")
            res = generate_daily_script_and_post(day_num, custom_direction=req.direction)
            _wlog(f"✅ جاهز: {res.get('title_ar', '')} | تم اقتراح {res.get('new_next90_proposals', 0)} أفكار جديدة للـ 3 أشهر القادمة.")
        except Exception as exc:
            _SHORTS_STUDIO_WORKER["last_error"] = str(exc)[:240]
            _wlog(f"❌ خطأ: {_SHORTS_STUDIO_WORKER['last_error']}")
        finally:
            _SHORTS_STUDIO_WORKER["busy"] = False

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "message": f"بدأ المشرف الذكي تجهيز سكريبت وبوستات اليوم #{day_num}..."}


@router.post("/api/shorts/days/{day_num}/generate-posts")
def api_shorts_studio_generate_posts_only(day_num: int, req: GenScriptReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    if _SHORTS_STUDIO_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً: {_SHORTS_STUDIO_WORKER['task']}")

    def _run() -> None:
        _SHORTS_STUDIO_WORKER.update({"busy": True, "task": f"توليد بوستات اليوم #{day_num} فقط", "logs": [], "last_error": ""})
        try:
            _wlog(f"✍️ المشرف الذكي يكتب بوستات Facebook وX وTikTok لليوم #{day_num} بدون لمس الفيديو...")
            generate_daily_posts_only(day_num, custom_direction=req.direction)
            _wlog(f"✅ تم توليد وحفظ بوستات الـ 3 منصات لليوم #{day_num} بنجاح (الفيديو سليم كما هو).")
        except Exception as exc:
            _SHORTS_STUDIO_WORKER["last_error"] = str(exc)[:240]
            _wlog(f"❌ خطأ: {_SHORTS_STUDIO_WORKER['last_error']}")
        finally:
            _SHORTS_STUDIO_WORKER["busy"] = False

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "message": f"بدأ توليد بوستات الـ 3 منصات لليوم #{day_num} بدون لمس الفيديو..."}


@router.post("/api/shorts/days/{day_num}/render")
def api_shorts_studio_render(day_num: int, res: str = "1080p") -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    if _SHORTS_STUDIO_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً: {_SHORTS_STUDIO_WORKER['task']}")

    def _run() -> None:
        _SHORTS_STUDIO_WORKER.update({"busy": True, "task": f"رندر فيديو الشورتس اليوم #{day_num} ({res})", "logs": [], "last_error": ""})
        try:
            render_shorts_studio_day_video(day_num, resolution=res, log_cb=_wlog)
        except Exception as exc:
            _SHORTS_STUDIO_WORKER["last_error"] = str(exc)[:240]
            _wlog(f"❌ فشل الرندر: {_SHORTS_STUDIO_WORKER['last_error']}")
        finally:
            _SHORTS_STUDIO_WORKER["busy"] = False

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "message": f"بدأ رندر فيديو اليوم #{day_num} العمودي ({res})..."}


@router.post("/api/shorts/days/{day_num}/save")
def api_shorts_studio_save_day(day_num: int, req: SaveDayReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    data = {k: v for k, v in req.model_dump().items() if v is not None}
    updated = update_shorts_studio_day(day_num, **data)
    return {"ok": True, "day": updated}


@router.post("/api/shorts/topics/add")
def api_shorts_studio_add_topics(req: AddTopicsReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    lines = [ln.strip() for ln in (req.lines_text or "").splitlines() if ln.strip()]
    return add_manual_topics(lines, pillar=req.pillar)


@router.post("/api/shorts/topics/curate")
def api_shorts_studio_curate_topics(preserve_ready: bool = True) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    try:
        return curate_first_90_plan(preserve_ready_days=preserve_ready)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/shorts/social/accounts")
def api_shorts_studio_save_social_accounts(req: SocialAccountsReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    acc = save_social_accounts(req.x_url, req.tiktok_url, req.facebook_url)
    return {"ok": True, "accounts": acc}


@router.post("/api/shorts/social/analyze")
def api_shorts_studio_analyze_social(req: SocialAnalyzeReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    try:
        return run_daily_social_radar(manual_notes=req.manual_notes)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/shorts/chat")
def api_shorts_studio_chat(req: ChatReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    try:
        return chat_with_shorts_studio_director(req.message, active_day=req.active_day)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/shorts/next90/evolve")
def api_shorts_studio_evolve_next90(req: EvolveReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    try:
        return evolve_next90_strategy(extra_focus=req.focus)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/shorts/metrics")
def api_shorts_studio_save_metrics(req: WeekMetricReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    row = save_weekly_metric(req.week_num, req.model_dump())
    return {"ok": True, "week": row}


@router.get("/api/shorts/media")
def api_shorts_studio_media(path: str, download: bool = False):
    from src.core.security import safe_resolve_under
    full = safe_resolve_under(ROOT / "output/shorts_studio", path)
    if download:
        return FileResponse(full, filename=full.name, media_type="application/octet-stream")
    return FileResponse(full)



class PortfolioCreateReq(BaseModel):
    project_name: str
    project_type: str = "AI Agent / أداة ذكية"
    target_audience: str = "أصحاب الأعمال ومديرو العمليات في السعودية والخليج"
    problem_solved: str = ""
    key_features: str = ""
    proof_notes: str = ""
    cta_offer: str = "لو تبغى نبني أداة أو وكيل مشابه لشركتك راسلنا على الإيميل"
    is_experimental: bool = True


@router.post("/api/shorts/portfolio/create")
def api_shorts_studio_portfolio_create(req: PortfolioCreateReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    try:
        proj = create_portfolio_project(req.model_dump())
        return {"ok": True, "project": proj}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/shorts/portfolio/{project_id}/upload")
async def api_shorts_studio_portfolio_upload(
    project_id: int,
    file: UploadFile = File(...),
    caption: str = Form(""),
) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    try:
        raw = await file.read()
        if not raw:
            raise ValueError("الملف فارغ.")
        return add_portfolio_media_file(project_id, file.filename or "media.png", raw, caption=caption)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/api/shorts/portfolio/{project_id}/media/{media_id}")
def api_shorts_studio_portfolio_delete_media(project_id: int, media_id: str) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    try:
        return remove_portfolio_media_file(project_id, media_id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/shorts/portfolio/{project_id}/generate")
def api_shorts_studio_portfolio_generate(project_id: int, req: GenScriptReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    if _SHORTS_STUDIO_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً: {_SHORTS_STUDIO_WORKER['task']}")

    def _run() -> None:
        _SHORTS_STUDIO_WORKER.update({"busy": True, "task": f"كتابة سكريبت تسويقي لمعرض الأعمال #{project_id}", "logs": [], "last_error": ""})
        try:
            _wlog(f"💼 جاري كتابة سكريبت معرض الأعمال التسويقي + بوستات الـ 3 منصات للمشروع #{project_id}...")
            res = generate_portfolio_script_and_posts(project_id, custom_direction=req.direction)
            _wlog(f"✅ اكتمل السكريبت التسويقي للمشروع: {res.get('project_name', '')}")
        except Exception as exc:
            _SHORTS_STUDIO_WORKER["last_error"] = str(exc)[:240]
            _wlog(f"❌ خطأ: {_SHORTS_STUDIO_WORKER['last_error']}")
        finally:
            _SHORTS_STUDIO_WORKER["busy"] = False

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "message": f"بدأ توليد السكريبت التسويقي وبوستات الـ 3 منصات للمشروع #{project_id}..."}


@router.post("/api/shorts/portfolio/{project_id}/render")
def api_shorts_studio_portfolio_render(project_id: int, res: str = "1080p") -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    if _SHORTS_STUDIO_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً: {_SHORTS_STUDIO_WORKER['task']}")

    def _run() -> None:
        _SHORTS_STUDIO_WORKER.update({"busy": True, "task": f"رندر فيديو معرض الأعمال #{project_id} ({res})", "logs": [], "last_error": ""})
        try:
            render_portfolio_video(project_id, resolution=res, log_cb=_wlog)
        except Exception as exc:
            _SHORTS_STUDIO_WORKER["last_error"] = str(exc)[:240]
            _wlog(f"❌ فشل الرندر: {_SHORTS_STUDIO_WORKER['last_error']}")
        finally:
            _SHORTS_STUDIO_WORKER["busy"] = False

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "message": f"بدأ رندر فيديو معرض الأعمال #{project_id} العمودي ({res})..."}


SHORTS_STUDIO_HTML = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>استوديو الشورتس (9:16) — استوديو البيرسونال براند (90 يوم)</title>
<style>
  :root {
    --bg: #081E22; --card: #0E2B30; --card2: #12363C; --border: #1D4A52;
    --orange: #E4632B; --green: #1F8A5B; --teal: #2EE6C5; --text: #FDF7EE; --muted: #A7C2C6;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Geeza Pro", "SF Arabic", Tahoma, sans-serif; background: var(--bg); color: var(--text); }
  header { display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; padding:14px 22px; background:#06171A; border-bottom:1px solid var(--border); position:sticky; top:0; z-index:40; }
  .nav { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
  .nav a { padding:7px 14px; border-radius:10px; text-decoration:none; font-weight:800; font-size:13px; color:#D5E5E7; background:#0E2B30; border:1px solid var(--border); }
  .nav a.active { background: var(--orange); color: #fff; border-color: var(--orange); }
  .wrap { max-width: 1420px; margin: 0 auto; padding: 18px 20px 60px; }
  .kpi-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:12px; margin-bottom:16px; }
  .kpi { background:var(--card); border:1px solid var(--border); border-radius:14px; padding:14px 16px; }
  .kpi .lbl { font-size:12px; color:var(--muted); }
  .kpi .val { font-size:25px; font-weight:900; color:var(--orange); margin:4px 0; }
  .kpi .sub { font-size:11px; color:var(--teal); }
  .tabs { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:16px; }
  .tab { padding:9px 14px; border-radius:12px; border:1px solid var(--border); background:var(--card); color:#FDF7EE; font-weight:800; cursor:pointer; font-family:inherit; font-size:13px; }
  .tab.active { background:var(--orange); color:#fff; border-color:var(--orange); }
  .panel { display:none; }
  .panel.active { display:block; }
  .grid2 { display:grid; grid-template-columns: 360px 1fr; gap:16px; align-items:start; }
  @media (max-width: 980px) { .grid2 { grid-template-columns: 1fr; } }
  .card { background:var(--card); border:1px solid var(--border); border-radius:16px; padding:16px; margin-bottom:14px; }
  .btn { border:none; border-radius:10px; padding:9px 14px; font-weight:800; font-family:inherit; font-size:13px; cursor:pointer; background:var(--orange); color:#fff; }
  .btn.sec { background:#143B42; color:#FDF7EE; border:1px solid var(--border); }
  .btn.green { background:var(--green); color:#fff; }
  .btn.teal { background:#0F766E; color:#fff; }
  .btn:disabled { opacity:0.5; cursor:not-allowed; }
  .badge { display:inline-block; padding:3px 9px; border-radius:999px; font-size:11px; font-weight:800; background:#143B42; color:#D5E5E7; }
  .badge.ok { background:#065F46; color:#A7F3D0; }
  .badge.warn { background:#7C2D12; color:#FED7AA; }
  .badge.blue { background:#1E3A8A; color:#BFDBFE; }
  .day-list { max-height:690px; overflow-y:auto; display:flex; flex-direction:column; gap:6px; padding-left:4px; }
  .day-item { padding:10px 12px; border-radius:12px; background:var(--card2); border:1px solid var(--border); cursor:pointer; transition:0.15s; }
  .day-item:hover, .day-item.sel { border-color:var(--orange); background:#17454D; }
  textarea, input, select { width:100%; background:#07191C; color:#FDF7EE; border:1px solid var(--border); border-radius:10px; padding:10px; font-family:inherit; font-size:14px; }
  .chat-box { height:460px; overflow-y:auto; display:flex; flex-direction:column; gap:10px; padding:12px; background:#061619; border:1px solid var(--border); border-radius:14px; margin-bottom:12px; }
  .msg { max-width:85%; padding:12px 14px; border-radius:14px; line-height:1.65; white-space:pre-wrap; font-size:14px; }
  .msg.user { align-self:flex-start; background:#13424A; border:1px solid #246570; color:#FFF; }
  .msg.assistant { align-self:flex-end; background:#0E2B30; border:1px solid #1D4A52; color:#FDF7EE; }
  .guardrail-bar { background:rgba(31,138,91,0.14); border:1px solid rgba(31,138,91,0.45); border-radius:12px; padding:10px 14px; font-size:12px; color:#A7F3D0; margin-bottom:14px; display:flex; gap:14px; flex-wrap:wrap; }
  .beat-row { background:#07191C; border:1px solid var(--border); border-radius:10px; padding:10px 12px; margin-bottom:8px; }
  .log-pre { background:#041114; color:#6EE7B7; padding:10px; border-radius:10px; font-size:12px; max-height:140px; overflow:auto; white-space:pre-wrap; }
  table { width:100%; border-collapse:collapse; font-size:13px; }
  th, td { padding:9px 8px; border-bottom:1px solid #183E45; text-align:right; vertical-align:top; }
  th { color:var(--orange); font-size:12px; }
  .plat-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(300px,1fr)); gap:12px; margin-top:12px; }
  .plat-card { background:#07191C; border:1px solid var(--border); border-radius:12px; padding:12px; }
</style>
</head>
<body>
<header>
  <div>
    <strong style="font-size:19px;color:var(--orange);">🎯 استوديو الشورتس (9:16)</strong>
    <span style="font-size:12px;color:var(--muted);margin-right:10px;">قرارات قبل ما تصرف • استوديو البيرسونال براند (X • TikTok • Facebook)</span>
  </div>
  <div class="nav">
    <a href="/">⚽ استوديو الأخبار</a>
    <a href="/explainer">✨ Explainer (EN)</a>
    <a href="/shorts" class="active">🎯 استوديو الشورتس</a>
  </div>
</header>

<div class="wrap">
  <div class="guardrail-bar">
    <strong>🛡️ الهوية والقواعد المثبّتة:</strong>
    <span>1) لا رقم بلا دليل</span>
    <span>2) وسم «تجريبي» بوضوح</span>
    <span>3) ممنوع ذكر أي عميل سري بلا إذن</span>
    <span style="color:#FDE68A;">🟢 شخصية المذيع: بدون نظارة • عيون خضراء #1F8A5B • بترولي #0E3A40 • برتقالي #E4632B</span>
  </div>

  <div id="liveWorker" class="card" style="display:none;border-color:var(--orange);">
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
      <strong id="workerTask" style="color:var(--orange);">⏳ جاري التنفيذ...</strong>
      <span id="workerErr" style="color:#FCA5A5;font-size:12px;"></span>
    </div>
    <pre id="workerLogs" class="log-pre"></pre>
  </div>

  <div id="kpiGrid" class="kpi-grid"></div>

  <div class="tabs">
    <button class="tab active" onclick="switchTab('daily', this)">🎬 الإنتاج اليومي (90 يوم)</button>
    <button class="tab" onclick="switchTab('ghrepos', this); pollGhRepos();">🐙 شورت ريبوهات GitHub (#2)</button>
    <button class="tab" onclick="switchTab('portfolio', this)">💼 الإنتاج اليدوي (معرض الأعمال)</button>
    <button class="tab" onclick="switchTab('bank', this)">📚 بنك الـ 296 موضوع والفرز</button>
    <button class="tab" onclick="switchTab('next90', this)">🚀 الموضوعات المتجددة للـ 3 أشهر القادمة</button>
    <button class="tab" onclick="switchTab('social', this)">📡 رادار حساباتنا (X / TikTok / FB)</button>
    <button class="tab" onclick="switchTab('director', this)">🧠 شات المشرف الذكي</button>
    <button class="tab" onclick="switchTab('metrics', this)">📊 قياس كل جمعة</button>
  </div>

  <div id="tab_ghrepos" class="panel">
    <div class="card" style="margin-bottom:14px;border:1px solid rgba(228,99,43,0.45);">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
        <div>
          <strong style="font-size:16px;">🐙 الشورت اليومي #2 — أقوى 3 ريبوهات GitHub مجانية</strong>
          <div id="ghStatsBar" style="color:#94A3B8;font-size:13px;margin-top:4px;">جاري تحميل بنك الريبوهات...</div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn" onclick="ghScanRadar(true)">📡 رادار اليوم (أقوى 10 ريبوهات AI)</button>
          <button class="btn" style="background:#10B981;color:#052E16;" id="btnGhFull" onclick="ghProduceShort(true)">🚀 إنتاج شورت 3 ريبوهات كامل (سكريبت + فيديو 1080p)</button>
          <button class="btn sec" id="btnGhScript" onclick="ghProduceShort(false)">📝 سكريبت + بوستات فقط (للمراجعة)</button>
        </div>
      </div>
      <div style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
        <input id="ghDirection" type="text" placeholder="توجيه اختياري للشورت (مثلاً: ركّز على أدوات AI Agents أو أدوات الفيديو المجانية)..." style="flex:1;min-width:260px;" />
        <span id="ghSelCounter" style="font-size:12px;color:#FFD166;">الوضع التلقائي: الذكاء الاصطناعي يختار أقوى 3 ريبوهات (أو حدّد 3 يدوياً من البنك بالأسفل)</span>
      
      <div id="ghActionStatus" style="display:none;margin-top:10px;padding:10px 12px;border-radius:10px;background:rgba(16,185,129,0.14);border:1px solid #10B981;color:#ECFDF5;font-size:13px;font-weight:700;"></div>
      <pre id="ghLiveLogBox" style="display:none;margin-top:8px;max-height:170px;overflow-y:auto;background:rgba(2,6,23,0.85);border:1px solid rgba(56,189,248,0.35);border-radius:10px;padding:10px;font-size:12px;color:#E2E8F0;white-space:pre-wrap;"></pre></div>
    </div>

    <div class="card" style="margin-bottom:14px;border:1px solid rgba(46,230,197,0.35);">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;flex-wrap:wrap;gap:8px;">
        <strong>✨ اقتراحات الرادار اليومي الذكي (أقوى 10 ريبوهات AI Agents الصاعدة)</strong>
        <span id="ghRadarMeta" style="font-size:12px;color:#94A3B8;"></span>
      </div>
      <div id="ghSuggestedBox" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(310px,1fr));gap:10px;"></div>
    </div>

    <div class="grid2">
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;gap:8px;flex-wrap:wrap;">
          <strong>🎬 حلقات شورتات الريبوهات المنتَجة</strong>
          <button class="btn sec" onclick="pollGhRepos()">🔄 تحديث</button>
        </div>
        <div id="ghEpisodesList"></div>
      </div>

      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;gap:8px;flex-wrap:wrap;">
          <strong>📚 بنك ريبوهات GitHub الخاصة بنا</strong>
          <select id="ghRepoFilter" onchange="renderGhBank()" style="width:auto;padding:5px 10px;font-size:12px;">
            <option value="available">المتاحة للشرح</option>
            <option value="used">تم شرحها</option>
            <option value="all">الكل</option>
          </select>
        </div>
        <div style="display:flex;gap:6px;margin-bottom:10px;">
          <textarea id="ghBulkInput" rows="2" placeholder="الصق روابط GitHub جديدة هنا (سيتم تنظيفها وإزالة التكرار تلقائياً)..." style="flex:1;font-size:12px;"></textarea>
          <button class="btn sec" onclick="ghAddBulk()">➕ إضافة</button>
        </div>
        <div id="ghBankList" style="max-height:540px;overflow-y:auto;display:flex;flex-direction:column;gap:6px;"></div>
      </div>
    </div>
  </div>

  <div id="tab_daily" class="panel active">
    <div class="grid2">
      <div class="card">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;gap:8px;">
          <strong>📅 خطة أول 90 يوم</strong>
          <select id="pillarFilter" onchange="renderDayList()" style="width:auto;padding:6px 10px;font-size:12px;">
            <option value="all">كل المحاور (90)</option>
            <option value="before_you_build">استوديو الشورتس (35%)</option>
            <option value="agents_no_chaos">وكلاء بلا فوضى (30%)</option>
            <option value="idea_on_table">فكرة على الطاولة (20%)</option>
            <option value="behind_scenes">من الكواليس (15%)</option>
          </select>
        </div>
        <div id="dayList" class="day-list"></div>
      </div>
      <div id="dayWorkspace"></div>
    </div>
  </div>

  <div id="tab_portfolio" class="panel">
    <div class="grid2">
      <div>
        <div class="card">
          <strong style="color:var(--orange);display:block;margin-bottom:10px;">➕ إضافة مشروع / أداة جديدة لمعرض الأعمال</strong>
          <div style="display:grid;gap:8px;">
            <div><label style="font-size:12px;">اسم المشروع أو الأداة</label><input id="pfName" placeholder="مثلاً: وكيل خدمة عملاء ومرتجعات ذكي" /></div>
            <div><label style="font-size:12px;">التصنيف</label><input id="pfType" value="AI Agent / أداة ذكية" /></div>
            <div><label style="font-size:12px;">الجمهور المستهدف</label><input id="pfAudience" value="أصحاب الأعمال ومديرو العمليات في السعودية والخليج" /></div>
            <div><label style="font-size:12px;">المشكلة اللي يحلها المشروع</label><textarea id="pfProblem" rows="2" placeholder="مثلاً: ضياع وقت الفريق في الردود المتكررة وأخطاء الاسترجاع..."></textarea></div>
            <div><label style="font-size:12px;">أبرز الميزات وكيف يشتغل</label><textarea id="pfFeatures" rows="2" placeholder="مثلاً: لوحة تحكم + 6 قواعد سياسة + موافقة بشرية قبل التنفيذ..."></textarea></div>
            <div><label style="font-size:12px;">الدليل / النتيجة (بدون مبالغة)</label><input id="pfProof" placeholder="مثلاً: اجتاز 19 من 19 اختباراً على متجر وهمي" /></div>
            <div><label style="font-size:12px;">الدعوة التسويقية (CTA)</label><input id="pfCta" value="لو تبغى نبني أداة أو وكيل مشابه لشركتك راسلنا على الإيميل" /></div>
            <label style="display:flex;align-items:center;gap:8px;font-size:13px;cursor:pointer;">
              <input id="pfExp" type="checkbox" checked style="width:auto;" />
              <span>وسم المشروع بـ «نسخة تجريبية» بوضوح (القاعدة #2)</span>
            </label>
            <button class="btn green" onclick="createPortfolioProject()">💾 حفظ وإنشاء المشروع</button>
          </div>
        </div>

        <div class="card">
          <strong style="color:var(--teal);display:block;margin-bottom:8px;">🗂️ مشاريع معرض الأعمال المحفوظة</strong>
          <div id="pfList" class="day-list" style="max-height:360px;"></div>
        </div>
      </div>

      <div id="pfWorkspace"></div>
    </div>
  </div>

  <div id="tab_bank" class="panel">
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:12px;">
        <div>
          <strong style="font-size:17px;color:var(--orange);">📚 مكتبة المواضيع الأساسية والفرز الذكي</strong>
          <div id="bankCountsLine" style="font-size:12px;color:var(--teal);margin-top:4px;"></div>
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
          <select id="bankRoleFilter" onchange="renderTopicBank()" style="width:auto;padding:7px 10px;font-size:12px;">
            <option value="all">الكل</option>
            <option value="video_90">🎬 مختار للفيديو (أول 90)</option>
            <option value="post_90">✍️ مختار للبوست (أول 90)</option>
            <option value="next_90">🚀 مرشح للـ 3 أشهر القادمة</option>
            <option value="unassigned">📦 احتياطي في المكتبة</option>
          </select>
          <button id="btnCurate" class="btn green" onclick="runSmartCurate()">🧠 إعادة الفرز الذكي (90 فيديو + 90 بوست)</button>
        </div>
      </div>

      <details style="background:#07191C;border:1px solid var(--border);border-radius:12px;padding:12px;margin-bottom:14px;">
        <summary style="cursor:pointer;font-weight:800;color:var(--teal);">➕ إضافة دفعة مواضيع جديدة إلى المكتبة (سطر لكل موضوع)</summary>
        <div style="margin-top:10px;display:grid;gap:8px;">
          <select id="addTopicPillar" style="max-width:280px;">
            <option value="before_you_build">استوديو الشورتس (35%)</option>
            <option value="agents_no_chaos">وكلاء بلا فوضى (30%)</option>
            <option value="idea_on_table">فكرة على الطاولة (20%)</option>
            <option value="behind_scenes">من الكواليس (15%)</option>
          </select>
          <textarea id="addTopicsText" rows="4" placeholder="اكتب كل موضوع في سطر... مثال: العنوان — أول جملة خطاف (فيديو)"></textarea>
          <button class="btn" style="max-width:220px;" onclick="submitManualTopics()">💾 إضافة للمكتبة</button>
        </div>
      </details>
      <div style="max-height:540px;overflow:auto;" id="topicBankTable"></div>
    </div>
  </div>

  <div id="tab_next90" class="panel">
    <div class="card">
      <div style="margin-bottom:12px;">
        <strong style="font-size:18px;color:var(--teal);">🚀 الموضوعات المتجددة المقترحة للـ 3 أشهر القادمة (اليوم 91 – 180)</strong>
        <div style="font-size:12px;color:var(--muted);margin-top:4px;">يتغذى تلقائياً كل يوم بعد كل فيديو وبوست تنتجه + نتائج رادار منصاتك الـ 3.</div>
      </div>
      <div id="next90TopicsTable" style="max-height:380px;overflow:auto;margin-bottom:18px;"></div>

      <div style="border-top:1px solid var(--border);padding-top:14px;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:12px;">
        <div>
          <strong style="font-size:16px;color:var(--orange);">🧭 الاستراتيجية المتطورة للـ 90 يوم التالية</strong>
          <div id="next90Meta" style="font-size:12px;color:var(--muted);margin-top:3px;"></div>
        </div>
        <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
          <input id="evolveFocus" placeholder="توجيه اختياري للتحديث..." style="width:280px;" />
          <button id="btnEvolve" class="btn green" onclick="evolveNext90()">✨ حدّث الاستراتيجية الآن</button>
        </div>
      </div>
      <div id="next90Body"></div>
    </div>
  </div>

  <div id="tab_social" class="panel">
    <div class="grid2">
      <div class="card">
        <strong style="color:var(--orange);display:block;margin-bottom:10px;">🔗 روابط حساباتنا على الـ 3 منصات</strong>
        <div style="display:grid;gap:10px;">
          <div><label style="font-size:12px;">رابط حساب X</label><input id="accX" placeholder="https://x.com/shorts_studio_builds" /></div>
          <div><label style="font-size:12px;">رابط حساب TikTok</label><input id="accTikTok" placeholder="https://www.tiktok.com/@shorts_studiobuildss" /></div>
          <div><label style="font-size:12px;">رابط صفحة Facebook</label><input id="accFb" placeholder="https://www.facebook.com/shorts_studiobuilds/" /></div>
          <button class="btn sec" onclick="saveSocialAccounts()">💾 حفظ الروابط</button>
        </div>
        <div style="margin-top:16px;border-top:1px solid var(--border);padding-top:12px;">
          <strong style="color:var(--teal);display:block;margin-bottom:6px;">📡 تشغيل التحليل اليومي للمنصات</strong>
          <label style="font-size:12px;color:var(--muted);">ملاحظات أو تعليقات بارزة من X / Facebook اليوم (اختياري):</label>
          <textarea id="socialManualNotes" rows="4" placeholder="مثلاً: بوست البوت جاب 12 تعليق و3 رسائل خاصة..."></textarea>
          <button id="btnSocialRun" class="btn green" style="margin-top:10px;width:100%;" onclick="runSocialRadar()">🔍 حلّل أداء الـ 3 منصات اليوم</button>
        </div>
      </div>
      <div class="card">
        <strong style="color:var(--teal);display:block;margin-bottom:10px;">📊 آخر تحليل لتفضيلات الجمهور</strong>
        <div id="socialAnalysisBox"></div>
      </div>
    </div>
  </div>

  <div id="tab_director" class="panel">
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
        <div>
          <strong style="font-size:16px;color:var(--orange);">🧠 المشرف الذكي — خبير استراتيجية «استوديو الشورتس (9:16)»</strong>
          <div style="font-size:12px;color:var(--muted);">يتكلم معك يومياً، يحلل الفيديوهات الفيرال، ويصيغ المحتوى باللهجة السعودية البيضاء.</div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button class="btn sec" onclick="quickAsk('اقترح لي 3 زوايا فيرال قوية للأسبوع الجاي تناسب أصحاب الأفكار ومديري العمليات في السعودية')">🔥 3 زوايا فيرال</button>
          <button class="btn sec" onclick="quickAsk('كيف أرفع نسبة الحفظ والمشاركة الخاصة في فيديوهات الشورتس على تيك توك وX؟')">📈 رفع المشاركات</button>
        </div>
      </div>
      <div id="chatBox" class="chat-box"></div>
      <div style="display:flex;gap:10px;">
        <textarea id="chatInput" rows="2" placeholder="اكتب للمشرف الذكي..."></textarea>
        <button id="btnSendChat" class="btn" style="min-width:120px;" onclick="sendChat()">إرسال ↵</button>
      </div>
    </div>
  </div>

  <div id="tab_metrics" class="panel">
    <div class="grid2">
      <div class="card">
        <strong style="color:var(--orange);display:block;margin-bottom:10px;">📝 تسجيل قياس يوم الجمعة الأسبوعي</strong>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;">
          <div><label style="font-size:12px;">رقم الأسبوع (1–13)</label><input id="mWeek" type="number" min="1" max="13" value="1" /></div>
          <div><label style="font-size:12px;">محادثات خاصة جديدة</label><input id="mDms" type="number" min="0" value="0" /></div>
          <div><label style="font-size:12px;">مكالمات تشخيص (20 د)</label><input id="mCalls" type="number" min="0" value="0" /></div>
          <div><label style="font-size:12px;">عروض مكتوبة</label><input id="mProps" type="number" min="0" value="0" /></div>
          <div><label style="font-size:12px;">فرص مدفوعة</label><input id="mWins" type="number" min="0" value="0" /></div>
          <div><label style="font-size:12px;">إكمال أول 3 ثواني %</label><input id="mHold" type="number" step="0.1" value="0" /></div>
          <div><label style="font-size:12px;">مشاركات وحفظ</label><input id="mShares" type="number" min="0" value="0" /></div>
          <div><label style="font-size:12px;">أفضل فيديو (اليوم #)</label><input id="mTopDay" type="number" min="1" max="90" value="1" /></div>
        </div>
        <div style="margin-top:10px;"><label style="font-size:12px;">ماذا تعلّمت هذا الأسبوع؟</label><textarea id="mLearn" rows="3"></textarea></div>
        <button class="btn green" style="margin-top:12px;width:100%;" onclick="saveWeekMetric()">💾 حفظ قياس الأسبوع</button>
      </div>
      <div class="card">
        <strong style="color:var(--teal);display:block;margin-bottom:10px;">📈 سجل الأسابيع</strong>
        <div id="weeksTable"></div>
      </div>
    </div>
  </div>
</div>

<script>
let DATA = null;
let SELECTED_DAY = 1;
let LAST_WS_SIG = '';
let LAST_CHAT_LEN = -1;
let SOCIAL_LOADED = false;
let SELECTED_PF = null;
let LAST_PF_SIG = '';

const PILLAR_AR = {
  before_you_build: 'استوديو الشورتس (35%)',
  agents_no_chaos: 'وكلاء بلا فوضى (30%)',
  idea_on_table: 'فكرة على الطاولة (20%)',
  behind_scenes: 'من الكواليس (15%)',
};
const ST_AR = { planned: 'مخطط', script_ready: 'سكريبت وبوست جاهز', rendering: 'جاري الرندر...', ready: 'فيديو جاهز 9:16', published: 'تم النشر ✅', failed: 'فشل' };
const ROLE_AR = { video_90: '🎬 فيديو (أول 90)', post_90: '✍️ بوست (أول 90)', next_90: '🚀 للـ 3 أشهر القادمة', unassigned: '📦 احتياطي' };

function esc(s) {
  return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}
function switchTab(id, btn) {
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(b => b.classList.remove('active'));
  document.getElementById('tab_' + id).classList.add('active');
  if (btn) btn.classList.add('active');
}
function copyVal(elId, btn) {
  const el = document.getElementById(elId);
  const txt = el ? (el.value !== undefined ? el.value : el.innerText) : '';
  navigator.clipboard.writeText(txt).then(() => {
    const old = btn.textContent;
    btn.textContent = '✅ تم النسخ';
    setTimeout(() => btn.textContent = old, 1400);
  });
}

async function poll() {
  try {
    const r = await fetch('/api/shorts/overview');
    if (!r.ok) return;
    DATA = await r.json();
    render();
  } catch (e) {}
}

function render() {
  if (!DATA || !DATA.db_alive) return;
  const w = DATA.worker || {};
  const wBox = document.getElementById('liveWorker');
  if (w.busy || (w.logs && w.logs.length) || w.last_error) {
    wBox.style.display = 'block';
    document.getElementById('workerTask').textContent = w.busy ? ('⏳ ' + w.task) : '✅ آخر عملية للعامل';
    document.getElementById('workerErr').textContent = w.last_error ? ('⚠️ ' + w.last_error) : '';
    document.getElementById('workerLogs').textContent = (w.logs || []).join('\n');
  } else {
    wBox.style.display = 'none';
  }

  const k = DATA.kpi || {};
  const tb = (DATA.topic_brain && DATA.topic_brain.counts) || {};
  document.getElementById('kpiGrid').innerHTML = `
    <div class="kpi"><div class="lbl">مكتبة المواضيع الأساسية</div><div class="val">${tb.total || 0}</div><div class="sub">90 فيديو + 90 بوست مفروزين بذكاء</div></div>
    <div class="kpi"><div class="lbl">فيديوهات جاهزة (9:16)</div><div class="val">${k.ready_videos || 0} / 90</div><div class="sub">${k.scripted_days || 0} يوم بسكريبت وبوستات جاهزة</div></div>
    <div class="kpi"><div class="lbl">موضوعات الـ 3 أشهر القادمة</div><div class="val">${tb.next_90 || 0}</div><div class="sub">تتجدد يومياً مع التعلم والرادار</div></div>
    <div class="kpi"><div class="lbl">محادثات خاصة / مكالمات</div><div class="val">${k.private_dms || 0} / ${k.diagnostic_calls || 0}</div><div class="sub">الهدف: 60 محادثة • 10 مكالمات</div></div>
  `;

  renderDayList();
  renderDayWorkspace();
  renderPortfolio();
  renderTopicBank();
  renderNext90();
  renderSocialRadar();
  renderChat();
  renderWeeks();
}

function renderDayList() {
  const flt = document.getElementById('pillarFilter').value;
  const days = (DATA.days || []).filter(d => flt === 'all' || d.pillar === flt);
  document.getElementById('dayList').innerHTML = days.map(d => {
    const cls = d.day_num === SELECTED_DAY ? 'day-item sel' : 'day-item';
    const bCls = (d.status === 'ready' || d.status === 'published') ? 'ok' : (d.status === 'script_ready' ? 'warn' : '');
    return `<div class="${cls}" onclick="selectDay(${d.day_num})">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
        <strong>اليوم ${d.day_num} • ${esc(d.day_of_week)}</strong>
        <span class="badge ${bCls}">${esc(ST_AR[d.status] || d.status)}</span>
      </div>
      <div style="font-size:13px;margin-top:4px;color:#FFF;">🎬 ${esc(d.title_ar)}</div>
      ${d.post_topic_title ? `<div style="font-size:11px;color:var(--teal);margin-top:3px;">✍️ بوست: ${esc(d.post_topic_title.slice(0, 62))}</div>` : ''}
    </div>`;
  }).join('');
}

function selectDay(n) {
  SELECTED_DAY = n;
  LAST_WS_SIG = '';
  renderDayList();
  renderDayWorkspace();
}

function renderDayWorkspace() {
  const d = (DATA.days || []).find(x => x.day_num === SELECTED_DAY);
  if (!d) return;
  const w = DATA.worker || {};
  const sig = JSON.stringify([d.day_num, d.status, d.video_path, d.updated_at, d.post_topic_title, !!w.busy]);
  if (sig === LAST_WS_SIG) return;
  LAST_WS_SIG = sig;

  const sc = d.script_json || {};
  const beats = sc.beats || [];
  const pp = d.platform_posts_json || {};
  const fbPost = pp.facebook_post || d.post_text || '';
  const xPost = pp.x_post || '';
  const xThread = Array.isArray(pp.x_thread) && pp.x_thread.length ? pp.x_thread : (Array.isArray(d.x_thread_json) ? d.x_thread_json : []);
  const ttCap = pp.tiktok_caption || '';

  const videoBlock = d.video_path ? `
    <div style="margin-top:14px;display:grid;grid-template-columns:270px 1fr;gap:16px;align-items:start;">
      <div>
        <video controls preload="metadata" style="width:100%;border-radius:14px;background:#000;border:2px solid var(--orange);" src="/api/shorts/media?path=${encodeURIComponent(d.video_path)}"></video>
        <div style="display:flex;gap:8px;margin-top:8px;">
          <a class="btn teal" style="text-decoration:none;flex:1;text-align:center;" href="/api/shorts/media?path=${encodeURIComponent(d.video_path)}&download=1">⬇️ تحميل MP4</a>
          <button class="btn green" onclick="markPublished(${d.day_num})">✅ تم النشر</button>
        </div>
      </div>
      <div class="card" style="margin:0;background:#07191C;">
        <strong style="color:var(--teal);display:block;margin-bottom:8px;">✅ فحص ما قبل النشر</strong>
        <div style="font-size:13px;line-height:1.9;color:#D5E5E7;">
          • أول 3 ثوانٍ خطاف مفهوم بدون صوت<br/>
          • شخصية المذيع الموحّدة (بدون نظارة، عيون خضراء #1F8A5B، بترولي #0E3A40)<br/>
          • خاتمة المتابعة + إيميل الخدمات إيميل الخدمات الرسمي (من .env)<br/>
          • وسم «تجريبي» واضح للنماذج التجريبية وبلا أرقام وهمية
        </div>
      </div>
    </div>` : '';

  document.getElementById('dayWorkspace').innerHTML = `
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
        <div>
          <span class="badge warn">اليوم #${d.day_num} • ${esc(d.day_of_week)} (${esc(d.format_type)})</span>
          <span class="badge" style="margin-right:6px;">${esc(PILLAR_AR[d.pillar] || d.pillar)}</span>
          ${d.is_experimental ? '<span class="badge" style="background:#7F1D1D;color:#FECACA;">🧪 مثال تجريبي</span>' : ''}
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn" ${w.busy ? 'disabled' : ''} onclick="genDayScript(${d.day_num})">🧠 ${beats.length ? 'إعادة التوليد + بوستات الـ 3 منصات' : 'توليد سكريبت + بوستات الـ 3 منصات'}</button>
          <button class="btn green" ${(!beats.length || w.busy) ? 'disabled' : ''} onclick="renderDay(${d.day_num}, '720p')">⚡ معاينة 720p</button>
          <button class="btn teal" ${(!beats.length || w.busy) ? 'disabled' : ''} onclick="renderDay(${d.day_num}, '1080p')">🎬 رندر 1080×1920</button>
          <button class="btn sec" ${w.busy ? 'disabled' : ''} onclick="genDayPostsOnly(${d.day_num})">✍️ توليد البوستات فقط</button>
          <button class="btn sec" onclick="document.getElementById('dayPostsSection')?.scrollIntoView({behavior:'smooth',block:'start'})">📋 عرض البوستات</button>
        </div>
      </div>

      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px;">
        <div>
          <label style="font-size:12px;color:var(--orange);">🎬 موضوع الفيديو العمودي (60 ثانية)</label>
          <input id="edTitle" value="${esc(d.title_ar)}" />
        </div>
        <div>
          <label style="font-size:12px;color:var(--teal);">✍️ موضوع البوست الكتابي المخصص لهذا اليوم</label>
          <input readonly value="${esc(d.post_topic_title || d.title_ar)}" />
        </div>
      </div>

      <div style="margin-bottom:10px;">
        <label style="font-size:12px;color:var(--muted);">توجيه اختياري للمشرف الذكي قبل التوليد</label>
        <input id="genDir" placeholder="اتركه فارغاً أو اكتب توجيهك هنا..." />
      </div>

      ${d.viral_notes ? `<div style="background:rgba(228,99,43,0.14);border:1px solid rgba(228,99,43,0.4);border-radius:10px;padding:9px 12px;font-size:12px;color:#FDE68A;margin-bottom:10px;">🔥 تحليل الفيرال: ${esc(d.viral_notes)}</div>` : ''}
      ${videoBlock}

      <div style="margin-top:16px;">
        <strong style="color:var(--orange);display:block;margin-bottom:8px;">📜 لقطات سكريبت الفيديو (${beats.length} لقطات • هوك + حوار + حل + متابعة وإيميل)</strong>
        ${beats.length ? beats.map((b, i) => `
          <div class="beat-row">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;gap:6px;flex-wrap:wrap;">
              <span class="badge">${i+1}. ${esc(b.type)} • ${esc(b.speaker)} • ${esc(b.expression)}</span>
              <span style="font-size:12px;color:var(--orange);">${esc(b.on_screen || b.title || '')}</span>
            </div>
            <div style="font-size:14px;color:#FFF;line-height:1.6;">${esc(b.spoken || '')}</div>
            ${(b.steps || b.points) ? `<div style="font-size:12px;color:var(--teal);margin-top:4px;">• ${(b.steps || b.points).map(esc).join('  |  ')}</div>` : ''}
          </div>`).join('') : '<p style="color:var(--muted);">اضغط «توليد سكريبت + بوستات الـ 3 منصات» ليجهز لك المشرف الذكي كل محتوى اليوم بلهجة سعودية بيضاء.</p>'}
      </div>

      <div id="dayPostsSection" style="margin-top:18px;border-top:1px solid var(--border);padding-top:14px;">
        <strong style="color:var(--teal);font-size:15px;">📋 البوستات الجاهزة للنسخ واللصق الفوري لكل منصة</strong>
        <div class="plat-grid">
          <div class="plat-card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
              <strong style="color:#60A5FA;">📘 بوست Facebook (متكامل)</strong>
              <div style="display:flex;gap:5px;">
                <button class="btn sec" style="padding:4px 9px;font-size:11px;" onclick="copyVal('edPost', this)">📋 نسخ</button>
                <button class="btn sec" style="padding:4px 9px;font-size:11px;" onclick="saveDayEdits(${d.day_num})">💾 حفظ</button>
              </div>
            </div>
            <textarea id="edPost" rows="8">${esc(fbPost)}</textarea>
          </div>

          <div class="plat-card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
              <strong style="color:#FDF7EE;">✖️ بوست X السريع (Viral)</strong>
              <button class="btn sec" style="padding:4px 9px;font-size:11px;" onclick="copyVal('xPostBox', this)">📋 نسخ</button>
            </div>
            <textarea id="xPostBox" rows="4" readonly>${esc(xPost || 'اضغط «توليد سكريبت + بوستات الـ 3 منصات» لتوليد بوست X الفيرال.')}</textarea>
            <div style="display:flex;justify-content:space-between;align-items:center;margin:10px 0 6px;">
              <strong style="color:#93C5FD;font-size:13px;">🧵 ثريد X (${xThread.length} تغريدات)</strong>
              <button class="btn sec" style="padding:4px 9px;font-size:11px;" onclick="copyVal('xThreadBox', this)">📋 نسخ الثريد</button>
            </div>
            <textarea id="xThreadBox" rows="4" readonly>${esc(xThread.map((t, i) => (i+1) + '/ ' + t).join('\n\n'))}</textarea>
          </div>

          <div class="plat-card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
              <strong style="color:#F472B6;">🎵 كابشن TikTok (جاهز مع الفيديو)</strong>
              <button class="btn sec" style="padding:4px 9px;font-size:11px;" onclick="copyVal('ttCapBox', this)">📋 نسخ</button>
            </div>
            <textarea id="ttCapBox" rows="6" readonly>${esc(ttCap || 'اضغط «توليد سكريبت + بوستات الـ 3 منصات» لتوليد كابشن TikTok.')}</textarea>
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderTopicBank() {
  const tb = DATA.topic_brain || {};
  const c = tb.counts || {};
  document.getElementById('bankCountsLine').textContent =
    `الإجمالي: ${c.total || 0} موضوع | 🎬 فيديو أول 90: ${c.video_90 || 0} | ✍️ بوست أول 90: ${c.post_90 || 0} | 🚀 الـ 3 أشهر القادمة: ${c.next_90 || 0} | 📦 احتياطي: ${c.unassigned || 0}`;
  const flt = document.getElementById('bankRoleFilter').value;
  const rows = (tb.bank || []).filter(x => flt === 'all' || x.assigned_role === flt);
  document.getElementById('topicBankTable').innerHTML = `<table><thead><tr><th>#</th><th>الدور واليوم</th><th>المحور</th><th>الموضوع والخطاف</th><th>المصدر</th><th>التقييم</th></tr></thead><tbody>` +
    rows.slice(0, 300).map(r => `<tr>
      <td>${r.id}</td>
      <td><span class="badge ${r.assigned_role === 'video_90' ? 'warn' : (r.assigned_role === 'post_90' ? 'ok' : (r.assigned_role === 'next_90' ? 'blue' : ''))}">${esc(ROLE_AR[r.assigned_role] || r.assigned_role)}${r.assigned_day ? (' • يوم ' + r.assigned_day) : ''}</span></td>
      <td style="font-size:12px;">${esc(PILLAR_AR[r.pillar] || r.pillar)}</td>
      <td><strong>${esc(r.title)}</strong>${r.hook && r.hook !== r.title ? `<div style="font-size:12px;color:var(--muted);margin-top:2px;">${esc(r.hook)}</div>` : ''}</td>
      <td style="font-size:11px;color:var(--muted);">${esc(r.source)} ${r.angle ? ('• ' + esc(r.angle)) : ''}</td>
      <td><strong>${r.base_score}/20</strong></td>
    </tr>`).join('') + `</tbody></table>`;
}

function renderNext90() {
  const ntopics = (DATA.topic_brain && DATA.topic_brain.next90_topics) || [];
  document.getElementById('next90TopicsTable').innerHTML = ntopics.length ? `<table><thead><tr><th>#</th><th>الصيغة</th><th>المحور</th><th>الموضوع والخطاف المقترح للـ 3 أشهر القادمة</th><th>سبب الاقتراح والتعلم</th></tr></thead><tbody>` +
    ntopics.map((t, idx) => `<tr>
      <td>${idx + 1}</td>
      <td><span class="badge ${t.recommended_format === 'video' ? 'warn' : 'ok'}">${t.recommended_format === 'video' ? '🎬 فيديو' : '✍️ بوست'}</span>${t.inspired_by_day ? `<div style="font-size:10px;color:var(--teal);margin-top:3px;">من يوم #${t.inspired_by_day}</div>` : ''}</td>
      <td style="font-size:12px;">${esc(PILLAR_AR[t.pillar] || t.pillar)}</td>
      <td><strong>${esc(t.title)}</strong>${t.hook && t.hook !== t.title ? `<div style="font-size:12px;color:var(--muted);">${esc(t.hook)}</div>` : ''}</td>
      <td style="font-size:12px;color:#D5E5E7;">${esc(t.rationale || '')}</td>
    </tr>`).join('') + `</tbody></table>` : '<p style="color:var(--muted);">لا توجد اقتراحات بعد.</p>';

  const s = DATA.next90_strategy || {};
  document.getElementById('next90Meta').textContent = `الإصدار v${s.version || 1} • آخر تحديث: ${DATA.next90_updated_at || 'اليوم'}`;
  const block = (title, arr, col) => (arr && arr.length) ? `
    <div style="background:#07191C;border:1px solid var(--border);border-radius:12px;padding:12px;margin-bottom:10px;">
      <strong style="color:${col};display:block;margin-bottom:6px;">${title}</strong>
      <ul style="margin:0;padding-right:18px;line-height:1.7;font-size:13px;">${arr.map(x => `<li>${esc(x)}</li>`).join('')}</ul>
    </div>` : '';
  document.getElementById('next90Body').innerHTML = `
    <div style="background:rgba(46,230,197,0.08);border:1px solid rgba(46,230,197,0.35);border-radius:12px;padding:12px;margin-bottom:12px;line-height:1.7;">
      <strong style="color:var(--teal);">📌 الرؤية التنفيذية:</strong><br/>${esc(s.summary || '')}
    </div>
    ${block('🏆 المحاور الرابحة للتوسّع فيها', s.winning_pillars_to_double_down, '#E4632B')}
    ${block('🔥 الأنماط الفيرال المكتشفة', s.viral_patterns_detected, '#2EE6C5')}
    ${block('💼 تطوير العرض ومسار التحويل', s.offer_and_funnel_upgrades, '#FBBF24')}
    ${block('💡 أقوى 5 أفكار فيرال مقترحة', s.top_5_viral_ideas_next90, '#A7F3D0')}
  `;
}

function renderSocialRadar() {
  const sr = DATA.social_radar || {};
  const acc = sr.accounts || {};
  if (!SOCIAL_LOADED) {
    SOCIAL_LOADED = true;
    document.getElementById('accX').value = acc.x_url || '';
    document.getElementById('accTikTok').value = acc.tiktok_url || '';
    document.getElementById('accFb').value = acc.facebook_url || '';
  }
  const lat = sr.latest;
  const box = document.getElementById('socialAnalysisBox');
  if (!lat) {
    box.innerHTML = '<p style="color:var(--muted);">روابطك الـ 3 محفوظة وجاهزة — اضغط <strong>«🔍 حلّل أداء الـ 3 منصات اليوم»</strong> لبدء أول قراءة يومية لتفضيلات الجمهور.</p>';
    return;
  }
  const ai = lat.ai_analysis_json || {};
  const raw = lat.raw_data_json || {};
  const tt = raw.tiktok || {};
  const lst = (t, arr, col) => (arr && arr.length) ? `<div style="margin-bottom:10px;"><strong style="color:${col};">${t}</strong><ul style="margin:4px 0 0;padding-right:18px;line-height:1.7;font-size:13px;">${arr.map(x => `<li>${esc(x)}</li>`).join('')}</ul></div>` : '';
  box.innerHTML = `
    <div style="font-size:12px;color:var(--muted);margin-bottom:10px;">
      📅 آخر فحص: <strong>${esc(lat.snapshot_date)}</strong> • TikTok: <span class="badge">${esc(tt.status || '—')} (${tt.count || 0} فيديو)</span> • X: <span class="badge">${esc((raw.x && raw.x.status) || '—')}</span> • FB: <span class="badge">${esc((raw.facebook && raw.facebook.status) || '—')}</span>
    </div>
    ${lst('❤️ تفضيلات الجمهور المكتشفة', ai.audience_preferences, '#2EE6C5')}
    ${lst('🔥 أقوى الزوايا تفاعلاً', ai.top_performing_angles, '#E4632B')}
    ${lst('🛠️ نقاط تحتاج تحسين', ai.weak_spots_to_fix, '#FCA5A5')}
    ${lst('🧪 3 مواضيع نقترح اختبارها فوراً', ai.next_3_topics_to_test, '#A7F3D0')}
    ${ai.recommended_tone_tweaks ? `<div style="background:#07191C;border:1px solid var(--border);border-radius:10px;padding:10px;font-size:13px;"><strong style="color:#FBBF24;">🎙️ توصية اللهجة والأسلوب:</strong> ${esc(ai.recommended_tone_tweaks)}</div>` : ''}
  `;
}

function renderChat() {
  const msgs = DATA.chat || [];
  if (msgs.length === LAST_CHAT_LEN) return;
  LAST_CHAT_LEN = msgs.length;
  const box = document.getElementById('chatBox');
  box.innerHTML = msgs.map(m => `<div class="msg ${m.role}"><div style="font-size:11px;color:var(--orange);margin-bottom:4px;font-weight:800;">${m.role === 'user' ? 'أنت (فتحي)' : '🧠 المشرف الذكي'}</div>${esc(m.content)}</div>`).join('');
  box.scrollTop = box.scrollHeight;
}

function renderWeeks() {
  const ws = DATA.weeks || [];
  document.getElementById('weeksTable').innerHTML = ws.length ? `<table><thead><tr><th>الأسبوع</th><th>محادثات</th><th>مكالمات</th><th>إكمال 3ث</th><th>حفظ/مشاركة</th><th>التعلّم</th></tr></thead><tbody>` +
    ws.map(w => `<tr><td>#${w.week_num}</td><td>${w.private_dms}</td><td>${w.diagnostic_calls}</td><td>${w.hold_3s_pct}%</td><td>${w.shares_saves}</td><td style="color:var(--muted);">${esc(w.learnings)}</td></tr>`).join('') + `</tbody></table>` : '<p style="color:var(--muted);">لم يُسجّل قياس أسبوعي بعد.</p>';
}

async function genDayPostsOnly(dayNum) {
  const dir = (document.getElementById('genDir')?.value || '').trim();
  const r = await fetch(`/api/shorts/days/${dayNum}/generate-posts`, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({direction: dir})
  });
  const d = await r.json();
  if (!r.ok) { alert(d.detail || 'تعذر توليد البوستات'); return; }
  document.getElementById('dayPostsSection')?.scrollIntoView({behavior: 'smooth', block: 'start'});
}
async function genDayScript(dayNum) {
  const dir = (document.getElementById('genDir') || {}).value || '';
  const r = await fetch(`/api/shorts/days/${dayNum}/generate`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({direction: dir})});
  const d = await r.json();
  if (!r.ok) alert(d.detail || 'تعذر البدء');
  poll();
}
async function renderDay(dayNum, res) {
  const r = await fetch(`/api/shorts/days/${dayNum}/render?res=${res}`, {method:'POST'});
  const d = await r.json();
  if (!r.ok) alert(d.detail || 'تعذر بدء الرندر');
  poll();
}
async function saveDayEdits(dayNum) {
  const title_ar = document.getElementById('edTitle').value;
  const post_text = document.getElementById('edPost').value;
  const r = await fetch(`/api/shorts/days/${dayNum}/save`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({title_ar, post_text})});
  if (r.ok) { alert('✅ تم حفظ التعديلات'); LAST_WS_SIG = ''; poll(); }
}
async function markPublished(dayNum) {
  await fetch(`/api/shorts/days/${dayNum}/save`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({status: 'published'})});
  LAST_WS_SIG = ''; poll();
}
async function submitManualTopics() {
  const lines_text = document.getElementById('addTopicsText').value;
  const pillar = document.getElementById('addTopicPillar').value;
  const r = await fetch('/api/shorts/topics/add', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({lines_text, pillar})});
  const d = await r.json();
  alert(`تمت إضافة ${d.inserted || 0} موضوعاً — الإجمالي الآن: ${d.total_in_bank || 0}`);
  document.getElementById('addTopicsText').value = '';
  poll();
}
async function runSmartCurate() {
  const btn = document.getElementById('btnCurate');
  btn.disabled = true; btn.textContent = '⏳ جاري الفرز الذكي...';
  try {
    const r = await fetch('/api/shorts/topics/curate?preserve_ready=true', {method:'POST'});
    const d = await r.json();
    alert(d.ok ? `✅ تم الفرز الذكي: ${d.assigned_videos} فيديو + ${d.assigned_posts} بوست\n${d.rationale || ''}` : (d.detail || 'خطأ'));
    LAST_WS_SIG = ''; await poll();
  } finally {
    btn.disabled = false; btn.textContent = '🧠 إعادة الفرز الذكي (90 فيديو + 90 بوست)';
  }
}
async function saveSocialAccounts() {
  const payload = {
    x_url: document.getElementById('accX').value,
    tiktok_url: document.getElementById('accTikTok').value,
    facebook_url: document.getElementById('accFb').value,
  };
  const r = await fetch('/api/shorts/social/accounts', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)});
  if (r.ok) { alert('✅ تم حفظ روابط الـ 3 منصات'); poll(); }
}
async function runSocialRadar() {
  const btn = document.getElementById('btnSocialRun');
  btn.disabled = true; btn.textContent = '⏳ جاري فحص وتحليل المنصات...';
  try {
    const manual_notes = document.getElementById('socialManualNotes').value;
    const r = await fetch('/api/shorts/social/analyze', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({manual_notes})});
    const d = await r.json();
    if (!r.ok) alert(d.detail || 'تعذر التحليل');
    else { alert('✅ اكتمل التحليل اليومي للمنصات الـ 3 وتم ربطه بعقل المشرف الذكي!'); await poll(); }
  } finally { btn.disabled = false; btn.textContent = '🔍 حلّل أداء الـ 3 منصات اليوم'; }
}
function quickAsk(txt) { document.getElementById('chatInput').value = txt; sendChat(); }
async function sendChat() {
  const inp = document.getElementById('chatInput');
  const msg = inp.value.trim();
  if (!msg) return;
  const btn = document.getElementById('btnSendChat');
  btn.disabled = true; btn.textContent = '⏳ يفكر...';
  try {
    const r = await fetch('/api/shorts/chat', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({message: msg, active_day: SELECTED_DAY})});
    const d = await r.json();
    if (!r.ok) alert(d.detail || 'حدث خطأ');
    else { inp.value = ''; LAST_CHAT_LEN = -1; await poll(); }
  } finally { btn.disabled = false; btn.textContent = 'إرسال ↵'; }
}
async function evolveNext90() {
  const btn = document.getElementById('btnEvolve');
  const focus = document.getElementById('evolveFocus').value.trim();
  btn.disabled = true; btn.textContent = '⏳ يحدّث...';
  try {
    const r = await fetch('/api/shorts/next90/evolve', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({focus})});
    const d = await r.json();
    if (!r.ok) alert(d.detail || 'تعذر التحديث');
    else { alert('✨ تم تحديث الاستراتيجية المقترحة للـ 90 يوم التالية!'); await poll(); }
  } finally { btn.disabled = false; btn.textContent = '✨ حدّث الاستراتيجية الآن'; }
}
async function saveWeekMetric() {
  const payload = {
    week_num: parseInt(document.getElementById('mWeek').value || '1', 10),
    private_dms: parseInt(document.getElementById('mDms').value || '0', 10),
    diagnostic_calls: parseInt(document.getElementById('mCalls').value || '0', 10),
    written_proposals: parseInt(document.getElementById('mProps').value || '0', 10),
    paid_wins: parseInt(document.getElementById('mWins').value || '0', 10),
    hold_3s_pct: parseFloat(document.getElementById('mHold').value || '0'),
    shares_saves: parseInt(document.getElementById('mShares').value || '0', 10),
    top_video_day: parseInt(document.getElementById('mTopDay').value || '1', 10),
    learnings: document.getElementById('mLearn').value || '',
  };
  const r = await fetch('/api/shorts/metrics', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)});
  if (r.ok) { alert('✅ تم حفظ قياس الأسبوع!'); poll(); }
}


function renderPortfolio() {
  const list = DATA.portfolio_projects || [];
  if (!SELECTED_PF && list.length) SELECTED_PF = list[0].id;
  if (SELECTED_PF && !list.some(p => p.id === SELECTED_PF)) SELECTED_PF = list.length ? list[0].id : null;

  document.getElementById('pfList').innerHTML = list.length ? list.map(p => {
    const cls = p.id === SELECTED_PF ? 'day-item sel' : 'day-item';
    const bCls = p.status === 'ready' ? 'ok' : (p.status === 'script_ready' ? 'warn' : '');
    const mCnt = (p.media_items_json || []).length;
    return `<div class="${cls}" onclick="selectPortfolio(${p.id})">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;">
        <strong>#${p.id} • ${esc(p.project_name)}</strong>
        <span class="badge ${bCls}">${esc(ST_AR[p.status] || p.status)}</span>
      </div>
      <div style="font-size:11px;color:var(--muted);margin-top:3px;">${esc(p.project_type)} • ${mCnt} ملفات مرفوعة ${p.is_experimental ? '• 🧪 تجريبي' : ''}</div>
    </div>`;
  }).join('') : '<p style="color:var(--muted);font-size:13px;">أنشئ أول مشروع لك من النموذج بالأعلى وارفع صوره ومقاطعه القصيرة (3–5ث).</p>';

  const p = list.find(x => x.id === SELECTED_PF);
  const ws = document.getElementById('pfWorkspace');
  if (!p) {
    LAST_PF_SIG = 'empty';
    ws.innerHTML = '<div class="card"><p style="color:var(--muted);">اختر مشروعاً من القائمة أو أضف مشروعاً جديداً للبدء في إنتاج فيديو معرض الأعمال التسويقي الخاص بك.</p></div>';
    return;
  }

  const w = DATA.worker || {};
  const sig = JSON.stringify([p.id, p.status, p.video_path, p.updated_at_str, (p.media_items_json || []).length, !!w.busy]);
  if (sig === LAST_PF_SIG) return;
  LAST_PF_SIG = sig;

  const media = p.media_items_json || [];
  const sc = p.script_json || {};
  const beats = sc.beats || [];
  const pp = p.platform_posts_json || {};
  const xThread = Array.isArray(pp.x_thread) ? pp.x_thread : [];

  const mediaGallery = media.length ? `
    <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(175px,1fr));gap:10px;margin-top:12px;">
      ${media.map(m => `
        <div style="background:#07191C;border:1px solid var(--border);border-radius:10px;padding:8px;">
          ${m.kind === 'video'
            ? `<video controls preload="metadata" style="width:100%;height:110px;object-fit:cover;border-radius:8px;background:#000;" src="/api/shorts/media?path=${encodeURIComponent(m.path)}"></video>`
            : `<img style="width:100%;height:110px;object-fit:cover;border-radius:8px;display:block;" src="/api/shorts/media?path=${encodeURIComponent(m.path)}" />`}
          <div style="font-size:12px;margin-top:6px;color:#FFF;font-weight:700;">${esc(m.caption || m.file_name)}</div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-top:4px;">
            <span class="badge">${m.kind === 'video' ? ('🎬 ' + (m.duration_sec || 4) + 'ث') : '🖼️ صورة'}</span>
            <button class="btn sec" style="padding:3px 7px;font-size:11px;color:#FCA5A5;" onclick="deletePortfolioMedia(${p.id}, '${esc(m.id)}')">🗑️</button>
          </div>
        </div>`).join('')}
    </div>` : '<p style="color:var(--muted);font-size:12px;margin-top:8px;">لم ترفع صوراً أو مقاطع قصيرة بعد — ارفع لقطات الشاشة أو مقاطع 3–5 ثواني ليتم دمجها مباشرة داخل الفيديو.</p>';

  const videoBlock = p.video_path ? `
    <div style="margin-top:14px;display:grid;grid-template-columns:270px 1fr;gap:16px;align-items:start;">
      <div>
        <video controls preload="metadata" style="width:100%;border-radius:14px;background:#000;border:2px solid var(--orange);" src="/api/shorts/media?path=${encodeURIComponent(p.video_path)}"></video>
        <a class="btn teal" style="display:block;text-align:center;text-decoration:none;margin-top:8px;" href="/api/shorts/media?path=${encodeURIComponent(p.video_path)}&download=1">⬇️ تحميل فيديو معرض الأعمال MP4</a>
      </div>
      <div class="card" style="margin:0;background:#07191C;">
        <strong style="color:var(--teal);display:block;margin-bottom:8px;">💼 جاهز للنشر التسويقي</strong>
        <div style="font-size:13px;line-height:1.9;color:#D5E5E7;">
          • نبرة تسويق B2B سعودية بيضاء واثقة<br/>
          • دمج صورك ومقاطعك القصيرة حيّة داخل شاشة العرض<br/>
          • شخصية استوديو الشورتس الموحّدة تشرح وتقنع أسفل العرض<br/>
          • خاتمة متابعة الصفحة + إيميل الخدمات إيميل الخدمات الرسمي (من .env)
        </div>
      </div>
    </div>` : '';

  ws.innerHTML = `
    <div class="card">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px;">
        <div>
          <strong style="font-size:18px;color:var(--orange);">💼 ${esc(p.project_name)}</strong>
          <span class="badge" style="margin-right:6px;">${esc(p.project_type)}</span>
          ${p.is_experimental ? '<span class="badge" style="background:#7F1D1D;color:#FECACA;">🧪 نسخة تجريبية</span>' : ''}
        </div>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn" ${w.busy ? 'disabled' : ''} onclick="genPortfolioScript(${p.id})">🧠 ${beats.length ? 'إعادة توليد السكريبت التسويقي' : 'توليد السكريبت التسويقي + البوستات'}</button>
          <button class="btn green" ${(!beats.length || w.busy) ? 'disabled' : ''} onclick="renderPortfolioVideo(${p.id}, '720p')">⚡ معاينة 720p</button>
          <button class="btn teal" ${(!beats.length || w.busy) ? 'disabled' : ''} onclick="renderPortfolioVideo(${p.id}, '1080p')">🎬 رندر 1080×1920</button>
        </div>
      </div>

      <div style="font-size:13px;color:var(--muted);margin-bottom:12px;line-height:1.7;">
        <strong>المشكلة:</strong> ${esc(p.problem_solved || '—')} &nbsp;|&nbsp; <strong>الميزات:</strong> ${esc(p.key_features || '—')}<br/>
        <strong>الدليل:</strong> ${esc(p.proof_notes || '—')} &nbsp;|&nbsp; <strong>العرض:</strong> ${esc(p.cta_offer || '—')}
      </div>

      <div style="background:#07191C;border:1px dashed var(--teal);border-radius:12px;padding:12px;margin-bottom:12px;">
        <strong style="color:var(--teal);display:block;margin-bottom:8px;">📤 رفع صور ولقطات قصيرة (3–5 ثواني) للمشروع</strong>
        <div style="display:grid;grid-template-columns:1fr 1fr auto;gap:8px;align-items:center;">
          <input id="pfMediaFile" type="file" accept="image/*,video/*" multiple />
          <input id="pfMediaCaption" placeholder="وصف مختصر للقطة (مثلاً: لوحة التحكم وقت التشغيل)" />
          <button id="btnPfUp" class="btn green" onclick="uploadPortfolioMedia(${p.id})">⬆️ رفع</button>
        </div>
        ${mediaGallery}
      </div>

      <div style="margin-bottom:10px;">
        <label style="font-size:12px;color:var(--muted);">توجيه تسويقي إضافي اختياري قبل توليد السكريبت</label>
        <input id="pfGenDir" placeholder="مثلاً: ركّز على سرعة التنفيذ وتقليل الأخطاء اليدوية لمديري العمليات في الرياض..." />
      </div>

      ${sc.marketing_angle ? `<div style="background:rgba(228,99,43,0.14);border:1px solid rgba(228,99,43,0.4);border-radius:10px;padding:9px 12px;font-size:12px;color:#FDE68A;margin-bottom:10px;">🎯 الزاوية التسويقية: ${esc(sc.marketing_angle)}</div>` : ''}
      ${videoBlock}

      <div style="margin-top:16px;">
        <strong style="color:var(--orange);display:block;margin-bottom:8px;">📜 لقطات فيديو معرض الأعمال (${beats.length} لقطات)</strong>
        ${beats.length ? beats.map((b, i) => `
          <div class="beat-row">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:4px;gap:6px;flex-wrap:wrap;">
              <span class="badge">${i+1}. ${esc(b.type)}${b.media_id ? (' • 📎 ' + esc(b.media_id)) : ''} • ${esc(b.expression || 'happy')}</span>
              <span style="font-size:12px;color:var(--orange);">${esc(b.on_screen || b.title || '')}</span>
            </div>
            <div style="font-size:14px;color:#FFF;line-height:1.6;">${esc(b.spoken || '')}</div>
            ${(b.steps && b.steps.length) ? `<div style="font-size:12px;color:var(--teal);margin-top:4px;">• ${b.steps.map(esc).join('  |  ')}</div>` : ''}
          </div>`).join('') : '<p style="color:var(--muted);">ارفع الصور والمقاطع القصيرة أولاً، ثم اضغط «توليد السكريبت التسويقي + البوستات».</p>'}
      </div>

      ${(pp.facebook_post || pp.x_post) ? `
      <div style="margin-top:16px;border-top:1px solid var(--border);padding-top:14px;">
        <strong style="color:var(--teal);font-size:15px;">📋 البوستات التسويقية الجاهزة للنسخ (معرض الأعمال)</strong>
        <div class="plat-grid">
          <div class="plat-card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
              <strong style="color:#60A5FA;">📘 بوست Facebook التسويقي</strong>
              <button class="btn sec" style="padding:4px 9px;font-size:11px;" onclick="copyVal('pfFbBox', this)">📋 نسخ</button>
            </div>
            <textarea id="pfFbBox" rows="7" readonly>${esc(pp.facebook_post || '')}</textarea>
          </div>
          <div class="plat-card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
              <strong style="color:#FDF7EE;">✖️ بوست X + ثريد دراسة الحالة</strong>
              <button class="btn sec" style="padding:4px 9px;font-size:11px;" onclick="copyVal('pfXBox', this)">📋 نسخ X</button>
            </div>
            <textarea id="pfXBox" rows="3" readonly>${esc(pp.x_post || '')}</textarea>
            <div style="display:flex;justify-content:space-between;align-items:center;margin:8px 0 4px;">
              <strong style="color:#93C5FD;font-size:12px;">🧵 ثريد X (${xThread.length})</strong>
              <button class="btn sec" style="padding:3px 8px;font-size:11px;" onclick="copyVal('pfXThrBox', this)">📋 نسخ الثريد</button>
            </div>
            <textarea id="pfXThrBox" rows="4" readonly>${esc(xThread.map((t, i) => (i+1) + '/ ' + t).join('\n\n'))}</textarea>
          </div>
          <div class="plat-card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
              <strong style="color:#F472B6;">🎵 كابشن TikTok</strong>
              <button class="btn sec" style="padding:4px 9px;font-size:11px;" onclick="copyVal('pfTtBox', this)">📋 نسخ</button>
            </div>
            <textarea id="pfTtBox" rows="6" readonly>${esc(pp.tiktok_caption || '')}</textarea>
          </div>
        </div>
      </div>` : ''}
    </div>
  `;
}

function selectPortfolio(id) {
  SELECTED_PF = id;
  LAST_PF_SIG = '';
  renderPortfolio();
}

async function createPortfolioProject() {
  const payload = {
    project_name: document.getElementById('pfName').value.trim(),
    project_type: document.getElementById('pfType').value.trim(),
    target_audience: document.getElementById('pfAudience').value.trim(),
    problem_solved: document.getElementById('pfProblem').value.trim(),
    key_features: document.getElementById('pfFeatures').value.trim(),
    proof_notes: document.getElementById('pfProof').value.trim(),
    cta_offer: document.getElementById('pfCta').value.trim(),
    is_experimental: document.getElementById('pfExp').checked,
  };
  if (!payload.project_name) { alert('اكتب اسم المشروع أو الأداة أولاً'); return; }
  const r = await fetch('/api/shorts/portfolio/create', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify(payload)});
  const d = await r.json();
  if (!r.ok) { alert(d.detail || 'تعذر إنشاء المشروع'); return; }
  SELECTED_PF = d.project.id;
  LAST_PF_SIG = '';
  document.getElementById('pfName').value = '';
  document.getElementById('pfProblem').value = '';
  document.getElementById('pfFeatures').value = '';
  document.getElementById('pfProof').value = '';
  await poll();
}

async function uploadPortfolioMedia(projId) {
  const inp = document.getElementById('pfMediaFile');
  const cap = (document.getElementById('pfMediaCaption') || {}).value || '';
  if (!inp || !inp.files || !inp.files.length) { alert('اختر صورة أو مقطع فيديو قصير (3–5 ثواني) أولاً'); return; }
  const btn = document.getElementById('btnPfUp');
  btn.disabled = true; btn.textContent = '⏳ يرفع...';
  try {
    let okCnt = 0;
    for (const f of inp.files) {
      const fd = new FormData();
      fd.append('file', f);
      fd.append('caption', inp.files.length === 1 ? cap : (cap || f.name));
      const r = await fetch(`/api/shorts/portfolio/${projId}/upload`, {method:'POST', body: fd});
      if (r.ok) okCnt++;
      else { const d = await r.json(); alert(d.detail || ('فشل رفع ' + f.name)); }
    }
    if (okCnt > 0) { LAST_PF_SIG = ''; await poll(); }
  } finally {
    btn.disabled = false; btn.textContent = '⬆️ رفع';
  }
}

async function deletePortfolioMedia(projId, mediaId) {
  if (!confirm('حذف هذا الملف من المشروع؟')) return;
  const r = await fetch(`/api/shorts/portfolio/${projId}/media/${encodeURIComponent(mediaId)}`, {method:'DELETE'});
  if (r.ok) { LAST_PF_SIG = ''; await poll(); }
}

async function genPortfolioScript(projId) {
  const dir = (document.getElementById('pfGenDir') || {}).value || '';
  const r = await fetch(`/api/shorts/portfolio/${projId}/generate`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({direction: dir})});
  const d = await r.json();
  if (!r.ok) alert(d.detail || 'تعذر البدء');
  poll();
}

async function renderPortfolioVideo(projId, res) {
  const r = await fetch(`/api/shorts/portfolio/${projId}/render?res=${res}`, {method:'POST'});
  const d = await r.json();
  if (!r.ok) alert(d.detail || 'تعذر بدء الرندر');
  poll();
}


let GH_DATA = null;
let GH_SELECTED_IDS = [];

function ghEsc(s) {
  return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

async function pollGhRepos() {
  try {
    const r = await fetch('/api/shorts/github/overview');
    const d = await r.json();
    if (!d.db_alive) return;
    GH_DATA = d;
    renderGhStudio();
  } catch (e) {}
}

function toggleGhPick(id) {
  const idx = GH_SELECTED_IDS.indexOf(id);
  if (idx >= 0) GH_SELECTED_IDS.splice(idx, 1);
  else if (GH_SELECTED_IDS.length < 3) GH_SELECTED_IDS.push(id);
  else alert('يمكن اختيار 3 ريبوهات كحد أقصى لكل شورت.');
  renderGhBank();
}

function renderGhBank() {
  if (!GH_DATA) return;
  const flt = (document.getElementById('ghRepoFilter') || {}).value || 'available';
  const rows = (GH_DATA.repos || []).filter(r => flt === 'all' ? r.status !== 'dismissed' : r.status === flt);
  const cntEl = document.getElementById('ghSelCounter');
  if (cntEl) {
    cntEl.textContent = GH_SELECTED_IDS.length
      ? `تم تحديد ${GH_SELECTED_IDS.length}/3 ريبوهات يدوياً (حدد 3 أو أفرغ التحديد للاختيار الذكي التلقائي)`
      : 'الوضع التلقائي: الذكاء الاصطناعي يختار أقوى 3 ريبوهات (أو حدّد 3 يدوياً من البنك بالأسفل)';
  }
  const el = document.getElementById('ghBankList');
  if (!el) return;
  el.innerHTML = rows.length ? rows.map(r => {
    const sel = GH_SELECTED_IDS.includes(r.id);
    const badge = r.status === 'used' ? '✅ تم شرحه' : '🟢 متاح';
    return `<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;padding:8px 10px;border-radius:10px;background:${sel ? 'rgba(228,99,43,0.22)' : 'rgba(255,255,255,0.04)'};border:1px solid ${sel ? '#E4632B' : 'rgba(255,255,255,0.08)'};">
      <div style="min-width:0;">
        <div style="font-weight:700;font-size:13px;direction:ltr;text-align:left;"><a href="${ghEsc(r.url)}" target="_blank" style="color:#38BDF8;text-decoration:none;">${ghEsc(r.full_name)}</a> ${r.stars ? `<span style="color:#FFD166;">★${r.stars.toLocaleString()}</span>` : ''}</div>
        <div style="font-size:11px;color:#94A3B8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:340px;">${ghEsc(r.ai_summary_ar || r.description || r.category)}</div>
      </div>
      <div style="display:flex;gap:5px;align-items:center;flex-shrink:0;">
        <span style="font-size:11px;color:#CBD5E1;">${badge}</span>
        ${r.status === 'available' ? `<button class="btn sec" style="padding:4px 8px;font-size:11px;" onclick="toggleGhPick(${r.id})">${sel ? '✓ محدد' : 'اختيار'}</button>` : ''}
      </div>
    </div>`;
  }).join('') : '<div style="color:#94A3B8;font-size:13px;">لا توجد ريبوهات في هذا الفلتر.</div>';
}

function renderGhStudio() {
  if (!GH_DATA) return;
  const c = GH_DATA.counts || {};
  const w = GH_DATA.worker || {};
  const logBox = document.getElementById('ghLiveLogBox');
  if (logBox) {
    if (w.busy || (w.logs && w.logs.length) || w.last_error) {
      logBox.style.display = 'block';
      const NL = String.fromCharCode(10);
      const lines = (w.logs || []).slice(-14);
      logBox.textContent = (w.busy ? ('⚡ ' + w.task + NL) : '') + lines.join(NL) + (w.last_error ? (NL + '❌ ' + w.last_error) : '');
      if (w.busy) ghShowStatus('⚡ شغال الآن: ' + w.task, false);
      else if (w.last_error) ghShowStatus('❌ ' + w.last_error, true);
    } else {
      logBox.style.display = 'none';
    }
  }
  const bar = document.getElementById('ghStatsBar');
  if (bar) {
    bar.textContent = `متاح في البنك: ${c.available || 0} ريبو • اقتراحات الرادار: ${c.suggested || 0} • تم شرحه: ${c.used || 0} • شورتات جاهزة: ${c.ready_episodes || 0}/${c.total_episodes || 0}`;
  }
  const rmeta = document.getElementById('ghRadarMeta');
  if (rmeta) {
    rmeta.textContent = GH_DATA.last_radar
      ? `آخر فحص: ${GH_DATA.last_radar.run_date} — ${GH_DATA.last_radar.summary_ar || ''}`
      : 'لم يتم تشغيل فحص الرادار بعد.';
  }
  const sug = (GH_DATA.repos || []).filter(r => r.status === 'suggested');
  const sugBox = document.getElementById('ghSuggestedBox');
  if (sugBox) {
    sugBox.innerHTML = sug.length ? sug.map(r => `
      <div style="background:rgba(15,23,42,0.72);border:1px solid rgba(46,230,197,0.35);border-radius:12px;padding:10px;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:4px;">
          <a href="${ghEsc(r.url)}" target="_blank" style="color:#2EE6C5;font-weight:800;font-size:13px;direction:ltr;text-decoration:none;">${ghEsc(r.full_name)}</a>
          <span style="color:#FFD166;font-weight:800;font-size:12px;">★${Number(r.stars||0).toLocaleString()}</span>
        </div>
        <div style="font-size:12px;color:#E2E8F0;margin-bottom:4px;">${ghEsc(r.ai_summary_ar || r.description)}</div>
        <div style="font-size:11px;color:#94A3B8;margin-bottom:8px;">💡 ${ghEsc(r.ai_why_ar || '')}</div>
        <div style="display:flex;gap:6px;">
          <button class="btn" style="padding:4px 10px;font-size:12px;" onclick="ghSetRepoStatus(${r.id},'available')">➕ أضف لقائمتنا</button>
          <button class="btn sec" style="padding:4px 10px;font-size:12px;" onclick="ghSetRepoStatus(${r.id},'dismissed')">✖ تجاهل</button>
        </div>
      </div>
    `).join('') : '<div style="color:#94A3B8;font-size:13px;">لا توجد اقتراحات معلّقة — اضغط «📡 رادار اليوم» لفحص أقوى 10 ريبوهات AI Agents جديدة.</div>';
  }

  const epEl = document.getElementById('ghEpisodesList');
  const eps = GH_DATA.episodes || [];
  if (epEl) {
    epEl.innerHTML = eps.length ? eps.map(ep => {
      const vidUrl = ep.video_path ? `/api/shorts/media?path=${encodeURIComponent(ep.video_path)}` : '';
      const posts = ep.social_posts || {};
      const allPostsTxt = [posts.tiktok_caption, posts.x_post, posts.facebook_post].filter(Boolean).join('\n---\n');
      return `<div style="background:rgba(15,23,42,0.68);border:1px solid rgba(255,255,255,0.1);border-radius:12px;padding:12px;margin-bottom:10px;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;">
          <strong>#${ep.episode_num} — ${ghEsc(ep.title_ar)}</strong>
          <span style="font-size:12px;color:${ep.status==='ready'?'#10B981':'#FFD166'};">${ep.status === 'ready' ? ('✅ جاهز • ' + ep.duration_sec + 'ث') : '📝 سكريبت جاهز'}</span>
        </div>
        <div style="font-size:12px;color:#38BDF8;direction:ltr;text-align:left;margin-bottom:8px;">${(ep.repos || []).map(x => 'github.com/' + ghEsc(x)).join('  •  ')}</div>
        ${vidUrl ? `<video controls src="${vidUrl}" style="width:100%;max-height:360px;border-radius:10px;background:#000;margin-bottom:8px;"></video>` : ''}
        <div style="display:flex;gap:8px;flex-wrap:wrap;margin-bottom:4px;">
          <button class="btn" onclick="ghRenderEp(${ep.id},'1080p',false)">🎬 رندر 1080p (Gemini)</button>
          <button class="btn sec" onclick="ghRenderEp(${ep.id},'1080p',true)">🔊 صوت بديل</button>
          <button class="btn sec" style="border:1px solid #2EE6C5;color:#2EE6C5;" onclick="openGhSeoModal(${ep.id})">🔍 SEO والمنصات</button>
          ${vidUrl ? `<a class="btn sec" href="${vidUrl}&download=1" style="text-decoration:none;">⬇️ تحميل MP4</a>` : ''}
        </div>
      </div>`;
    }).join('') : '<div style="color:#94A3B8;font-size:13px;">لم يتم إنتاج شورتات ريبوهات بعد — اضغط «🚀 إنتاج شورت 3 ريبوهات كامل» بالأعلى للبدء!</div>';
  }
  renderGhBank();
}

async function ghScanRadar(force) {
  const r = await fetch(`/api/shorts/github/radar/scan?force=${force ? 'true' : 'false'}`, {method:'POST'});
  const d = await r.json();
  alert(d.message || d.detail);
  poll();
  setTimeout(pollGhRepos, 2500);
}

async function ghSetRepoStatus(id, status) {
  const r = await fetch(`/api/shorts/github/repos/${id}/status`, {
    method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({status})
  });
  if (r.ok) pollGhRepos();
}

async function ghAddBulk() {
  const box = document.getElementById('ghBulkInput');
  const txt = (box || {}).value || '';
  if (!txt.trim()) return;
  const r = await fetch('/api/shorts/github/repos/bulk', {
    method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({raw_text: txt})
  });
  const d = await r.json();
  alert(d.message || d.detail);
  if (r.ok && box) { box.value = ''; pollGhRepos(); }
}

function ghShowStatus(msg, isErr = false) {
  const box = document.getElementById('ghActionStatus');
  if (!box) return;
  box.style.display = msg ? 'block' : 'none';
  box.style.background = isErr ? 'rgba(239,68,68,0.18)' : 'rgba(16,185,129,0.16)';
  box.style.borderColor = isErr ? '#EF4444' : '#10B981';
  box.textContent = msg;
}

async function ghProduceShort(autoRender) {
  if (GH_SELECTED_IDS.length > 0 && GH_SELECTED_IDS.length !== 3) {
    ghShowStatus('⚠️ حدد 3 ريبوهات بالضبط، أو أزل التحديد ليختار الذكاء الاصطناعي أفضل 3 ريبوهات تلقائياً.', true);
    return;
  }
  const bFull = document.getElementById('btnGhFull');
  const bScr = document.getElementById('btnGhScript');
  if (bFull) bFull.disabled = true;
  if (bScr) bScr.disabled = true;
  ghShowStatus('⏳ جاري إرسال أمر إنتاج شورت الـ 3 ريبوهات للسيرفر...');
  try {
    const dir = (document.getElementById('ghDirection') || {}).value || '';
    const r = await fetch('/api/shorts/github/episodes/create', {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({repo_ids: GH_SELECTED_IDS, direction: dir, auto_render: autoRender, res: '1080p'})
    });
    const raw = await r.text();
    let d = {};
    try { d = JSON.parse(raw); } catch { d = {detail: raw.slice(0, 260)}; }
    if (!r.ok) {
      const errMsg = typeof d.detail === 'string' ? d.detail : JSON.stringify(d.detail || d);
      ghShowStatus('❌ تعذر البدء (' + r.status + '): ' + errMsg, true);
      return;
    }
    ghShowStatus('✅ ' + (d.message || 'بدأ الإنتاج بنجاح! تابع الخطوات الحية بالأسفل...'));
    GH_SELECTED_IDS = [];
    renderGhBank();
    if (typeof poll === 'function') poll();
    setTimeout(pollGhRepos, 1500);
  } catch (err) {
    ghShowStatus('❌ خطأ في الاتصال بالسيرفر: ' + (err && err.message ? err.message : String(err)), true);
  } finally {
    if (bFull) bFull.disabled = false;
    if (bScr) bScr.disabled = false;
  }
}

async function ghRenderEp(epId, res, fallbackEdge = false) {
  ghShowStatus('⏳ جاري بدء رندر الشورت #' + epId + (fallbackEdge ? ' (بصوت بديل موحّد)...' : ' (Gemini مجمّع 1-Call)...'));
  try {
    const r = await fetch(`/api/shorts/github/episodes/${epId}/render?res=${res}&fallback_edge=${fallbackEdge ? 'true' : 'false'}`, {method:'POST'});
    const d = await r.json();
    if (!r.ok) { ghShowStatus('❌ ' + (d.detail || 'تعذر بدء الرندر'), true); return; }
    ghShowStatus('✅ ' + (d.message || 'بدأ الرندر — تابع اللوج الحي.'));
    if (typeof poll === 'function') poll();
    setTimeout(pollGhRepos, 1500);
  } catch (err) {
    ghShowStatus('❌ خطأ في الاتصال: ' + err.message, true);
  }
}

pollGhRepos();
setInterval(() => { if (document.getElementById('tab_ghrepos')?.classList.contains('active')) pollGhRepos(); }, 2500);

poll();
setInterval(poll, 3500);

function closeGhSeoModal() {
  const m = document.getElementById('ghSeoModal');
  if (m) m.style.display = 'none';
}

async function copyGhSeoText(btn, text) {
  try {
    await navigator.clipboard.writeText(text);
    const old = btn.textContent;
    btn.textContent = '✅ تم النسخ!';
    setTimeout(() => { btn.textContent = old; }, 1600);
  } catch (e) {
    alert('تعذر النسخ التلقائي — انسخ النص يدوياً.');
  }
}

function openGhSeoModal(epId) {
  const ep = ((GH_DATA || {}).episodes || []).find(x => x.id === epId);
  if (!ep) return;
  const posts = ep.social_posts || {};
  const repos = ep.repos || [];
  const linksTxt = repos.map((r, i) => `${i + 1}) https://github.com/${r}`).join('\n');
  const ytDesc = `${ep.title_ar || ''}\n\nروابط الـ 3 ريبوهات المجانية على GitHub:\n${linksTxt}\n\nتابع القناة عشان توصلك أقوى الريبوهات المجانية الجديدة يومياً!\n#Shorts #فتحي_تك #GitHub #ذكاء_اصطناعي`;
  const ytTags = `استوديو الشورتس, ريبوهات جيتهاب, GitHub, AI Agents, ذكاء اصطناعي, برمجة, أدوات مجانية, ${repos.map(r => r.split('/').pop()).join(', ')}`;

  const sections = [
    { label: '📺 YouTube Shorts — العنوان + الوصف', text: `${ep.title_ar || ''}\n\n${ytDesc}` },
    { label: '🏷️ YouTube Tags (الكلمات المفتاحية)', text: ytTags },
    { label: '🎵 TikTok Caption', text: posts.tiktok_caption || ytDesc },
    { label: '𝕏 X (Twitter) Post', text: posts.x_post || ytDesc },
    { label: '📘 Facebook Post', text: posts.facebook_post || ytDesc },
    { label: '🔗 الروابط الـ 3 النظيفة فقط', text: linksTxt },
  ];

  const titleEl = document.getElementById('ghSeoModalTitle');
  const bodyEl = document.getElementById('ghSeoModalBody');
  if (titleEl) titleEl.textContent = `🔍 SEO وبوستات المنصات — حلقة #${ep.episode_num}`;
  if (bodyEl) {
    bodyEl.innerHTML = sections.map((sec, idx) => `
      <div style="background:rgba(2,6,23,0.65);border:1px solid rgba(255,255,255,0.1);border-radius:12px;padding:10px 12px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;gap:8px;">
          <strong style="font-size:13px;color:#F8FAFC;">${ghEsc(sec.label)}</strong>
          <button class="btn" style="padding:4px 10px;font-size:12px;" data-sec-idx="${idx}">📋 نسخ</button>
        </div>
        <pre style="margin:0;white-space:pre-wrap;font-size:12px;color:#CBD5E1;line-height:1.55;font-family:inherit;">${ghEsc(sec.text)}</pre>
      </div>
    `).join('');
    bodyEl.querySelectorAll('button[data-sec-idx]').forEach(btn => {
      const i = Number(btn.getAttribute('data-sec-idx'));
      btn.addEventListener('click', () => copyGhSeoText(btn, sections[i].text));
    });
  }
  const m = document.getElementById('ghSeoModal');
  if (m) m.style.display = 'flex';
}

</script>

<div id="ghSeoModal" onclick="if(event.target===this) closeGhSeoModal()" style="display:none;position:fixed;inset:0;z-index:9999;background:rgba(2,6,23,0.82);backdrop-filter:blur(6px);align-items:center;justify-content:center;padding:18px;">
  <div style="background:#0F172A;border:1px solid rgba(46,230,197,0.45);border-radius:16px;max-width:780px;width:100%;max-height:88vh;overflow-y:auto;padding:18px 20px;box-shadow:0 24px 60px rgba(0,0,0,0.65);">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;border-bottom:1px solid rgba(255,255,255,0.1);padding-bottom:10px;margin-bottom:14px;">
      <strong id="ghSeoModalTitle" style="font-size:16px;color:#2EE6C5;">🔍 SEO وبوستات المنصات</strong>
      <button class="btn sec" style="padding:4px 12px;" onclick="closeGhSeoModal()">✖ إغلاق</button>
    </div>
    <div id="ghSeoModalBody" style="display:flex;flex-direction:column;gap:12px;"></div>
  </div>
</div>

</body></html>"""




class GhBulkAddReq(BaseModel):
    raw_text: str


class GhRepoStatusReq(BaseModel):
    status: str


class GhGenShortReq(BaseModel):
    repo_ids: List[int] = []
    direction: str = ""
    auto_render: bool = False
    res: str = "1080p"


@router.get("/api/shorts/github/overview")
def api_shorts_studio_gh_overview() -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        return {"db_alive": False}
    ov = get_github_studio_overview()
    # Auto-trigger once-per-day AI GitHub Radar quietly in background if not yet run today
    if not ov["counts"].get("radar_ran_today") and not _SHORTS_STUDIO_WORKER["busy"]:
        def _bg_radar() -> None:
            try:
                run_daily_github_radar(force=False)
            except Exception as exc:
                logger.info("%s", f'[AutoDailyRadar] {exc}')
        threading.Thread(target=_bg_radar, daemon=True).start()
    return {"db_alive": True, "worker": _SHORTS_STUDIO_WORKER, **ov}


@router.post("/api/shorts/github/repos/bulk")
def api_shorts_studio_gh_bulk_add(req: GhBulkAddReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    return add_github_repos_bulk(req.raw_text, source="manual")


@router.post("/api/shorts/github/repos/{repo_id}/status")
def api_shorts_studio_gh_repo_status(repo_id: int, req: GhRepoStatusReq) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    try:
        return update_repo_status(repo_id, req.status)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/api/shorts/github/radar/scan")
def api_shorts_studio_gh_radar_scan(force: bool = True) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    if _SHORTS_STUDIO_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً: {_SHORTS_STUDIO_WORKER['task']}")

    def _run() -> None:
        _SHORTS_STUDIO_WORKER.update({"busy": True, "task": "📡 رادار GitHub اليومي: فحص أقوى 10 ريبوهات AI Agents", "logs": [], "last_error": ""})
        try:
            run_daily_github_radar(force=force, log_cb=_wlog)
        except Exception as exc:
            _SHORTS_STUDIO_WORKER["last_error"] = str(exc)[:240]
            _wlog(f"❌ خطأ في الرادار: {_SHORTS_STUDIO_WORKER['last_error']}")
        finally:
            _SHORTS_STUDIO_WORKER["busy"] = False
            _SHORTS_STUDIO_WORKER["task"] = "جاهز (Idle)"

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "message": "بدأ رادار GitHub اليومي في البحث عن أقوى 10 ريبوهات AI Agents — تابع اللوج الحي."}


@router.post("/api/shorts/github/episodes/create")
async def api_shorts_studio_gh_create_episode(request: Request) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    if _SHORTS_STUDIO_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً: {_SHORTS_STUDIO_WORKER['task']}")
    try:
        body = await request.json()
    except Exception:
        body = {}
    raw_ids = body.get("repo_ids") if isinstance(body, dict) else []
    repo_ids = [int(x) for x in (raw_ids or []) if str(x).isdigit()]
    direction = str((body or {}).get("direction") or "").strip()
    auto_render = bool((body or {}).get("auto_render", True))
    res_mode = str((body or {}).get("res") or "1080p").strip()

    def _run() -> None:
        _SHORTS_STUDIO_WORKER.update({"busy": True, "task": "🐙 توليد الشورت #2 (أقوى 3 ريبوهات GitHub مجانية)", "logs": ["🚀 تم استلام الأمر وبدء تجهيز شورت الـ 3 ريبوهات..."], "last_error": ""})
        try:
            res = create_and_generate_github_short(
                repo_ids=repo_ids if len(repo_ids) == 3 else None,
                custom_direction=direction,
                log_cb=_wlog,
            )
            if auto_render and res.get("episode_id"):
                _SHORTS_STUDIO_WORKER["task"] = f"🎬 رندر شورت الريبوهات #{res['episode_num']} ({res_mode})"
                render_github_short_video(int(res["episode_id"]), resolution=res_mode, log_cb=_wlog)
        except Exception as exc:
            _SHORTS_STUDIO_WORKER["last_error"] = str(exc)[:260]
            _wlog(f"❌ خطأ: {_SHORTS_STUDIO_WORKER['last_error']}")
        finally:
            _SHORTS_STUDIO_WORKER["busy"] = False
            _SHORTS_STUDIO_WORKER["task"] = "جاهز (Idle)"

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "message": "بدأ إنتاج شورت أقوى 3 ريبوهات جيتهاب مجانية — تابع التقدم الحي بالأسفل."}


@router.post("/api/shorts/github/episodes/{episode_id}/render")
def api_shorts_studio_gh_render_episode(episode_id: int, res: str = "1080p", fallback_edge: bool = False) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    if _SHORTS_STUDIO_WORKER["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً: {_SHORTS_STUDIO_WORKER['task']}")

    def _run() -> None:
        _SHORTS_STUDIO_WORKER.update({"busy": True, "task": f"🎬 رندر شورت الريبوهات #{episode_id} ({res})", "logs": [], "last_error": ""})
        try:
            render_github_short_video(episode_id, resolution=res, log_cb=_wlog, allow_edge_fallback=fallback_edge)
        except Exception as exc:
            _SHORTS_STUDIO_WORKER["last_error"] = str(exc)[:240]
            _wlog(f"❌ فشل الرندر: {_SHORTS_STUDIO_WORKER['last_error']}")
        finally:
            _SHORTS_STUDIO_WORKER["busy"] = False
            _SHORTS_STUDIO_WORKER["task"] = "جاهز (Idle)"

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "message": f"بدأ رندر شورت الريبوهات #{episode_id} ({res}) مع السكرين شوت والروابط الثابتة."}


@router.get("/shorts", response_class=HTMLResponse)
def shorts_studio_dashboard() -> HTMLResponse:
    return HTMLResponse(inject_studio_chrome(SHORTS_STUDIO_HTML, "shorts_studio"))
