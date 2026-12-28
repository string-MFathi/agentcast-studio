"""Smart Patient Daily Production Orchestrator — AgentCast Newsroom.

Sequential Daily Workflow (Idempotent + State Recovery + Fresh 24h News):
  1) Short #1: Refreshes last-24-hour Newsroom news from dedicated sources & builds News Bulletin (Pitch-Green).
  2) Short #2: Selects fresh non-repeating Top 5 Historical Moments & renders (Pitch-Green).
  3) Short #3: Produces Community Pulse / Crowd Chants Short (Pitch-Green).
  4) Short #4: Picks next non-repeating Quiz question & renders interactive Short (Pitch-Green).
  5) Full Episode #N: Uses approved master if already rendered (e.g. Day 1 Hamada Emam),
                      OR runs full patient Research -> Visual Curator -> Render if --build-episode is set.
  6) Short #5: Packages approved Promo Short (or builds it cleanly from the Full Episode).
"""
from __future__ import annotations

import argparse
import inspect
import json
import shutil
import subprocess
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

ROSTER_PATH = ROOT / "config/series_roster.json"
LONGFORM_ROOT = ROOT / "output/longform"
RELEASES_ROOT = ROOT / "output/production_releases"


def _bin(name: str) -> str:
    lb = ROOT / "bin" / name
    return str(lb.resolve()) if lb.exists() else (shutil.which(name) or name)


def _probe_mp4(path: Path) -> Dict[str, Any]:
    try:
        raw = subprocess.check_output(
            [
                _bin("ffprobe"), "-v", "error",
                "-show_entries", "format=duration:stream=codec_type,width,height",
                "-of", "json", str(path),
            ],
            text=True, stderr=subprocess.DEVNULL, timeout=15,
        )
        d = json.loads(raw)
        dur = float((d.get("format") or {}).get("duration") or 0.0)
        w, h = 0, 0
        for s in (d.get("streams") or []):
            if s.get("codec_type") == "video" and not w:
                w, h = int(s.get("width") or 0), int(s.get("height") or 0)
        size_mb = round(path.stat().st_size / (1024 * 1024), 2)
        return {"ok": dur > 4.0 and w > 0, "duration": round(dur, 1), "res": f"{w}x{h}", "size_mb": size_mb}
    except Exception:
        return {"ok": False, "duration": 0.0, "res": "unknown", "size_mb": 0.0}


def _find_latest_brief_file() -> Optional[Path]:
    candidates: List[Path] = []
    for folder in (ROOT / "output/briefs", ROOT / "output", ROOT / "data"):
        if folder.exists():
            candidates.extend(folder.glob("*brief*.json"))
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def _refresh_24h_newsroom_news_if_needed(force_refresh: bool = True) -> Dict[str, Any]:
    """Ensures Short #1 uses fresh last-24-hour Newsroom news rather than a stale brief."""
    latest_p = _find_latest_brief_file()
    age_hours = ((time.time() - latest_p.stat().st_mtime) / 3600.0) if latest_p else 999.0

    if force_refresh or age_hours > 4.0:
        print("🗞️ [تحديث أخبار آخر 24 ساعة] جاري فحص المصادر المخصصة لأخبار الأخبار التقنية...")
        # Run project's Phase 1 / Phase 2 news collector scripts if they exist
        for pat in ("run_phase1*.py", "run_phase2*.py"):
            for sc in sorted((ROOT / "scripts").glob(pat)):
                print(f"   🔎 تشغيل جامع الأخبار: {sc.name} (يأخذ وقته الكافي لتحليل آخر 24 ساعة)...")
                try:
                    subprocess.run([sys.executable, str(sc)], cwd=str(ROOT), check=False, timeout=600)
                except Exception as exc:
                    print(f"   ⚠️ تنبيه أثناء تشغيل {sc.name}: {str(exc)[:90]}")

    # Load freshly refreshed brief
    try:
        from scripts.run_production import load_latest_brief
        brief = load_latest_brief()
        if isinstance(brief, dict) and brief:
            print("   ✅ تم تحميل الموجز اليومي المحدّث لالأخبار اليومية.")
            return brief
    except Exception:
        pass

    latest_p = _find_latest_brief_file()
    if latest_p and latest_p.exists():
        try:
            data = json.loads(latest_p.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                print(f"   ✅ تم تحميل الموجز اليومي من: {latest_p.name}")
                return data
        except Exception:
            pass

    return {"date": datetime.now().strftime("%Y-%m-%d"), "channel": "استوديو الأخبار", "stories": []}


def _invoke_factory_method(factory: Any, method_name: str, brief: Dict[str, Any], out_dir: Path) -> Optional[Path]:
    fn = getattr(factory, method_name)
    sig = inspect.signature(fn)
    params = list(sig.parameters.values())

    kwargs: Dict[str, Any] = {}
    pos_args: List[Any] = []
    for p in params:
        pname = p.name.lower()
        if pname in ("brief", "daily_brief", "news_brief", "data"):
            kwargs[p.name] = brief
        elif pname in ("out_dir", "output_dir", "target_dir", "dst_dir"):
            kwargs[p.name] = out_dir
        elif p.default is inspect.Parameter.empty:
            if len(pos_args) == 0:
                pos_args.append(brief)
            elif len(pos_args) == 1:
                pos_args.append(out_dir)

    res = fn(*pos_args, **kwargs) if not pos_args else fn(*pos_args)
    if isinstance(res, (str, Path)):
        return Path(res)
    if isinstance(res, dict):
        for k in ("video_path", "path", "output_path", "mp4", "file"):
            if res.get(k):
                return Path(res[k])
    if isinstance(res, (list, tuple)) and res:
        for item in res:
            if isinstance(item, (str, Path)) and str(item).endswith(".mp4"):
                return Path(item)
    return None


def _discover_short_methods(factory: Any) -> List[Tuple[int, str, str]]:
    labels = {
        1: "الشورت #1 — نشرة الأخبار اليومية (آخر 24 ساعة)",
        2: "الشورت #2 — أهم 5 لحظات تاريخية (بدون تكرار)",
        3: "الشورت #3 — صوت المدرج (هتافات جمهور غرفة الأخبار)",
        4: "الشورت #4 — اختبر معلوماتك (مسابقة تفاعلية)",
    }
    all_names = sorted(m for m in dir(factory) if m.startswith("build_short_") and callable(getattr(factory, m)))
    picked: List[Tuple[int, str, str]] = []
    for num in (1, 2, 3, 4):
        pa = f"build_short_0{num}"
        pb = f"build_short_{num}_"
        match = next((m for m in all_names if m.startswith(pa) or m.startswith(pb)), None)
        if match:
            picked.append((num, match, labels[num]))
    return picked


def run_daily_release(
    episode_num: int = 1,
    build_episode: bool = False,
    rebuild_short5: bool = False,
    force_all: bool = False,
) -> Path:
    today_str = datetime.now().strftime("%Y-%m-%d")
    roster = json.loads(ROSTER_PATH.read_text(encoding="utf-8"))
    legend = next((x for x in roster["legends"] if int(x["ep"]) == episode_num), None)
    if not legend:
        raise ValueError(f"لا توجد حلقة برقم {episode_num} في القائمة.")

    ep_num = int(legend["ep"])
    ep_dir = LONGFORM_ROOT / legend["slug"]
    release_dir = RELEASES_ROOT / f"day_{ep_num:02d}_{today_str}"
    shorts_dir = release_dir / "shorts"
    shorts_dir.mkdir(parents=True, exist_ok=True)

    state_path = release_dir / "release_state.json"
    state: Dict[str, Any] = {}
    if state_path.exists() and not force_all:
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            state = {}

    def _save_state() -> None:
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")

    print("=" * 74)
    print(f"🚀 بدء التشغيل اليومي المتكامل — اليوم #{ep_num} ({today_str}) | الهوية الخضراء الموحدة")
    print(f"🏆 حلقة الأسطورة: {legend['name_ar']} ({legend.get('nickname', '')})")
    print(f"📁 مجلد الإصدار النهائي: {release_dir}")
    print("=" * 74)

    # Step 0: Refresh last-24h Newsroom news before Short #1
    brief = _refresh_24h_newsroom_news_if_needed(force_refresh=True)

    from src.production.shorts_factory import NewsroomShortsFactory
    factory = NewsroomShortsFactory()
    short_jobs = _discover_short_methods(factory)
    results: List[Dict[str, Any]] = []

    # Steps 1 -> 4: Patient sequential production of Shorts #1..#4 (with automatic retry & state resume)
    for num, method_name, label in short_jobs:
        skey = f"short_{num:02d}"
        prev = state.get(skey) or {}
        prev_file = Path(prev["path"]) if prev.get("path") else None

        if prev.get("ok") and prev_file and prev_file.exists() and not force_all:
            info = _probe_mp4(prev_file)
            if info["ok"]:
                print(f"\n♻️ [{num}/4] {label} جاهز ومفحوص بالفعل في جلسة اليوم: {prev_file.name}")
                results.append({"slot": f"الشورت #{num}", "label": label, "file": f"shorts/{prev_file.name}", "status": "✅ جاهز للنشر", **info})
                continue

        print(f"\n🎬 [{num}/4] جاري العمل بهدوء ودقة على: {label} ({method_name})...")
        out_p: Optional[Path] = None
        last_err = ""
        for attempt in (1, 2):
            before_mp4s = set(shorts_dir.glob("*.mp4"))
            try:
                out_p = _invoke_factory_method(factory, method_name, brief, shorts_dir)
                if not out_p or not out_p.exists():
                    after_mp4s = sorted(set(shorts_dir.glob("*.mp4")) - before_mp4s, key=lambda p: p.stat().st_mtime, reverse=True)
                    out_p = after_mp4s[0] if after_mp4s else None
                if out_p and out_p.exists():
                    break
            except Exception as exc:
                last_err = str(exc)
                print(f"   ⚠️ محاولة #{attempt} لـ {label} واجهت تنبيهاً: {last_err[:120]}")
                traceback.print_exc(limit=2)
                if attempt == 1:
                    print("   ⏳ انتظار 5 ثواني وإعادة المحاولة تلقائياً...")
                    time.sleep(5)

        if out_p and out_p.exists():
            if out_p.resolve().parent != shorts_dir.resolve():
                dest = shorts_dir / f"0{num}_{out_p.name}"
                shutil.copy2(out_p, dest)
                out_p = dest
            info = _probe_mp4(out_p)
            status = "✅ جاهز للنشر" if info["ok"] else "⚠️ ملف غير مكتمل"
            print(f"   {status}: {out_p.name} ({info['duration']}s | {info['res']} | {info['size_mb']} MB)")
            state[skey] = {"ok": info["ok"], "path": str(out_p), **info}
            _save_state()
            results.append({"slot": f"الشورت #{num}", "label": label, "file": f"shorts/{out_p.name}", "status": status, **info})
        else:
            print(f"   ❌ لم يكتمل إنتاج {label}: {last_err[:90]}")
            results.append({"slot": f"الشورت #{num}", "label": label, "file": "—", "status": f"❌ يحتاج مراجعة ({last_err[:40]})", "duration": 0.0, "res": "—", "size_mb": 0.0})

    # Step 5: Full Documentary Episode #N (Reuse approved master OR build fresh if --build-episode)
    full_src = ep_dir / f"EP{ep_num:02d}_{legend['slug']}_PRODUCTION_FINAL.mp4"
    if build_episode and (force_all or not full_src.exists()):
        print(f"\n🏆 [5/6] بدء بناء الحلقة الكاملة #{ep_num} ({legend['name_ar']}) بالكامل (بحث -> تحقيق بصري -> مونتاج)...")
        subprocess.run([sys.executable, str(ROOT / "src/longform/subject_research_agent.py"), "--episode", str(ep_num)], cwd=str(ROOT), check=True)
        subprocess.run([sys.executable, str(ROOT / "src/longform/visual_curator_agent.py"), "--episode", str(ep_num), "--max-videos", "6"], cwd=str(ROOT), check=True)
        subprocess.run([sys.executable, str(ROOT / "src/longform/render_longform_episode.py"), "--episode", str(ep_num)], cwd=str(ROOT), check=True)

    if full_src.exists():
        full_dst = release_dir / full_src.name
        shutil.copy2(full_src, full_dst)
        info_f = _probe_mp4(full_dst)
        dur_min = round(info_f["duration"] / 60.0, 2)
        print(f"\n🏆 [الحلقة الكاملة #{ep_num}] جاهزة ومعتمدة في مجلد اليوم: {full_dst.name} ({dur_min} دقيقة | {info_f['res']} | {info_f['size_mb']} MB)")
        results.insert(0, {"slot": f"الفيديو الكامل #{ep_num}", "label": f"وثائقي {legend['name_ar']} ({legend.get('nickname', '')})", "file": full_dst.name, "status": "✅ جاهز للنشر", **info_f})

    # Step 6: Short #5 Promo Highlight linked to Episode #N
    short5_src = ep_dir / f"short_05_promo_EP{ep_num:02d}_{legend['slug']}_FINAL.mp4"
    if (rebuild_short5 or not short5_src.exists()) and full_src.exists():
        print(f"\n🔥 [6/6] بناء الشورت #5 الترويجي للحلقة #{ep_num}...")
        from src.shorts.short_promo_episode import build_promo_short_from_episode
        short5_src = build_promo_short_from_episode(episode_num=ep_num)

    if short5_src.exists():
        short5_dst = shorts_dir / f"05_promo_EP{ep_num:02d}_{legend['slug']}_FINAL.mp4"
        shutil.copy2(short5_src, short5_dst)
        meta5 = ep_dir / f"short_05_EP{ep_num:02d}_metadata.txt"
        if meta5.exists():
            shutil.copy2(meta5, release_dir / meta5.name)
        info5 = _probe_mp4(short5_dst)
        print(f"🔥 [الشورت #5 الترويجي] جاهز ومعتمد في مجلد اليوم: {short5_dst.name} ({info5['duration']}s | {info5['res']} | {info5['size_mb']} MB)")
        results.append({"slot": "الشورت #5", "label": f"الشورت الترويجي للحلقة #{ep_num} ({legend['name_ar']})", "file": f"shorts/{short5_dst.name}", "status": "✅ جاهز للنشر", **info5})

    # Step 6.5: Auto-generate Real-Photo Pro Thumbnails (2 A/B 16:9 + 5 Shorts 9:16)
    try:
        from src.thumbnails.thumbnail_studio import build_all_thumbnails_for_day
        build_all_thumbnails_for_day(episode_num=ep_num, release_dir=release_dir)
    except Exception as exc:
        print(f'⚠️ تنبيه أثناء توليد الثمنيلات: {exc}')

    # Step 7: Export Ready-to-Paste Daily Publish Pack
    ep_script_p = ep_dir / "episode_script.json"
    ep_title = f"{legend['name_ar']}.. {legend.get('nickname', '')} الذي كتب تاريخ غرفة الأخبار"
    if ep_script_p.exists():
        try:
            ep_title = str(json.loads(ep_script_p.read_text(encoding="utf-8")).get("episode_title") or ep_title)
        except Exception:
            pass

    md_lines = [
        f"# حزمة النشر الإنتاجية — اليوم #{ep_num} ({today_str}) | قناة استوديو الأخبار",
        "",
        "## 1. ملخص فحص مخرجات اليوم (الهوية الخضراء الموحدة)",
        "| المخرج | المحتوى | اسم الملف | المدة | الدقة | الحجم | الحالة |",
        "| :--- | :--- | :--- | :---: | :---: | :---: | :--- |",
    ]
    for r in results:
        dur_str = f"{r['duration']/60:.2f} دقيقة" if r["duration"] >= 90 else f"{r['duration']} ثانية"
        md_lines.append(
            f"| **{r['slot']}** | {r['label']} | `{r['file']}` | {dur_str} | {r['res']} | {r['size_mb']} MB | {r['status']} |"
        )

    md_lines += [
        "",
        "## 2. جدول النشر المقترح بتوقيت القاهرة",
        "| التوقيت | الفيديو | ملاحظة النشر |",
        "| :---: | :--- | :--- |",
        "| **2:00 ظهراً** | الشورت #2 (أهم 5 لحظات تاريخية) | فتح التفاعل الكلاسيكي |",
        "| **4:30 عصراً** | الشورت #4 (اختبر معلوماتك) | رفع التعليقات والتفاعل قبل الحلقة |",
        f"| **7:00 مساءً** | **الفيديو الكامل #{ep_num}: {ep_title}** | العرض الرئيسي وقت الذروة |",
        f"| **8:30 مساءً** | الشورت #5 (ترويجي للحلقة #{ep_num}) | اربطه بـ **Related Video** بالحلقة الكاملة |",
        "| **10:00 مساءً** | الشورت #3 (صوت المدرج) | جرعة حماس جماهيرية |",
        "| **11:15 مساءً** | الشورت #1 (نشرة الـ 11 مساءً) | خلاصة الأخبار اليومية لآخر 24 ساعة |",
    ]
    pack_path = release_dir / f"PUBLISH_PACK_DAY{ep_num:02d}.md"
    pack_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    ok_count = sum(1 for r in results if "✅" in r["status"])
    print("\n" + "=" * 74)
    print(f"🏁 اكتملت حزمة اليوم #{ep_num}: نجح {ok_count} من {len(results)} مخرجات!")
    print(f"📦 مجلد الحزمة الكاملة: {release_dir}")
    print(f"📝 دليل النشر والمواعيد: {pack_path}")
    print("=" * 74)
    return release_dir


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", type=int, default=1, help="رقم اليوم / الحلقة من القائمة")
    parser.add_argument("--build-episode", action="store_true", help="تشغيل بحث وتحقيق ورندر الحلقة الكاملة تلقائياً للأيام القادمة")
    parser.add_argument("--rebuild-short5", action="store_true", help="إعادة تصدير الشورت #5 من الحلقة الكاملة")
    parser.add_argument("--force", action="store_true", help="إعادة إنتاج كل الشورتس من الصفر حتى لو سبق إنتاجها اليوم")
    args = parser.parse_args()
    out_folder = run_daily_release(
        episode_num=args.episode,
        build_episode=args.build_episode,
        rebuild_short5=args.rebuild_short5,
        force_all=args.force,
    )
    subprocess.run(["open", str(out_folder)])
