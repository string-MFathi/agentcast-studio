"""LangGraph Daily Production Graph with PostgreSQL Checkpointer & Human-in-the-Loop News Approval."""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)

import inspect
import json
import yaml
import shutil
import subprocess
import sys
import time
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, TypedDict

import httpx
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.db.postgres_store import (
    get_pool,
    record_output,
    save_news_candidates,
    sync_real_disk_artifacts,
    upsert_daily_run,
    upsert_step,
)

ROSTER_PATH = ROOT / "config/series_roster.json"
RELEASES_ROOT = ROOT / "output/production_releases"


class DailyPipelineState(TypedDict, total=False):
    run_id: str
    episode_num: int
    legend_name: str
    legend_slug: str
    release_dir: str
    include_longform: bool
    news_candidates: List[Dict[str, Any]]
    approved_news: List[Dict[str, Any]]
    curated_brief_path: str
    completed_steps: List[str]
    status: str



import threading as _dg_threading

_CANCEL_EVENT = _dg_threading.Event()
_ACTIVE_SUBPROCS: set = set()


def clear_cancel_run() -> None:
    _CANCEL_EVENT.clear()


def is_cancel_requested() -> bool:
    return _CANCEL_EVENT.is_set()


def request_cancel_run() -> None:
    _CANCEL_EVENT.set()
    for p in list(_ACTIVE_SUBPROCS):
        try:
            p.terminate()
        except Exception:
            logger.debug("Suppressed non-fatal exception", exc_info=True)


def _load_sources_cfg() -> Dict[str, Any]:
    cfg_p = ROOT / "config" / "sources.yaml"
    if cfg_p.exists():
        try:
            return yaml.safe_load(cfg_p.read_text(encoding="utf-8")) or {}
        except Exception:
            return {}
    return {}


def _get_newsroom_channel_name() -> str:
    ch = (_load_sources_cfg().get("channel") or {})
    return str(ch.get("name_en") or ch.get("name_ar") or "Demo Newsroom HITL")


def _load_series_roster() -> List[Dict[str, Any]]:
    for candidate in (ROOT / "data" / "series_roster.json", ROSTER_PATH, ROOT / "config" / "series_roster.json"):
        if candidate.exists():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                return list(data.get("legends") or data.get("players") or [])
            except Exception:
                continue
    return []


def _get_legend(episode_num: int) -> Dict[str, Any]:
    roster = _load_series_roster()
    leg = next((x for x in roster if int(x.get("ep") or x.get("day") or 0) == episode_num), None)
    if leg:
        return {
            "ep": episode_num,
            "slug": leg.get("slug") or f"{episode_num:02d}_episode",
            "name_ar": leg.get("name_ar") or leg.get("name_en") or f"Episode #{episode_num}",
            "name_en": leg.get("name_en") or leg.get("name_ar") or f"Episode #{episode_num}",
            "position": leg.get("position") or "Featured Subject",
            "nickname": leg.get("nickname") or "",
        }
    return {
        "ep": episode_num,
        "name_ar": f"Episode #{episode_num}",
        "name_en": f"Episode #{episode_num}",
        "slug": f"{episode_num:02d}_episode",
        "position": "Featured Subject",
        "nickname": "",
    }


def _fetch_newsroom_candidates_with_meta() -> tuple[List[Dict[str, Any]], List[str]]:
    """Collects newsroom candidates dynamically from config/sources.yaml and blueprints/newsroom_hitl.json."""
    items: List[Dict[str, Any]] = []
    errors: List[str] = []

    cfg = _load_sources_cfg()
    ch_name = _get_newsroom_channel_name()
    ns_cfg = cfg.get("news_sources") or {}
    cfg_queries = list(ns_cfg.get("queries") or [
        "AI engineering systems news",
        "Open source developer tools",
    ])
    rss_feeds: List[str] = list(ns_cfg.get("rss_feeds") or [])

    bp_p = ROOT / "blueprints" / "newsroom_hitl.json"
    if bp_p.exists():
        try:
            bp_data = json.loads(bp_p.read_text(encoding="utf-8"))
            for feed in bp_data.get("rss_feeds") or []:
                if feed not in rss_feeds:
                    rss_feeds.append(feed)
        except Exception as exc:
            errors.append(f"blueprint:{type(exc).__name__}")

    brief_files: List[Path] = []
    for folder in (ROOT / "output/briefs", ROOT / "output", ROOT / "data"):
        if folder.exists():
            brief_files.extend(folder.glob("*brief*.json"))
    brief_files.sort(key=lambda pf: pf.stat().st_mtime, reverse=True)
    if brief_files and (time.time() - brief_files[0].stat().st_mtime) < 86400:
        try:
            data = json.loads(brief_files[0].read_text(encoding="utf-8"))
            stories = data.get("stories") or data.get("news") or data.get("items") or []
            for st in stories[:8]:
                if isinstance(st, dict):
                    t = str(st.get("title") or st.get("headline") or "").strip()
                    s = str(st.get("summary") or st.get("details") or st.get("body") or t).strip()
                    src = str(st.get("source") or st.get("channel") or ch_name).strip()
                    if t and not any(t[:28] in x["title"] for x in items):
                        items.append({
                            "title": t,
                            "summary": s,
                            "source_name": src,
                            "source_url": str(st.get("url") or ""),
                            "published_at": str(st.get("published_at") or "Last 24h"),
                        })
        except Exception as exc:
            errors.append(f"brief:{type(exc).__name__}:{str(exc)[:80]}")

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; AgentCastNewsroomBot/2.0)",
        "Accept": "application/rss+xml, application/xml, text/xml;q=0.9, */*;q=0.8",
    }

    feed_urls: List[tuple[str, str]] = [(u, "rss") for u in rss_feeds]
    for q_raw in cfg_queries[:3]:
        q_enc = urllib.parse.quote_plus(f"{q_raw} when:2d")
        feed_urls.append((f"https://news.google.com/rss/search?q={q_enc}&hl=en-US&gl=US&ceid=US:en", q_raw[:24]))

    for rss_url, label in feed_urls:
        if len(items) >= 7:
            break
        for attempt in range(2):
            try:
                r = httpx.get(rss_url, headers=headers, timeout=18.0, follow_redirects=True)
                if r.status_code != 200:
                    errors.append(f"rss({label}):HTTP_{r.status_code}")
                    time.sleep(1.0)
                    continue
                root_xml = ET.fromstring(r.text)
                for item in root_xml.findall(".//item")[:10]:
                    raw_t = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    pub = (item.findtext("pubDate") or "Recent").strip()[:25]
                    src_el = item.find("source")
                    src_name = src_el.text.strip() if (src_el is not None and src_el.text) else ch_name
                    clean_t = raw_t.rsplit(" - ", 1)[0].strip() if " - " in raw_t else raw_t
                    if clean_t and not any(clean_t[:28] in x["title"] for x in items):
                        items.append({
                            "title": clean_t,
                            "summary": clean_t,
                            "source_name": src_name,
                            "source_url": link,
                            "published_at": pub,
                        })
                break
            except Exception as exc:
                errors.append(f"rss({label}):{type(exc).__name__}:{str(exc)[:80]}")
                time.sleep(1.0)

    return items[:10], errors


def _fetch_24h_newsroom_candidates() -> List[Dict[str, Any]]:
    items, _ = _fetch_newsroom_candidates_with_meta()
    return items

def _invoke_factory_safe(factory: Any, method_name: str, brief: Dict[str, Any], out_dir: Path) -> Optional[Path]:
    fn = getattr(factory, method_name)
    sig = inspect.signature(fn)
    kwargs: Dict[str, Any] = {}
    pos: List[Any] = []
    for p in sig.parameters.values():
        low = p.name.lower()
        if low in ("brief", "daily_brief", "news_brief", "data"):
            kwargs[p.name] = brief
        elif low in ("out_dir", "output_dir", "target_dir", "dst_dir"):
            kwargs[p.name] = out_dir
        elif p.default is inspect.Parameter.empty:
            pos.append(brief if len(pos) == 0 else out_dir)
    res = fn(*pos, **kwargs) if not pos else fn(*pos)
    if isinstance(res, (str, Path)):
        return Path(res)
    if isinstance(res, dict):
        for k in ("video_path", "path", "output_path", "mp4"):
            if res.get(k):
                return Path(res[k])
    return None


def _run_with_recovery(run_id: str, step_key: str, agent_name: str, fn_call, max_attempts: int = 2) -> Optional[Path]:
    t0 = time.time()
    upsert_step(run_id, step_key, agent_name, "running", append_log=f"[{datetime.now().strftime('%H:%M:%S')}] بدء تنفيذ {step_key}...")
    last_err = ""
    for attempt in range(1, max_attempts + 1):
        try:
            out_p = fn_call()
            elapsed = round(time.time() - t0, 1)
            recovered = attempt > 1
            st = "recovered" if recovered else "completed"
            upsert_step(
                run_id, step_key, agent_name, st,
                attempt_count=attempt, recovered=recovered, duration_sec=elapsed,
                output_path=str(out_p.relative_to(ROOT)) if (out_p and out_p.exists() and out_p.resolve().is_relative_to(ROOT.resolve())) else str(out_p or ""),
                append_log=f"[{datetime.now().strftime('%H:%M:%S')}] اكتمل بنجاح ({elapsed}s | محاولة {attempt})",
            )
            return out_p
        except Exception as exc:
            last_err = str(exc)[:300]
            upsert_step(run_id, step_key, agent_name, "running", attempt_count=attempt, error_message=last_err, append_log=f"[{datetime.now().strftime('%H:%M:%S')}] ⚠️ محاولة {attempt} فشلت: {last_err}")
            if attempt < max_attempts:
                time.sleep(4 * attempt)
    elapsed = round(time.time() - t0, 1)
    upsert_step(run_id, step_key, agent_name, "failed", attempt_count=max_attempts, duration_sec=elapsed, error_message=last_err, append_log=f"[{datetime.now().strftime('%H:%M:%S')}] ❌ توقفت الخطوة بعد {max_attempts} محاولات.")
    return None


def collect_news_node(state: DailyPipelineState) -> DailyPipelineState:
    run_id = state["run_id"]
    upsert_daily_run(run_id, state["episode_num"], state["legend_name"], status="collecting_news", current_step="collect_news", release_dir=state["release_dir"])
    t0 = time.time()
    upsert_step(run_id, "collect_news", "NewsCollectorAgent", "running", append_log="جاري مسح أخبار الأخبار التقنية (24h مع توسيع تلقائي حتى 72h عند الحاجة)...")
    raw_items, errs = _fetch_newsroom_candidates_with_meta()
    saved = save_news_candidates(run_id, raw_items)
    elapsed = round(time.time() - t0, 1)
    if not saved:
        err_detail = " | ".join(errs[-3:]) if errs else "لم تُرجع المصادر أي أخبار"
        upsert_step(run_id, "collect_news", "NewsCollectorAgent", "failed", duration_sec=elapsed, error_message=err_detail[:280], append_log=f"⚠️ فشل جلب الأخبار (0 خبر): {err_detail}")
        upsert_daily_run(run_id, state["episode_num"], state["legend_name"], status="failed", current_step="collect_news", release_dir=state["release_dir"])
        raise RuntimeError(f"فشل جمع الأخبار اليومية لـ {run_id}: {err_detail}")
    upsert_step(run_id, "collect_news", "NewsCollectorAgent", "completed", duration_sec=elapsed, append_log=f"تم تجميع {len(saved)} خبر مرشح — بانتظار اختيارك في الداشبورد.")
    upsert_daily_run(run_id, state["episode_num"], state["legend_name"], status="waiting_news_approval", current_step="human_news_approval", release_dir=state["release_dir"])
    return {"news_candidates": saved, "status": "waiting_news_approval"}

def human_news_approval_node(state: DailyPipelineState) -> DailyPipelineState:
    decision = interrupt({
        "stage": "news_approval",
        "run_id": state["run_id"],
        "candidates_count": len(state.get("news_candidates") or []),
    })
    approved_items = (decision or {}).get("approved_items") or []
    rel_dir = ROOT / state["release_dir"]
    rel_dir.mkdir(parents=True, exist_ok=True)
    brief_obj = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "channel": "استوديو الأخبار",
        "approved_by_human": True,
        "stories": approved_items,
    }
    brief_p = rel_dir / "approved_news_brief.json"
    brief_p.write_text(json.dumps(brief_obj, ensure_ascii=False, indent=2), encoding="utf-8")
    upsert_daily_run(state["run_id"], state["episode_num"], state["legend_name"], status="running", current_step="short_01", release_dir=state["release_dir"])
    return {"approved_news": approved_items, "curated_brief_path": str(brief_p), "status": "running"}


def produce_short1_node(state: DailyPipelineState) -> DailyPipelineState:
    run_id = state["run_id"]
    rel_dir = ROOT / state["release_dir"]
    shorts_dir = rel_dir / "shorts"
    shorts_dir.mkdir(parents=True, exist_ok=True)
    brief = json.loads(Path(state["curated_brief_path"]).read_text(encoding="utf-8"))

    from src.production.shorts_factory import NewsroomShortsFactory
    factory = NewsroomShortsFactory()
    m1 = next((m for m in dir(factory) if m.startswith("build_short_01")), None)
    if m1:
        def _do():
            before = set(shorts_dir.glob("*.mp4"))
            p = _invoke_factory_safe(factory, m1, brief, shorts_dir)
            if not p or not p.exists():
                after = sorted(set(shorts_dir.glob("*.mp4")) - before, key=lambda x: x.stat().st_mtime, reverse=True)
                p = after[0] if after else None
            if not p or not p.exists():
                raise RuntimeError("لم يتم إنتاج ملف الشورت #1")
            if p.resolve().parent != shorts_dir.resolve():
                dst = shorts_dir / f"01_{p.name}"
                shutil.copy2(p, dst)
                p = dst
            record_output(run_id, "short_01", "الشورت #1 — نشرة الأخبار اليومية (معتمد بشرياً)", "video", p)
            return p
        _run_with_recovery(run_id, "short_01", "NewsAnchorAgent", _do)

    done = list(state.get("completed_steps") or []) + ["short_01"]
    return {"completed_steps": done}


def produce_autonomous_suite_node(state: DailyPipelineState) -> DailyPipelineState:
    run_id = state["run_id"]
    ep_num = int(state["episode_num"])
    rel_dir = ROOT / state["release_dir"]
    shorts_dir = rel_dir / "shorts"
    shorts_dir.mkdir(parents=True, exist_ok=True)

    from src.production.shorts_factory import NewsroomShortsFactory
    factory = NewsroomShortsFactory()
    _leg = _get_legend(ep_num)
    brief = {
        "date": datetime.now().strftime("%Y-%m-%d"),
        "channel": "استوديو الأخبار",
        "stories": state.get("approved_news") or [],
        "legend_of_the_day": {**_leg, "day": ep_num, "position": _leg.get("position") or "شخصية الحلقة"},
    }

    auto_jobs = [
        (2, "short_02", "Top5ArchiveAgent", "الشورت #2 — أهم 5 لحظات تاريخية"),
        (3, "short_03", "CrowdChantsAgent", "الشورت #3 — صوت المدرج والجمهور"),
        (4, "short_04", "QuizBuilderAgent", "الشورت #4 — اختبر معلوماتك"),
    ]
    for num, skey, agent, title in auto_jobs:
        if is_cancel_requested():
            raise RuntimeError("تم إيقاف الدورة بناءً على طلب المستخدم.")
        upsert_daily_run(run_id, ep_num, state["legend_name"], status="running", current_step=skey, release_dir=state["release_dir"])
        meth = next((m for m in dir(factory) if m.startswith(f"build_short_0{num}")), None)
        if not meth:
            continue
        def _run_s(m=meth, n=num, sk=skey, tl=title):
            before = set(shorts_dir.glob("*.mp4"))
            p = _invoke_factory_safe(factory, m, brief, shorts_dir)
            if not p or not p.exists():
                after = sorted(set(shorts_dir.glob("*.mp4")) - before, key=lambda x: x.stat().st_mtime, reverse=True)
                p = after[0] if after else None
            if not p or not p.exists():
                raise RuntimeError(f"تعذر إيجاد ملف MP4 لـ {sk}")
            if p.resolve().parent != shorts_dir.resolve():
                dst = shorts_dir / f"0{n}_{p.name}"
                shutil.copy2(p, dst)
                p = dst
            record_output(run_id, sk, tl, "video", p)
            return p
        _run_with_recovery(run_id, skey, agent, _run_s)

    ep_dir = ROOT / "output/longform" / state["legend_slug"]
    master_mp4 = ep_dir / f"EP{ep_num:02d}_{state['legend_slug']}_PRODUCTION_FINAL.mp4"
    if is_cancel_requested():
        raise RuntimeError("تم إيقاف الدورة بناءً على طلب المستخدم.")
    if state.get("include_longform") and not master_mp4.exists():
        upsert_daily_run(run_id, ep_num, state["legend_name"], status="running", current_step="longform", release_dir=state["release_dir"])
        def _do_ep():
            _run_subprocess_checked([sys.executable, str(ROOT / "src/longform/subject_research_agent.py"), "--episode", str(ep_num)])
            _run_subprocess_checked([sys.executable, str(ROOT / "src/longform/visual_curator_agent.py"), "--episode", str(ep_num), "--max-videos", "6"])
            _run_subprocess_checked([sys.executable, str(ROOT / "src/longform/render_longform_episode.py"), "--episode", str(ep_num)])
            dst = rel_dir / master_mp4.name
            shutil.copy2(master_mp4, dst)
            record_output(run_id, "longform", f"الفيديو الكامل #{ep_num} — {state['legend_name']} (1080p)", "video", dst)
            return dst
        _run_with_recovery(run_id, "longform", "LongformRenderer+CopyrightShield", _do_ep, max_attempts=1)
    elif master_mp4.exists():
        dst = rel_dir / master_mp4.name
        shutil.copy2(master_mp4, dst)
        record_output(run_id, "longform", f"الفيديو الكامل #{ep_num} — {state['legend_name']} (1080p)", "video", dst)
        upsert_step(run_id, "longform", "LongformRenderer+CopyrightShield", "completed", output_path=str(dst.relative_to(ROOT)))

    if master_mp4.exists():
        upsert_daily_run(run_id, ep_num, state["legend_name"], status="running", current_step="short_05", release_dir=state["release_dir"])
        def _do_s5():
            from src.shorts.short_promo_episode import build_promo_short_from_episode
            out5 = shorts_dir / f"05_promo_EP{ep_num:02d}_{state['legend_slug']}_FINAL.mp4"
            build_promo_short_from_episode(episode_num=ep_num, out_mp4=out5)
            record_output(run_id, "short_05", f"الشورت #5 — ترويجي للحلقة #{ep_num}", "video", out5)
            return out5
        _run_with_recovery(run_id, "short_05", "PromoHighlightAgent", _do_s5)

    upsert_daily_run(run_id, ep_num, state["legend_name"], status="running", current_step="thumbnails", release_dir=state["release_dir"])
    def _do_thumbs():
        from src.thumbnails.thumbnail_studio import build_all_thumbnails_for_day
        prev = build_all_thumbnails_for_day(episode_num=ep_num, release_dir=rel_dir)
        sync_real_disk_artifacts()
        return prev
    _run_with_recovery(run_id, "thumbnails", "ThumbnailStudio", _do_thumbs)

    st = _finalize_run_status(run_id, ep_num, state["legend_name"], state["release_dir"])
    return {"status": st}


_GRAPH = None
_CHECKPOINTER = None


def reset_graph() -> None:
    global _GRAPH, _CHECKPOINTER
    _GRAPH = None
    _CHECKPOINTER = None


def get_daily_graph():
    global _GRAPH, _CHECKPOINTER
    if _GRAPH is None:
        pool = get_pool()
        _CHECKPOINTER = PostgresSaver(pool)
        _CHECKPOINTER.setup()
        builder = StateGraph(DailyPipelineState)
        builder.add_node("collect_news", collect_news_node)
        builder.add_node("human_news_approval", human_news_approval_node)
        builder.add_node("produce_short1", produce_short1_node)
        builder.add_node("produce_autonomous_suite", produce_autonomous_suite_node)

        builder.add_edge(START, "collect_news")
        builder.add_edge("collect_news", "human_news_approval")
        builder.add_edge("human_news_approval", "produce_short1")
        builder.add_edge("produce_short1", "produce_autonomous_suite")
        builder.add_edge("produce_autonomous_suite", END)
        _GRAPH = builder.compile(checkpointer=_CHECKPOINTER)
    return _GRAPH


def start_daily_graph_run(episode_num: int, include_longform: bool = True, auto_triggered: bool = False) -> str:
    clear_cancel_run()
    leg = _get_legend(episode_num)
    today_s = datetime.now().strftime("%Y-%m-%d")
    run_id = f"day_{episode_num:02d}_{today_s}"
    rel_dir = RELEASES_ROOT / run_id
    rel_dir.mkdir(parents=True, exist_ok=True)
    upsert_daily_run(run_id, episode_num, leg["name_ar"], status="collecting_news", current_step="collect_news", release_dir=str(rel_dir.relative_to(ROOT)), auto_triggered=auto_triggered)

    graph = get_daily_graph()
    cfg = {"configurable": {"thread_id": run_id}}
    graph.invoke(
        {
            "run_id": run_id,
            "episode_num": episode_num,
            "legend_name": leg["name_ar"],
            "legend_slug": leg["slug"],
            "release_dir": str(rel_dir.relative_to(ROOT)),
            "include_longform": include_longform,
            "completed_steps": [],
        },
        config=cfg,
    )
    return run_id



def _run_subprocess_checked(cmd: List[str]) -> None:
    if is_cancel_requested():
        raise RuntimeError("تم إيقاف الدورة بناءً على طلب المستخدم.")
    proc = subprocess.Popen(cmd, cwd=str(ROOT), text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    _ACTIVE_SUBPROCS.add(proc)
    try:
        out, err = proc.communicate()
    finally:
        _ACTIVE_SUBPROCS.discard(proc)
    if out:
        sys.stdout.write(out[-4000:])
    if err:
        sys.stderr.write(err[-4000:])
    if is_cancel_requested():
        raise RuntimeError("تم إيقاف الدورة بناءً على طلب المستخدم.")
    if proc.returncode != 0:
        lines = [ln.strip() for ln in ((err or "") + "\n" + (out or "")).splitlines() if ln.strip()]
        tail = " | ".join(lines[-5:])[-450:]
        raise RuntimeError(tail or f"Command failed with exit code {proc.returncode}")



def _finalize_run_status(run_id: str, ep_num: int, legend_name: str, release_dir: str) -> str:
    with get_pool().connection() as conn:
        rows = conn.execute("SELECT status FROM step_executions WHERE run_id = %s", (run_id,)).fetchall()
    has_failed = any(r["status"] == "failed" for r in rows)
    final_st = "partial" if has_failed else "completed"
    upsert_daily_run(run_id, ep_num, legend_name, status=final_st, current_step=final_st, release_dir=release_dir)
    return final_st


def retry_failed_steps_for_run(run_id: str) -> str:
    clear_cancel_run()
    """Re-runs ONLY failed/missing steps (e.g., longform -> short_05 -> thumbnails) without redoing finished Shorts."""
    with get_pool().connection() as conn:
        run_row = conn.execute("SELECT * FROM daily_runs WHERE run_id = %s", (run_id,)).fetchone()
        if not run_row:
            raise ValueError(f"الدورة غير موجودة: {run_id}")
        srows = conn.execute("SELECT step_key, status FROM step_executions WHERE run_id = %s", (run_id,)).fetchall()

    done_keys = {r["step_key"] for r in srows if r["status"] in ("completed", "recovered")}
    ep_num = int(run_row["episode_num"])
    leg = _get_legend(ep_num)
    rel_dir_str = str(run_row.get("release_dir") or f"output/production_releases/{run_id}")
    rel_dir = ROOT / rel_dir_str
    shorts_dir = rel_dir / "shorts"
    shorts_dir.mkdir(parents=True, exist_ok=True)
    ep_dir = ROOT / "output/longform" / leg["slug"]
    master_mp4 = ep_dir / f"EP{ep_num:02d}_{leg['slug']}_PRODUCTION_FINAL.mp4"

    upsert_daily_run(run_id, ep_num, leg["name_ar"], status="running", current_step="retry_failed", release_dir=rel_dir_str)

    if "longform" not in done_keys:
        upsert_daily_run(run_id, ep_num, leg["name_ar"], status="running", current_step="longform", release_dir=rel_dir_str)
        def _do_ep():
            if not (ep_dir / "episode_script.json").exists():
                _run_subprocess_checked([sys.executable, str(ROOT / "src/longform/subject_research_agent.py"), "--episode", str(ep_num)])
            if not (ep_dir / "verified_media_catalog.json").exists():
                _run_subprocess_checked([sys.executable, str(ROOT / "src/longform/visual_curator_agent.py"), "--episode", str(ep_num), "--max-videos", "6"])
            if not master_mp4.exists():
                _run_subprocess_checked([sys.executable, str(ROOT / "src/longform/render_longform_episode.py"), "--episode", str(ep_num)])
            dst = rel_dir / master_mp4.name
            shutil.copy2(master_mp4, dst)
            record_output(run_id, "longform", f"الفيديو الكامل #{ep_num} — {leg['name_ar']} (1080p)", "video", dst)
            return dst
        _run_with_recovery(run_id, "longform", "LongformRenderer+CopyrightShield", _do_ep, max_attempts=1)

    if master_mp4.exists() and "short_05" not in done_keys:
        upsert_daily_run(run_id, ep_num, leg["name_ar"], status="running", current_step="short_05", release_dir=rel_dir_str)
        def _do_s5():
            from src.shorts.short_promo_episode import build_promo_short_from_episode
            out5 = shorts_dir / f"05_promo_EP{ep_num:02d}_{leg['slug']}_FINAL.mp4"
            build_promo_short_from_episode(episode_num=ep_num, out_mp4=out5)
            record_output(run_id, "short_05", f"الشورت #5 — ترويجي للحلقة #{ep_num}", "video", out5)
            return out5
        _run_with_recovery(run_id, "short_05", "PromoHighlightAgent", _do_s5)

    if "thumbnails" not in done_keys:
        upsert_daily_run(run_id, ep_num, leg["name_ar"], status="running", current_step="thumbnails", release_dir=rel_dir_str)
        def _do_thumbs():
            from src.thumbnails.thumbnail_studio import build_all_thumbnails_for_day
            prev = build_all_thumbnails_for_day(episode_num=ep_num, release_dir=rel_dir)
            sync_real_disk_artifacts()
            return prev
        _run_with_recovery(run_id, "thumbnails", "ThumbnailStudio", _do_thumbs)

    sync_real_disk_artifacts()
    return _finalize_run_status(run_id, ep_num, leg["name_ar"], rel_dir_str)


def resume_daily_graph_with_news(run_id: str, approved_items: List[Dict[str, Any]]) -> None:
    clear_cancel_run()
    graph = get_daily_graph()
    cfg = {"configurable": {"thread_id": run_id}}
    graph.invoke(Command(resume={"approved_items": approved_items}), config=cfg)


def run_longform_only(episode_num: int, include_promo_short5: bool = True) -> str:
    """Runs ONLY the Full Documentary Episode (+ optional Short #5 & Thumbnails) without touching Shorts #1-#4."""
    clear_cancel_run()
    leg = _get_legend(episode_num)
    today_s = datetime.now().strftime("%Y-%m-%d")
    run_id = f"day_{episode_num:02d}_{today_s}"
    rel_dir = RELEASES_ROOT / run_id
    shorts_dir = rel_dir / "shorts"
    rel_dir.mkdir(parents=True, exist_ok=True)
    shorts_dir.mkdir(parents=True, exist_ok=True)

    rel_str = str(rel_dir.relative_to(ROOT))
    upsert_daily_run(run_id, episode_num, leg["name_ar"], status="running", current_step="longform", release_dir=rel_str)

    ep_dir = ROOT / "output/longform" / leg["slug"]
    master_mp4 = ep_dir / f"EP{episode_num:02d}_{leg['slug']}_PRODUCTION_FINAL.mp4"

    def _do_ep():
        if not master_mp4.exists():
            _run_subprocess_checked([sys.executable, str(ROOT / "src/longform/subject_research_agent.py"), "--episode", str(episode_num)])
            _run_subprocess_checked([sys.executable, str(ROOT / "src/longform/visual_curator_agent.py"), "--episode", str(episode_num), "--max-videos", "6"])
            _run_subprocess_checked([sys.executable, str(ROOT / "src/longform/render_longform_episode.py"), "--episode", str(episode_num)])
        if not master_mp4.exists():
            raise RuntimeError(f"لم يتم العثور على ملف الحلقة النهائي: {master_mp4.name}")
        dst = rel_dir / master_mp4.name
        shutil.copy2(master_mp4, dst)
        record_output(run_id, "longform", f"الفيديو الكامل #{episode_num} — {leg['name_ar']} (1080p)", "video", dst)
        return dst

    _run_with_recovery(run_id, "longform", "LongformRenderer+CopyrightShield", _do_ep, max_attempts=1)

    if include_promo_short5 and master_mp4.exists() and not is_cancel_requested():
        upsert_daily_run(run_id, episode_num, leg["name_ar"], status="running", current_step="short_05", release_dir=rel_str)
        def _do_s5():
            from src.shorts.short_promo_episode import build_promo_short_from_episode
            out5 = shorts_dir / f"05_promo_EP{episode_num:02d}_{leg['slug']}_FINAL.mp4"
            build_promo_short_from_episode(episode_num=episode_num, out_mp4=out5)
            record_output(run_id, "short_05", f"الشورت #5 — ترويجي للحلقة #{episode_num}", "video", out5)
            return out5
        _run_with_recovery(run_id, "short_05", "PromoHighlightAgent", _do_s5)

    if not is_cancel_requested():
        upsert_daily_run(run_id, episode_num, leg["name_ar"], status="running", current_step="thumbnails", release_dir=rel_str)
        def _do_thumbs():
            from src.thumbnails.thumbnail_studio import build_all_thumbnails_for_day
            prev = build_all_thumbnails_for_day(episode_num=episode_num, release_dir=rel_dir)
            sync_real_disk_artifacts()
            return prev
        _run_with_recovery(run_id, "thumbnails", "ThumbnailStudio", _do_thumbs)

    _finalize_run_status(run_id, episode_num, leg["name_ar"], rel_str)
    return run_id
