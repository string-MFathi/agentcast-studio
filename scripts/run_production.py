"""Runs Phase 3 Full Daily Production: 5 Shorts + Legend Documentary + Thumbnail + SEO + SRT."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.production.documentary_factory import DocumentaryFactory
from src.production.shorts_factory import NewsroomShortsFactory


def load_latest_brief() -> dict:
    briefs = sorted(Path("data/daily_briefs").glob("*_brief.json"))
    if not briefs:
        raise SystemExit("لا يوجد ملخص يومي بعد! شغّل أولاً: python scripts/run_daily_intel.py")
    return json.loads(briefs[-1].read_text(encoding="utf-8"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full-doc", action="store_true", help="توليد الحلقة الوثائقية الكاملة (4-8 دقائق)")
    ap.add_argument("--shorts-only", action="store_true", help="إنتاج الـ 5 شورتس فقط")
    ap.add_argument("--doc-only", action="store_true", help="إنتاج الفيديو الطويل فقط")
    args = ap.parse_args()

    brief = load_latest_brief()
    date_str = brief.get("date", "today")
    out_root = Path(f"output/{date_str}")
    out_root.mkdir(parents=True, exist_ok=True)

    print("============================================================")
    print(f"🏹 استوديو الأخبار | خط الإنتاج اليومي ({date_str})")
    print("============================================================")

    if not args.doc_only:
        sf = NewsroomShortsFactory()
        sf.build_all_daily_shorts(brief, out_root / "shorts")
        print(f"\n✅ اكتملت جميع الشورتس الـ 5 في: {out_root / 'shorts'}")

    if not args.shorts_only:
        df = DocumentaryFactory()
        df.build_legend_episode(brief, out_root, full_length=args.full_doc)

    print(f"\n🎉 باكدج اليوم ({date_str}) جاهز بالكامل! لفتح مجلد المخرجات:")
    print(f"   open {out_root}")


if __name__ == "__main__":
    main()
