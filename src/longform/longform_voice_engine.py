"""Long-Form Documentary Voice Engine: Gemini Native TTS (Natural Egyptian Arabic) + Optional Colab VC."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import time
import wave
from pathlib import Path
from typing import List, Tuple

import httpx
from dotenv import load_dotenv

load_dotenv(".env", override=True)

DOC_STUDIO_EQ = (
    "highpass=f=75,"
    "atempo=1.25,"
    "equalizer=f=170:t=q:w=1.2:g=2.4,"
    "equalizer=f=4800:t=q:w=1.4:g=-1.8,"
    "acompressor=threshold=-18dB:ratio=2.2:attack=10:release=120,"
    "loudnorm=I=-15:TP=-1.5:LRA=10"
)

PREFERRED_GEMINI_TTS_MODELS = [
    "gemini-2.5-flash-preview-tts",
    "gemini-3.1-flash-tts-preview",
    "gemini-3.8-flash-tts",
    "gemini-3.8-flash-lite-tts",
    "gemini-2.5-pro-preview-tts",
]


def _bin(name: str) -> str:
    lb = Path("bin") / name
    return str(lb.resolve()) if lb.exists() else (shutil.which(name) or name)


def probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [_bin("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True, stderr=subprocess.DEVNULL,
    ).strip()
    return float(out or 0.0)


def _apply_pronunciation_lexicon(text: str) -> str:
    lex_p = Path("data/pronunciation_lexicon.json")
    s = re.sub(r"\s+", " ", (text or "")).strip()
    # Built-in Egyptian documentary pronunciation tuning for Gemini Native TTS
    builtin_fixes = {
        "المصدر الرئيسي": "مِيت عُقبة",
        "بيتولد": "بِيِتوِلِد",
        "اتولد": "اتوَلَد",
        "حمادة إمام": "حَمادَة إِمام",
        "حماده إمام": "حَمادَة إِمام",
        "وست هام": "وِست هام",
        "ويستهام": "وِست هام",
        "الستينيات": "السِّتّينات",
        "الستينات": "السِّتّينات",
        "شيكوبانزا": "شيكو بانزا",
    }
    for k, v in builtin_fixes.items():
        s = s.replace(k, v)
    if lex_p.exists():
        try:
            for k, v in json.loads(lex_p.read_text(encoding="utf-8")).items():
                s = s.replace(k, v)
        except Exception:
            pass
    return s


def _gemini_native_tts_to_wav(text: str, raw_wav: Path, voice_name: str = "Charon") -> Tuple[bool, str]:
    gem_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not gem_key:
        return False, "GEMINI_API_KEY missing"

    director_prompt = (
        "اقرأ النص التالي بصوت راوٍ وثائقي رياضي مصري واثق وحماسي بهدوء، بلهجة عامية مصرية طبيعية وسليمة تماماً في مخارج الحروف (انتبه لنطق الأسماء المصرية مثل حَمادَة إِمام ومِيت عُقبة بدقة)، وبإيقاع سريع متماسك بدون بطء مبالغ فيه "
        "(مثل أسلوب الوثائقيات الرياضية القصصية)، مع إيقاع مريح ومشاعر دافئة ووقفات تنفس طبيعية، "
        "وبدون أي مبالغة مسرحية:\n\n"
        f"{text}"
    )

    last_err = ""
    for model in PREFERRED_GEMINI_TTS_MODELS:
        for attempt in range(2):
            try:
                r = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gem_key}",
                    json={
                        "contents": [{"parts": [{"text": director_prompt}]}],
                        "generationConfig": {
                            "responseModalities": ["AUDIO"],
                            "speechConfig": {
                                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}
                            },
                        },
                    },
                    timeout=75.0,
                )
                if r.status_code == 200:
                    cands = r.json().get("candidates") or []
                    parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
                    for pt in parts:
                        inline = pt.get("inlineData") or pt.get("inline_data")
                        if inline and inline.get("data"):
                            pcm_bytes = base64.b64decode(inline["data"])
                            mime = str(inline.get("mimeType") or inline.get("mime_type") or "")
                            sr_m = re.search(r"rate=(\d+)", mime)
                            sr = int(sr_m.group(1)) if sr_m else 24000
                            with wave.open(str(raw_wav), "wb") as wf:
                                wf.setnchannels(1)
                                wf.setsampwidth(2)
                                wf.setframerate(sr)
                                wf.writeframes(pcm_bytes)
                            if raw_wav.exists() and raw_wav.stat().st_size > 4000:
                                return True, f"Gemini Native TTS ({model} / {voice_name})"
                    last_err = f"{model}: empty audio payload"
                elif r.status_code == 429:
                    last_err = f"{model}: HTTP 429"
                    time.sleep(2.5)
                else:
                    last_err = f"{model}: HTTP {r.status_code}"
                    break
            except Exception as exc:
                last_err = f"{model}: {str(exc)[:80]}"
                time.sleep(1.5)
    return False, last_err


def _try_colab_audio_vc(src_wav: Path, dst_wav: Path) -> bool:
    """Optional Step 2: sends natural Gemini Egyptian WAV to Colab ChatterboxVC (/vc_audio) if online."""
    vc_url = os.getenv("VOICE_CLONE_URL", "").strip()
    if not vc_url:
        return False
    try:
        from gradio_client import Client, handle_file
        client = Client(vc_url, verbose=False)
        res = client.predict(audio_in=handle_file(str(src_wav)), api_name="/vc_audio")
        out_path = Path(res[0] if isinstance(res, (list, tuple)) else res)
        if out_path.exists() and out_path.stat().st_size > 4000:
            shutil.copy2(out_path, dst_wav)
            return True
    except Exception as exc:
        print(f"   ℹ️ Colab VC غير متصل أو غير مفعّل بوضع audio-to-audio ({str(exc)[:75]}) — المتابعة بصوت Gemini الطبيعي.")
    return False


def synth_documentary_scene_voice(
    text: str,
    out_wav: Path,
    use_colab_vc: bool = False,
    voice_name: str = "Charon",
) -> Tuple[Path, float, str]:
    ffmpeg = _bin("ffmpeg")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    clean_text = _apply_pronunciation_lexicon(text)
    raw_wav = out_wav.with_suffix(".raw.wav")

    ok, engine_label = _gemini_native_tts_to_wav(clean_text, raw_wav, voice_name=voice_name)
    if not ok:
        print(f"   ⚠️ Gemini TTS تنبيه ({engine_label}) — استخدام Edge-TTS مصري كبديل مؤقت...")
        mp3_tmp = out_wav.with_suffix(".mp3")
        subprocess.run(
            ["edge-tts", "--voice", "ar-EG-ShakirNeural", "--rate=+0%", "--text", clean_text, "--write-media", str(mp3_tmp)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45,
        )
        subprocess.run(
            [ffmpeg, "-y", "-i", str(mp3_tmp), "-ar", "24000", "-ac", "1", str(raw_wav)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        mp3_tmp.unlink(missing_ok=True)
        engine_label = "Edge-TTS Fallback (ar-EG-ShakirNeural)"

    src_for_eq = raw_wav
    if use_colab_vc:
        vc_wav = out_wav.with_suffix(".vc.wav")
        if _try_colab_audio_vc(raw_wav, vc_wav):
            src_for_eq = vc_wav
            engine_label = f"{engine_label} + بصمتك الصوتية (Colab VC)"

    subprocess.run(
        [
            ffmpeg, "-y", "-i", str(src_for_eq),
            "-af", DOC_STUDIO_EQ,
            "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
            str(out_wav),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    for tmp in (raw_wav, out_wav.with_suffix(".vc.wav")):
        tmp.unlink(missing_ok=True)
    return out_wav, probe_duration(out_wav), engine_label
