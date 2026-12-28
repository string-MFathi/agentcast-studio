"""Runs Phase 1 Daily Intelligence: Newsroom Feed + Reference Channel + Featured Subject."""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.intelligence.news_scout import NewsroomNewsScout
from src.intelligence.reference_channel_watcher import ReferenceChannelWatcher


def get_next_legend() -> dict:
    p = Path("config/series_roster.json")
    data = json.loads(p.read_text(encoding="utf-8"))
    for pl in data["players"]:
        if pl.get("status") == "pending":
            return pl
    return data["players"][0]


def main() -> None:
    today = datetime.now().strftime("%Y-%m-%d")
    print(f"=== 🏹 استوديو الأخبار | رصد أخبار وكواليس اليوم ({today}) ===")

    print("\n[1/3] جاري رصد الأخبار اليومية من المواقع الرياضية (FreeLLMAPI + RSS)...")
    scout = NewsroomNewsScout()
    raw_news = scout.fetch_raw_news()
    print(f"  -> تم جمع {len(raw_news)} خبر خام. جاري التحقق والفلترة...")
    news_summary = scout.verify_and_summarize(raw_news)

    print("\n[2/3] جاري فحص آخر لايف للصحفي المصدر المرجعي (@example_channel)...")
    watcher = ReferenceChannelWatcher()
    meta = watcher.fetch_latest_video_meta()
    ref_channel_pack = {"meta": meta, "method": "none", "analysis": {}}
    if meta:
        print(f"  -> أحدث بث: {meta['title']} ({meta['url']})")
        tr = watcher.get_transcript(meta)
        ref_channel_pack["method"] = tr["method"]
        ref_channel_pack["transcript_chars"] = len(tr["text"])
        if tr["text"]:
            print(f"  -> تم استخراج النص ({len(tr['text'])} حرف عبر {tr['method']}). جاري استخلاص الكواليس...")
            ref_channel_pack["analysis"] = watcher.analyze_broadcast(meta, tr["text"])
        else:
            print("  -> تنبيه: لم يتم استخراج نص هذا البث.")
    else:
        print("  -> تعذر الوصول لقائمة فيديوهات القناة حالياً.")

    legend = get_next_legend()
    print(f"\n[3/3] نجم حلقة اليوم (سلسلة «أسماء مؤثرة في تاريخ غرفة الأخبار»): يوم #{legend['day']} — {legend['name_ar']} ({legend['nickname']})")

    brief = {
        "date": today,
        "channel": "استوديو الأخبار",
        "playlist_title": "أسماء مؤثرة في تاريخ غرفة الأخبار",
        "legend_of_the_day": legend,
        "news": news_summary,
        "reference_channel": ref_channel_pack,
    }
    out_file = Path(f"data/daily_briefs/{today}_brief.json")
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(json.dumps(brief, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n" + "=" * 60)
    print(f"✅ تم حفظ ملخص اليوم بنجاح في: {out_file}")
    print("=" * 60)
    print("📰 شريط العاجل:", news_summary.get("headline_ticker", "-"))
    print("\n📌 أهم الأخبار المؤكدة:")
    for i, item in enumerate(news_summary.get("top_confirmed_news", [])[:5], 1):
        print(f"  {i}. {item.get('title')} [{item.get('confidence', '')}]")
    excl = ref_channel_pack.get("analysis", {}).get("confirmed_exclusives", [])
    if excl:
        print("\n🎙️ كواليس وتأكيدات لايف سانتياجو:")
        for i, ex in enumerate(excl[:4], 1):
            print(f"  {i}. {ex}")
    if news_summary.get("debate_question"):
        print("\n🔥 سؤال الجدل المقترح للشورت #5:", news_summary["debate_question"])
    if news_summary.get("comedy_angle_hint"):
        print("😂 زاوية الشورت الكوميدي #2:", news_summary["comedy_angle_hint"])


if __name__ == "__main__":
    main()
