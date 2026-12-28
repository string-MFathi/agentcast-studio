"""Phase 2 v2 Verification: 0-Tofu Arabic + Egyptian Voice + Real Wiki Photo + English Subtitles."""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.voice.newsroom_voice import NewsroomVoiceEngine
from src.visuals.frame_engine import NewsroomFrameEngine, HAS_RAQM, _pick_verified_arabic_font, fetch_wikipedia_photo


def main() -> None:
    briefs = sorted(Path("data/daily_briefs").glob("*_brief.json"))
    brief = json.loads(briefs[-1].read_text(encoding="utf-8")) if briefs else {}
    headline = brief.get("news", {}).get("headline_ticker") or "غرفة الأخبار يستعد بقوة لمواجهة يانج أفريكانز"
    legend = brief.get("legend_of_the_day", {"name_ar": "حمادة إمام", "name_en": "Hamada Emam", "nickname": "الثعلب", "day": 1})

    print(f"🔤 محرك الخط العربي: RAQM/HarfBuzz={HAS_RAQM} | الخط المعتمد (0 مربعات): {_pick_verified_arabic_font(True)}")
    voice = NewsroomVoiceEngine()
    frame = NewsroomFrameEngine()
    out_dir = Path("output/phase2_v2_test")
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1) Authentic Egyptian Colloquial News Short Preview
    news_eg = f"أهلاً بيكم يا متابعة في استوديو الأخبار! النهاردة عندنا أخبار نار: {headline}."
    wav1, dur1, eng1 = voice.synthesize(news_eg, out_dir / "v2_news.wav", speaker="anchor_male")
    print(f"🎙️ صوت الشورت: {dur1:.2f}s | المحرك: {eng1}")

    bg1 = frame.make_placeholder_stadium_image(out_dir / "bg_news.jpg", f"أخبار اليوم\n{headline}")
    short_mp4 = frame.render_framed_clip(
        media_source=bg1, audio_wav=wav1, out_mp4=out_dir / "preview_short_v2_9x16.mp4",
        orientation="9x16", top_title="استوديو الأخبار", badge_tag="نشرة الـ 11 مساءً",
        bottom_headline=headline, subtitle_text=news_eg, ticker_label="عاجل",
    )

    # 2) 16:9 Legend Documentary Preview WITH Real Wikipedia Photo + Burned-in English Subtitles!
    doc_eg = f"في أول حلقة من سلسلة أسماء مؤثرة في تاريخ غرفة الأخبار، بنحكي النهاردة حكاية الثعلب {legend['name_ar']}!"
    doc_en = f"In episode one of Iconic Names in Newsroom History, we tell the story of The Fox, {legend['name_en']}!"
    wav2, dur2, eng2 = voice.synthesize(doc_eg, out_dir / "v2_doc.wav", speaker="narrator_main")
    print(f"🎙️ صوت الوثائقي: {dur2:.2f}s | المحرك: {eng2}")

    wiki_img = fetch_wikipedia_photo(legend.get("name_en", "Hamada Emam"), legend["name_ar"], out_dir / "wiki_hamada.jpg")
    bg2 = wiki_img or frame.make_placeholder_stadium_image(out_dir / "bg_doc.jpg", f"{legend['name_ar']} ({legend['nickname']})")
    print(f"📸 صورة الوثائقي: {bg2}")

    doc_mp4 = frame.render_framed_clip(
        media_source=bg2, audio_wav=wav2, out_mp4=out_dir / "preview_doc_v2_16x9_EN.mp4",
        orientation="16x9", top_title="استوديو الأخبار", badge_tag="أسماء مؤثرة في تاريخ غرفة الأخبار",
        bottom_headline=f"الحلقة #1 — {legend['name_ar']} ({legend['nickname']})",
        english_subtitle=doc_en, ticker_label="أسطورة",
    )
    print(f"\n✅ اكتمل الاختبار المحسّن v2!\n   open {short_mp4}\n   open {doc_mp4}")


if __name__ == "__main__":
    main()
