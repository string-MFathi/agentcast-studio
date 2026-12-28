"""Short #4: Newsroom Smart Quiz & Golden Fact (NO voiceover — Music + Countdown Ticks + Newsroom Crowd Roar)."""
from __future__ import annotations

import array
import json
import math
import shutil
import subprocess
import sys
import wave
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.news.smart_image_resolver import resolve_story_image
from src.visuals.reels_html_engine import render_quiz_frame_overlay

BANK_PATH = Path("data/newsroom_quiz_bank.json")
HISTORY_PATH = Path("data/used_quiz_ids.json")
CROWD_SFX_DIR = Path("assets/crowd_sfx")
MUSIC_DIR = Path("assets/music_library")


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


def _pick_next_quiz() -> tuple[Dict[str, Any], bool]:
    bank: List[Dict[str, Any]] = json.loads(BANK_PATH.read_text(encoding="utf-8"))
    used: List[str] = []
    if HISTORY_PATH.exists():
        try:
            used = list(json.loads(HISTORY_PATH.read_text(encoding="utf-8")).get("used_quiz_ids") or [])
        except Exception:
            used = []
    unused = [q for q in bank if q["id"] not in used]
    reset = False
    if not unused:
        unused = bank
        reset = True
    return unused[0], reset


def _mark_quiz_used(qid: str, reset: bool = False) -> None:
    used: List[str] = []
    if not reset and HISTORY_PATH.exists():
        try:
            used = list(json.loads(HISTORY_PATH.read_text(encoding="utf-8")).get("used_quiz_ids") or [])
        except Exception:
            used = []
    if qid not in used:
        used.append(qid)
    HISTORY_PATH.write_text(
        json.dumps(
            {"updated_at": datetime.now().isoformat(timespec="seconds"), "used_quiz_ids": used},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


def _generate_quiz_sfx_track(out_wav: Path, total_dur: float = 21.0) -> Path:
    sr = 44100
    n_samples = int(round(total_dur * sr))
    buf = [0.0] * n_samples

    def add_tone(start_s: float, dur_s: float, freq: float, amp: float, decay: float = 18.0):
        i0 = int(start_s * sr)
        n = int(dur_s * sr)
        for k in range(n):
            idx = i0 + k
            if 0 <= idx < n_samples:
                t = k / sr
                env = math.exp(-decay * t) * min(1.0, t / 0.004)
                buf[idx] += amp * env * math.sin(2.0 * math.pi * freq * t)

    tick_freqs = [780.0, 780.0, 820.0, 960.0, 1120.0]
    for idx, f in enumerate(tick_freqs):
        t0 = 3.5 + idx * 1.0
        add_tone(t0, 0.14, f, 0.42, decay=28.0)
        add_tone(t0, 0.08, f * 2.0, 0.16, decay=40.0)

    for delay, freq in [(0.00, 523.25), (0.05, 659.25), (0.10, 783.99), (0.15, 1046.50)]:
        add_tone(8.5 + delay, 0.85, freq, 0.30, decay=4.5)

    pcm = array.array("h")
    for s in buf:
        clamped = max(-0.95, min(0.95, s))
        val = int(clamped * 32767)
        pcm.append(val)
        pcm.append(val)

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out_wav


def _ensure_quiz_music(ffmpeg: str) -> Optional[Path]:
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    quiz_bed = MUSIC_DIR / "quiz_tension_bed.m4a"
    if quiz_bed.exists() and quiz_bed.stat().st_size > 20000:
        return quiz_bed
    try:
        subprocess.run(
            [
                "yt-dlp", "--no-playlist", "--no-warnings",
                "--ffmpeg-location", _ffmpeg_dir(ffmpeg),
                "-f", "ba[ext=m4a]/ba",
                "--download-sections", "*00:00:05-00:00:55",
                "-o", str(quiz_bed),
                "ytsearch1:epic football quiz suspense background music no copyright",
            ],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45,
        )
        if quiz_bed.exists() and quiz_bed.stat().st_size > 20000:
            return quiz_bed
    except Exception:
        pass
    existing = sorted(list(MUSIC_DIR.glob("*.m4a")) + list(MUSIC_DIR.glob("*.mp3")))
    return existing[0] if existing else None


def _pick_newsroom_crowd_stem() -> Optional[Path]:
    stems = sorted([p for p in CROWD_SFX_DIR.glob("newsroom_chant_*.wav") if p.stat().st_size > 80000])
    return stems[0] if stems else None


def _fallback_bg(ffmpeg: str, work_dir: Path) -> Path:
    out_jpg = work_dir / "quiz_bg_fallback.jpg"
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=#062118:s=1080x1920:d=1", "-vframes", "1", str(out_jpg)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return out_jpg


def build_quiz_short(
    out_mp4: Path = Path("output/step5_quiz_trivia/short_04_newsroom_quiz_FINAL.mp4"),
) -> Path:
    ffmpeg = _bin("ffmpeg")
    total_dur = 21.0
    frames = int(round(total_dur * 30))

    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    work_dir = out_mp4.parent / "_work_quiz"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    quiz, reset_hist = _pick_next_quiz()
    print(f"🧠 [الشورت #4 — اختبر معلوماتك | بدون صوت مذيع | {total_dur:.0f} ثانية]")
    print(f"   ❓ السؤال: {quiz['question']}")
    print(f"   ✅ الإجابة: {quiz['choices'][quiz['correct_index']]}")

    used_urls: Set[str] = set()
    bg_img = resolve_story_image(
        story={
            "headline": quiz["question"],
            "spoken": quiz["fact"],
            "image_search_query": quiz["image_search_query"],
        },
        dst_path=work_dir / "bg_quiz.jpg",
        used_urls=used_urls,
    )
    if not bg_img:
        bg_img = _fallback_bg(ffmpeg, work_dir)

    print("🎨 جاري رندر بطاقات السؤال والعدّ التنازلي (5 ← 1) وكارت الإجابة...")
    timeline_spec = [
        ("ov_00_q.png",   "question",  5, 0.0,  3.5),
        ("ov_01_c5.png",  "countdown", 5, 3.5,  4.5),
        ("ov_02_c4.png",  "countdown", 4, 4.5,  5.5),
        ("ov_03_c3.png",  "countdown", 3, 5.5,  6.5),
        ("ov_04_c2.png",  "countdown", 2, 6.5,  7.5),
        ("ov_05_c1.png",  "countdown", 1, 7.5,  8.5),
        ("ov_06_rev.png", "reveal",    0, 8.5, 16.5),
        ("ov_07_cta.png", "cta",       0, 16.5, total_dur),
    ]
    ov_paths: List[Path] = []
    for fname, phase, cnum, _, _ in timeline_spec:
        p = render_quiz_frame_overlay(
            out_png=work_dir / fname,
            question=quiz["question"],
            choices=quiz["choices"],
            correct_index=int(quiz["correct_index"]),
            fact_text=quiz["fact"],
            category=quiz.get("category") or "اختبر معلوماتك",
            phase=phase,
            countdown_num=cnum,
        )
        ov_paths.append(p)

    sfx_wav = _generate_quiz_sfx_track(work_dir / "quiz_sfx.wav", total_dur=total_dur)
    music_bed = _ensure_quiz_music(ffmpeg)
    crowd_stem = _pick_newsroom_crowd_stem()

    inputs: List[str] = ["-loop", "1", "-t", f"{total_dur:.2f}", "-i", str(bg_img)]
    for ovp in ov_paths:
        inputs += ["-loop", "1", "-t", f"{total_dur:.2f}", "-i", str(ovp)]

    sfx_idx = len(ov_paths) + 1
    inputs += ["-i", str(sfx_wav)]

    music_idx = None
    if music_bed and music_bed.exists():
        music_idx = sfx_idx + 1
        inputs += ["-i", str(music_bed)]

    crowd_idx = None
    if crowd_stem and crowd_stem.exists():
        crowd_idx = (music_idx if music_idx is not None else sfx_idx) + 1
        inputs += ["-i", str(crowd_stem)]

    vf_parts = [
        f"[0:v]scale=1200:2134:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop=1200:2134,eq=contrast=1.06:saturation=1.10:brightness=-0.05,"
        f"zoompan=z='min(1.14,1.0+0.14*on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,"
        f"setsar=1[v0]"
    ]
    prev_v = "v0"
    for idx, (_, _, _, t0, t1) in enumerate(timeline_spec, start=1):
        nxt_v = f"v{idx}"
        vf_parts.append(f"[{idx}:v]format=rgba[ov{idx}]")
        vf_parts.append(f"[{prev_v}][ov{idx}]overlay=0:0:enable='between(t,{t0:.2f},{t1:.2f})':format=auto[{nxt_v}]")
        prev_v = nxt_v
    vf_parts.append(f"[{prev_v}]fade=t=in:st=0:d=0.35,fade=t=out:st={total_dur - 0.55:.2f}:d=0.50,format=yuv420p[vfinal]")

    af_parts = [
        f"[{sfx_idx}:a]aresample=44100,aformat=channel_layouts=stereo,volume=0.88[asfx]"
    ]
    mix_labels = ["[asfx]"]

    if music_idx is not None:
        af_parts.append(
            f"[{music_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"aloop=loop=-1:size=2000000000,atrim=0:{total_dur:.2f},"
            f"volume='if(lt(t,8.5),0.36,0.20)':eval=frame,"
            f"afade=t=in:st=0:d=0.6,afade=t=out:st={total_dur - 0.9:.2f}:d=0.85[amus]"
        )
        mix_labels.append("[amus]")

    if crowd_idx is not None:
        af_parts.append(
            f"[{crowd_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"aloop=loop=-1:size=2000000000,atrim=0:{total_dur:.2f},"
            f"volume='if(lt(t,8.5),0.14,min(0.85,0.14+(t-8.5)*0.85))':eval=frame,"
            f"afade=t=in:st=0:d=0.5,afade=t=out:st={total_dur - 0.9:.2f}:d=0.85[acrowd]"
        )
        mix_labels.append("[acrowd]")

    af_parts.append(
        f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:dropout_transition=2:normalize=0,"
        f"alimiter=limit=0.95[afinal]"
    )

    print(f"🎬 جاري تصدير الشورت #4 (موسيقى + دقّات العدّ + هتاف جمهور غرفة الأخبار — {total_dur:.0f} ثانية)...")
    subprocess.run(
        [
            ffmpeg, "-y", *inputs,
            "-filter_complex", ";".join(vf_parts + af_parts),
            "-map", "[vfinal]", "-map", "[afinal]",
            "-t", f"{total_dur:.2f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
    )

    _mark_quiz_used(quiz["id"], reset=reset_hist)
    print(f"\n✅ تم إنتاج الشورت #4 بنجاح: {out_mp4} ({total_dur:.1f} ثانية)")
    return out_mp4


if __name__ == "__main__":
    out = build_quiz_short()
    subprocess.run(["open", str(out)])
