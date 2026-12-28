"""AgentCast Newsroom Upgraded Voice Engine (v2).

3-tier natural Egyptian Arabic routing:
  1. Personal Voice Clone API (VOICE_CLONE_URL from free Google Colab T4 notebook)
  2. Gemini 2.5 Flash Preview TTS (direct via GEMINI_API_KEY in .env) — authentic Cairo sports persona
  3. Edge-TTS Egyptian Arabic fallback (with retries)
"""
from __future__ import annotations

import asyncio
import base64
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from typing import Dict, Optional, Tuple

import httpx
from dotenv import load_dotenv

load_dotenv(dotenv_path=Path(".env"))

SPEAKER_PRESETS: Dict[str, Dict[str, str]] = {
    "narrator_main": {
        "label": "المعلق الرئيسي (استوديو الأخبار)",
        "gemini_voice": "Charon",
        "style_prompt": "اتكلم بلهجة مصرية قاهرية طبيعية جداً، صوت مذيع وصانع محتوى رياضي دافئ وحماسي، إيقاع بشري سلس بدون أي رتابة أو تقطيع آلي",
        "edge_voice": "ar-EG-ShakirNeural",
        "edge_rate": "+4%",
    },
    "anchor_male": {
        "label": "مذيع النشرة",
        "gemini_voice": "Puck",
        "style_prompt": "اتكلم بلهجة مصرية قاهرية سريعة وحيوية زي مذيع نشرة كورة شبابي على يوتيوب، صوت طبيعي وواثق",
        "edge_voice": "ar-EG-ShakirNeural",
        "edge_rate": "+6%",
    },
    "anchor_female": {
        "label": "مذيعة النشرة",
        "gemini_voice": "Aoede",
        "style_prompt": "اتكلمي بلهجة مصرية قاهرية لطيفة وحيوية زي مذيعة أخبار رياضية شبابية على يوتيوب، صوت بشري طبيعي جداً",
        "edge_voice": "ar-EG-SalmaNeural",
        "edge_rate": "+5%",
    },
    "comic_a": {
        "label": "شخصية كوميدية 1",
        "gemini_voice": "Puck",
        "style_prompt": "اتكلم بلهجة مصرية شعبية ساخرة وخفيفة الدم بأداء تمثيلي كوميدي متحمس",
        "edge_voice": "ar-EG-ShakirNeural",
        "edge_rate": "+10%",
    },
    "comic_b": {
        "label": "شخصية كوميدية 2",
        "gemini_voice": "Fenrir",
        "style_prompt": "اتكلم بلهجة مصرية ساخرة وهادئة بتهكم مضحك وأداء تمثيلي طبيعي",
        "edge_voice": "ar-EG-ShakirNeural",
        "edge_rate": "-4%",
    },
}

PRONUNCIATION_MAP = [
    (r"\bFIFA\b", "فيفا"),
    (r"\bCAF\b", "كاف"),
    (r"\bVAR\b", "الفار"),
    (r"\bVS\b", "ضد"),
    (r"\bAI\b", "الذكاء الاصطناعي"),
    (r"%", " في المية"),
]


def get_ffmpeg_bin() -> str:
    local = Path("bin/ffmpeg")
    return str(local.resolve()) if local.exists() else (shutil.which("ffmpeg") or "ffmpeg")


def get_ffprobe_bin() -> str:
    local = Path("bin/ffprobe")
    return str(local.resolve()) if local.exists() else (shutil.which("ffprobe") or "ffprobe")


def probe_duration(media_path: Path) -> float:
    try:
        out = subprocess.check_output(
            [
                get_ffprobe_bin(), "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(media_path),
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        return max(0.5, float(out))
    except Exception:
        return 3.0


def normalize_egyptian_text(text: str) -> str:
    s = " ".join((text or "").strip().split())
    for pat, rep in PRONUNCIATION_MAP:
        s = re.sub(pat, rep, s, flags=re.IGNORECASE)
    return s


from src.voice.arabic_tashkeel import ArabicPronunciationEngine


class NewsroomVoiceEngine:
    def __init__(self) -> None:
        self.ffmpeg = get_ffmpeg_bin()
        self.gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
        self.clone_url = os.getenv("VOICE_CLONE_URL", "").strip().rstrip("/")
        self.pronouncer = ArabicPronunciationEngine()
        self.voice_ref = Path("assets/voice_ref/my_voice.wav")

    def _master_to_wav(self, src_audio: Path, dst_wav: Path, raw_pcm_rate: Optional[int] = None) -> Path:
        in_args = ["-f", "s16le", "-ar", str(raw_pcm_rate), "-ac", "1", "-i", str(src_audio)] if raw_pcm_rate else ["-i", str(src_audio)]
        subprocess.run(
            [
                self.ffmpeg, "-y", *in_args,
                "-af", "loudnorm=I=-14:TP=-1.0:LRA=9",
                "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
                str(dst_wav),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return dst_wav

    def _synth_voice_clone(self, text: str, dst_wav: Path) -> bool:
        if not self.clone_url:
            return False
        tmp = dst_wav.with_suffix(".clone.wav")
        try:
            with httpx.Client(timeout=120.0) as client:
                if self.voice_ref.exists():
                    with self.voice_ref.open("rb") as ref_f:
                        r = client.post(
                            f"{self.clone_url}/clone",
                            data={"text": text, "language": "ar"},
                            files={"reference": (self.voice_ref.name, ref_f, "audio/wav")},
                        )
                else:
                    r = client.post(f"{self.clone_url}/clone", json={"text": text, "language": "ar"})
                if r.status_code == 200 and len(r.content) > 2048:
                    tmp.write_bytes(r.content)
                    self._master_to_wav(tmp, dst_wav)
                    tmp.unlink(missing_ok=True)
                    return True
        except Exception as exc:
            print(f"  [VoiceClone] تنبيه: {str(exc)[:70]}")
        return False

    def _synth_gemini_tts(self, text: str, dst_wav: Path, speaker: str) -> bool:
        """Calls Gemini 2.5 Flash TTS via both AI Studio (AIza...) and Vertex Express (AQ....) endpoints."""
        if not self.gemini_api_key or "your_" in self.gemini_api_key.lower():
            return False

        preset = SPEAKER_PRESETS.get(speaker, SPEAKER_PRESETS["narrator_main"])
        is_vertex_key = self.gemini_api_key.startswith("AQ.")
        models = ["gemini-2.5-flash-preview-tts", "gemini-2.5-flash-preview-tts"]

        endpoints = []
        if is_vertex_key:
            for m in models:
                endpoints.append(f"https://aiplatform.googleapis.com/v1beta1/publishers/google/models/{m}:generateContent?key={self.gemini_api_key}")
                endpoints.append(f"https://aiplatform.googleapis.com/v1/publishers/google/models/{m}:generateContent?key={self.gemini_api_key}")
            for m in models:
                endpoints.append(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={self.gemini_api_key}")
        else:
            for m in models:
                endpoints.append(f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={self.gemini_api_key}")
                endpoints.append(f"https://aiplatform.googleapis.com/v1beta1/publishers/google/models/{m}:generateContent?key={self.gemini_api_key}")

        payload = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": (
                                f"{preset['style_prompt']}. "
                                f"اقرأ النص التالي فقط بدون إضافة أي كلام من عندك:\n{text}"
                            )
                        }
                    ],
                }
            ],
            "generationConfig": {
                "responseModalities": ["AUDIO"],
                "speechConfig": {
                    "voiceConfig": {
                        "prebuiltVoiceConfig": {"voiceName": preset["gemini_voice"]}
                    }
                },
            },
        }

        last_err = ""
        with httpx.Client(timeout=60.0) as client:
            for url in endpoints:
                try:
                    r = client.post(url, json=payload)
                    if r.status_code != 200:
                        last_err = f"{r.status_code}: {r.text[:160]}"
                        continue
                    data = r.json()
                    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                    for part in parts:
                        inline = part.get("inlineData") or {}
                        b64 = inline.get("data")
                        mime = (inline.get("mimeType") or "").lower()
                        if b64:
                            raw_bytes = base64.b64decode(b64)
                            tmp = dst_wav.with_suffix(".gemini.raw")
                            tmp.write_bytes(raw_bytes)
                            if "l16" in mime or "pcm" in mime:
                                m_rate = re.search(r"rate=(\d+)", mime)
                                rate = int(m_rate.group(1)) if m_rate else 24000
                                self._master_to_wav(tmp, dst_wav, raw_pcm_rate=rate)
                            else:
                                self._master_to_wav(tmp, dst_wav)
                            tmp.unlink(missing_ok=True)
                            return True
                except Exception as exc:
                    last_err = str(exc)[:100]
        if last_err:
            print(f"  [Gemini-TTS] آخر خطأ: {last_err}")
        return False

    def _synth_edge_tts(self, text: str, dst_wav: Path, speaker: str) -> bool:
        import edge_tts

        preset = SPEAKER_PRESETS.get(speaker, SPEAKER_PRESETS["narrator_main"])
        tmp_mp3 = dst_wav.with_suffix(".edge.mp3")
        for attempt_idx, rate in enumerate((preset["edge_rate"], "+0%"), 1):
            async def _run(r=rate) -> None:
                comm = edge_tts.Communicate(text=text, voice=preset["edge_voice"], rate=r)
                await comm.save(str(tmp_mp3))

            try:
                try:
                    asyncio.run(_run())
                except RuntimeError:
                    loop = asyncio.new_event_loop()
                    try:
                        loop.run_until_complete(_run())
                    finally:
                        loop.close()
                if tmp_mp3.exists() and tmp_mp3.stat().st_size > 1024:
                    self._master_to_wav(tmp_mp3, dst_wav)
                    tmp_mp3.unlink(missing_ok=True)
                    return True
            except Exception as exc:
                print(f"  [Edge-TTS] محاولة {attempt_idx}/2: {str(exc)[:60]}")
                time.sleep(0.7)
        return False

    def synthesize(
        self,
        text: str,
        out_wav: Path,
        speaker: str = "narrator_main",
        use_clone: bool = True,
    ) -> Tuple[Path, float, str]:
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        clean_text = normalize_egyptian_text(text) or "أهلاً بيكم في استوديو الأخبار."

        # Tier 1: User's Personal Cloned Voice
        if use_clone and speaker in ("narrator_main", "anchor_male") and self._synth_voice_clone(clean_text, out_wav):
            return out_wav, probe_duration(out_wav), "Personal-Voice-Clone (صوتك)"

        # Tier 2: Gemini 2.5 Flash Preview TTS (Authentic Egyptian Cairo Dialect)
        if self._synth_gemini_tts(clean_text, out_wav, speaker):
            return out_wav, probe_duration(out_wav), "Gemini-2.5-Flash-TTS (مصري طبيعي)"

        # Tier 3: Edge-TTS Fallback
        if self._synth_edge_tts(clean_text, out_wav, speaker):
            return out_wav, probe_duration(out_wav), "Edge-TTS Fallback (أضف GEMINI_API_KEY أو VOICE_CLONE_URL)"

        subprocess.run(
            [self.ffmpeg, "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", "2.5", str(out_wav)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return out_wav, 2.5, "Silence-Fallback"

    def mix_with_ambient_or_crowd(
        self,
        voice_wav: Path,
        bg_audio: Optional[Path],
        out_wav: Path,
        bg_volume: float = 0.14,
    ) -> Path:
        if not bg_audio or not bg_audio.exists():
            shutil.copy2(voice_wav, out_wav)
            return out_wav
        dur = probe_duration(voice_wav)
        fc = (
            f"[1:a]aloop=loop=-1:size=2e+09,atrim=0:{dur:.2f},volume={bg_volume:.2f}[bg];"
            f"[0:a][bg]amix=inputs=2:duration=first:dropout_transition=1,loudnorm=I=-14:TP=-1.0:LRA=9[outa]"
        )
        subprocess.run(
            [
                self.ffmpeg, "-y", "-i", str(voice_wav), "-i", str(bg_audio),
                "-filter_complex", fc, "-map", "[outa]",
                "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(out_wav),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return out_wav
