"""Short #3: Community Pulse & Newsroom Crowd Atmosphere (STRICT 50-59s, 10-15s HD scenes, ZERO voiceover).

Uses the project's permanent fan-channel brain (data/fan_sources.json):
  - @Zamalkawy-official
  - @Kawaleselmodragat
  - @UWKmedia
Intelligently mixes BOTH recent uploads (الجديد) and classic archive clips (القديم),
detects the peak crowd-roar 10-15s window inside each video, enforces HD quality,
strips black bars (cropdetect), applies smooth cinematic stadium panning on widescreen tifos,
mixes authentic stadium crowd chants with a subtle epic instrumental bed, and guarantees
a final output strictly between 50.0 and 59.0 seconds.
"""
from __future__ import annotations

import array
import json
import math
import random
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.visuals.reels_html_engine import render_community_pulse_overlay

SOURCES_PATH = Path("data/fan_sources.json")
HISTORY_PATH = Path("data/used_fan_clips.json")
TRANSITIONS = ["fadewhite", "wipeleft", "smoothup", "slideleft", "dissolve"]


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


def _last_err_line(stderr: str) -> str:
    lines = [l.strip() for l in (stderr or "").splitlines() if l.strip()]
    return lines[-1][:140] if lines else "unknown error"


def load_fan_brain() -> Dict[str, Any]:
    if not SOURCES_PATH.exists():
        raise RuntimeError(f"ملف مصادر الجمهور غير موجود: {SOURCES_PATH}")
    return json.loads(SOURCES_PATH.read_text(encoding="utf-8"))


def load_used_ids() -> List[str]:
    if not HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        return list(data.get("used_video_ids") or [])
    except Exception:
        return []


def save_used_ids(new_ids: List[str]) -> None:
    existing = load_used_ids()
    merged = existing + [vid for vid in new_ids if vid not in existing]
    # Keep rolling history of last 120 clips so classic gems can eventually cycle back
    merged = merged[-120:]
    HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
    HISTORY_PATH.write_text(
        json.dumps({"updated_at": datetime.now().isoformat(timespec="seconds"), "used_video_ids": merged}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def probe_video_info(path: Path) -> Dict[str, Any]:
    ffprobe = _bin("ffprobe")
    out = subprocess.check_output(
        [
            ffprobe, "-v", "error",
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


def ensure_music_bed(ffmpeg_bin: str, music_dir: Path = Path("assets/music_library")) -> Optional[Path]:
    music_dir.mkdir(parents=True, exist_ok=True)
    bed = music_dir / "community_pulse_epic_bed.m4a"
    if bed.exists() and bed.stat().st_size > 20000:
        return bed
    existing = [p for p in music_dir.glob("*") if p.suffix.lower() in {".mp3", ".m4a", ".wav"} and p.stat().st_size > 20000]
    try:
        print("🎵 جاري تحميل موسيقى خلفية حماسية هادية (بدون حقوق) مرة واحدة...")
        r = subprocess.run(
            [
                "yt-dlp", "--no-playlist", "--no-warnings",
                "--ffmpeg-location", _ffmpeg_dir(ffmpeg_bin),
                "-f", "ba[ext=m4a]/ba",
                "--download-sections", "*00:00:10-00:01:30",
                "-o", str(bed),
                "ytsearch1:epic cinematic stadium drums no copyright music instrumental",
            ],
            capture_output=True, text=True, timeout=60,
        )
        if r.returncode == 0 and bed.exists() and bed.stat().st_size > 20000:
            return bed
    except Exception:
        pass
    return existing[0] if existing else None


def scout_channel_brain(brain: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Scans all configured fan channels, splits into Recent (الجديد) & Classic (القديم),
    prioritizes unused videos, and interleaves channels + eras for a balanced daily short."""
    rules = brain.get("rules") or {}
    recent_n = int(rules.get("recent_pool_size", 25))
    scan_limit = int(rules.get("archive_scan_limit", 120))
    exclude_words = tuple(brain.get("exclude_title_keywords") or [])
    used_set = set(load_used_ids())

    recent_buckets: Dict[str, List[Dict[str, Any]]] = {}
    classic_buckets: Dict[str, List[Dict[str, Any]]] = {}
    seen_ids = set()

    for ch in brain.get("channels") or []:
        cid = ch["id"]
        cname = ch["name"]
        recent_buckets[cid] = []
        classic_buckets[cid] = []
        ch_entries: List[Dict[str, Any]] = []

        for url in ch.get("urls") or []:
            is_shorts_tab = "/shorts" in url
            try:
                raw = subprocess.check_output(
                    [
                        "yt-dlp", "--flat-playlist", "--dump-single-json",
                        "--no-warnings", "--playlist-end", str(scan_limit),
                        url,
                    ],
                    text=True, stderr=subprocess.DEVNULL, timeout=35,
                )
                entries = json.loads(raw).get("entries") or []
            except Exception:
                continue

            for idx, e in enumerate(entries):
                vid = e.get("id")
                title = str(e.get("title") or "").strip()
                dur = float(e.get("duration") or 0)
                if not vid or vid in seen_ids:
                    continue
                if any(bad in title for bad in exclude_words):
                    continue
                # Need at least 12s to cut a clean 10-15s scene; avoid massive 1-hour livestreams
                if dur and (dur < 12 or dur > 480):
                    continue
                seen_ids.add(vid)
                era = "جديد" if idx < recent_n else "قديم"
                item = {
                    "id": vid,
                    "title": title,
                    "duration": dur,
                    "channel_id": cid,
                    "channel_name": cname,
                    "era": era,
                    "is_short": is_shorts_tab,
                    "used": vid in used_set,
                    "url": f"https://www.youtube.com/watch?v={vid}",
                }
                ch_entries.append(item)

        rec = [x for x in ch_entries if x["era"] == "جديد"]
        cls = [x for x in ch_entries if x["era"] == "قديم"]
        random.shuffle(rec)
        random.shuffle(cls)
        # Unused first, then prefer vertical Shorts or crisp medium-length videos
        rec.sort(key=lambda x: (x["used"], 0 if x["is_short"] else 1))
        cls.sort(key=lambda x: (x["used"], 0 if x["is_short"] else 1))
        recent_buckets[cid] = rec
        classic_buckets[cid] = cls
        print(f"   📡 {cname}: {len(rec)} حديث + {len(cls)} أرشيف قديم")

    # Interleave: alternate Recent & Classic across all 3 channels round-robin
    channel_ids = [ch["id"] for ch in (brain.get("channels") or [])]
    random.shuffle(channel_ids)

    ordered: List[Dict[str, Any]] = []
    max_rounds = 40
    for r in range(max_rounds):
        added = False
        for cid in channel_ids:
            # Alternate era per round so we naturally get 50% new + 50% classic
            primary = recent_buckets[cid] if (r % 2 == 0) else classic_buckets[cid]
            secondary = classic_buckets[cid] if (r % 2 == 0) else recent_buckets[cid]
            if primary:
                ordered.append(primary.pop(0))
                added = True
            elif secondary:
                ordered.append(secondary.pop(0))
                added = True
        if not added:
            break

    return ordered


def find_peak_energy_start(ffmpeg: str, media_path: Path, total_dur: float, seg_len: float) -> float:
    """Scans the audio track to find the most electric (loudest sustained chant/roar)
    10-15s window inside the clip, avoiding quiet intros and outros."""
    if total_dur <= seg_len + 1.2:
        return 0.0

    # Keep away from channel intros & end-screens
    min_start = min(max(2.0, total_dur * 0.08), max(0.0, total_dur - seg_len - 0.5))
    max_start = max(min_start, total_dur - seg_len - max(1.0, total_dur * 0.06))
    if max_start <= min_start + 1.0:
        return round(min_start, 2)

    try:
        sr = 4000
        raw = subprocess.check_output(
            [
                ffmpeg, "-v", "error", "-i", str(media_path),
                "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-",
            ],
            stderr=subprocess.DEVNULL, timeout=25,
        )
        samples = array.array("h")
        samples.frombytes(raw[: (len(raw) // 2) * 2])
        n_sec = len(samples) // sr
        if n_sec < int(seg_len) + 1:
            return round(min_start, 2)

        sec_rms: List[float] = []
        for s in range(n_sec):
            chunk = samples[s * sr : (s + 1) * sr]
            if not chunk:
                sec_rms.append(0.0)
                continue
            mean_sq = sum(v * v for v in chunk) / len(chunk)
            sec_rms.append(math.sqrt(mean_sq))

        win = max(1, int(round(seg_len)))
        lo = max(0, int(math.floor(min_start)))
        hi = min(len(sec_rms) - win, int(math.ceil(max_start)))
        if hi <= lo:
            return round(min_start, 2)

        best_start = lo
        best_score = -1.0
        for s in range(lo, hi + 1):
            window_vals = sec_rms[s : s + win]
            # Favor sustained loud chants (average RMS + penalize silent dips)
            avg_e = sum(window_vals) / len(window_vals)
            min_e = min(window_vals)
            score = avg_e * 0.75 + min_e * 0.25
            if score > best_score:
                best_score = score
                best_start = s
        return float(best_start)
    except Exception:
        return round(min(max_start, total_dur * 0.25), 2)


def detect_clean_crop(ffmpeg: str, media_path: Path, start_s: float, src_w: int, src_h: int) -> Optional[str]:
    """Detects baked-in black letterbox/pillarbox bars so we strip them before vertical framing."""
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
        # Only apply if bars are real (>=18px) and content isn't over-cropped (<62% of frame)
        if cw >= int(src_w * 0.62) and ch >= int(src_h * 0.62):
            if cw <= src_w - 18 or ch <= src_h - 18:
                return f"crop={cw}:{ch}:{cx}:{cy}"
    except Exception:
        pass
    return None


def _prep_hd_vertical_scene(
    ffmpeg: str,
    raw_mp4: Path,
    prep_mp4: Path,
    seg_len: float,
    pan_idx: int,
    min_hd_side: int = 640,
) -> Optional[Tuple[Path, float, str]]:
    try:
        info = probe_video_info(raw_mp4)
    except Exception:
        return None

    dur, w, h, has_audio = info["duration"], info["width"], info["height"], info["has_audio"]
    if dur < 10.1:
        return None
    if min(w, h) < min_hd_side:
        return None

    use_len = min(seg_len, dur - 0.15)
    if use_len < 10.0:
        return None

    start_s = find_peak_energy_start(ffmpeg, raw_mp4, dur, use_len)
    if start_s + use_len > dur - 0.05:
        start_s = max(0.0, dur - use_len - 0.05)

    clean_crop = detect_clean_crop(ffmpeg, raw_mp4, start_s, w, h)

    vf_steps: List[str] = ["setpts=PTS-STARTPTS"]
    if clean_crop:
        vf_steps.append(clean_crop)

    # High-quality Lanczos framing:
    # - Landscape video: scale to cover 1080x1920 + smooth cinematic horizontal pan across the stadium/tifo
    # - Vertical video: crisp full-frame fill with subtle sharpening
    vf_steps.append("scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos")
    if w > h:
        if pan_idx % 2 == 0:
            pan_x = f"(iw-1080)*(0.24+0.52*t/{use_len:.2f})"
        else:
            pan_x = f"(iw-1080)*(0.76-0.52*t/{use_len:.2f})"
        vf_steps.append(f"crop=1080:1920:x='{pan_x}':y='(ih-1920)/2'")
    else:
        vf_steps.append("crop=1080:1920")

    vf_steps += [
        "unsharp=5:5:0.55:5:5:0.0",
        "eq=contrast=1.07:saturation=1.15:brightness=-0.01",
        "vignette=PI/6.5",
        "fps=30",
        "setsar=1",
        "format=yuv420p",
    ]
    vf = ",".join(vf_steps)

    cmd = [ffmpeg, "-y", "-ss", f"{start_s:.2f}", "-t", f"{use_len:.2f}", "-i", str(raw_mp4)]
    if has_audio:
        cmd += [
            "-vf", vf,
            "-af", "aresample=44100,aformat=channel_layouts=stereo,highpass=f=65,dynaudnorm=f=150:g=13",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-video_track_timescale", "30000",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            str(prep_mp4),
        ]
    else:
        cmd += [
            "-f", "lavfi", "-t", f"{use_len:.2f}", "-i", "anullsrc=r=44100:cl=stereo",
            "-map", "0:v:0", "-map", "1:a:0",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-video_track_timescale", "30000",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            str(prep_mp4),
        ]

    r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    if r.returncode != 0 or not prep_mp4.exists() or prep_mp4.stat().st_size < 100000:
        print(f"   ⚠️ [FFmpeg prep] {_last_err_line(r.stderr)}")
        return None

    final_info = probe_video_info(prep_mp4)
    return prep_mp4, final_info["duration"], f"{w}x{h}"


def download_channel_clip(
    ffmpeg: str,
    candidate: Dict[str, Any],
    work_dir: Path,
    cache_dir: Path,
    idx: int,
    seg_len: float,
    min_hd_side: int = 640,
) -> Optional[Tuple[Path, float, str]]:
    vid = candidate["id"]
    cached = cache_dir / f"hd_{vid}.mp4"
    prep_mp4 = work_dir / f"scene_{idx:02d}.mp4"

    if cached.exists() and cached.stat().st_size > 200000:
        res = _prep_hd_vertical_scene(ffmpeg, cached, prep_mp4, seg_len, idx, min_hd_side=min_hd_side)
        if res:
            return res

    raw_tmpl = str(work_dir / f"raw_{idx:02d}.%(ext)s")
    ff_dir = _ffmpeg_dir(ffmpeg)
    dur_est = candidate.get("duration") or 60.0

    # Strict HD-first format selector (1080p -> 720p -> best)
    fmt = (
        "bv*[height>=720][height<=1080][ext=mp4]+ba[ext=m4a]/"
        "bv*[height>=720][height<=1080]+ba/"
        "b[height>=720][height<=1080][ext=mp4]/"
        "bv*[height<=1080]+ba/b[height<=1080]/b"
    )
    cmd = [
        "yt-dlp", "--no-playlist", "--no-warnings", "--socket-timeout", "20",
        "--ffmpeg-location", ff_dir,
        "-f", fmt,
        "--merge-output-format", "mp4",
        "-o", raw_tmpl,
    ]

    # For very long clips (>150s), grab a rich 55-second mid-section so peak-energy scanner still chooses the best 10-15s
    if dur_est > 150:
        s_start = int(max(12, dur_est * 0.22))
        s_end = int(min(dur_est - 5, s_start + 55))
        cmd += ["--download-sections", f"*{s_start}-{s_end}"]

    cmd.append(candidate["url"])

    for old in work_dir.glob(f"raw_{idx:02d}.*"):
        old.unlink(missing_ok=True)

    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=110)
    except subprocess.TimeoutExpired:
        print(f"   ⚠️ تخطي ({vid}): انتهى وقت التحميل")
        return None

    matches = [p for p in work_dir.glob(f"raw_{idx:02d}.*") if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov"}]
    if r.returncode != 0 or not matches or matches[0].stat().st_size < 150000:
        print(f"   ⚠️ تخطي ({vid}): {_last_err_line(r.stderr or r.stdout)}")
        return None

    raw_file = matches[0]
    info = probe_video_info(raw_file)
    if min(info["width"], info["height"]) < min_hd_side:
        print(f"   🔎 تخطي جودة منخفضة ({info['width']}x{info['height']}): {candidate['title'][:45]}")
        return None

    try:
        shutil.copy2(raw_file, cached)
    except Exception:
        pass

    return _prep_hd_vertical_scene(ffmpeg, raw_file, prep_mp4, seg_len, idx, min_hd_side=min_hd_side)


def build_community_pulse_short(
    out_mp4: Path = Path("output/step2_community_pulse/short_03_community_pulse_FINAL.mp4"),
) -> Path:
    ffmpeg = _bin("ffmpeg")
    brain = load_fan_brain()
    rules = brain.get("rules") or {}

    min_total = float(rules.get("total_duration_min_sec", 50.0))
    max_total = float(rules.get("total_duration_max_sec", 59.0))
    min_scene = float(rules.get("scene_duration_min_sec", 10.0))
    max_scene = float(rules.get("scene_duration_max_sec", 15.0))
    min_hd = int(rules.get("prefer_hd_min_side_px", 640))

    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cache_dir = Path("assets/fan_clips/hd_channels")
    cache_dir.mkdir(parents=True, exist_ok=True)
    work_dir = out_mp4.parent / "_work_wk_final"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    print("🔥 [الشورت #3 — صوت المدرج والوايت نايتس | النسخة النهائية 50–59 ثانية]")
    print("🧠 جاري مسح القنوات الرسمية المعتمدة (الجديد + الأرشيف القديم)...")
    candidates = scout_channel_brain(brain)
    if not candidates:
        raise RuntimeError("تعذر سحب قوائم القنوات الـ 3 — تأكد من اتصال الإنترنت وتحديث yt-dlp.")
    print(f"   تم تجهيز {len(candidates)} مقطع مرشح من القنوات الـ 3 — جاري اختيار 5 مشاهد HD (كل مشهد 10–14 ثانية)...")

    # 5 scenes with rhythmic lengths strictly in [10, 15]s -> ~55.6s after 4x0.35s crossfades
    trans = 0.35
    scene_plan = [11.6, 12.2, 11.2, 12.4, 11.4]
    segments: List[Path] = []
    seg_durs: List[float] = []
    chosen_ids: List[str] = []

    def projected_total(durs: List[float]) -> float:
        if not durs:
            return 0.0
        return sum(durs) - (len(durs) - 1) * trans

    # Pass 1: Strict HD (>= 720p). Pass 2 (only if needed): relaxed >= 480p
    for hd_floor in (min_hd, 480):
        if len(segments) >= 5 and projected_total(seg_durs) >= min_total + 1.0:
            break
        if hd_floor < min_hd:
            print(f"   ℹ️ استكمال المشاهد المتبقية بحد جودة {hd_floor}p...")
        for cand in candidates:
            if cand["id"] in chosen_ids:
                continue
            cur_total = projected_total(seg_durs)
            if len(segments) >= 5 or cur_total >= 55.5:
                break

            idx = len(segments)
            # Dynamically adjust target length so final total lands strictly inside [51, 58]
            remaining_to_target = 56.0 - cur_total + (trans if segments else 0.0)
            target_len = scene_plan[idx % len(scene_plan)]
            if idx == 4:
                target_len = max(min_scene, min(max_scene, remaining_to_target))

            res = download_channel_clip(ffmpeg, cand, work_dir, cache_dir, idx, seg_len=target_len, min_hd_side=hd_floor)
            if res:
                seg_path, actual_d, res_str = res
                if actual_d >= min_scene:
                    segments.append(seg_path)
                    seg_durs.append(actual_d)
                    chosen_ids.append(cand["id"])
                    print(
                        f"   ✅ مشهد {len(segments)} ({actual_d:.1f}s | {res_str} | {cand['era']} | {cand['channel_name']}): "
                        f"{cand['title'][:52]}"
                    )

    if len(segments) < 4 or projected_total(seg_durs) < min_total:
        raise RuntimeError(
            f"تم تجميع {len(segments)} مشهد فقط بإجمالي {projected_total(seg_durs):.1f}s (أقل من الحد الأدنى {min_total}s)."
        )

    # Strict post-cap inside [50.0, 59.0] (never exceeds 58.6s)
    total_dur = round(projected_total(seg_durs), 2)
    if total_dur > max_total - 0.3:
        total_dur = round(max_total - 0.5, 2)

    print("🎨 جاري رندر جرافيك الريلز الشفاف (HTML/CSS Reels Engine)...")
    overlay_png = render_community_pulse_overlay(
        work_dir / "wk_overlay.png",
        badge_title="صوت المدرج",
        badge_sub="الوايت نايتس • غرفة الأخبار",
        channel_name="استوديو الأخبار",
    )

    music_bed = ensure_music_bed(ffmpeg)

    inputs: List[str] = []
    for s in segments:
        inputs += ["-i", str(s)]
    ov_idx = len(segments)
    inputs += ["-loop", "1", "-i", str(overlay_png)]

    music_idx = None
    if music_bed and music_bed.exists():
        music_idx = ov_idx + 1
        inputs += ["-i", str(music_bed)]

    filters: List[str] = []
    for i in range(len(segments)):
        filters.append(f"[{i}:v]settb=AVTB,fps=30,format=yuv420p[v{i}]")
        filters.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo[a{i}]")

    cum_dur = seg_durs[0]
    v_prev, a_prev = "v0", "a0"
    for i in range(1, len(segments)):
        offset = max(0.5, round(cum_dur - trans, 3))
        tr_name = TRANSITIONS[(i - 1) % len(TRANSITIONS)]
        v_next, a_next = f"vx{i}", f"ax{i}"
        filters.append(f"[{v_prev}][v{i}]xfade=transition={tr_name}:duration={trans}:offset={offset}[{v_next}]")
        filters.append(f"[{a_prev}][a{i}]acrossfade=d={trans}:c1=tri:c2=tri[{a_next}]")
        v_prev, a_prev = v_next, a_next
        cum_dur = cum_dur + seg_durs[i] - trans

    fade_out_v = max(1.0, round(total_dur - 0.8, 2))
    fade_out_a = max(1.0, round(total_dur - 1.5, 2))

    filters.append(f"[{ov_idx}:v]format=rgba,fade=t=in:st=0.25:d=0.6:alpha=1[ov]")
    filters.append(
        f"[{v_prev}][ov]overlay=0:0:shortest=1:format=auto,"
        f"fade=t=in:st=0:d=0.45,fade=t=out:st={fade_out_v}:d=0.75,format=yuv420p[vfinal]"
    )

    if music_idx is not None:
        filters.append(
            f"[{a_prev}]volume=1.08,afade=t=in:st=0:d=0.5,afade=t=out:st={fade_out_a}:d=1.4[crowd]"
        )
        filters.append(
            f"[{music_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"aloop=loop=-1:size=2000000000,atrim=0:{total_dur},"
            f"volume=0.16,afade=t=in:st=0:d=1.2,afade=t=out:st={fade_out_a}:d=1.5[bed]"
        )
        filters.append(
            "[crowd][bed]amix=inputs=2:duration=first:dropout_transition=2,alimiter=limit=0.95[afinal]"
        )
    else:
        filters.append(
            f"[{a_prev}]volume=1.08,afade=t=in:st=0:d=0.5,afade=t=out:st={fade_out_a}:d=1.4,alimiter=limit=0.95[afinal]"
        )

    print(f"🎬 جاري مونتاج وتصدير النسخة النهائية ({total_dur:.1f} ثانية — HD 1080x1920 30fps)...")
    cmd = [
        ffmpeg, "-y",
        *inputs,
        "-filter_complex", ";".join(filters),
        "-map", "[vfinal]", "-map", "[afinal]",
        "-t", f"{total_dur:.2f}",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)

    final_dur = probe_video_info(out_mp4)["duration"]
    if not (min_total <= final_dur <= max_total):
        raise RuntimeError(f"المدة النهائية {final_dur:.2f}s خارج النطاق الصارم [{min_total}, {max_total}]!")

    save_used_ids(chosen_ids)
    print(f"\n✅ تم إنتاج الشورت #3 النهائي بنجاح: {out_mp4}")
    print(f"⏱️ المدة المؤكدة: {final_dur:.2f} ثانية (ضمن النطاق الصارم 50–59 ثانية | {len(segments)} مشاهد HD)")
    return out_mp4


if __name__ == "__main__":
    out = build_community_pulse_short()
    subprocess.run(["open", str(out)])
