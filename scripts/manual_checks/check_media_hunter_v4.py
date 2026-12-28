"""v4 Live Test: Context-Aware Media Hunter (Real Hamada Emam Photo + Real YouTube Goal Clip + Real Newsroom News Photos)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.visuals.frame_engine import NewsroomFrameEngine
from src.visuals.media_hunter import NewsroomMediaHunter
from src.voice.newsroom_voice import NewsroomVoiceEngine, get_ffmpeg_bin


def make_studio_bed(out_wav: Path, duration: float = 25.0) -> Path:
    ffmpeg = get_ffmpeg_bin()
    expr = "0.08*sin(2*PI*110*t)+0.05*sin(2*PI*165*t)+0.03*sin(2*PI*220*t)*(0.5+0.5*sin(2*PI*2*t))"
    subprocess.run(
        [
            ffmpeg, "-y", "-f", "lavfi", "-i", f"aevalsrc={expr}:s=44100:d={duration:.2f}",
            "-af", f"lowpass=f=320,afade=t=in:d=0.5,afade=t=out:st={duration-0.8:.2f}:d=0.8",
            "-ac", "2", str(out_wav),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return out_wav



import json
briefs = sorted(Path("data/daily_briefs").glob("*_brief.json"))
brief = json.loads(briefs[-1].read_text(encoding="utf-8")) if briefs else {}
top_news = brief.get("news", {}).get("top_confirmed_news") or []
n1 = top_news[0].get("title", "استعدادات غرفة الأخبار") if len(top_news) > 0 else "استعدادات غرفة الأخبار"
n2 = top_news[1].get("title", "أزمات الفيفا") if len(top_news) > 1 else "أزمات الفيفا"
ticker_today = brief.get("news", {}).get("headline_ticker") or "الأخبار اليومية اليوم"

def main() -> None:
    hunter = NewsroomMediaHunter()
    voice = NewsroomVoiceEngine()
    frame = NewsroomFrameEngine()
    ffmpeg = get_ffmpeg_bin()

    out_dir = Path("output/phase2_v4_smart_media")
    out_dir.mkdir(parents=True, exist_ok=True)
    bed_wav = make_studio_bed(out_dir / "bed.wav", duration=25.0)

    # ------------------------------------------------------------------
    # 1) 16:9 Documentary Preview:
    #    Beat 1 (Mentions Hamada Emam) -> Real Portrait Photo of Hamada Emam
    #    Beat 2 (Mentions his goals & legacy) -> Real YouTube Clip of Hamada Emam Goals!
    # ------------------------------------------------------------------
    print("=== [1/2] اختبار الوثائقي الذكي (صورة حمادة إمام + فيديو أهدافه من يوتيوب) ===")
    doc_beats = [
        (
            "في أول حلقة من سلسلة أسماء مؤثرة في تاريخ غرفة الأخبار، بنحكي النهاردة حكاية الثعلب حمادة إمام!",
            "In episode 1 of Iconic Names in Newsroom History, we tell the story of The Fox, Hamada Emam!",
            False,  # Beat 1: Portrait photo
            "حمادة إمام لاعب الأخبار التقنية",
        ),
        (
            "أهدافه ومهاراته مع غرفة الأخبار لسه محفورة في ذاكرة كل مشجع متابع لحد النهاردة!",
            "His goals and brilliance with Newsroom remain carved in every fan's memory to this day!",
            True,   # Beat 2: Real YouTube video clip
            "أهداف حمادة إمام مع غرفة الأخبار",
        ),
    ]
    doc_segs = []
    for idx, (ar_line, en_line, want_vid, direct_topic) in enumerate(doc_beats, 1):
        media = hunter.hunt_for_beat(ar_line, topic_context=direct_topic, prefer_video=want_vid)
        if not media:
            media = frame.make_placeholder_stadium_image(out_dir / f"doc_fb_{idx}.jpg", "حمادة إمام (الثعلب)")
        raw_w, dur, eng = voice.synthesize(ar_line, out_dir / f"d{idx}_raw.wav", speaker="narrator_main")
        mix_w = voice.mix_with_ambient_or_crowd(raw_w, bed_wav, out_dir / f"d{idx}_mix.wav", bg_volume=0.14)
        print(f"  -> لقطة {idx}: {media.name} | الصوت: {dur:.2f}s ({eng})")
        seg = frame.render_framed_clip(
            media_source=media, audio_wav=mix_w, out_mp4=out_dir / f"d{idx}.mp4",
            orientation="16x9", top_title="استوديو الأخبار", badge_tag="أسماء مؤثرة في تاريخ غرفة الأخبار",
            bottom_headline="الحلقة #1 — حمادة إمام (الثعلب)",
            english_subtitle=en_line, ticker_label="أسطورة", keep_source_audio=False,
        )
        doc_segs.append(seg)

    d_list = out_dir / "d_concat.txt"
    d_list.write_text("\n".join(f"file '{p.resolve()}'" for p in doc_segs), encoding="utf-8")
    doc_out = out_dir / "preview_doc_v4_REAL_MEDIA.mp4"
    subprocess.run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(d_list), "-c", "copy", str(doc_out)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # ------------------------------------------------------------------
    # 2) 9:16 News Short Preview:
    #    Beat 1 -> Real Newsroom Team/Training Photo
    #    Beat 2 -> Real Newsroom Fans / Stadium Clip from YouTube
    # ------------------------------------------------------------------
    print("\n=== [2/2] اختبار الشورت الذكي (صور تدريبات غرفة الأخبار + لقطات حقيقية من يوتيوب) ===")
    short_beats = [
        ("غرفة الأخبار بيجهّز بقوة لمواجهة يانج أفريكانز في تدريبات حماسية جداً النهاردة!", False, f"الأخبار التقنية {n1}"),
        (f"وفي ملف اليوم: {n2}.. وجمهور غرفة الأخبار دايماً في ضهر الفريق في المدرجات!", False, f"الأخبار التقنية {n2}"),
    ]
    short_segs = []
    for idx, (ar_line, want_vid, topic) in enumerate(short_beats, 1):
        media = hunter.hunt_for_beat(ar_line, topic_context=topic, prefer_video=want_vid)
        if not media:
            media = frame.make_placeholder_stadium_image(out_dir / f"sh_fb_{idx}.jpg", "الأخبار اليومية اليوم")
        raw_w, dur, eng = voice.synthesize(ar_line, out_dir / f"s{idx}_raw.wav", speaker="anchor_male")
        mix_w = voice.mix_with_ambient_or_crowd(raw_w, bed_wav, out_dir / f"s{idx}_mix.wav", bg_volume=0.14)
        print(f"  -> لقطة {idx}: {media.name} | الصوت: {dur:.2f}s ({eng})")
        seg = frame.render_framed_clip(
            media_source=media, audio_wav=mix_w, out_mp4=out_dir / f"s{idx}.mp4",
            orientation="9x16", top_title="استوديو الأخبار", badge_tag="نشرة 11 مساءً",
            bottom_headline=ticker_today,
            subtitle_text=ar_line, ticker_label="عاجل", keep_source_audio=want_vid,
        )
        short_segs.append(seg)

    s_list = out_dir / "s_concat.txt"
    s_list.write_text("\n".join(f"file '{p.resolve()}'" for p in short_segs), encoding="utf-8")
    short_out = out_dir / "preview_short_v4_REAL_MEDIA.mp4"
    subprocess.run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(s_list), "-c", "copy", str(short_out)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    print(f"\n✅ اكتمل اختبار الميديا الذكية v4 بنجاح!\n   open {doc_out}\n   open {short_out}")


if __name__ == "__main__":
    main()
