"""AgentCast Newsroom — AI Control Plane with Smart Standby, Wake-on-Demand, and Safe Sleep."""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)
from contextlib import asynccontextmanager

import json
import mimetypes
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.db.postgres_store import (
    check_db_alive,
    close_pool,
    get_pool,
    get_sql_analytics,
    init_schema,
    sync_real_disk_artifacts,
)
from src.orchestrator.daily_graph import (
    get_daily_graph,
    request_cancel_run,
    reset_graph,
    resume_daily_graph_with_news,
    retry_failed_steps_for_run,
    run_longform_only,
    start_daily_graph_run,
)

from src.explainer.router import router as explainer_router
from src.shorts_studio.router import router as shorts_studio_router

from fastapi.middleware.cors import CORSMiddleware
from src.core.ui_kit import inject_studio_chrome
from src.core.command_center import get_command_center_snapshot
from src.core.command_center_ui import COMMAND_CENTER_HTML
from src.core.security import (
    AgentCastSecurityMiddleware,
    auth_router,
    get_allowed_cors_origins,
)

app = FastAPI(title="AgentCast Studio — Multi-Channel AI Media Control Plane", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-API-Key"],
)
app.add_middleware(AgentCastSecurityMiddleware)
app.include_router(auth_router)
app.include_router(explainer_router)
app.include_router(shorts_studio_router)

SYSTEM_STATE: Dict[str, Any] = {
    "mode": "standby",  # standby | waking | awake | sleeping
    "step": "في وضع السكون — Docker و PostgreSQL متوقفين لتوفير موارد الجهاز",
    "docker_ready": False,
    "postgres_ready": False,
    "logs": [],
    "error": "",
}

WORKER_STATE: Dict[str, Any] = {
    "busy": False,
    "active_run_id": None,
    "active_task": "جاهز (Idle)",
    "autopilot_enabled": False,
    "autopilot_next_episode": 2,
    "last_autopilot_date": None,
    "last_error": "",
}


class StartRunReq(BaseModel):
    episode_num: int = 2
    include_longform: bool = True


class NewsItemIn(BaseModel):
    id: int
    selected: bool = True
    edited_text: str = ""


class ApproveNewsReq(BaseModel):
    items: List[NewsItemIn]


class AutoPilotReq(BaseModel):
    enabled: bool
    next_episode: int = 2


def _sys_log(msg: str) -> None:
    ts = datetime.now().strftime("%H:%M:%S")
    SYSTEM_STATE["step"] = msg
    SYSTEM_STATE["logs"] = (SYSTEM_STATE["logs"] + [f"[{ts}] {msg}"])[-25:]


def _docker_bin() -> str:
    for cand in (
        "/Applications/Docker.app/Contents/Resources/bin/docker",
        str(Path.home() / ".docker/bin/docker"),
        "/usr/local/bin/docker",
        "/opt/homebrew/bin/docker",
    ):
        if Path(cand).exists():
            return cand
    return shutil.which("docker") or "docker"


def _cmd_env() -> Dict[str, str]:
    env = dict(os.environ)
    extra = [
        "/Applications/Docker.app/Contents/Resources/bin",
        str(Path.home() / ".docker/bin"),
        str(ROOT / ".venv/bin"),
        str(ROOT / "bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
    ]
    env["PATH"] = ":".join(extra) + ":" + env.get("PATH", "")
    return env


def _is_docker_running() -> bool:
    try:
        r = subprocess.run([_docker_bin(), "info"], env=_cmd_env(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
        return r.returncode == 0
    except Exception:
        return False


def _wake_system_task() -> None:
    SYSTEM_STATE["mode"] = "waking"
    SYSTEM_STATE["error"] = ""
    SYSTEM_STATE["logs"] = []
    try:
        _sys_log("1/4 فحص محرك Docker Desktop...")
        if not _is_docker_running():
            _sys_log("🐳 تشغيل Docker Desktop في الخلفية (قد يستغرق 15–40 ثانية)...")
            subprocess.run(["open", "-a", "Docker"], check=False)
            ready = False
            for i in range(35):
                time.sleep(3)
                if _is_docker_running():
                    ready = True
                    break
                if i % 3 == 2:
                    _sys_log(f"⏳ بانتظار جاهزية Docker Engine ({(i + 1) * 3} ثانية)...")
            if not ready:
                raise RuntimeError("تأخر Docker Desktop في التشغيل — تأكد أنه مفتوح ثم اضغط بدء التهيئة مرة أخرى.")
        SYSTEM_STATE["docker_ready"] = True
        _sys_log("✅ محرك Docker جاهز.")

        _sys_log("2/4 تشغيل قاعدة بيانات PostgreSQL + pgvector...")
        subprocess.run([_docker_bin(), "compose", "up", "-d", "postgres"], cwd=str(ROOT), env=_cmd_env(), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120)

        pg_ok = False
        for _ in range(25):
            if check_db_alive(timeout_sec=2):
                pg_ok = True
                break
            time.sleep(2)
        if not pg_ok:
            raise RuntimeError("تعذر الاتصال بـ PostgreSQL على البورت 5433.")
        SYSTEM_STATE["postgres_ready"] = True
        _sys_log("✅ قاعدة البيانات PostgreSQL جاهزة.")

        _sys_log("3/4 تهيئة LangGraph Checkpointer ومزامنة الملفات الحقيقية...")
        close_pool()
        reset_graph()
        init_schema()
        get_daily_graph()
        synced = sync_real_disk_artifacts()
        _sys_log(f"✅ تمت المزامنة ({synced.get('runs', 0)} دورات • {synced.get('outputs', 0)} مخرج).")

        SYSTEM_STATE["mode"] = "awake"
        _sys_log("🚀 النظام صاحي وجاهز بالكامل!")
    except Exception as exc:
        SYSTEM_STATE["error"] = str(exc)[:300]
        SYSTEM_STATE["mode"] = "standby"
        _sys_log(f"❌ توقفت التهيئة: {SYSTEM_STATE['error']}")


def _sleep_system_task() -> None:
    SYSTEM_STATE["mode"] = "sleeping"
    SYSTEM_STATE["error"] = ""
    WORKER_STATE["autopilot_enabled"] = False
    try:
        _sys_log("😴 جاري إغلاق اتصالات LangGraph و PostgreSQL بأمان...")
        reset_graph()
        close_pool()
        if _is_docker_running():
            _sys_log("🛑 إيقاف كونتينر PostgreSQL (مع حفظ كل البيانات بأمان)...")
            subprocess.run([_docker_bin(), "compose", "stop", "postgres"], cwd=str(ROOT), env=_cmd_env(), check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45)
        SYSTEM_STATE["postgres_ready"] = False
        SYSTEM_STATE["mode"] = "standby"
        _sys_log("✅ النظام الآن في وضع السكون الآمن — تقدر تقفل اللاب وأنت مطمّن.")
    except Exception as exc:
        SYSTEM_STATE["error"] = str(exc)[:240]
        SYSTEM_STATE["mode"] = "standby"


def _run_bg(task_label: str, run_id_hint: Optional[str], fn) -> None:
    def _target():
        WORKER_STATE["busy"] = True
        WORKER_STATE["active_run_id"] = run_id_hint
        WORKER_STATE["active_task"] = task_label
        WORKER_STATE["last_error"] = ""
        try:
            fn()
        except Exception as exc:
            WORKER_STATE["last_error"] = str(exc)[:300]
        finally:
            WORKER_STATE["busy"] = False
            WORKER_STATE["active_task"] = "جاهز (Idle)"
            WORKER_STATE["active_run_id"] = None
    threading.Thread(target=_target, daemon=True).start()


def _autopilot_loop() -> None:
    while True:
        time.sleep(60)
        try:
            if SYSTEM_STATE["mode"] != "awake" or not WORKER_STATE["autopilot_enabled"] or WORKER_STATE["busy"]:
                continue
            today_s = date.today().isoformat()
            if WORKER_STATE["last_autopilot_date"] == today_s:
                continue
            with get_pool().connection() as conn:
                exists = conn.execute("SELECT run_id FROM daily_runs WHERE run_date = %s LIMIT 1", (today_s,)).fetchone()
            if exists:
                WORKER_STATE["last_autopilot_date"] = today_s
                continue
            ep = int(WORKER_STATE["autopilot_next_episode"])
            WORKER_STATE["last_autopilot_date"] = today_s
            _run_bg(f"Auto-Pilot: سحب أخبار اليوم #{ep}", f"day_{ep:02d}_{today_s}", lambda: start_daily_graph_run(ep, include_longform=True, auto_triggered=True))
        except Exception:
            logger.debug("Suppressed non-fatal exception", exc_info=True)


def _startup() -> None:
    # Always boot cleanly in Standby mode without waking Docker/Postgres until user clicks Wake
    standby_boot = os.getenv("CONTROL_PLANE_STANDBY_ON_BOOT", "1").strip() == "1"
    if not standby_boot and check_db_alive(timeout_sec=2):
        init_schema()
        get_daily_graph()
        sync_real_disk_artifacts()
        SYSTEM_STATE["docker_ready"] = True
        SYSTEM_STATE["postgres_ready"] = True
        SYSTEM_STATE["mode"] = "awake"
        _sys_log("🚀 النظام متصل وجاهز.")
    else:
        SYSTEM_STATE["mode"] = "standby"
        SYSTEM_STATE["postgres_ready"] = False
        _sys_log("النظام في وضع السكون (Standby) — اضغط «بدء التهيئة» لما تكون جاهز تشتغل.")
    threading.Thread(target=_autopilot_loop, daemon=True).start()


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    _startup()
    yield


app.router.lifespan_context = _lifespan


@app.get("/api/system/resilience")
def api_system_resilience() -> Dict[str, Any]:
    """Live visibility into LiteLLM fallback chain, QuotaGuard daily budgets, disk caches & active blueprints."""
    from src.core.provider_gateway import get_resilience_status
    from src.core.blueprints import list_blueprints
    status = get_resilience_status()
    status["blueprints"] = [
        {
            "id": bp.get("blueprint_id"),
            "channel": bp.get("channel"),
            "llm_chain": bp.get("llm_chain"),
            "voice_chain": bp.get("voice_chain"),
        }
        for bp in list_blueprints()
    ]
    return status


@app.get("/health")
def health() -> Dict[str, Any]:
    from src.core.observability import get_uptime_sec
    from src.core.quota_guard import quota_guard

    db_alive = bool(SYSTEM_STATE.get("postgres_ready"))
    if SYSTEM_STATE["mode"] == "awake":
        try:
            db_alive = check_db_alive(timeout_sec=1)
        except Exception:
            db_alive = False

    snap = quota_guard.get_daily_snapshot()
    today_calls = sum(int(p.get("calls", 0)) for p in snap["providers"].values())
    today_cost = round(sum(float(p.get("cost_usd", 0.0)) for p in snap["providers"].values()), 6)
    return {
        "status": "ok",
        "version": "2.0.0",
        "mode": SYSTEM_STATE["mode"],
        "worker_busy": WORKER_STATE["busy"],
        "db_alive": db_alive,
        "uptime_sec": get_uptime_sec(),
        "today_api_calls": today_calls,
        "today_cost_usd": today_cost,
        "ts": datetime.now().isoformat(timespec="seconds"),
    }


@app.get("/api/system/cost-xray")
def api_system_cost_xray(limit: int = Query(25, ge=1, le=100)) -> Dict[str, Any]:
    """Cost X-Ray observability report: tokens, USD cost, render seconds & provider breakdown."""
    from src.core.observability import get_cost_xray_report
    return get_cost_xray_report(limit_recent=limit)


@app.get("/api/system/status")
def api_system_status() -> Dict[str, Any]:
    return {"system": SYSTEM_STATE, "worker": WORKER_STATE}


@app.post("/api/system/wake")
def api_system_wake() -> Dict[str, Any]:
    if SYSTEM_STATE["mode"] == "awake":
        return {"ok": True, "mode": "awake", "message": "النظام صاحي وجاهز بالفعل."}
    if SYSTEM_STATE["mode"] == "waking":
        return {"ok": True, "mode": "waking", "message": "التهيئة شغالة بالفعل..."}
    threading.Thread(target=_wake_system_task, daemon=True).start()
    return {"ok": True, "mode": "waking", "message": "بدأت تهيئة Docker و PostgreSQL و LangGraph..."}


@app.post("/api/system/sleep")
def api_system_sleep() -> Dict[str, Any]:
    if WORKER_STATE["busy"]:
        raise HTTPException(status_code=409, detail=f"لا يمكن التوقف الآن؛ العامل مشغول في: {WORKER_STATE['active_task']}")
    if SYSTEM_STATE["mode"] == "standby":
        return {"ok": True, "mode": "standby", "message": "النظام في وضع السكون بالفعل."}
    threading.Thread(target=_sleep_system_task, daemon=True).start()
    return {"ok": True, "mode": "sleeping", "message": "جاري نقل النظام لوضع السكون الآمن..."}


def _require_awake() -> None:
    if SYSTEM_STATE["mode"] != "awake":
        raise HTTPException(status_code=503, detail="النظام في وضع السكون — اضغط «بدء التهيئة» أولاً.")


@app.get("/api/overview")
def api_overview() -> Dict[str, Any]:
    from src.control_plane.retention_manager import maybe_auto_purge_newsroom
    maybe_auto_purge_newsroom(5)
    if SYSTEM_STATE["mode"] != "awake":
        return {"system": SYSTEM_STATE, "worker": WORKER_STATE}
    with get_pool().connection() as conn:
        runs = conn.execute("SELECT * FROM daily_runs ORDER BY run_date DESC, started_at DESC LIMIT 20").fetchall()
        steps_by_run: Dict[str, List[Dict[str, Any]]] = {}
        if runs:
            rids = [r["run_id"] for r in runs[:5]]
            srows = conn.execute("SELECT * FROM step_executions WHERE run_id = ANY(%s) ORDER BY id ASC", (rids,)).fetchall()
            for sr in srows:
                steps_by_run.setdefault(sr["run_id"], []).append(dict(sr))
        waiting_run = next((r for r in runs if r["status"] == "waiting_news_approval"), None)
        pending_news = []
        if waiting_run:
            pending_news = [dict(x) for x in conn.execute("SELECT * FROM news_candidates WHERE run_id = %s ORDER BY id ASC", (waiting_run["run_id"],)).fetchall()]
        outputs = [dict(o) for o in conn.execute("SELECT po.*, dr.legend_name, dr.episode_num, dr.run_date::text AS run_date FROM published_outputs po JOIN daily_runs dr ON dr.run_id = po.run_id ORDER BY dr.run_date DESC, po.id ASC LIMIT 60").fetchall()]

    _rp = (ROOT / "data/series_roster.json") if (ROOT / "data/series_roster.json").exists() else (ROOT / "config/series_roster.json")
    roster = (json.loads(_rp.read_text(encoding="utf-8")).get("legends") or []) if _rp.exists() else []
    bp = json.loads((ROOT / "config/presets/newsroom.json").read_text(encoding="utf-8"))
    return {
        "system": SYSTEM_STATE,
        "worker": WORKER_STATE,
        "blueprint": bp,
        "roster": roster[:19],
        "runs": [dict(r) for r in runs],
        "steps_by_run": steps_by_run,
        "waiting_news_run": dict(waiting_run) if waiting_run else None,
        "pending_news": pending_news,
        "outputs": outputs,
        "analytics": get_sql_analytics(),
    }



@app.post("/api/runs/stop")
def api_stop_active_run() -> Dict[str, Any]:
    request_cancel_run()
    rid = WORKER_STATE.get("active_run_id")
    if check_db_alive(timeout_sec=2):
        with get_pool().connection() as conn:
            if rid:
                conn.execute("UPDATE daily_runs SET status = 'cancelled', current_step = 'cancelled' WHERE run_id = %s", (rid,))
                conn.execute("UPDATE step_executions SET status = 'cancelled' WHERE run_id = %s AND status = 'running'", (rid,))
            else:
                conn.execute("UPDATE daily_runs SET status = 'cancelled', current_step = 'cancelled' WHERE status = 'running'")
                conn.execute("UPDATE step_executions SET status = 'cancelled' WHERE status = 'running'")
    WORKER_STATE["active_task"] = "⏹ جاري إيقاف الدورة..."
    return {"ok": True, "run_id": rid, "message": "تم إرسال أمر إيقاف الدورة الحالية فوراً."}



class LongformOnlyReq(BaseModel):
    episode_num: int = 2
    include_short5: bool = True


@app.post("/api/runs/start-longform")
def api_start_longform_only(req: LongformOnlyReq) -> Dict[str, Any]:
    _require_awake()
    if WORKER_STATE["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً في: {WORKER_STATE['active_task']}")
    rid = f"day_{req.episode_num:02d}_{date.today().isoformat()}"
    _run_bg(
        f"إنتاج الحلقة الكاملة #{req.episode_num} لوحدها (+ الشورت #5 والثمنيلات)",
        rid,
        lambda: run_longform_only(req.episode_num, include_promo_short5=req.include_short5),
    )
    return {"ok": True, "run_id": rid, "message": f"بدأ إنتاج الحلقة الكاملة #{req.episode_num} لوحدها (+ الشورت #5 الترويجي والثمنيلات)."}


@app.post("/api/runs/start")
def api_start_run(req: StartRunReq) -> Dict[str, Any]:
    _require_awake()
    if WORKER_STATE["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً في: {WORKER_STATE['active_task']}")
    rid = f"day_{req.episode_num:02d}_{date.today().isoformat()}"
    _run_bg(f"تشغيل اليوم #{req.episode_num} (جمع أخبار 24 ساعة)", rid, lambda: start_daily_graph_run(req.episode_num, include_longform=req.include_longform))
    return {"ok": True, "run_id": rid, "message": "بدأ تجميع أخبار آخر 24 ساعة — ستظهر في غرفة الأخبار خلال لحظات."}


@app.post("/api/runs/{run_id}/approve-news")
def api_approve_news(run_id: str, req: ApproveNewsReq) -> Dict[str, Any]:
    _require_awake()
    if WORKER_STATE["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً في: {WORKER_STATE['active_task']}")
    with get_pool().connection() as conn:
        for it in req.items:
            conn.execute("UPDATE news_candidates SET selected = %s, edited_text = %s WHERE id = %s AND run_id = %s", (it.selected, it.edited_text.strip(), it.id, run_id))
        chosen = conn.execute("SELECT * FROM news_candidates WHERE run_id = %s AND selected = TRUE ORDER BY id ASC", (run_id,)).fetchall()
    if not chosen:
        raise HTTPException(status_code=400, detail="اختر خبراً واحداً على الأقل لاعتماد شورت الأخبار.")
    approved_payload = [
        {"title": (c["edited_text"] or c["title"]), "summary": (c["edited_text"] or c["summary"]), "source": c["source_name"], "url": c["source_url"]}
        for c in chosen
    ]
    _run_bg(f"استئناف LangGraph: إنتاج الشورت #1 ثم باقي اليوم ({run_id})", run_id, lambda: resume_daily_graph_with_news(run_id, approved_payload))
    return {"ok": True, "approved_count": len(approved_payload), "message": "تم اعتماد الأخبار واستئناف LangGraph من نقطة التوقف في PostgreSQL!"}



@app.post("/api/runs/{run_id}/retry-failed")
def api_retry_failed(run_id: str) -> Dict[str, Any]:
    _require_awake()
    if WORKER_STATE["busy"]:
        raise HTTPException(status_code=409, detail=f"العامل مشغول حالياً في: {WORKER_STATE['active_task']}")
    _run_bg(f"استكمال الخطوات الفاشلة فقط ({run_id})", run_id, lambda: retry_failed_steps_for_run(run_id))
    return {"ok": True, "run_id": run_id, "message": "بدأ استكمال الخطوات الفاشلة فقط (الحلقة الكاملة + الشورت #5 + الثمنيلات) بدون إعادة الشورتس المكتملة."}

@app.post("/api/autopilot")
def api_autopilot(req: AutoPilotReq) -> Dict[str, Any]:
    _require_awake()
    WORKER_STATE["autopilot_enabled"] = req.enabled
    WORKER_STATE["autopilot_next_episode"] = req.next_episode
    return {"ok": True, "worker": WORKER_STATE}


@app.post("/api/sync-artifacts")
def api_sync() -> Dict[str, Any]:
    _require_awake()
    return {"ok": True, "synced": sync_real_disk_artifacts()}


def _safe_output_path(rel_path: str) -> Path:
    from src.core.security import safe_resolve_under
    return safe_resolve_under(ROOT / "output", rel_path)



@app.get("/api/files/stream")
def api_stream_file(path: str = Query(...)):
    p = _safe_output_path(path)
    mt, _ = mimetypes.guess_type(str(p))
    return FileResponse(str(p), media_type=mt or "application/octet-stream")


@app.get("/api/files/download")
def api_download_file(path: str = Query(...)):
    p = _safe_output_path(path)
    return FileResponse(str(p), filename=p.name, media_type="application/octet-stream")


DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>استوديو الأخبار — غرفة التحكم الإنتاجية (AI Control Plane)</title>
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@600;700;800;900&display=swap" rel="stylesheet">
<style>
  :root {
    --bg: #041610; --card: #07261C; --card2: #0A3326; --emerald: #10B981;
    --mint: #A7F3D0; --gold: #FFD166; --red: #EF4444; --text: #ECFDF5; --muted: #9CA3AF;
  }
  * { box-sizing: border-box; }
  body { margin: 0; font-family: 'Cairo', sans-serif; background: var(--bg); color: var(--text); }
  .topbar {
    display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 16px;
    padding: 18px 28px; background: linear-gradient(135deg, #064E3B 0%, #051F17 100%);
    border-bottom: 2px solid var(--emerald); position: sticky; top: 0; z-index: 40;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .stripes { display: flex; flex-direction: column; gap: 3px; width: 28px; padding: 5px 4px; border-radius: 6px; background: #FFF; }
  .stripe { height: 4px; background: #D90429; border-radius: 2px; }
  .brand h1 { margin: 0; font-size: 22px; }
  .brand small { color: var(--mint); display: block; font-size: 13px; }
  .status-pill { padding: 8px 16px; border-radius: 999px; background: rgba(4,20,15,0.8); border: 1.5px solid var(--emerald); font-weight: 800; font-size: 14px; }
  .status-pill.busy { border-color: var(--gold); color: var(--gold); }
  .tabs { display: flex; gap: 10px; padding: 14px 28px 0; flex-wrap: wrap; border-bottom: 1px solid rgba(52,211,153,0.2); }
  .tab {
    padding: 10px 20px; border-radius: 14px 14px 0 0; cursor: pointer; font-weight: 800;
    background: transparent; border: 1.5px solid transparent; color: var(--mint); font-family: inherit; font-size: 15px;
  }
  .tab.active { background: var(--card); border-color: rgba(52,211,153,0.45); border-bottom-color: var(--card); color: #FFF; }
  .container { padding: 24px 28px 60px; max-width: 1440px; margin: 0 auto; }
  .pane { display: none; }
  .pane.active { display: block; }
  .kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 14px; margin-bottom: 22px; }
  .kpi { background: var(--card); border: 1.5px solid rgba(52,211,153,0.3); border-radius: 16px; padding: 16px 18px; }
  .kpi .lbl { color: var(--mint); font-size: 13px; font-weight: 700; }
  .kpi .val { font-size: 28px; font-weight: 900; color: #FFF; margin-top: 4px; }
  .kpi .sub { color: var(--gold); font-size: 12px; font-weight: 700; }
  .panel { background: var(--card); border: 1.5px solid rgba(52,211,153,0.32); border-radius: 18px; padding: 20px 22px; margin-bottom: 20px; }
  .panel h2 { margin: 0 0 14px; font-size: 19px; color: #6EE7B7; border-right: 5px solid var(--emerald); padding-right: 12px; }
  .controls { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
  select, input[type="text"], textarea {
    background: #041A13; color: #FFF; border: 1.5px solid rgba(52,211,153,0.45); border-radius: 12px;
    padding: 9px 14px; font-family: inherit; font-size: 14px; font-weight: 700;
  }
  .btn {
    padding: 10px 20px; border-radius: 12px; border: none; cursor: pointer; font-family: inherit;
    font-weight: 900; font-size: 14px; background: linear-gradient(90deg, #10B981, #059669); color: #041610;
  }
  .btn.sec { background: #0A3326; color: var(--mint); border: 1.5px solid rgba(52,211,153,0.45); }
  .btn.gold { background: linear-gradient(90deg, #FFD166, #F59E0B); color: #1F1300; }
  .btn.sleep { background: rgba(239,68,68,0.16); color: #FCA5A5; border: 1.5px solid rgba(239,68,68,0.5); }
  .btn.big { padding: 16px 34px; font-size: 18px; border-radius: 16px; box-shadow: 0 10px 28px rgba(16,185,129,0.35); }
  .btn:disabled { opacity: 0.5; cursor: not-allowed; }
  .standby-wrap {
    min-height: calc(100vh - 90px); display: flex; align-items: center; justify-content: center; padding: 28px;
  }
  .standby-card {
    max-width: 680px; width: 100%; background: var(--card); border: 2px solid rgba(52,211,153,0.45);
    border-radius: 24px; padding: 34px 32px; text-align: center; box-shadow: 0 24px 60px rgba(0,0,0,0.45);
  }
  .standby-card h2 { margin: 12px 0 8px; font-size: 26px; color: #FFF; }
  .standby-card p { color: var(--mint); margin: 0 0 22px; line-height: 1.7; }
  .chips { display: flex; justify-content: center; gap: 10px; flex-wrap: wrap; margin-bottom: 24px; }
  .chip { padding: 6px 14px; border-radius: 999px; background: #041A13; border: 1px solid rgba(52,211,153,0.35); font-size: 13px; font-weight: 800; color: var(--muted); }
  .chip.ok { color: #6EE7B7; border-color: var(--emerald); }
  .steps-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 14px; margin-top: 14px; }
  .step-card { background: var(--card2); border: 1.5px solid rgba(52,211,153,0.28); border-radius: 14px; padding: 14px; }
  .badge { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: 12px; font-weight: 800; background: #064E3B; color: var(--mint); }
  .badge.completed, .badge.recovered { background: #059669; color: #FFF; }
  .badge.running, .badge.waiting_news_approval { background: #D97706; color: #FFF; }
  .badge.failed { background: #DC2626; color: #FFF; }
  .news-item { background: var(--card2); border: 1.5px solid rgba(52,211,153,0.3); border-radius: 14px; padding: 14px; margin-bottom: 12px; }
  .news-item textarea { width: 100%; margin-top: 8px; min-height: 54px; resize: vertical; }
  .media-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(310px, 1fr)); gap: 18px; }
  .mcard { background: var(--card2); border: 1.5px solid rgba(52,211,153,0.32); border-radius: 16px; overflow: hidden; display: flex; flex-direction: column; }
  .mcard video, .mcard img { width: 100%; height: 205px; object-fit: cover; background: #000; }
  .mcard .meta { padding: 14px; display: flex; flex-direction: column; gap: 8px; flex: 1; }
  .mcard .actions { margin-top: auto; display: flex; gap: 8px; padding-top: 8px; }
  .mcard a.btn { text-decoration: none; text-align: center; flex: 1; display: inline-block; }
  table { width: 100%; border-collapse: collapse; font-size: 14px; }
  th, td { padding: 11px 12px; border-bottom: 1px solid rgba(52,211,153,0.18); text-align: right; }
  th { color: var(--mint); background: rgba(6,78,59,0.55); }
  pre.log { background: #03110C; color: #A7F3D0; padding: 12px; border-radius: 12px; font-size: 12px; max-height: 150px; overflow: auto; white-space: pre-wrap; margin: 16px 0 0; text-align: right; }
</style>
</head>
<body>
  <div class="topbar">
    <div class="brand">
      <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
      <div>
        <h1>استوديو الأخبار — AI Production Control Plane</h1>
        <small>Smart Standby Mode • LangGraph + PostgreSQL Checkpointer • HITL News Room</small>
      </div>
    </div>
    <div style="display:flex;gap:6px;background:rgba(4,20,15,0.85);padding:5px;border-radius:14px;border:1.5px solid rgba(52,211,153,0.45);">
      <a href="/" style="padding:7px 14px;border-radius:10px;text-decoration:none;font-weight:900;font-size:13px;background:#10B981;color:#041610;">⚽ استوديو الأخبار (AR)</a>
      <a href="/explainer" style="padding:7px 14px;border-radius:10px;text-decoration:none;font-weight:900;font-size:13px;color:#FFD166;">🎬 Explainer 1080p</a>
      <a href="/shorts" style="padding:7px 14px;border-radius:10px;text-decoration:none;font-weight:900;font-size:13px;color:#FF9F43;">⚡ Shorts Studio</a>
    </div>
    <div id="topActions" style="display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
      <div id="workerPill" class="status-pill">😴 وضع السكون (Standby)</div>
      <button id="btnSync" class="btn sec" style="display:none;" onclick="syncDisk()">🔄 مزامنة الملفات</button>
      <button id="btnStopRun" class="btn" style="display:none;background:#DC2626;color:#fff;" onclick="stopActiveRun()">⏹ إيقاف الدورة</button>
        <button id="btnSleep" class="btn sleep" style="display:none;" onclick="sleepSystem()">😴 وضع السكون (قبل النوم)</button>
    </div>
  </div>

  <!-- STANDBY / WAKE SCREEN -->
  <div id="standbyView" class="standby-wrap">
    <div class="standby-card">
      <div style="font-size:48px;" id="stIcon">😴</div>
      <h2 id="stTitle">النظام في وضع السكون الآمن (Standby)</h2>
      <p id="stDesc">قاعدة البيانات وDocker والوكلاء متوقفين حالياً لتوفير بطارية وموارد الماك، مع حفظ كل بياناتك ودوراتك السابقة بأمان. لما تكون جاهز تشتغل اضغط الزر تحت لتشغيل كل حاجة تلقائياً بدون فتح التيرمنال.</p>
      <div class="chips">
        <div class="chip" id="chDocker">🐳 Docker Engine</div>
        <div class="chip" id="chPg">🐘 PostgreSQL + pgvector</div>
        <div class="chip" id="chLg">🧠 LangGraph Checkpointer</div>
      </div>
      <button id="btnWake" class="btn big" onclick="wakeSystem()">⚡ بدء التهيئة وتشغيل المشروع</button>
      <div id="stErr" style="color:#FCA5A5;margin-top:14px;font-weight:800;"></div>
      <pre id="stLogs" class="log" style="display:none;"></pre>
    </div>
  </div>

  <!-- FULL AWAKE DASHBOARD -->
  <div id="awakeView" style="display:none;">
    <div class="tabs">
      <button class="tab active" onclick="openTab('live', this)">🚀 التشغيل الحي (Live Pipeline)</button>
      <button class="tab" onclick="openTab('news', this)">🗞️ غرفة الأخبار (HITL) <span id="newsBadge"></span></button>
      <button class="tab" onclick="openTab('outputs', this)">🎬 المخرجات والتحميل</button>
      <button class="tab" onclick="openTab('analytics', this)">📊 تحليلات PostgreSQL والـ Evals</button>
    </div>

    <div class="container">
      <div class="kpi-grid" id="kpiGrid"></div>

      <div id="tab-live" class="pane active">
        <div class="panel">
          <h2>بدء دورة إنتاج يومية جديدة + وضع Auto-Pilot</h2>
          <div class="controls">
            <label>الحلقة / اليوم:</label>
            <select id="epSelect"></select>
            <button id="btnStartShorts" class="btn" onclick="startShortsOnly()">📱 إنتاج الشورتس كاملة (1–4 • يسحب الأخبار أولاً)</button>
            <button id="btnStartLongform" class="btn" style="background:#D97706;color:#FFF;" onclick="startLongformOnly()">🎬 إنتاج الحلقة الكاملة لوحدها (+ الشورت #5)</button>
            <label style="display:flex;align-items:center;gap:6px;margin-right:auto;cursor:pointer;color:#FFD166;font-weight:800;">
              <input type="checkbox" id="chkAutoPilot" onchange="toggleAutoPilot()" /> 🤖 Auto-Pilot يومي تلقائي طول ما النظام صاحي
            </label>
          </div>
          <div id="workerErr" style="color:#FCA5A5;margin-top:10px;font-weight:700;"></div>
        </div>

        <div class="panel">
          <h2>حالة آخر دورة تشغيل (LangGraph State & Steps)</h2>
          <div id="liveSteps"></div>
        </div>
      </div>

      <div id="tab-news" class="pane">
        <div class="panel">
          <h2>غرفة اعتماد أخبار آخر 24 ساعة (LangGraph HITL Checkpoint)</h2>
          <p style="color:var(--mint);margin-top:0;">علّم على الأخبار اللي عاوز المذيع يقولها في الشورت #1 (وتقدر تعدّل أي سطر)، وبمجرد الضغط على اعتماد، الـ LangGraph بيستأنف فوراً وينفذ الشورت #1 وباقي مخرجات اليوم أوتوماتيك.</p>
          <div id="newsRoom"></div>
        </div>
      </div>

      <div id="tab-outputs" class="pane">
        <div class="panel">
          <h2>المخرجات الجاهزة للمعاينة والتحميل المباشر</h2>
          <div class="media-grid" id="outputsGrid"></div>
        </div>
      </div>

      <div id="tab-analytics" class="pane">
        <div class="panel">
          <h2>📈 استعلام PostgreSQL (CTE + Window Functions): متوسط الـ 7 أيام والإنتاج التراكمي</h2>
          <div id="tblRolling"></div>
        </div>
        <div class="panel">
          <h2>👁️ تقييم بوابة Gemini Vision (Rejection Rate + Source Poisoning + RANK() OVER)</h2>
          <div id="tblVision"></div>
        </div>
        <div class="panel">
          <h2>🛡️ اعتمادية الوكلاء ومعدل التعافي التلقائي (Tool-Level Error Recovery)</h2>
          <div id="tblAgents"></div>
        </div>
      </div>
    </div>
  </div>

<script>
let STATE = null;
let POLL_TIMER = null;

function openTab(id, btn) {
  document.querySelectorAll('.pane').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
  document.getElementById('tab-' + id).classList.add('active');
  btn.classList.add('active');
}

function scheduleNextPoll(ms) {
  if (POLL_TIMER) clearTimeout(POLL_TIMER);
  POLL_TIMER = setTimeout(poll, ms);
}

async function poll() {
  try {
    const r = await fetch('/api/overview');
    STATE = await r.json();
    const mode = (STATE.system && STATE.system.mode) || 'standby';
    renderLifecycle(STATE.system || {});
    if (mode === 'awake') {
      renderAwakeDashboard();
      scheduleNextPoll(5000);
    } else if (mode === 'waking' || mode === 'sleeping') {
      scheduleNextPoll(1500);
    } else {
      scheduleNextPoll(6000);
    }
  } catch (e) {
    scheduleNextPoll(5000);
  }
}

function renderLifecycle(sys) {
  const mode = sys.mode || 'standby';
  const isAwake = mode === 'awake';
  document.getElementById('standbyView').style.display = isAwake ? 'none' : 'flex';
  document.getElementById('awakeView').style.display = isAwake ? 'block' : 'none';
  document.getElementById('btnSync').style.display = isAwake ? 'inline-block' : 'none';
  if (document.getElementById('btnStopRun')) document.getElementById('btnStopRun').style.display = (STATE && STATE.worker && STATE.worker.busy) ? 'inline-flex' : 'none';
        document.getElementById('btnSleep').style.display = isAwake ? 'inline-block' : 'none';

  if (!isAwake) {
    const pill = document.getElementById('workerPill');
    pill.textContent = mode === 'waking' ? '⚡ جاري التهيئة...' : (mode === 'sleeping' ? '😴 جاري الإيقاف الآمن...' : '😴 وضع السكون (Standby)');
    pill.className = 'status-pill' + (mode === 'waking' ? ' busy' : '');

    document.getElementById('stIcon').textContent = mode === 'waking' ? '⚡' : '😴';
    document.getElementById('stTitle').textContent = mode === 'waking'
      ? 'جاري إيقاظ النظام وتهيئة البيئة...'
      : (mode === 'sleeping' ? 'جاري حفظ الحالة وإيقاف الخدمات بأمان...' : 'النظام في وضع السكون الآمن (Standby)');
    document.getElementById('stDesc').textContent = sys.step || '';
    document.getElementById('chDocker').className = 'chip' + (sys.docker_ready ? ' ok' : '');
    document.getElementById('chPg').className = 'chip' + (sys.postgres_ready ? ' ok' : '');
    document.getElementById('chLg').className = 'chip' + (mode === 'awake' ? ' ok' : '');
    document.getElementById('btnWake').disabled = (mode === 'waking' || mode === 'sleeping');
    document.getElementById('btnWake').textContent = mode === 'waking' ? '⏳ جاري التشغيل... انتظر لحظات' : '⚡ بدء التهيئة وتشغيل المشروع';
    document.getElementById('stErr').textContent = sys.error ? ('⚠️ ' + sys.error) : '';
    const logEl = document.getElementById('stLogs');
    if (sys.logs && sys.logs.length) {
      logEl.style.display = 'block';
      logEl.textContent = sys.logs.join('\n');
    }
  }
}

function renderAwakeDashboard() {
  if (!STATE) return;
  const w = STATE.worker || {};
  const pill = document.getElementById('workerPill');
  pill.textContent = w.busy ? ('⚡ شغال الآن: ' + w.active_task) : '🟢 العامل جاهز (Idle)';
  pill.className = 'status-pill' + (w.busy ? ' busy' : '');
  ['btnStartShorts','btnStartLongform'].forEach(id => { const el = document.getElementById(id); if (el) el.disabled = !!w.busy; });
  document.getElementById('btnSleep').disabled = !!w.busy;
  document.getElementById('workerErr').textContent = w.last_error ? ('⚠️ آخر تنبيه: ' + w.last_error) : '';
  document.getElementById('chkAutoPilot').checked = !!w.autopilot_enabled;

  const sel = document.getElementById('epSelect');
  if (sel.options.length === 0 && STATE.roster) {
    STATE.roster.forEach(l => {
      const opt = document.createElement('option');
      opt.value = l.ep;
      opt.textContent = `اليوم #${l.ep} — ${l.name_ar} (${l.nickname || ''})`;
      if (l.ep === (w.autopilot_next_episode || 2)) opt.selected = true;
      sel.appendChild(opt);
    });
  }

  const k = (STATE.analytics && STATE.analytics.kpi) || {};
  const rejPct = k.total_vision_checked ? ((k.total_vision_rejected / k.total_vision_checked) * 100).toFixed(1) : '0.0';
  document.getElementById('kpiGrid').innerHTML = `
    <div class="kpi"><div class="lbl">دورات الإنتاج المسجلة (Postgres)</div><div class="val">${k.total_runs || 0}</div><div class="sub">LangGraph Checkpointed</div></div>
    <div class="kpi"><div class="lbl">الفيديوهات النهائية المنتجة</div><div class="val">${k.total_videos || 0}</div><div class="sub">1080p + 9:16 Pitch-Green</div></div>
    <div class="kpi"><div class="lbl">الثمنيلات الاحترافية</div><div class="val">${k.total_thumbnails || 0}</div><div class="sub">100% Real Subject Photos</div></div>
    <div class="kpi"><div class="lbl">دقة فلترة Vision Gate</div><div class="val">${rejPct}%</div><div class="sub">رُفض ${k.total_vision_rejected || 0} من ${k.total_vision_checked || 0} لقطة</div></div>
    <div class="kpi"><div class="lbl">فترات الدرع الأخضر للحقوق</div><div class="val">${k.total_shield_events || 0}</div><div class="sub">1-FPS Dynamic Logo Shield</div></div>
  `;

  const latest = (STATE.runs || [])[0];
  if (!latest) {
    document.getElementById('liveSteps').innerHTML = '<p>لا توجد دورات تشغيل بعد.</p>';
  } else {
    const steps = (STATE.steps_by_run && STATE.steps_by_run[latest.run_id]) || [];
    document.getElementById('liveSteps').innerHTML = `
      <div style="margin-bottom:12px;">
        <strong>الدورة:</strong> ${latest.run_id} (${latest.legend_name}) •
        <span class="badge ${latest.status}">${latest.status}</span> •
        الخطوة الحالية: <strong>${latest.current_step}</strong>
        ${(latest.status === "partial" || latest.status === "failed" || steps.some(s => s.status === "failed")) ? `<button class="btn gold" style="margin-right:12px;" onclick="retryFailed('${latest.run_id}')">🔁 استكمال الخطوات الفاشلة فقط</button>` : ""}
      </div>
      <div class="steps-grid">
        ${steps.map(s => `
          <div class="step-card">
            <div style="display:flex;justify-content:space-between;align-items:center;">
              <strong>${s.step_key}</strong>
              <span class="badge ${s.status}">${s.status}</span>
            </div>
            <div style="font-size:12px;color:#A7F3D0;margin-top:4px;">الوكيل: ${s.agent_name} • ${s.duration_sec || 0}s • محاولات: ${s.attempt_count}</div>
            ${s.logs ? `<pre class="log">${s.logs}</pre>` : ''}
          </div>
        `).join('') || '<p>اضغط «تشغيل اليوم» لبدء التنفيذ.</p>'}
      </div>`;
  }

  const wr = STATE.waiting_news_run;
  const pn = STATE.pending_news || [];
  document.getElementById('newsBadge').textContent = wr ? `(${pn.length} بانتظار الاعتماد)` : '';
  const nr = document.getElementById('newsRoom');
  if (!wr) {
    nr.innerHTML = '<p style="color:var(--muted);">لا توجد أخبار معلّقة للاعتماد حالياً. ابدأ دورة يوم جديد من تبويب «التشغيل الحي» لتجميع أخبار آخر 24 ساعة تلقائياً.</p>';
  } else if (!nr.dataset.loadedRun || nr.dataset.loadedRun !== wr.run_id) {
    nr.dataset.loadedRun = wr.run_id;
    nr.innerHTML = `
      <div style="margin-bottom:14px;color:var(--gold);font-weight:800;">📌 الدورة المعلّقة: ${wr.run_id} (${wr.legend_name}) — اختر أهم 3 إلى 4 أخبار لشورت اليوم:</div>
      ${pn.map(n => `
        <div class="news-item">
          <label style="display:flex;align-items:flex-start;gap:10px;cursor:pointer;font-weight:800;">
            <input type="checkbox" class="news-chk" data-id="${n.id}" ${n.selected ? 'checked' : ''} style="transform:scale(1.3);margin-top:5px;" />
            <div>
              <div>${n.title}</div>
              <small style="color:var(--mint);">المصدر: ${n.source_name} • ${n.published_at || ''}</small>
            </div>
          </label>
          <textarea class="news-edit" data-id="${n.id}" placeholder="تعديل اختياري لصياغة الخبر...">${n.edited_text || n.summary || ''}</textarea>
        </div>
      `).join('')}
      <button class="btn gold" onclick="approveNews('${wr.run_id}')">✅ اعتماد الأخبار المختارة وتشغيل الشورت #1 + باقي اليوم أوتوماتيك</button>
    `;
  }

  const outs = STATE.outputs || [];
  const byRun = {};
  const runOrder = [];
  outs.forEach(o => {
    const k = o.run_id || o.run_date || 'unknown';
    if (!byRun[k]) {
      byRun[k] = { run_id: k, run_date: o.run_date || '', episode_num: o.episode_num || '', legend_name: o.legend_name || '', items: [] };
      runOrder.push(k);
    }
    byRun[k].items.push(o);
  });
  const latestRunKey = runOrder[0] || '';
  if (!window.ZAM_SELECTED_DAY || !byRun[window.ZAM_SELECTED_DAY]) {
    window.ZAM_SELECTED_DAY = latestRunKey;
  }
  const activeGrp = byRun[window.ZAM_SELECTED_DAY];
  const prevKeys = runOrder.slice(1);
  const toolbarHtml = runOrder.length ? `
    <div style="grid-column:1/-1;display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;background:#07261C;border:1px solid #134E3A;padding:12px 16px;border-radius:14px;margin-bottom:4px;">
      <div>
        <span class="badge" style="background:#065F46;color:#A7F3D0;">${window.ZAM_SELECTED_DAY === latestRunKey ? '📌 اليوم الحالي المعروض' : '🗂️ يوم سابق'}</span>
        <strong style="margin-right:8px;font-size:15px;">${activeGrp ? (activeGrp.run_date + ' — ح#' + activeGrp.episode_num + ' (' + activeGrp.legend_name + ')') : ''}</strong>
        <span style="font-size:12px;color:#A7F3D0;margin-right:8px;">(${activeGrp ? activeGrp.items.length : 0} مخرج • الحذف التلقائي بعد 5 أيام)</span>
      </div>
      <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;">
        <select id="zamDaySelect" onchange="selectZamDay(this.value)" style="background:#041A13;color:#ECFDF5;border:1px solid #10B981;border-radius:10px;padding:8px 12px;font-family:inherit;font-size:13px;">
          <option value="${latestRunKey}" ${window.ZAM_SELECTED_DAY === latestRunKey ? 'selected' : ''}>🟢 اليوم الحالي: ${byRun[latestRunKey].run_date} (${byRun[latestRunKey].legend_name})</option>
          ${prevKeys.length ? `<optgroup label="الأيام السابقة (تُحذف تلقائياً بعد 5 أيام)">${prevKeys.map(pk => `<option value="${pk}" ${window.ZAM_SELECTED_DAY === pk ? 'selected' : ''}>📁 ${byRun[pk].run_date} — ح#${byRun[pk].episode_num} (${byRun[pk].legend_name})</option>`).join('')}</optgroup>` : ''}
        </select>
        <button class="btn" style="background:#7F1D1D;color:#FEE2E2;border:1px solid #DC2626;" onclick="runZamPurge()">🧹 حذف ما تجاوز 5 أيام</button>
      </div>
    </div>` : '';
  const visibleOuts = activeGrp ? activeGrp.items : [];
  document.getElementById('outputsGrid').innerHTML = toolbarHtml + (visibleOuts.map(o => {
    const enc = encodeURIComponent(o.file_path);
    const preview = o.media_kind === 'video'
      ? `<video controls preload="metadata" src="/api/files/stream?path=${enc}"></video>`
      : (o.media_kind === 'image' ? `<img src="/api/files/stream?path=${enc}" />` : `<div style="height:120px;display:flex;align-items:center;justify-content:center;background:#041A13;color:#6EE7B7;font-weight:900;">📝 ملف نشر جاهز (${o.slot_key})</div>`);
    const dur = o.duration_sec ? (o.duration_sec >= 90 ? (o.duration_sec/60).toFixed(2)+' د' : o.duration_sec+' ث') : '';
    const seoBtn = (o.media_kind === 'video') ? `<button class="btn gold" onclick="openZamSeo(${o.id}, false)">📋 باقة النشر (SEO)</button>` : '';
    return `
      <div class="mcard">
        ${preview}
        <div class="meta">
          <div style="display:flex;justify-content:space-between;align-items:center;">
            <span class="badge">${o.run_date} • #${o.episode_num}</span>
            <span style="color:var(--gold);font-size:12px;font-weight:800;">${o.resolution || ''} ${dur ? '• '+dur : ''} • ${o.size_mb} MB</span>
          </div>
          <div style="font-weight:800;font-size:15px;">${o.title}</div>
          <div class="actions" style="display:flex;gap:8px;flex-wrap:wrap;">
            <a class="btn" href="/api/files/download?path=${enc}">⬇️ تحميل الملف</a>
            ${seoBtn}
          </div>
        </div>
      </div>`;
  }).join('') || '<p>لا توجد مخرجات بعد.</p>');

  const an = STATE.analytics || {};
  document.getElementById('tblRolling').innerHTML = `<table><thead><tr><th>الدورة</th><th>التاريخ</th><th>الأسطورة</th><th>الحالة</th><th>المخرجات</th><th>متوسط 7 أيام (Window)</th><th>الإجمالي التراكمي</th></tr></thead><tbody>` +
    (an.rolling_runs || []).map(r => `<tr><td>${r.run_id}</td><td>${r.run_date}</td><td>${r.legend_name}</td><td><span class="badge ${r.status}">${r.status}</span></td><td>${r.outputs_count}</td><td>${r.rolling_7d_avg_outputs}</td><td>${r.cumulative_outputs}</td></tr>`).join('') + `</tbody></table>`;

  document.getElementById('tblVision').innerHTML = `<table><thead><tr><th>الحلقة</th><th>الأسطورة</th><th>المفحوص</th><th>مقبول</th><th>مرفوض</th><th>نسبة الرفض %</th><th>مصادر مسمّمة</th><th>متوسط الثقة</th><th>الترتيب (RANK)</th></tr></thead><tbody>` +
    (an.vision_evals || []).map(v => `<tr><td>#${v.episode_num}</td><td>${v.legend_name}</td><td>${v.total_checked}</td><td>${v.approved_cnt}</td><td>${v.rejected_cnt}</td><td><strong>${v.rejection_rate_pct || 0}%</strong></td><td>${v.poisoned_cnt}</td><td>${v.avg_approved_conf_pct || 0}%</td><td>#${v.strictness_rank}</td></tr>`).join('') + `</tbody></table>`;

  document.getElementById('tblAgents').innerHTML = `<table><thead><tr><th>الوكيل (Agent)</th><th>التشغيلات</th><th>الناجحة</th><th>التعافي التلقائي</th><th>معدل النجاح %</th><th>متوسط المدة (ث)</th></tr></thead><tbody>` +
    (an.agent_stats || []).map(a => `<tr><td>${a.agent_name}</td><td>${a.total_runs}</td><td>${a.succeeded}</td><td>${a.recovered}</td><td><strong>${a.success_rate_pct || 0}%</strong></td><td>${a.avg_sec || 0}</td></tr>`).join('') + `</tbody></table>`;
}

async function wakeSystem() {
  document.getElementById('btnWake').disabled = true;
  await fetch('/api/system/wake', {method: 'POST'});
  poll();
}

async function stopActiveRun() {
      if (!confirm('إيقاف دورة الإنتاج الحالية فوراً؟')) return;
      const r = await fetch('/api/runs/stop', {method: 'POST'});
      const d = await r.json();
      alert(d.message || 'تم إرسال أمر الإيقاف.');
      poll();
    }

    async function sleepSystem() {
  if (!confirm('تحويل النظام لوضع السكون الآمن وإيقاف PostgreSQL (مع حفظ كل البيانات)؟')) return;
  const r = await fetch('/api/system/sleep', {method: 'POST'});
  const d = await r.json();
  if (!r.ok) { alert(d.detail || 'تعذر الإيقاف الآن'); return; }
  poll();
}

async function startShortsOnly() {
  const ep = parseInt(document.getElementById('epSelect').value, 10);
  const r = await fetch('/api/runs/start', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({episode_num: ep, include_longform: false})});
  const d = await r.json();
  alert(d.message || d.detail || 'بدأ إنتاج الشورتس كاملة (1–4)');
  poll();
}

async function startLongformOnly() {
  const ep = parseInt(document.getElementById('epSelect').value, 10);
  const r = await fetch('/api/runs/start-longform', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({episode_num: ep, include_short5: true})});
  const d = await r.json();
  alert(d.message || d.detail || 'بدأ إنتاج الحلقة الكاملة لوحدها');
  poll();
}

async function startRun() { return startShortsOnly(); }

async function approveNews(runId) {
  const chks = Array.from(document.querySelectorAll('.news-chk'));
  const items = chks.map(c => {
    const id = parseInt(c.dataset.id, 10);
    const ed = document.querySelector(`.news-edit[data-id="${id}"]`);
    return {id, selected: c.checked, edited_text: ed ? ed.value : ''};
  });
  const r = await fetch(`/api/runs/${runId}/approve-news`, {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({items})});
  const d = await r.json();
  alert(d.message || d.detail);
  document.getElementById('newsRoom').dataset.loadedRun = '';
  poll();
}


async function retryFailed(runId) {
  const r = await fetch(`/api/runs/${runId}/retry-failed`, {method: 'POST'});
  const d = await r.json();
  alert(d.message || d.detail || 'بدأ الاستكمال');
  poll();
}

async function toggleAutoPilot() {
  const enabled = document.getElementById('chkAutoPilot').checked;
  const ep = parseInt(document.getElementById('epSelect').value || '2', 10);
  await fetch('/api/autopilot', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({enabled, next_episode: ep})});
}

async function syncDisk() {
  const r = await fetch('/api/sync-artifacts', {method:'POST'});
  const d = await r.json();
  alert('تمت مزامنة الملفات الحقيقية مع PostgreSQL: ' + JSON.stringify(d.synced));
  poll();
}

poll();

  function _escZ(s) {
    return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  }
  function selectZamDay(runKey) {
    window.ZAM_SELECTED_DAY = runKey;
    render();
  }
  async function runZamPurge() {
    if (!confirm('تطبيق سياسة الـ 5 أيام وحذف جميع الفيديوهات والثمنيلات والمصادر للأيام التي تجاوزت 5 أيام نهائياً؟')) return;
    const r = await fetch('/api/newsroom/purge-old', {method:'POST'});
    const d = await r.json();
    if (!r.ok) { alert(d.detail || 'تعذر التنظيف'); return; }
    alert(`تم الفحص بنجاح:\nالأيام المحذوفة (>5 أيام): ${(d.purged_runs || []).length}\nالمجلدات المحذوفة: ${(d.removed_paths || []).length}`);
    poll();
  }
  function copyTextBox(elId, btn) {
    const el = document.getElementById(elId);
    const val = el ? (el.value !== undefined ? el.value : el.innerText) : '';
    navigator.clipboard.writeText(val).then(() => {
      const old = btn.textContent;
      btn.textContent = '✅ تم النسخ';
      setTimeout(() => { btn.textContent = old; }, 1400);
    });
  }
  async function openZamSeo(outputId, force) {
    const modal = document.getElementById('zamSeoModal');
    const body = document.getElementById('zamSeoBody');
    document.getElementById('zamSeoTitle').textContent = '📋 جاري تحليل أفضل 3 عناوين ووصف وتاجز يوتيوب...';
    body.innerHTML = '<div style="padding:28px;text-align:center;color:#A7F3D0;">⏳ لحظات — إيجنت YouTube SEO يحلل محتوى الفيديو...</div>';
    modal.style.display = 'flex';
    const r = await fetch(`/api/newsroom/seo/${outputId}?force=${force ? 'true' : 'false'}`);
    const d = await r.json();
    if (!r.ok) {
      body.innerHTML = `<div style="color:#FCA5A5;padding:16px;">⚠️ ${_escZ(d.detail || 'فشل التحليل')}</div>`;
      return;
    }
    document.getElementById('zamSeoTitle').textContent = `📋 باقة النشر ليوتيوب — ${d.file_name || ('#' + outputId)} (${d.item_type === 'longform' ? 'فيديو كامل' : 'شورت'})`;
    const titlesHtml = (d.titles || []).map((t, i) => `
      <div style="background:#041A13;border:1px solid #134E3A;border-radius:12px;padding:12px;margin-bottom:8px;">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:6px;">
          <span class="badge" style="background:#065F46;color:#A7F3D0;">#${i+1} • ${_escZ(t.angle)} • قوة النقر ${t.score || 92}/100</span>
          <button class="btn" style="padding:4px 10px;font-size:12px;" onclick="copyTextBox('zTitle_${i}', this)">📋 نسخ العنوان</button>
        </div>
        <div id="zTitle_${i}" style="font-size:16px;font-weight:800;color:#FFF;margin-bottom:4px;">${_escZ(t.title)}</div>
        <div style="font-size:12px;color:#A7F3D0;">${_escZ(t.ctr_reason)}</div>
      </div>`).join('');
    body.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px;">
        <span style="font-size:12px;color:#A7F3D0;">${d.cached ? '⚡ محمّل من الكاش المحفوظ' : '✨ تم توليده الآن'}</span>
        <button class="btn gold" style="padding:6px 12px;font-size:12px;" onclick="openZamSeo(${outputId}, true)">🔄 إعادة التحليل بالذكاء الاصطناعي</button>
      </div>
      <h4 style="margin:8px 0;color:#FBBF24;">🏆 أفضل 3 عناوين مقترحة ليوتيوب</h4>
      ${titlesHtml}
      <div style="margin-top:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
          <h4 style="margin:0;color:#FBBF24;">📝 الوصف الجاهز للصق (Description)</h4>
          <button class="btn" style="padding:4px 10px;font-size:12px;" onclick="copyTextBox('zSeoDesc', this)">📋 نسخ الوصف</button>
        </div>
        <textarea id="zSeoDesc" readonly style="width:100%;min-height:150px;background:#041A13;color:#ECFDF5;border:1px solid #134E3A;border-radius:10px;padding:10px;font-family:inherit;line-height:1.6;">${_escZ(d.description)}</textarea>
      </div>
      <div style="margin-top:14px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;">
          <h4 style="margin:0;color:#FBBF24;">🏷️ الكلمات المفتاحية (Tags)</h4>
          <button class="btn" style="padding:4px 10px;font-size:12px;" onclick="copyTextBox('zSeoTags', this)">📋 نسخ كل التاجز</button>
        </div>
        <textarea id="zSeoTags" readonly style="width:100%;min-height:68px;background:#041A13;color:#A7F3D0;border:1px solid #134E3A;border-radius:10px;padding:10px;font-family:inherit;">${_escZ(d.tags_csv)}</textarea>
      </div>
      <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:10px;margin-top:14px;">
        <div style="background:#041A13;border:1px solid #134E3A;border-radius:10px;padding:10px;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:6px;"><strong style="color:#6EE7B7;">📌 التعليق المثبّت</strong><button class="btn" style="padding:3px 8px;font-size:11px;" onclick="copyTextBox('zSeoPin', this)">نسخ</button></div>
          <div id="zSeoPin" style="font-size:13px;color:#ECFDF5;">${_escZ(d.pinned_comment)}</div>
        </div>
        <div style="background:#041A13;border:1px solid #134E3A;border-radius:10px;padding:10px;">
          <strong style="color:#FBBF24;display:block;margin-bottom:6px;">🎨 نص مقترح للثمنيل + نصيحة النشر</strong>
          <div style="font-size:13px;color:#FFF;margin-bottom:6px;"><strong>الثمنيل:</strong> ${_escZ(d.thumbnail_text_tip)}</div>
          <div style="font-size:12px;color:#A7F3D0;">${_escZ(d.best_publish_note)}</div>
        </div>
      </div>`;
  }
  </script>
  <div id="zamSeoModal" onclick="if(event.target===this)this.style.display='none'" style="display:none;position:fixed;inset:0;background:rgba(0,0,0,0.78);z-index:9999;align-items:center;justify-content:center;padding:18px;">
    <div style="background:#062319;border:1px solid #10B981;border-radius:18px;max-width:860px;width:100%;max-height:88vh;overflow-y:auto;padding:20px;box-shadow:0 24px 60px rgba(0,0,0,0.6);">
      <div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #134E3A;padding-bottom:10px;margin-bottom:12px;">
        <strong id="zamSeoTitle" style="font-size:17px;color:#ECFDF5;">📋 باقة النشر</strong>
        <button class="btn" onclick="document.getElementById('zamSeoModal').style.display='none'">✖ إغلاق</button>
      </div>
      <div id="zamSeoBody"></div>
    </div>
  </div>
  </body></html>"""



@app.get("/api/newsroom/seo/{output_id}")
def api_newsroom_seo(output_id: int, force: bool = False) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    try:
        from src.explainer.youtube_seo_agent import get_newsroom_output_seo
        return get_newsroom_output_seo(output_id, force=force)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/newsroom/purge-old")
def api_newsroom_purge_old(days: int = 5) -> Dict[str, Any]:
    if not check_db_alive(timeout_sec=2):
        raise HTTPException(status_code=503, detail="قاعدة البيانات في وضع السكون.")
    from src.control_plane.retention_manager import purge_old_newsroom_days
    return purge_old_newsroom_days(retention_days=max(1, int(days)))


@app.get("/", response_class=HTMLResponse)
def dashboard_home() -> HTMLResponse:
    return HTMLResponse(inject_studio_chrome(COMMAND_CENTER_HTML, "command_center", wrapped_channel=False))


@app.get("/newsroom", response_class=HTMLResponse)
def newsroom_workspace():
    return inject_studio_chrome(DASHBOARD_HTML, "newsroom", wrapped_channel=True)


@app.get("/api/system/command-center")
def api_system_command_center():
    try:
        _rs = api_system_resilience()
    except Exception:
        _rs = None
    return get_command_center_snapshot(resilience=_rs)


@app.post("/api/system/backup-now")
def api_system_backup_now():
    import subprocess
    script = Path(__file__).resolve().parents[2] / "scripts" / "backup_postgres.sh"
    if not script.exists():
        return {"ok": False, "output": "backup_postgres.sh not found"}
    proc = subprocess.run(["bash", str(script)], capture_output=True, text=True, timeout=60)
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "output": (proc.stdout or "") + (proc.stderr or ""),
    }
