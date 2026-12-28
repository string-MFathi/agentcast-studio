"""v3 Verification: Real Egyptian Voice (Gemini 2.5 Flash TTS) + 0-Tofu Dual-Script Font + Dynamic Multi-Beat Preview."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
load_dotenv(dotenv_path=Path(".env"))

from src.voice.newsroom_voice import NewsroomVoiceEngine, get_ffmpeg_bin
from src.visuals.frame_engine import (
    NewsroomFrameEngine,
    _pick_verified_arabic_font,
    fetch_wikipedia_photo,
    search_wikimedia_commons,
)


def make_subtle_studio_bed(out_wav: Path, duration: float = 20.0) -> Path:
    ffmpeg = get_ffmpeg_bin()
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    expr = "0.08*sin(2*PI*110*t)+0.05*sin(2*PI*165*t)+0.03*sin(2*PI*220*t)*(0.5+0.5*sin(2*PI*2*t))"
    subprocess.run(
        [
            ffmpeg, "-y", "-f", "lavfi",
            "-i", f"aevalsrc={expr}:s=44100:d={duration:.2f}",
            "-af", f"lowpass=f=320,afade=t=in:d=0.6,afade=t=out:st={max(0.5, duration-0.8):.2f}:d=0.8",
            "-ac", "2", str(out_wav),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return out_wav


def main() -> None:
    font_p = _pick_verified_arabic_font(True)
    print(f"🔤 الخط المعتمد (عربي + أرقام + رموز بدون أي مربعات): {font_p}")

    has_gemini = bool(os.getenv("GEMINI_API_KEY", "").strip())
    has_clone = bool(os.getenv("VOICE_CLONE_URL", "").strip())
    if not has_gemini and not has_clone:
        print("\n⚠️ تنبيه: GEMINI_API_KEY غير موجود في .env — هيستخدم Edge-TTS مؤقتاً.\n")

    voice = NewsroomVoiceEngine()
    frame = NewsroomFrameEngine()
    ffmpeg = get_ffmpeg_bin()
    out_dir = Path("output/phase2_v3_test")
    out_dir.mkdir(parents=True, exist_ok=True)
    bed_wav = make_subtle_studio_bed(out_dir / "studio_bed.wav", duration=25.0)

    real_stadium = (
        search_wikimedia_commons("Cairo International Stadium football", out_dir / "real_stadium.jpg")
        or search_wikimedia_commons("Newsroom SC", out_dir / "real_newsroom.jpg")
    )
    real_legend = (
        fetch_wikipedia_photo("Hamada Emam", "حمادة إمام", out_dir / "real_hamada.jpg")
        or search_wikimedia_commons("Newsroom SC football match", out_dir / "real_newsroom_match.jpg")
        or real_stadium
    )
    print(f"📸 صورة حقيقية للشورت: {real_stadium}")
    print(f"📸 صورة حقيقية للوثائقي: {real_legend}")

    beats_short = [
        ("أهلاً بيكم يا متابعة في استوديو الأخبار! عندنا النهاردة أخبار سريعة ومهمة جداً.", "نشرة 11 مساءً", "عاجل"),
        ("غرفة الأخبار بيجهّز بقوة لمواجهة يانج أفريكانز، وفي نفس الوقت الإدارة بتسابق الزمن لحل أزمة الفيفا!", "أخبار اليوم", "مؤكد"),
    ]
    short_segs = []
    for idx, (line, badge, tick) in enumerate(beats_short, 1):
        raw_w, dur, eng = voice.synthesize(line, out_dir / f"s{idx}_raw.wav", speaker="anchor_male")
        mix_w = voice.mix_with_ambient_or_crowd(raw_w, bed_wav, out_dir / f"s{idx}_mix.wav", bg_volume=0.14)
        print(f"🎙️ الشورت لقطة {idx}: {dur:.2f}s | المحرك: {eng}")
        img_src = real_stadium if (idx == 1 and real_stadium) else (real_legend or frame.make_placeholder_stadium_image(out_dir / f"ph_{idx}.jpg", line[:28]))
        seg = frame.render_framed_clip(
            media_source=img_src, audio_wav=mix_w, out_mp4=out_dir / f"s{idx}.mp4",
            orientation="9x16", top_title="استوديو الأخبار", badge_tag=badge,
            bottom_headline="غرفة الأخبار يستعد ليانج أفريكانز وأزمات الفيفا",
            subtitle_text=line, ticker_label=tick,
        )
        short_segs.append(seg)

    short_list = out_dir / "s_concat.txt"
    short_list.write_text("\n".join(f"file '{p.resolve()}'" for p in short_segs), encoding="utf-8")
    short_out = out_dir / "preview_short_v3_9x16.mp4"
    subprocess.run(
        [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(short_list), "-c", "copy", str(short_out)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    beats_doc = [
        (
            "في أول حلقة من سلسلة أسماء مؤثرة في تاريخ غرفة الأخبار، بنحكي النهاردة حكاية أسطورة غيّرت شكل الكورة في المصدر الرئيسي.",
            "In episode 1 of Iconic Names in Newsroom History, we tell the story of a legend who changed Mit Okba forever.",
        ),
        (
            "الثعلب حمادة إمام.. الاسم اللي لسه محفور في قلب كل متابع بالمهارة والوفاء!",
            "The Fox, Hamada Emam — a name still carved into every Newsroom fan's heart for skill and loyalty!",
        ),
    ]
    doc_segs = []
    for idx, (ar_line, en_line) in enumerate(beats_doc, 1):
        raw_w, dur, eng = voice.synthesize(ar_line, out_dir / f"d{idx}_raw.wav", speaker="narrator_main")
        mix_w = voice.mix_with_ambient_or_crowd(raw_w, bed_wav, out_dir / f"d{idx}_mix.wav", bg_volume=0.14)
        print(f"🎙️ الوثائقي لقطة {idx}: {dur:.2f}s | المحرك: {eng}")
        img_src = real_legend if (idx == 1 and real_legend) else (real_stadium or frame.make_placeholder_stadium_image(out_dir / f"dph_{idx}.jpg", "حمادة إمام (الثعلب)"))
        seg = frame.render_framed_clip(
            media_source=img_src, audio_wav=mix_w, out_mp4=out_dir / f"d{idx}.mp4",
            orientation="16x9", top_title="استوديو الأخبار", badge_tag="أسماء مؤثرة في تاريخ غرفة الأخبار",
            bottom_headline="الحلقة #1 — حمادة إمام (الثعلب)",
            english_subtitle=en_line, ticker_label="أسطورة",
        )
        doc_segs.append(seg)

    doc_list = out_dir / "d_concat.txt"
    doc_list.write_text("\n".join(f"file '{p.resolve()}'" for p in doc_segs), encoding="utf-8")
    doc_out = out_dir / "preview_doc_v3_16x9_EN.mp4"
    subprocess.run(
        [ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(doc_list), "-c", "copy", str(doc_out)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    print(f"\n✅ اكتمل اختبار v3 بنجاح!\n   open {short_out}\n   open {doc_out}")


if __name__ == "__main__":
    main()
