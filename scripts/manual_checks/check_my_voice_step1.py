"""Step 1 Verification: Arabic Tashkeel + Pronunciation Lexicon + Cloned Voice (Chatterbox Colab)."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
load_dotenv(dotenv_path=Path(".env"))

from src.voice.arabic_tashkeel import ArabicPronunciationEngine
from src.voice.newsroom_voice import NewsroomVoiceEngine


def main() -> None:
    pron = ArabicPronunciationEngine()
    print("=== [1/2] اختبار طبقة التشكيل والنحو + مدقق النطق من يوتيوب ===")

    # Test learning a tricky player name
    pron.learn_pronunciation_from_youtube("شيكويانزا")

    sample_eg = (
        "أهلاً بيكم في استوديو الأخبار! النهاردة معتمد جمال حسم مصير فتوح والدباغ وشيكويانزا "
        "قبل صدام يانج أفريكانز، والإدارة بتسابق الزمن لتسديد 600 ألف دولار لإنهاء أزمة القيد في الفيفا!"
    )
    vocalized = pron.prepare_for_tts(sample_eg, dialect="egyptian")
    print(f"\n📝 النص الأصلي:\n{sample_eg}")
    print(f"\n✨ النص المشكّل الجاهز لصوتك:\n{vocalized}")

    url = os.getenv("VOICE_CLONE_URL", "").strip()
    if not url:
        print("\n⏳ الخطوة الجاية: ارفع نوت بوك scripts/colab_voice_cloner.ipynb على Google Colab T4")
        print("   وحط الرابط في ملف .env بالشكل ده:")
        print("   VOICE_CLONE_URL=https://xxxx.trycloudflare.com/tts")
        print("   وبعدها أعد تشغيل: python scripts/manual_checks/check_my_voice_step1.py")
        return

    print(f"\n=== [2/2] توليد عينة اختبار بصوتك الشخصي عبر: {url} ===")
    ve = NewsroomVoiceEngine()
    out_dir = Path("output/step1_my_voice_test")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_wav, dur, eng = ve.synthesize(vocalized, out_dir / "my_cloned_voice_test.wav", speaker="narrator_main")
    print(f"✅ تم التوليد بنجاح! المدة: {dur:.2f}s | المحرك: {eng}")
    print(f"   للاستماع: afplay {out_wav}")


if __name__ == "__main__":
    main()
