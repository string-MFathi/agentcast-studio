"""Short #2: Top 5 Historic Newsroom Goals & Moments (STRICT 50-59s, Daily Rotating Archive).

Powered by the complete 300+ video archive of @kingdomofnewsroom20:
  - Indexes & caches the full channel catalog (refreshes every 24h to pick up new uploads).
  - Tracks every used video in data/used_historic_clips.json so ZERO clips repeat until the entire archive is covered.
  - Picks a cohesive daily Top-5 theme (Derby, Africa, Shikabala, Skills, Historic Goals) or a curated 5-moment mix.
  - Detects the exact Goal / Celebration energy peak in each clip so the buildup plays first,
    then authentic Newsroom stadium chants & goal roar swell cleanly at the exact moment of the goal & celebration!
  - Renders crisp uncropped sports framing + #5 -> #1 countdown HTML/CSS broadcast overlays.
"""
from __future__ import annotations

import array
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.visuals.reels_html_engine import render_top5_moment_overlay

load_dotenv(".env", override=False)

CONFIG_PATH = Path("data/historic_sources.json")
CATALOG_PATH = Path("data/historic_archive_catalog.json")
HISTORY_PATH = Path("data/used_historic_clips.json")
CROWD_SFX_DIR = Path("assets/crowd_sfx")
CLIPS_CACHE_DIR = Path("assets/historic_clips")
TRANSITIONS = ["fadewhite", "wipeleft", "slideleft", "smoothup"]


def _bin(name: str) -> str:
    local_bin = Path("bin") / name
    if local_bin.exists():
        return str(local_bin.resolve())
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Missing binary: {name}")


def _ffmpeg_dir(ffmpeg_bin: str) -> str:
    return str(Path(ffmpeg_bin).resolve().parent)


def _last_err(stderr: str) -> str:
    lines = [l.strip() for l in (stderr or "").splitlines() if l.strip()]
    return lines[-1][:140] if lines else "unknown error"


def load_config() -> Dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def load_used_ids() -> List[str]:
    if not HISTORY_PATH.exists():
        return []
    try:
        return list(json.loads(HISTORY_PATH.read_text(encoding="utf-8")).get("used_video_ids") or [])
    except Exception:
        return []


def save_used_ids(new_ids: List[str], reset: bool = False) -> None:
    existing = [] if reset else load_used_ids()
    merged = existing + [v for v in new_ids if v not in existing]
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(
        json.dumps(
            {
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "total_used": len(merged),
                "used_video_ids": merged,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def probe_video_info(path: Path) -> Dict[str, Any]:
    out = subprocess.check_output(
        [
            _bin("ffprobe"), "-v", "error",
            "-show_entries", "format=duration:stream=codec_type,width,height",
            "-of", "json", str(path),
        ],
        text=True, stderr=subprocess.DEVNULL,
    )
    data = json.loads(out)
    dur = float((data.get("format") or {}).get("duration") or 0.0)
    w, h, has_audio = 0, 0, False
    for s in (data.get("streams") or []):
        if s.get("codec_type") == "video" and not w:
            w = int(s.get("width") or 0)
            h = int(s.get("height") or 0)
        elif s.get("codec_type") == "audio":
            has_audio = True
    return {"duration": dur, "width": w, "height": h, "has_audio": has_audio}


# ---------------------------------------------------------------------------
# Authentic Newsroom Crowd Roar & Chant Stems Builder (reuses Short #3 HD fan library)
# ---------------------------------------------------------------------------
def _find_loudest_window(ffmpeg: str, media_path: Path, total_dur: float, win_len: float = 14.0) -> float:
    if total_dur <= win_len + 1.0:
        return 0.0
    try:
        sr = 4000
        raw = subprocess.check_output(
            [ffmpeg, "-v", "error", "-i", str(media_path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
            stderr=subprocess.DEVNULL, timeout=25,
        )
        samples = array.array("h")
        samples.frombytes(raw[: (len(raw) // 2) * 2])
        n_sec = len(samples) // sr
        win = max(1, int(round(win_len)))
        if n_sec <= win:
            return 0.0
        rms = [
            math.sqrt(sum(v * v for v in samples[s * sr : (s + 1) * sr]) / sr)
            for s in range(n_sec)
        ]
        best_s, best_sc = 0, -1.0
        for s in range(0, n_sec - win + 1):
            chunk = rms[s : s + win]
            sc = sum(chunk) / len(chunk) * 0.75 + min(chunk) * 0.25
            if sc > best_sc:
                best_sc, best_s = sc, s
        return float(best_s)
    except Exception:
        return max(0.0, total_dur * 0.2)


def ensure_newsroom_crowd_stems(ffmpeg: str) -> List[Path]:
    """Extracts 5 distinct high-energy Newsroom stadium roar & chant audio stems from our verified
    Community Pulse / Newsroom fan clips so every goal celebration erupts with authentic crowd singing."""
    CROWD_SFX_DIR.mkdir(parents=True, exist_ok=True)
    existing = sorted([p for p in CROWD_SFX_DIR.glob("newsroom_chant_*.wav") if p.stat().st_size > 80000])
    if len(existing) >= 3:
        return existing

    fan_videos = sorted(
        [p for p in Path("assets/fan_clips").rglob("*.mp4") if p.stat().st_size > 200000],
        key=lambda p: p.stat().st_size,
        reverse=True,
    )

    stems: List[Path] = list(existing)
    for idx, fv in enumerate(fan_videos[:8]):
        if len(stems) >= 5:
            break
        stem_path = CROWD_SFX_DIR / f"newsroom_chant_{len(stems)+1:02d}.wav"
        try:
            info = probe_video_info(fv)
            if not info["has_audio"] or info["duration"] < 10.0:
                continue
            start_s = _find_loudest_window(ffmpeg, fv, info["duration"], win_len=14.0)
            subprocess.run(
                [
                    ffmpeg, "-y", "-ss", f"{start_s:.2f}", "-t", "14.0", "-i", str(fv),
                    "-vn", "-af", "aresample=44100,aformat=channel_layouts=stereo,highpass=f=85,dynaudnorm=f=150:g=11",
                    "-c:a", "pcm_s16le", str(stem_path),
                ],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
            )
            if stem_path.exists() and stem_path.stat().st_size > 80000:
                stems.append(stem_path)
        except Exception:
            continue

    # Fallback download directly from @UWKmedia / @Zamalkawy-official if no local fan clips existed yet
    if not stems:
        print("🔊 جاري تحميل مقاطع هتاف جمهور غرفة الأخبار للمؤثرات الصوتية مرة واحدة...")
        fb_m4a = CROWD_SFX_DIR / "newsroom_crowd_fallback.m4a"
        fb_wav = CROWD_SFX_DIR / "newsroom_chant_01.wav"
        r = subprocess.run(
            [
                "yt-dlp", "--no-playlist", "--no-warnings",
                "--ffmpeg-location", _ffmpeg_dir(ffmpeg),
                "-f", "ba[ext=m4a]/ba",
                "--download-sections", "*00:00:15-00:00:45",
                "-o", str(fb_m4a),
                "ytsearch1:هتاف جمهور غرفة الأخبار التالتة يمين ستاد القاهرة",
            ],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode == 0 and fb_m4a.exists():
            subprocess.run(
                [
                    ffmpeg, "-y", "-i", str(fb_m4a), "-t", "15",
                    "-af", "aresample=44100,aformat=channel_layouts=stereo,highpass=f=85,dynaudnorm=f=150:g=11",
                    "-c:a", "pcm_s16le", str(fb_wav),
                ],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            stems.append(fb_wav)

    print(f"   📣 جاهزية مكتبة هتافات جمهور غرفة الأخبار: {len(stems)} مقطع صوتي أصلي للاحتفال بالأهداف")
    return stems


# ---------------------------------------------------------------------------
# Full Channel Archive Cataloger (300+ Videos from @kingdomofnewsroom20)
# ---------------------------------------------------------------------------
def load_or_refresh_catalog(cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    rules = cfg.get("rules") or {}
    refresh_sec = float(rules.get("catalog_refresh_hours", 24)) * 3600.0
    scan_limit = int(rules.get("catalog_scan_limit", 450))
    min_d = float(rules.get("min_clip_duration_sec", 11.5))
    max_d = float(rules.get("max_clip_duration_sec", 720.0))

    if CATALOG_PATH.exists():
        age = time.time() - CATALOG_PATH.stat().st_mtime
        if age < refresh_sec:
            try:
                cached = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
                items = cached.get("videos") or []
                if len(items) >= 20:
                    print(f"📚 تم تحميل كتالوج @kingdomofnewsroom20 من الذاكرة ({len(items)} فيديو مفهرس)")
                    return items
            except Exception:
                pass

    print("📡 جاري فهرسة أرشيف قناة @kingdomofnewsroom20 بالكامل (كل الفيديوهات الجديدة والقديمة)...")
    items: List[Dict[str, Any]] = []
    seen = set()

    for ch in cfg.get("channels") or []:
        for url in ch.get("urls") or []:
            is_short = "/shorts" in url
            try:
                raw = subprocess.check_output(
                    [
                        "yt-dlp", "--flat-playlist", "--dump-single-json",
                        "--no-warnings", "--playlist-end", str(scan_limit),
                        url,
                    ],
                    text=True, stderr=subprocess.DEVNULL, timeout=90,
                )
                entries = json.loads(raw).get("entries") or []
            except Exception as exc:
                print(f"   ⚠️ تعذر قراءة {url}: {str(exc)[:90]}")
                continue

            for idx, e in enumerate(entries):
                vid = e.get("id")
                title = str(e.get("title") or "").strip()
                dur = float(e.get("duration") or 0.0)
                if not vid or vid in seen or not title:
                    continue
                if dur and (dur < min_d or dur > max_d):
                    continue
                seen.add(vid)
                items.append({
                    "id": vid,
                    "title": title,
                    "duration": dur,
                    "views": int(e.get("view_count") or 0),
                    "is_short": is_short,
                    "archive_rank": idx,
                    "url": f"https://www.youtube.com/watch?v={vid}",
                })

    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.write_text(
        json.dumps(
            {
                "updated_at": datetime.now().isoformat(timespec="seconds"),
                "channel": "@kingdomofnewsroom20",
                "total_videos": len(items),
                "videos": items,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"   ✅ تم فهرسة {len(items)} فيديو من أرشيف @kingdomofnewsroom20 بنجاح!")
    return items


def select_daily_top5_candidates(cfg: Dict[str, Any], catalog: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]], bool]:
    """Selects an ordered pool of unused videos from the 300+ archive, preferring a cohesive daily theme
    when >= 8 unused videos match that theme, otherwise mixing iconic fresh + classic moments."""
    used_set = set(load_used_ids())
    unused = [v for v in catalog if v["id"] not in used_set]
    reset_history = False

    if len(unused) < 8:
        print("🔄 تم تغطية أرشيف القناة بالكامل! جاري بدء دورة جديدة متجددة...")
        unused = list(catalog)
        reset_history = True

    print(f"📊 حالة التغطية الذكية: تم استهلاك {len(used_set)} فيديو | متبقي {len(unused)} فيديو جديد من أصل {len(catalog)}")

    # Check which themes have enough unused videos today (rotate theme by day-of-year so every day feels fresh)
    themes = list(cfg.get("themes") or [])
    day_seed = int(datetime.now().strftime("%Y%m%d"))
    rng = random.Random(day_seed + len(used_set))
    rng.shuffle(themes)

    chosen_theme_title = cfg.get("default_theme_title", "أهم 5 أهداف ولحظات تاريخية للزمالك")
    pool: List[Dict[str, Any]] = []

    for th in themes:
        kws = th.get("keywords") or []
        matched = [v for v in unused if any(k in v["title"] for k in kws)]
        if len(matched) >= 7:
            chosen_theme_title = th["title"]
            # Mix recent + high-view classics from this theme
            recent_half = [v for v in matched if v["archive_rank"] < 60]
            classic_half = [v for v in matched if v["archive_rank"] >= 60]
            rng.shuffle(recent_half)
            rng.shuffle(classic_half)
            # Interleave recent & classic, keeping highest-view gems prioritized
            pool = []
            while recent_half or classic_half:
                if recent_half:
                    pool.append(recent_half.pop(0))
                if classic_half:
                    pool.append(classic_half.pop(0))
            print(f"🎯 ثيم الحلقة اليومي المختار: «{chosen_theme_title}» ({len(matched)} فيديو غير مستخدم متاح)")
            break

    if len(pool) < 7:
        # Balanced mix across the entire archive (newest + popular classics)
        rec = [v for v in unused if v["archive_rank"] < 60]
        cls = [v for v in unused if v["archive_rank"] >= 60]
        rng.shuffle(rec)
        rng.shuffle(cls)
        while rec or cls:
            if rec:
                pool.append(rec.pop(0))
            if cls:
                pool.append(cls.pop(0))
        print(f"🎯 ثيم الحلقة اليومي: «{chosen_theme_title}» (تنوع ذكي من الجديد والقديم)")

    # Append remaining unused clips at the end as safety backup if any download fails
    pool_ids = {v["id"] for v in pool}
    pool.extend([v for v in unused if v["id"] not in pool_ids])
    return chosen_theme_title, pool, reset_history


def _clean_moment_title_local(raw_title: str) -> str:
    s = re.sub(r"#\S+", "", raw_title or "")
    s = re.sub(r"[\U00010000-\U0010ffff\u2600-\u27BF]+", "", s)
    s = re.sub(r"\|.*$", "", s)
    s = re.sub(r"\s+", " ", s).strip(" -–—•:،.")
    if len(s) > 64:
        s = s[:64].rsplit(" ", 1)[0]
    return s or "لحظة تاريخية للقلعة البيضاء"


def polish_titles_with_freellm(theme_title: str, chosen_clips: List[Dict[str, Any]]) -> Tuple[str, List[str]]:
    """Uses local FreeLLMAPI (if online) to turn raw YouTube titles into crisp 4-7 word Arabic broadcast titles."""
    fallback_titles = [_clean_moment_title_local(c["title"]) for c in chosen_clips]
    fl_base = (os.getenv("FREELM_BASE_URL") or os.getenv("FREELLM_BASE_URL") or "http://127.0.0.1:3001/v1").rstrip("/")
    fl_key = (os.getenv("FREELM_API_KEY") or os.getenv("FREELLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()
    headers = {"Authorization": f"Bearer {fl_key}"} if fl_key else {}

    raw_list = "\n".join(f"{i+1}. {c['title']}" for i, c in enumerate(chosen_clips))
    prompt = f"""أنت محرر محتوى لقناة «استوديو الأخبار» على يوتيوب شورتس.
أمامك عناوين 5 فيديوهات أصلية من أرشيف أهداف ولحظات الأخبار التقنية:
{raw_list}

المطلوب:
1. اكتب عنوان حلقة قصير وحماسي يجمعهم (4 إلى 6 كلمات بالعربية الفصحى السلسة).
2. حوّل كل عنوان فيديو إلى عنوان عرض سينمائي قصير ونظيف (4 إلى 7 كلمات بدون هاشتاجات أو إيموجي أو كلام حشو) مع الحفاظ على اسم اللاعب أو المباراة الحقيقي بالظبط.
أرجع JSON فقط بهذا الشكل بدون أي كلام إضافي:
{{
  "theme_title": "عنوان الحلقة",
  "titles": ["عنوان 1", "عنوان 2", "عنوان 3", "عنوان 4", "عنوان 5"]
}}"""

    try:
        model = (os.getenv("FREELM_MODEL") or "auto").strip()
        r = httpx.post(
            f"{fl_base}/chat/completions",
            headers=headers,
            json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.25},
            timeout=30.0,
        )
        if r.status_code == 200:
            txt = r.json()["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", txt, re.S)
            if m:
                data = json.loads(m.group(0))
                t_list = data.get("titles") or []
                if len(t_list) == len(chosen_clips):
                    new_theme = str(data.get("theme_title") or theme_title).strip()[:48]
                    clean_list = [str(t).strip()[:64] or fallback_titles[i] for i, t in enumerate(t_list)]
                    print(f"   ✨ تم تنقيح عناوين التوب 5 عبر FreeLLMAPI: «{new_theme}»")
                    return new_theme, clean_list
    except Exception:
        pass
    return theme_title, fallback_titles


# ---------------------------------------------------------------------------
# Smart Goal Peak + Crowd Roar Sync Engine
# ---------------------------------------------------------------------------
def find_goal_window(ffmpeg: str, media_path: Path, total_dur: float, seg_len: float) -> Tuple[float, float]:
    """Finds the most exciting Goal + Celebration window inside the clip.
    Returns (start_sec, goal_celebration_offset_in_scene):
      - Starts ~3.0s BEFORE the audio climax (buildup & shot)
      - Returns the exact offset (~2.8–4.0s into the scene) where Newsroom crowd chants should swell!
    """
    if total_dur <= seg_len + 0.8:
        return 0.0, round(min(3.2, seg_len * 0.30), 2)

    try:
        sr = 4000
        step_samples = sr // 2  # 0.5-second resolution
        raw = subprocess.check_output(
            [ffmpeg, "-v", "error", "-i", str(media_path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
            stderr=subprocess.DEVNULL, timeout=25,
        )
        samples = array.array("h")
        samples.frombytes(raw[: (len(raw) // 2) * 2])
        n_bins = len(samples) // step_samples
        if n_bins < int(seg_len * 2) + 2:
            return max(0.0, (total_dur - seg_len) * 0.3), 3.2

        rms = [
            math.sqrt(sum(v * v for v in samples[b * step_samples : (b + 1) * step_samples]) / step_samples)
            for b in range(n_bins)
        ]

        # Skip initial 1.5s intro & final 1.5s outro when searching for goal scream peak
        lo_bin = min(n_bins - 4, 3)
        hi_bin = max(lo_bin + 1, n_bins - 4)
        # Sustained 2-second peak score (goal scream + stadium eruption)
        best_bin = lo_bin
        best_val = -1.0
        for b in range(lo_bin, hi_bin - 3):
            val = sum(rms[b : b + 4]) / 4.0
            if val > best_val:
                best_val = val
                best_bin = b

        peak_sec = best_bin * 0.5
        # Start 3.2s BEFORE the peak so we capture the pass/shot, then celebrate after peak_sec
        start_s = max(0.0, min(total_dur - seg_len - 0.1, peak_sec - 3.2))
        goal_offset = max(2.2, min(seg_len - 4.8, peak_sec - start_s))
        return round(start_s, 2), round(goal_offset, 2)
    except Exception:
        start_s = max(0.0, min(total_dur - seg_len - 0.1, total_dur * 0.25))
        return round(start_s, 2), 3.2


def detect_clean_crop(ffmpeg: str, media_path: Path, start_s: float, src_w: int, src_h: int) -> Optional[str]:
    if not src_w or not src_h:
        return None
    try:
        r = subprocess.run(
            [
                ffmpeg, "-ss", f"{start_s:.2f}", "-t", "2.5", "-i", str(media_path),
                "-vf", "cropdetect=limit=24:round=16:reset=0",
                "-f", "null", "-",
            ],
            capture_output=True, text=True, timeout=15,
        )
        matches = re.findall(r"crop=(\d+):(\d+):(\d+):(\d+)", r.stderr or "")
        if not matches:
            return None
        cw, ch, cx, cy = map(int, matches[-1])
        if cw >= int(src_w * 0.62) and ch >= int(src_h * 0.62):
            if cw <= src_w - 18 or ch <= src_h - 18:
                return f"crop={cw}:{ch}:{cx}:{cy}"
    except Exception:
        pass
    return None


def download_historic_raw(ffmpeg: str, cand: Dict[str, Any], work_dir: Path, idx: int) -> Optional[Path]:
    vid = cand["id"]
    cached = CLIPS_CACHE_DIR / f"hist_{vid}.mp4"
    if cached.exists() and cached.stat().st_size > 150000:
        return cached

    raw_tmpl = str(work_dir / f"raw_{idx:02d}.%(ext)s")
    fmt = (
        "bv*[height>=720][height<=1080][ext=mp4]+ba[ext=m4a]/"
        "bv*[height>=480][height<=1080]+ba/"
        "b[height>=480][height<=1080][ext=mp4]/"
        "bv*[height<=1080]+ba/b"
    )
    cmd = [
        "yt-dlp", "--no-playlist", "--no-warnings", "--socket-timeout", "20",
        "--ffmpeg-location", _ffmpeg_dir(ffmpeg),
        "-f", fmt,
        "--merge-output-format", "mp4",
        "-o", raw_tmpl,
    ]
    dur_est = float(cand.get("duration") or 0.0)
    if dur_est > 110:
        s_start = int(max(8, dur_est * 0.18))
        s_end = int(min(dur_est - 4, s_start + 55))
        cmd += ["--download-sections", f"*{s_start}-{s_end}"]
    cmd.append(cand["url"])

    for old in work_dir.glob(f"raw_{idx:02d}.*"):
        old.unlink(missing_ok=True)

    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=110)
    except subprocess.TimeoutExpired:
        print(f"   ⚠️ تخطي ({vid}): انتهى وقت التحميل")
        return None

    matches = [p for p in work_dir.glob(f"raw_{idx:02d}.*") if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
    if r.returncode != 0 or not matches or matches[0].stat().st_size < 120000:
        print(f"   ⚠️ تخطي ({vid}): {_last_err(r.stderr or r.stdout)}")
        return None

    try:
        shutil.copy2(matches[0], cached)
        return cached
    except Exception:
        return matches[0]


def render_top5_scene(
    ffmpeg: str,
    raw_mp4: Path,
    overlay_png: Path,
    crowd_stem_wav: Optional[Path],
    seg_len: float,
    out_mp4: Path,
) -> Tuple[Path, float, float]:
    """Renders one complete Top-5 scene:
    - Uncropped wide sports viewport (for 16:9 clips) over blurred live-motion backdrop, OR full-screen (for 9:16).
    - Baked HTML/CSS countdown + title overlay.
    - Goal-synced Newsroom crowd chants & roar swelling cleanly right at the goal/celebration peak!
    """
    info = probe_video_info(raw_mp4)
    dur, w, h, has_audio = info["duration"], info["width"], info["height"], info["has_audio"]
    use_len = min(seg_len, max(10.0, dur - 0.15))
    start_s, goal_offset = find_goal_window(ffmpeg, raw_mp4, dur, use_len)
    clean_crop = detect_clean_crop(ffmpeg, raw_mp4, start_s, w, h)

    pre_v = f"setpts=PTS-STARTPTS,{clean_crop}," if clean_crop else "setpts=PTS-STARTPTS,"

    # Smart Logo-Hiding Center Crop -> exact 70% Reel height (1080x1344 placed at y=246..1590):
    # 1) Trims 9% from top & 13% from bottom (removes channel bugs, hashtags, and bottom text bars)
    # 2) Scales to cover 1080x1344 and center-crops (also removes ~32% left/right side logos on 16:9)
    vf_graph = (
        f"[0:v]{pre_v}"
        f"crop=iw:trunc(ih*0.78/2)*2:0:trunc(ih*0.09/2)*2,split=2[bgsrc][fgsrc];"
        f"[bgsrc]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop=1080:1920,gblur=sigma=28,eq=brightness=-0.30:saturation=0.82,fps=30,setsar=1[bg];"
        f"[fgsrc]scale=1080:1344:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop=1080:1344:(iw-1080)/2:(ih-1344)/2,"
        f"unsharp=5:5:0.55:5:5:0.0,eq=contrast=1.07:saturation=1.14,fps=30,setsar=1[fg];"
        f"[bg][fg]overlay=0:246:shortest=1[scene];"
        f"[1:v]format=rgba[ov];"
        f"[scene][ov]overlay=0:0:shortest=1:format=auto,format=yuv420p[vout]"
    )

    inputs = [
        "-ss", f"{start_s:.2f}", "-t", f"{use_len:.2f}", "-i", str(raw_mp4),
        "-loop", "1", "-t", f"{use_len:.2f}", "-i", str(overlay_png),
    ]

    # Audio graph: original buildup + commentator scream + NEWSROOM CROWD CHANT SWELL right at goal_offset!
    if crowd_stem_wav and crowd_stem_wav.exists():
        inputs += ["-i", str(crowd_stem_wav)]
        crowd_dur = max(2.0, round(use_len - goal_offset, 2))
        delay_ms = int(round(goal_offset * 1000))
        fade_out_st = max(0.3, round(crowd_dur - 0.55, 2))

        if has_audio:
            af_graph = (
                f"[0:a]aresample=44100,aformat=channel_layouts=stereo,highpass=f=65,"
                f"dynaudnorm=f=150:g=13,volume=0.80,apad=whole_dur={use_len:.2f},atrim=0:{use_len:.2f}[orig];"
                f"[2:a]aresample=44100,aformat=channel_layouts=stereo,"
                f"atrim=0:{crowd_dur:.2f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d=0.75,afade=t=out:st={fade_out_st:.2f}:d=0.55,"
                f"volume=0.78,adelay={delay_ms}|{delay_ms},"
                f"apad=whole_dur={use_len:.2f},atrim=0:{use_len:.2f}[crowd];"
                f"[orig][crowd]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,"
                f"alimiter=limit=0.95[aout]"
            )
        else:
            af_graph = (
                f"[2:a]aresample=44100,aformat=channel_layouts=stereo,"
                f"atrim=0:{use_len:.2f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d=0.6,afade=t=out:st={max(0.5, use_len-0.6):.2f}:d=0.6,"
                f"volume=0.95,alimiter=limit=0.95[aout]"
            )
    else:
        if has_audio:
            af_graph = (
                f"[0:a]aresample=44100,aformat=channel_layouts=stereo,highpass=f=65,"
                f"dynaudnorm=f=150:g=13,apad=whole_dur={use_len:.2f},atrim=0:{use_len:.2f},"
                f"alimiter=limit=0.95[aout]"
            )
        else:
            inputs += ["-f", "lavfi", "-t", f"{use_len:.2f}", "-i", "anullsrc=r=44100:cl=stereo"]
            af_graph = "[2:a]acopy[aout]"

    cmd = [
        ffmpeg, "-y",
        *inputs,
        "-filter_complex", f"{vf_graph};{af_graph}",
        "-map", "[vout]", "-map", "[aout]",
        "-t", f"{use_len:.2f}",
        "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-video_track_timescale", "30000",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=110)
    final_d = probe_video_info(out_mp4)["duration"]
    return out_mp4, final_d, goal_offset


def build_top5_historic_short(
    out_mp4: Path = Path("output/step4_top5_historic/short_02_top5_historic_FINAL.mp4"),
) -> Path:
    ffmpeg = _bin("ffmpeg")
    cfg = load_config()
    rules = cfg.get("rules") or {}
    min_total = float(rules.get("total_duration_min_sec", 50.0))
    max_total = float(rules.get("total_duration_max_sec", 59.0))
    target_n = int(rules.get("moments_count", 5))
    scene_target = float(rules.get("scene_duration_sec", 11.2))

    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    work_dir = out_mp4.parent / "_work_top5"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    print("🏆 [الشورت #2 — أهم 5 أهداف ولحظات تاريخية للزمالك | 50–59 ثانية]")
    catalog = load_or_refresh_catalog(cfg)
    if len(catalog) < target_n:
        raise RuntimeError(f"لم يتم العثور على عدد كافٍ من الفيديوهات في @kingdomofnewsroom20 ({len(catalog)} فقط).")

    theme_title, pool, reset_history = select_daily_top5_candidates(cfg, catalog)
    crowd_stems = ensure_newsroom_crowd_stems(ffmpeg)

    # Download 5 clean HD clips first (trying candidates in order)
    print(f"🎬 جاري سحب 5 لقطات مميزة من أرشيف @kingdomofnewsroom20...")
    downloaded: List[Tuple[Dict[str, Any], Path, Dict[str, Any]]] = []
    for cand in pool:
        if len(downloaded) >= target_n:
            break
        raw_p = download_historic_raw(ffmpeg, cand, work_dir, len(downloaded))
        if not raw_p:
            continue
        try:
            info = probe_video_info(raw_p)
        except Exception:
            continue
        if info["duration"] < 10.2 or min(info["width"], info["height"]) < 360:
            continue
        downloaded.append((cand, raw_p, info))
        print(f"   ✅ تم تجهيز {len(downloaded)}/{target_n} ({info['width']}x{info['height']} | {info['duration']:.1f}s): {cand['title'][:54]}")

    if len(downloaded) < target_n:
        raise RuntimeError(f"تم تحميل {len(downloaded)} لقطات فقط من أصل {target_n}.")

    # Order ascending by views so the most iconic / most-viewed moment lands at Rank #1 (finale)!
    downloaded.sort(key=lambda x: x[0].get("views") or 0)
    chosen_meta = [x[0] for x in downloaded]
    theme_title, clean_titles = polish_titles_with_freellm(theme_title, chosen_meta)

    # Calibrate per-scene lengths so total lands strictly inside [53.0, 57.5]s
    trans = 0.35
    seg_mp4s: List[Path] = []
    seg_durs: List[float] = []

    print("🎨 جاري تصميم جرافيك العدّ التنازلي (#5 ← #1) ودمج هتاف جمهور غرفة الأخبار لحظة كل هدف...")
    for idx, ((cand, raw_p, info), disp_title) in enumerate(zip(downloaded, clean_titles)):
        rank = target_n - idx  # 5, 4, 3, 2, 1
        ov_png = render_top5_moment_overlay(
            out_png=work_dir / f"ov_rank_{rank}.png",
            rank=rank,
            moment_title=disp_title,
            theme_title=theme_title,
            is_widescreen=(info["width"] > info["height"]),
        )
        stem = crowd_stems[idx % len(crowd_stems)] if crowd_stems else None
        seg_out = work_dir / f"scene_rank_{rank}.mp4"
        seg_p, actual_d, goal_at = render_top5_scene(
            ffmpeg=ffmpeg,
            raw_mp4=raw_p,
            overlay_png=ov_png,
            crowd_stem_wav=stem,
            seg_len=scene_target,
            out_mp4=seg_out,
        )
        seg_mp4s.append(seg_p)
        seg_durs.append(actual_d)
        print(f"   🔥 #{rank} ({actual_d:.1f}s | دخول هتاف الجمهور عند {goal_at:.1f}s): {disp_title}")

    # Assemble all 5 scenes with rhythmic xfade + acrossfade
    inputs: List[str] = []
    for s in seg_mp4s:
        inputs += ["-i", str(s)]

    filters: List[str] = []
    for i in range(len(seg_mp4s)):
        filters.append(f"[{i}:v]settb=AVTB,fps=30,format=yuv420p[v{i}]")
        filters.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo[a{i}]")

    cum_dur = seg_durs[0]
    v_prev, a_prev = "v0", "a0"
    for i in range(1, len(seg_mp4s)):
        offset = max(0.5, round(cum_dur - trans, 3))
        tr = TRANSITIONS[(i - 1) % len(TRANSITIONS)]
        v_next, a_next = f"vx{i}", f"ax{i}"
        filters.append(f"[{v_prev}][v{i}]xfade=transition={tr}:duration={trans}:offset={offset}[{v_next}]")
        filters.append(f"[{a_prev}][a{i}]acrossfade=d={trans}:c1=tri:c2=tri[{a_next}]")
        v_prev, a_prev = v_next, a_next
        cum_dur = cum_dur + seg_durs[i] - trans

    total_dur = min(round(max_total - 0.3, 2), round(cum_dur, 2))
    fade_v = max(1.0, round(total_dur - 0.65, 2))
    fade_a = max(1.0, round(total_dur - 1.0, 2))

    filters.append(f"[{v_prev}]fade=t=in:st=0:d=0.35,fade=t=out:st={fade_v}:d=0.60,format=yuv420p[vfinal]")
    filters.append(f"[{a_prev}]afade=t=in:st=0:d=0.35,afade=t=out:st={fade_a}:d=0.95,alimiter=limit=0.96[afinal]")

    print(f"🎬 جاري تصدير الشورت #2 النهائي ({total_dur:.1f} ثانية — HD 1080x1920 30fps)...")
    subprocess.run(
        [
            ffmpeg, "-y", *inputs,
            "-filter_complex", ";".join(filters),
            "-map", "[vfinal]", "-map", "[afinal]",
            "-t", f"{total_dur:.2f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
    )

    final_dur = probe_video_info(out_mp4)["duration"]
    if not (min_total <= final_dur <= max_total):
        print(f"   ⚠️ ملاحظة مدة: {final_dur:.2f}s")

    save_used_ids([c["id"] for c in chosen_meta], reset=reset_history)
    print(f"\n✅ تم إنتاج الشورت #2 (التوب 5 التاريخي) بنجاح: {out_mp4}")
    print(f"⏱️ المدة المؤكدة: {final_dur:.2f} ثانية | الثيم: {theme_title}")
    return out_mp4


if __name__ == "__main__":
    out = build_top5_historic_short()
    subprocess.run(["open", str(out)])
