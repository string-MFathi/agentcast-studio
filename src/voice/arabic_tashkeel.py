"""Arabic Diacritization (Tashkeel), Grammar Rules, and YouTube Pronunciation Verification Layer."""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Dict, Optional

import httpx
from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(".env"))

LEXICON_PATH = Path("data/pronunciation_lexicon.json")
AR_DIACRITICS_RE = r"[\u064B-\u065F\u0670\u0640]*"



def _norm_word(w: str) -> str:
    w = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", w)
    w = re.sub(r"[^\u0621-\u064A0-9a-zA-Z]", "", w)
    return w.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")


def _merge_preserving_letters(orig: str, vocalized: str) -> str:
    """Accepts LLM diacritics ONLY when base Arabic letters match; allows digit->word conversion."""
    import difflib
    o_toks = orig.split()
    v_toks = vocalized.split()
    o_norm = [_norm_word(t) for t in o_toks]
    v_norm = [_norm_word(t) for t in v_toks]
    sm = difflib.SequenceMatcher(a=o_norm, b=v_norm, autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out.extend(v_toks[j1:j2])
        elif tag == "replace":
            orig_seg = o_toks[i1:i2]
            if any(any(ch.isdigit() for ch in t) for t in orig_seg):
                out.extend(v_toks[j1:j2])
            else:
                out.extend(orig_seg)
        elif tag == "delete":
            out.extend(o_toks[i1:i2])
    return " ".join(out)


def _strip_diacritics(text: str) -> str:
    return re.sub(r"[\u064B-\u065F\u0670\u0640]", "", text)


class ArabicPronunciationEngine:
    def __init__(self) -> None:
        self.base_url = os.getenv("FREELM_BASE_URL", "http://localhost:3001/v1").rstrip("/")
        self.api_key = os.getenv("FREELM_API_KEY", "free")
        self.headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        self.lexicon: Dict[str, str] = self._load_lexicon()

    def _load_lexicon(self) -> Dict[str, str]:
        if LEXICON_PATH.exists():
            try:
                return json.loads(LEXICON_PATH.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def _save_lexicon(self) -> None:
        LEXICON_PATH.parent.mkdir(parents=True, exist_ok=True)
        LEXICON_PATH.write_text(json.dumps(self.lexicon, ensure_ascii=False, indent=2), encoding="utf-8")

    def apply_lexicon(self, text: str) -> str:
        """Applies exact phonetic lexicon entries even if the text already has different diacritics."""
        out = text.replace("\u0640", "")  # Remove Tatweel
        for raw, phonetic in sorted(self.lexicon.items(), key=lambda kv: len(kv[0]), reverse=True):
            base = _strip_diacritics(raw).strip()
            if not base:
                continue
            parts = [r"\s+" if ch.isspace() else (re.escape(ch) + AR_DIACRITICS_RE) for ch in base]
            pat = "".join(parts)
            if len(base) <= 3:
                pat = r"(?<![\u0621-\u064A])" + pat + r"(?![\u0621-\u064A])"
            out = re.sub(pat, lambda _: phonetic, out)
        return out

    def learn_pronunciation_from_youtube(self, term: str) -> Optional[str]:
        term_clean = term.strip()
        if not term_clean:
            return None
        if term_clean in self.lexicon:
            return self.lexicon[term_clean]

        sample_context = ""
        try:
            meta_out = subprocess.check_output(
                [
                    "yt-dlp", "--flat-playlist", "--dump-single-json",
                    "--no-warnings", f"ytsearch3:نطق اسم {term_clean} غرفة الأخبار او {term_clean} كرة قدم",
                ],
                text=True, stderr=subprocess.DEVNULL, timeout=20,
            )
            entries = json.loads(meta_out).get("entries") or []
            titles = [str(e.get("title") or "") for e in entries[:3] if e.get("title")]
            sample_context = " | ".join(titles)
        except Exception:
            pass

        prompt = (
            "أنت خبير نطق صوتي للمعلقين الرياضيين المصريين.\n"
            f"الاسم المطلوب ضبط نطقه الصوتي: «{term_clean}»\n"
            f"عناوين فيديوهات حقيقية ذكرت الاسم: {sample_context or 'غير متاح'}\n"
            "اكتب الكلمة بالطريقة الصوتية العربية المنطوقة فعلياً في مصر مع التشكيل الكامل وبدون أي كشيدة (ـ).\n"
            'أعد JSON فقط: {"phonetic_ar": "..."}'
        )
        try:
            with httpx.Client(timeout=25.0) as client:
                r = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self.headers,
                    json={
                        "model": "auto", "temperature": 0.1,
                        "messages": [
                            {"role": "system", "content": "Return strict JSON only."},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                if r.status_code == 200:
                    m = re.search(r"\{[\s\S]*\}", r.json()["choices"][0]["message"]["content"])
                    if m:
                        phon = str(json.loads(m.group(0)).get("phonetic_ar") or "").replace("\u0640", "").strip()
                        if phon:
                            self.lexicon[term_clean] = phon
                            self._save_lexicon()
                            print(f"  🗣️ [قاموس النطق] تم حفظ النطق الصوتي: {term_clean} -> {phon}")
                            return phon
        except Exception:
            pass
        return None

    def prepare_for_tts(self, text: str, dialect: str = "egyptian") -> str:
        # For Edge-TTS (ar-EG-ShakirNeural) + ChatterboxVC: keep Egyptian natural without heavy Fusha diacritics
        if dialect == "egyptian":
            cleaned_eg = re.sub(r"\s+", " ", (text or "").replace("\u0640", "")).strip()
            return self.apply_lexicon(cleaned_eg)
        cleaned = re.sub(r"\s+", " ", (text or "").strip())
        if not cleaned:
            return ""
        diac_count = len(re.findall(r"[\u064B-\u065F\u0670]", cleaned))
        if diac_count >= max(6, int(len(cleaned) * 0.18)):
            return self.apply_lexicon(cleaned)

        rules = (
            "اللهجة: عامية مصرية قاهرية طبيعية.\n"
            "- أضف التشكيل الضروري للنطق المصري الصحيح فقط (فتحة، ضمة، كسرة، شدة، سكون).\n"
            "- حوّل الأرقام فقط لكلمات منطوقة بالمصري (600 ألف -> سُتُّمِيَّة أَلْف، 11 -> حِدَاشَر)."
            if dialect == "egyptian"
            else
            "اللغة: عربية فصحى مضبوطة نحوياً وإعرابياً.\n"
            "- شكّل الكلمات تشكيلاً كاملاً صحيحاً حسب الإعراب.\n"
            "- حوّل الأرقام إلى حروف عربية مضبوطة نحوياً."
        )

        prompt = (
            "أنت مُدقِّق لغوي وصوتي صارم لقناة «استوديو الأخبار».\n"
            f"{rules}\n"
            "قواعد ممنوع مخالفتها نهائياً:\n"
            "1. ممنوع تغيير أي حرف أصلي في الكلمات (مثلاً: «حسم» تظل «حَسَم»، و«أفريكانز» تظل «أَفْرِيكَانْز»).\n"
            "2. ممنوع استخدام الكشيدة (ـ) أو دمج حروف الجر في الكلمة التالية (تظل «في مَلْعَب» منفصلة).\n"
            "3. لا تضف ولا تحذف أي كلمة.\n"
            f"النص:\n{cleaned}\n\n"
            'أعد JSON فقط: {"vocalized": "النص المشكّل فقط"}'
        )

        try:
            with httpx.Client(timeout=30.0) as client:
                r = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self.headers,
                    json={
                        "model": "auto", "temperature": 0.05,
                        "messages": [
                            {"role": "system", "content": "Return strict JSON only with key `vocalized`."},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                if r.status_code == 200:
                    m = re.search(r"\{[\s\S]*\}", r.json()["choices"][0]["message"]["content"])
                    if m:
                        voc = str(json.loads(m.group(0)).get("vocalized") or "").replace("\u0640", "").strip()
                        if voc:
                            voc = re.sub(r"\s+", " ", voc)
                            safe_voc = _merge_preserving_letters(cleaned, voc)
                            return self.apply_lexicon(safe_voc)
        except Exception as exc:
            print(f"  [Tashkeel] تنبيه: استخدام القاموس المحلي فقط ({str(exc)[:55]})")

        return self.apply_lexicon(cleaned)
