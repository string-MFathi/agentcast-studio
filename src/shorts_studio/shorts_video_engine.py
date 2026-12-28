"""Shorts Studio V2 Vertical Video Engine (1080x1920):
- Native Saudi Najdi/White Dialect via Gemini 2.5 Flash Preview TTS (with Edge-TTS fallback)
- IBM Plex Sans Arabic Bold/Medium (Zero missing-glyph boxes for Arabic + English + Numbers)
- Clean Minimalist Vector Visuals matching official Shorts Studio Brand Identity (#F7EDE0, #0E3A40, #E4632B, #1F8A5B)
- Zero bottom subtitles clutter -> rich full-canvas visual storytelling
"""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)

import argparse
import asyncio
import base64
import inspect
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import arabic_reshaper
import cv2
import httpx
import numpy as np
from bidi.algorithm import get_display
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", override=True)

from src.explainer.whiteboard_explainer_engine import (
    _draw_highlighter,
    _ease_in_out,
    _ease_out,
    _sketch_arrow,
    _sketch_box,
    _sketch_circle,
    _sketch_line,
    _sketch_polyline,
    _synthesize_pencil_sfx_track,
)
from src.explainer.voice_engine import find_ffmpeg, generate_playlist_bgm, measure_media_duration
from src.shorts_studio.store import BRAND_CONSTITUTION, SHORTS_STUDIO_OUT_DIR, get_shorts_studio_day, update_shorts_studio_day

FPS = 24

# Official Unified Brand Palette (exact match to Shorts Studio Logo & Cover)
BG_CREAM = (247, 237, 224)       # #F7EDE0
CARD_WHITE = (253, 247, 238)     # #FDF7EE
PETROL_DARK = (14, 58, 64)       # #0E3A40
PETROL_SOFT = (46, 98, 105)      # #2E6269
BRAND_ORANGE = (228, 99, 43)     # #E4632B
ORANGE_SOFT = (249, 224, 211)    # #F9E0D3
EYE_GREEN = (31, 138, 91)        # #1F8A5B
GREEN_SOFT = (223, 244, 233)     # #DFF4E9
BOT_BLUE = (30, 102, 168)        # #1E66A8
BOT_CYAN = (46, 204, 193)        # #2ECCC1
ACCENT_RED = (205, 62, 54)       # #CD3E36
DOT_GRID = (226, 212, 195)       # #E2D4C3

# Compatibility aliases for portfolio_studio.py
SHORTS_STUDIO_SHIRT = PETROL_DARK
SHORTS_STUDIO_EYE_GREEN = EYE_GREEN
SKIN_WARM = CARD_WHITE
HAIR_DARK = PETROL_DARK

# Gemini Native Saudi TTS speaker profiles
GEMINI_SAUDI_SPEAKERS: Dict[str, Tuple[str, str]] = {
    "shorts_studio": (
        "Puck",
        "تكلّم بلهجة سعودية نجدية بيضاء طبيعية، واثقة، وممتعة (مو فصحى أبداً، مثل مؤسس تقني سعودي ينصح صاحبه في تيك توك بإيقاع حيوي وسلس):",
    ),
    "abualfikra": (
        "Fenrir",
        "تكلّم بلهجة سعودية نجدية عفوية ومتحمسة وسريعة شوي (مثل رائد أعمال متحمس لفكرته في تيك توك، مو فصحى أبداً):",
    ),
    "bot": (
        "Orus",
        "تكلّم بلهجة سعودية بيضاء بنبرة روبوت ذكي متسرع وواثق زيادة عن اللزوم وخفيف دم:",
    ),
}

EDGE_FALLBACK_VOICES: Dict[str, Tuple[str, str, str]] = {
    "shorts_studio": ("ar-SA-HamedNeural", "+6%", "+0Hz"),
    "abualfikra": ("ar-AE-HamdanNeural", "+10%", "+4Hz"),
    "bot": ("ar-QA-MoazNeural", "+8%", "-4Hz"),
}

_AR_FONT_CACHE: Dict[Tuple[str, int], ImageFont.FreeTypeFont] = {}
_MEASURE_DRAW = ImageDraw.Draw(Image.new("RGB", (1, 1)))


def _ar(text: str) -> str:
    s = str(text or "").strip()
    if not s:
        return ""
    try:
        return get_display(arabic_reshaper.reshape(s))
    except Exception:
        return s


def _load_ar_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont:
    key = ("bold" if bold else "reg", max(12, int(size)))
    if key in _AR_FONT_CACHE:
        return _AR_FONT_CACHE[key]

    local_bold = ROOT / "assets/fonts/IBMPlexSansArabic-Bold.ttf"
    local_med = ROOT / "assets/fonts/IBMPlexSansArabic-Medium.ttf"
    candidates = (
        [
            str(local_bold),
            str(local_med),
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/Supplemental/Tahoma Bold.ttf",
        ]
        if bold
        else [
            str(local_med),
            str(local_bold),
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/Supplemental/Tahoma.ttf",
        ]
    )
    for fp in candidates:
        if Path(fp).exists():
            try:
                f = ImageFont.truetype(fp, key[1])
                _AR_FONT_CACHE[key] = f
                return f
            except Exception:
                continue
    f = ImageFont.load_default()
    _AR_FONT_CACHE[key] = f
    return f


def _wrap_arabic(text: str, font: ImageFont.FreeTypeFont, max_w: int, max_words_per_line: int = 0) -> List[str]:
    words = (text or "").split()
    if not words:
        return []
    lines: List[str] = []
    cur_words: List[str] = [words[0]]
    for w in words[1:]:
        cand_words = cur_words + [w]
        cand = " ".join(cand_words)
        bb = _MEASURE_DRAW.textbbox((0, 0), _ar(cand), font=font)
        too_wide = (bb[2] - bb[0]) > max_w
        too_many = (max_words_per_line > 0 and len(cand_words) > max_words_per_line)
        if not too_wide and not too_many:
            cur_words = cand_words
        else:
            lines.append(" ".join(cur_words))
            cur_words = [w]
    lines.append(" ".join(cur_words))
    return lines


def _measure_ar_block(text: str, font: ImageFont.FreeTypeFont, max_w: int, line_gap: int = 12) -> Tuple[int, int, List[str]]:
    lines = _wrap_arabic(text, font, max_w)
    if not lines:
        return 0, 0, []
    ws, hs = [], []
    for ln in lines:
        bb = _MEASURE_DRAW.textbbox((0, 0), _ar(ln), font=font)
        ws.append(bb[2] - bb[0])
        hs.append(bb[3] - bb[1])
    return max(ws), sum(hs) + line_gap * (len(lines) - 1), lines


def _draw_ar_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    x: float,
    cy: float,
    font: ImageFont.FreeTypeFont,
    fill: Tuple[int, int, int],
    max_w: int = 920,
    align: str = "center",
    line_gap: int = 14,
) -> None:
    lines = _wrap_arabic(text, font, max_w)
    if not lines:
        return
    shaped = [_ar(ln) for ln in lines]
    bbs = [draw.textbbox((0, 0), s, font=font) for s in shaped]
    ws = [b[2] - b[0] for b in bbs]
    hs = [b[3] - b[1] for b in bbs]
    tot_h = sum(hs) + line_gap * (len(lines) - 1)
    y = cy - tot_h * 0.5
    for s, lw, lh, bb in zip(shaped, ws, hs, bbs):
        if align == "right":
            tx = x - lw
        elif align == "left":
            tx = x
        else:
            tx = x - lw * 0.5
        draw.text((tx, y - bb[1]), s, font=font, fill=fill)
        y += lh + line_gap


def _build_ar_subtitles(spoken: str, dur: float, timings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    # Kept for API compatibility with portfolio_studio.py (subtitles disabled on screen per user request)
    return []


# ---------------------------------------------------------------------------
# GEMINI NATIVE SAUDI TTS ENGINE (Batched 1-Call Quota Saver + Smart Key Rotation)
# ---------------------------------------------------------------------------
_LAST_GEMINI_TTS_TS: float = 0.0
_MIN_GEMINI_TTS_GAP_SEC: float = 4.5
_EXHAUSTED_DAILY_KEYS: Dict[str, str] = {}


def _collect_gemini_tts_keys() -> List[str]:
    """Collects dedicated TTS keys first (GEMINI_TTS_API_KEYS), then general Gemini keys."""
    keys: List[str] = []
    for raw_env in ("GEMINI_TTS_API_KEYS", "GEMINI_API_KEYS"):
        raw_multi = os.getenv(raw_env) or ""
        for k in raw_multi.split(","):
            ks = k.strip()
            if ks and ks not in keys:
                keys.append(ks)
    for env_name in (
        "GEMINI_TTS_API_KEY",
        "GEMINI_TTS_API_KEY_2",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GEMINI_API_KEY_2",
        "GEMINI_API_KEY_3",
    ):
        ks = (os.getenv(env_name) or "").strip()
        if ks and ks not in keys:
            keys.append(ks)
    return keys


def _synthesize_gemini_saudi_mp3(text: str, speaker: str, out_mp3: Path, extra_style: str = "") -> bool:
    global _LAST_GEMINI_TTS_TS
    keys = _collect_gemini_tts_keys()
    if not keys:
        return False

    today_key = time.strftime("%Y-%m-%d")
    active_keys = [k for k in keys if _EXHAUSTED_DAILY_KEYS.get(k) != today_key]
    if not active_keys:
        logger.info("%s", "[GeminiSaudiTTS] All configured keys hit today's RPD quota.")
        return False

    voice_name, style_dir = GEMINI_SAUDI_SPEAKERS.get(speaker, GEMINI_SAUDI_SPEAKERS["shorts_studio"])
    full_style = f"{style_dir} {extra_style}".strip()
    payload = {
        "contents": [{"parts": [{"text": f"{full_style}\n{text}"}]}],
        "generationConfig": {
            "responseModalities": ["AUDIO"],
            "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice_name}}
            },
        },
    }
    ffmpeg_bin = find_ffmpeg()

    for gkey in active_keys:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-tts:generateContent?key={gkey}"
        for attempt, wait_sec in enumerate((6.0, 14.0, 26.0)):
            since_last = time.time() - _LAST_GEMINI_TTS_TS
            if _LAST_GEMINI_TTS_TS > 0 and since_last < _MIN_GEMINI_TTS_GAP_SEC:
                time.sleep(_MIN_GEMINI_TTS_GAP_SEC - since_last)
            try:
                _LAST_GEMINI_TTS_TS = time.time()
                r = httpx.post(url, json=payload, timeout=75.0)
                if r.status_code == 200:
                    data = r.json()
                    cands = data.get("candidates") or []
                    parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
                    inline = parts[0].get("inlineData") if parts else None
                    if inline and inline.get("data"):
                        pcm = base64.b64decode(inline["data"])
                        if len(pcm) > 4000:
                            proc = subprocess.run(
                                [
                                    ffmpeg_bin, "-y",
                                    "-f", "s16le", "-ar", "24000", "-ac", "1", "-i", "pipe:0",
                                    "-af", "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.06,loudnorm=I=-16:TP=-1.5:LRA=11",
                                    "-c:a", "libmp3lame", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                                    str(out_mp3),
                                ],
                                input=pcm,
                                capture_output=True,
                            )
                            if proc.returncode == 0 and out_mp3.exists() and out_mp3.stat().st_size > 1500:
                                return True
                elif r.status_code == 429:
                    body_low = (r.text or "").lower()
                    is_daily = ("per day" in body_low) or ("free_tier_requests" in body_low) or ("rpd" in body_low)
                    if is_daily:
                        _EXHAUSTED_DAILY_KEYS[gkey] = today_key
                        logger.info("%s", f'[GeminiSaudiTTS] Key hit daily quota (RPD 429) -> skipping to next key immediately.')
                        break
                    ra_hdr = r.headers.get("Retry-After")
                    try:
                        sleep_s = max(wait_sec, float(ra_hdr) + 1.0) if ra_hdr else wait_sec
                    except Exception:
                        sleep_s = wait_sec
                    logger.info("%s", f'[GeminiSaudiTTS] RPM 429 (attempt {attempt + 1}/3) -> waiting {sleep_s:.0f}s...')
                    time.sleep(sleep_s)
                elif r.status_code in (500, 503):
                    time.sleep(wait_sec)
                else:
                    logger.info("%s", f'[GeminiSaudiTTS] HTTP {r.status_code}: {r.text[:160]}')
                    break
            except Exception as exc:
                logger.info("%s", f'[GeminiSaudiTTS] Attempt {attempt + 1} error: {str(exc)[:120]}')
                time.sleep(min(wait_sec, 10.0))
    return False


async def _tts_edge_fallback(text: str, out_mp3: Path, speaker: str) -> None:
    import edge_tts
    voice, rate, pitch = EDGE_FALLBACK_VOICES.get(speaker, EDGE_FALLBACK_VOICES["shorts_studio"])
    comm = edge_tts.Communicate(text=text, voice=voice, rate=rate, pitch=pitch)
    await comm.save(str(out_mp3))


def _clean_spoken_line(text: str) -> str:
    clean = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "الخاص", str(text or ""))
    clean = re.sub(r"https?://\S+", "", clean)
    return re.sub(r"\s+", " ", clean.replace("*", "").strip()) or "استوديو الشورتس."


def synthesize_shorts_studio_line(
    text: str, speaker: str, out_mp3: Path, allow_edge_fallback: bool = False
) -> Tuple[Path, float, List[Dict[str, Any]]]:
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    clean = _clean_spoken_line(text)

    lock_file = out_mp3.parent / ".tts_engine_lock"
    locked_engine = lock_file.read_text(encoding="utf-8").strip() if lock_file.exists() else ""

    if out_mp3.exists() and out_mp3.stat().st_size > 2000:
        try:
            return out_mp3, measure_media_duration(out_mp3), []
        except Exception:
            pass

    has_gemini_key = bool(_collect_gemini_tts_keys())
    if has_gemini_key and locked_engine != "edge":
        if _synthesize_gemini_saudi_mp3(clean, speaker, out_mp3):
            if not locked_engine:
                lock_file.write_text("gemini", encoding="utf-8")
            return out_mp3, measure_media_duration(out_mp3), []
        if locked_engine == "gemini" or (not allow_edge_fallback and os.getenv("SHORTS_ALLOW_EDGE_FALLBACK", "0") != "1"):
            raise RuntimeError(
                "انتهت الحصة اليومية المجانية لـ Gemini Saudi TTS (10 طلبات/يوم) — تم منع خلط الصوت تلقائياً. "
                "أضف مفتاح مشروع ثانٍ في GEMINI_TTS_API_KEYS أو استخدم زر «🔊 رندر بصوت بديل موحّد»."
            )

    for attempt in range(3):
        try:
            asyncio.run(_tts_edge_fallback(clean, out_mp3, speaker))
            if out_mp3.exists() and out_mp3.stat().st_size > 1000:
                if not locked_engine:
                    lock_file.write_text("edge", encoding="utf-8")
                return out_mp3, measure_media_duration(out_mp3), []
        except Exception:
            time.sleep(1.2 * (attempt + 1))
    raise RuntimeError(f"تعذر توليد الصوت السعودي للسطر: {clean[:60]}")


def _detect_silence_midpoints(media_path: Path, ffmpeg_bin: str) -> List[float]:
    for db, min_d in (("-34dB", "0.35"), ("-30dB", "0.22")):
        res = subprocess.run(
            [ffmpeg_bin, "-i", str(media_path), "-af", f"silencedetect=noise={db}:d={min_d}", "-f", "null", "-"],
            text=True, encoding="utf-8", errors="replace", capture_output=True,
        )
        stderr = res.stderr or ""
        starts = [float(x) for x in re.findall(r"silence_start:\s*([0-9.]+)", stderr)]
        ends = [float(x) for x in re.findall(r"silence_end:\s*([0-9.]+)", stderr)]
        mids = [(st + en) / 2.0 for st, en in zip(starts, ends) if en > st]
        if mids:
            return mids
    return []


def synthesize_batched_beats(
    spoken_lines: List[str],
    speaker: str,
    audio_dir: Path,
    allow_edge_fallback: bool = False,
) -> Tuple[List[Tuple[Path, float, List[Dict[str, Any]]]], str]:
    """Synthesizes ALL beats of a single-speaker Short in ONE Gemini TTS request (saves 80% daily quota)
    and splits cleanly at silence midpoints via FFmpeg. Falls back cleanly to single-engine Edge-TTS if requested.
    """
    audio_dir.mkdir(parents=True, exist_ok=True)
    clean_lines = [_clean_spoken_line(t) for t in spoken_lines]
    n = len(clean_lines)
    if n == 0:
        return [], "none"

    lock_file = audio_dir / ".tts_engine_lock"
    beat_paths = [audio_dir / f"beat_{i:02d}.mp3" for i in range(1, n + 1)]

    # Full cache hit check
    if all(p.exists() and p.stat().st_size > 2000 for p in beat_paths):
        eng = lock_file.read_text(encoding="utf-8").strip() if lock_file.exists() else "cached"
        return [(p, measure_media_duration(p), []) for p in beat_paths], eng

    ffmpeg_bin = find_ffmpeg()
    full_batch_mp3 = audio_dir / "_batched_gemini_full.mp3"

    # Primary: 1 single Gemini Saudi TTS call for the entire Short
    if bool(_collect_gemini_tts_keys()):
        joined = "\n\n...\n\n".join(clean_lines)
        pause_hint = "اترك وقفة صمت واضحة ومريحة لمدة ثانية كاملة بين كل فقرة والفقرة التي تليها، وبنفس النبرة السعودية الواحدة طول المقطع."
        ok = False
        if full_batch_mp3.exists() and full_batch_mp3.stat().st_size > 4000:
            ok = True
        else:
            ok = _synthesize_gemini_saudi_mp3(joined, speaker, full_batch_mp3, extra_style=pause_hint)

        if ok and full_batch_mp3.exists():
            total_dur = measure_media_duration(full_batch_mp3)
            if n == 1:
                full_batch_mp3.replace(beat_paths[0])
                lock_file.write_text("gemini_batched", encoding="utf-8")
                return [(beat_paths[0], measure_media_duration(beat_paths[0]), [])], "gemini_batched"

            mids = _detect_silence_midpoints(full_batch_mp3, ffmpeg_bin)
            weights = [max(10, len(t)) for t in clean_lines]
            tot_w = float(sum(weights)) or 1.0
            cuts: List[float] = []
            prev = 0.0
            cum = 0.0
            for idx_k in range(n - 1):
                cum += weights[idx_k]
                exp_t = total_dur * (cum / tot_w)
                lo = max(prev + 1.4, exp_t - total_dur * 0.16)
                hi = min(total_dur - 1.4 * (n - 1 - idx_k), exp_t + total_dur * 0.16)
                cands = [m for m in mids if lo <= m <= hi]
                cut = min(cands, key=lambda m: abs(m - exp_t)) if cands else max(lo, min(hi, exp_t))
                cuts.append(cut)
                prev = cut

            bounds = [0.0] + cuts + [total_dur]
            results: List[Tuple[Path, float, List[Dict[str, Any]]]] = []
            for idx_b in range(n):
                st_t = bounds[idx_b]
                en_t = bounds[idx_b + 1]
                seg_dur = max(1.0, en_t - st_t)
                out_p = beat_paths[idx_b]
                subprocess.run(
                    [
                        ffmpeg_bin, "-y",
                        "-ss", f"{st_t:.3f}", "-t", f"{seg_dur:.3f}", "-i", str(full_batch_mp3),
                        "-af", "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05",
                        "-c:a", "libmp3lame", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                        str(out_p),
                    ],
                    check=True,
                    capture_output=True,
                )
                results.append((out_p, measure_media_duration(out_p), []))
            lock_file.write_text("gemini_batched", encoding="utf-8")
            return results, "gemini_batched"

    if not allow_edge_fallback and os.getenv("SHORTS_ALLOW_EDGE_FALLBACK", "0") != "1":
        raise RuntimeError(
            "انتهت الحصة اليومية المجانية لـ Gemini Saudi TTS (10 طلبات/يوم) — تم منع خلط الصوت تلقائياً. "
            "أضف مفتاح مشروع منفصل في GEMINI_TTS_API_KEYS أو اضغط زر «🔊 رندر بصوت بديل موحّد»."
        )

    # Consistent single-engine Edge-TTS fallback from Beat #1 to Beat #N (zero mid-video voice switching)
    lock_file.write_text("edge", encoding="utf-8")
    out_list: List[Tuple[Path, float, List[Dict[str, Any]]]] = []
    for p, line in zip(beat_paths, clean_lines):
        p.unlink(missing_ok=True)
        for attempt in range(3):
            try:
                asyncio.run(_tts_edge_fallback(line, p, speaker))
                if p.exists() and p.stat().st_size > 1000:
                    out_list.append((p, measure_media_duration(p), []))
                    break
            except Exception:
                time.sleep(1.2 * (attempt + 1))
        else:
            raise RuntimeError(f"تعذر توليد الصوت البديل للسطر: {line[:60]}")
    return out_list, "edge"


# ---------------------------------------------------------------------------
# CLEAN BRANDED PAPER CANVAS (#F7EDE0 + subtle dot grid + corner framing)
# ---------------------------------------------------------------------------
def _make_shorts_studio_brand_bg(w: int, h: int) -> np.ndarray:
    canvas = np.full((h, w, 3), BG_CREAM, dtype=np.uint8)
    step = max(36, int(round(48 * (w / 1080.0))))
    for y in range(step, h, step):
        for x in range(step, w, step):
            cv2.circle(canvas, (x, y), max(1, int(round(1.6 * (w / 1080.0)))), DOT_GRID, -1, lineType=cv2.LINE_AA)
    return canvas


def _draw_rounded_card(
    canvas: np.ndarray,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    fill_color: Tuple[int, int, int],
    border_color: Tuple[int, int, int],
    border_th: int = 4,
    shadow: bool = True,
) -> None:
    """Draws a crisp modern vector card with optional soft editorial offset shadow."""
    ix0, iy0, ix1, iy1 = int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1))
    r = max(4, min(int(round(radius)), (ix1 - ix0) // 2, (iy1 - iy0) // 2))

    def _rounded_mask(ax0: int, ay0: int, ax1: int, ay1: int, rad: int) -> np.ndarray:
        pts = []
        corners = [
            (ax1 - rad, ay0 + rad, 270, 360),
            (ax1 - rad, ay1 - rad, 0, 90),
            (ax0 + rad, ay1 - rad, 90, 180),
            (ax0 + rad, ay0 + rad, 180, 270),
        ]
        for ccx, ccy, a0, a1 in corners:
            for deg in range(a0, a1 + 1, 15):
                rd = math.radians(deg)
                pts.append([int(round(ccx + rad * math.cos(rd))), int(round(ccy + rad * math.sin(rd)))])
        return np.array(pts, dtype=np.int32)

    if shadow:
        off = max(6, int(round(border_th * 2.2)))
        sh_pts = _rounded_mask(ix0 + off, iy0 + off, ix1 + off, iy1 + off, r)
        ov = canvas.copy()
        cv2.fillPoly(ov, [sh_pts], (218, 204, 188), lineType=cv2.LINE_AA)
        cv2.addWeighted(ov, 0.55, canvas, 0.45, 0, canvas)

    poly = _rounded_mask(ix0, iy0, ix1, iy1, r)
    cv2.fillPoly(canvas, [poly], fill_color, lineType=cv2.LINE_AA)
    if border_th > 0:
        cv2.polylines(canvas, [poly], True, border_color, border_th, lineType=cv2.LINE_AA)


# ---------------------------------------------------------------------------
# UNIFIED MINIMALIST CHARACTER CAST (100% Matching Official Shorts Studio Avatar)
# ---------------------------------------------------------------------------
def _draw_shorts_studio_hero(
    canvas: np.ndarray,
    cx: float,
    cy: float,
    scale: float,
    expression: str,
    t_sec: float,
    boil: int,
    talking: bool = True,
) -> None:
    bob = math.sin(t_sec * 2.8) * (4.5 * scale)
    cy = cy + bob
    r = 86.0 * scale
    th = max(3, int(round(5.4 * scale)))

    # Signature burnt-orange circle backdrop
    cv2.circle(canvas, (int(cx), int(cy + r * 0.12)), int(r * 1.48), BRAND_ORANGE, -1, lineType=cv2.LINE_AA)

    # Neck
    nw = int(round(r * 0.21))
    ny0 = int(round(cy + r * 0.86))
    ny1 = int(round(cy + r * 1.38))
    cv2.rectangle(canvas, (int(cx) - nw, ny0), (int(cx) + nw, ny1), CARD_WHITE, -1)
    cv2.line(canvas, (int(cx) - nw, ny0), (int(cx) - nw, ny1), PETROL_DARK, max(2, th - 1), lineType=cv2.LINE_AA)
    cv2.line(canvas, (int(cx) + nw, ny0), (int(cx) + nw, ny1), PETROL_DARK, max(2, th - 1), lineType=cv2.LINE_AA)

    # Smooth dome shoulders (#0E3A40)
    sh_y = int(round(cy + r * 2.15))
    cv2.ellipse(canvas, (int(cx), sh_y), (int(r * 1.56), int(r * 0.96)), 0, 180, 360, PETROL_DARK, -1, lineType=cv2.LINE_AA)

    # Oval head (#FDF7EE)
    rx, ry = r * 0.88, r * 1.02
    cv2.ellipse(canvas, (int(cx), int(cy)), (int(rx), int(ry)), 0, 0, 360, CARD_WHITE, -1, lineType=cv2.LINE_AA)

    # Smooth hair cap
    hair_pts = []
    for deg in range(198, 343, 6):
        rad = math.radians(deg)
        hair_pts.append((int(round(cx + rx * math.cos(rad))), int(round(cy + ry * math.sin(rad)))))
    for k in range(11):
        u = k / 10.0
        hx = (cx + rx * math.cos(math.radians(342))) * (1.0 - u) + (cx + rx * math.cos(math.radians(198))) * u
        hy = cy - ry * 0.34 - math.sin(math.pi * u) * (ry * 0.24)
        hair_pts.append((int(round(hx)), int(round(hy))))
    cv2.fillPoly(canvas, [np.array(hair_pts, dtype=np.int32)], PETROL_DARK, lineType=cv2.LINE_AA)
    cv2.ellipse(canvas, (int(cx), int(cy)), (int(rx), int(ry)), 0, 0, 360, PETROL_DARK, th, lineType=cv2.LINE_AA)

    # Emerald green eyes (#1F8A5B)
    expr = (expression or "thinking").lower()
    ex_off = r * 0.34
    ey = cy - r * 0.04
    eye_r = int(round((19.0 if "shock" in expr else 17.5) * scale))
    pupil_r = max(4, int(round(8.2 * scale)))
    catch_r = max(2, int(round(4.4 * scale)))
    gaze_x = int(3 * scale) if "think" in expr else 0
    gaze_y = -int(2 * scale) if "think" in expr else 0

    for side in (-1, 1):
        ex = int(round(cx + side * ex_off))
        ey_i = int(round(ey))
        cv2.circle(canvas, (ex, ey_i), eye_r, EYE_GREEN, -1, lineType=cv2.LINE_AA)
        cv2.circle(canvas, (ex, ey_i), eye_r, PETROL_DARK, max(2, int(round(3.8 * scale))), lineType=cv2.LINE_AA)
        cv2.circle(canvas, (ex + gaze_x, ey_i + gaze_y), pupil_r, PETROL_DARK, -1, lineType=cv2.LINE_AA)
        cv2.circle(canvas, (ex + gaze_x + int(4.5 * scale), ey_i + gaze_y - int(4.5 * scale)), catch_r, (255, 255, 255), -1, lineType=cv2.LINE_AA)

    # Crisp eyebrows
    by = ey - eye_r - 16 * scale
    bw = 21 * scale
    bth = max(4, int(round(6.6 * scale)))
    if "skeptic" in expr:
        cv2.line(canvas, (int(cx - ex_off - bw), int(by - 2 * scale)), (int(cx - ex_off + bw), int(by - 10 * scale)), PETROL_DARK, bth, lineType=cv2.LINE_AA)
        cv2.line(canvas, (int(cx + ex_off - bw), int(by + 3 * scale)), (int(cx + ex_off + bw), int(by + 1 * scale)), PETROL_DARK, bth, lineType=cv2.LINE_AA)
    elif "shock" in expr:
        cv2.line(canvas, (int(cx - ex_off - bw), int(by - 8 * scale)), (int(cx - ex_off + bw), int(by - 13 * scale)), PETROL_DARK, bth, lineType=cv2.LINE_AA)
        cv2.line(canvas, (int(cx + ex_off - bw), int(by - 13 * scale)), (int(cx + ex_off + bw), int(by - 8 * scale)), PETROL_DARK, bth, lineType=cv2.LINE_AA)
    else:
        cv2.line(canvas, (int(cx - ex_off - bw), int(by)), (int(cx - ex_off + bw), int(by - 4 * scale)), PETROL_DARK, bth, lineType=cv2.LINE_AA)
        cv2.line(canvas, (int(cx + ex_off - bw), int(by - 4 * scale)), (int(cx + ex_off + bw), int(by)), PETROL_DARK, bth, lineType=cv2.LINE_AA)

    # Signature L-nose
    nose_pts = np.array([
        [int(cx - r * 0.03), int(cy + r * 0.14)],
        [int(cx + r * 0.04), int(cy + r * 0.34)],
        [int(cx + r * 0.15), int(cy + r * 0.31)],
    ], dtype=np.int32)
    cv2.polylines(canvas, [nose_pts], False, PETROL_DARK, max(3, int(round(4.6 * scale))), lineType=cv2.LINE_AA)

    # Charming expressive mouth (never awkward!)
    my = cy + r * 0.56
    talk_open = abs(math.sin(t_sec * 10.5)) * 6.5 * scale if talking else 0.0
    mth = max(3, int(round(5.2 * scale)))
    if "shock" in expr:
        cv2.ellipse(canvas, (int(cx), int(my + 2 * scale)), (int(11 * scale), int(13 * scale + talk_open * 0.3)), 0, 0, 360, PETROL_DARK, mth, lineType=cv2.LINE_AA)
    elif "skeptic" in expr:
        cv2.ellipse(canvas, (int(cx + 8 * scale), int(my - 4 * scale)), (int(22 * scale), int(12 * scale)), 0, 15, 130, PETROL_DARK, mth, lineType=cv2.LINE_AA)
    else:
        cv2.ellipse(canvas, (int(cx), int(my - 6 * scale)), (int(26 * scale), int(14 * scale + talk_open * 0.5)), 0, 15, 165, PETROL_DARK, mth, lineType=cv2.LINE_AA)


def _draw_abualfikra(canvas: np.ndarray, cx: float, cy: float, scale: float, expression: str, t_sec: float, boil: int) -> None:
    """Sleek minimalist Abu Al-Fikra matching Shorts Studio's exact vector art language (Petrol halo, Orange shirt, playful wave hair)."""
    bob = math.sin(t_sec * 3.6 + 1.0) * (5.5 * scale)
    cy = cy + bob
    r = 82.0 * scale
    th = max(3, int(round(5.0 * scale)))

    # Soft petrol-tint backdrop circle (contrasts cleanly with ShortsStudio's orange halo)
    cv2.circle(canvas, (int(cx), int(cy + r * 0.12)), int(r * 1.44), (210, 226, 228), -1, lineType=cv2.LINE_AA)
    cv2.circle(canvas, (int(cx), int(cy + r * 0.12)), int(r * 1.44), PETROL_SOFT, max(2, int(3 * scale)), lineType=cv2.LINE_AA)

    # Neck + Orange dome shoulders
    nw = int(round(r * 0.20))
    cv2.rectangle(canvas, (int(cx) - nw, int(cy + r * 0.85)), (int(cx) + nw, int(cy + r * 1.36)), CARD_WHITE, -1)
    sh_y = int(round(cy + r * 2.12))
    cv2.ellipse(canvas, (int(cx), sh_y), (int(r * 1.50), int(r * 0.92)), 0, 180, 360, BRAND_ORANGE, -1, lineType=cv2.LINE_AA)
    cv2.ellipse(canvas, (int(cx), sh_y), (int(r * 1.50), int(r * 0.92)), 0, 180, 360, PETROL_DARK, max(2, th - 1), lineType=cv2.LINE_AA)

    # Smooth oval head
    rx, ry = r * 0.86, r * 0.98
    cv2.ellipse(canvas, (int(cx), int(cy)), (int(rx), int(ry)), 0, 0, 360, CARD_WHITE, -1, lineType=cv2.LINE_AA)
    # Friendly rounded hair wave
    cv2.ellipse(canvas, (int(cx), int(cy - ry * 0.45)), (int(rx * 0.95), int(ry * 0.62)), 0, 185, 355, PETROL_SOFT, -1, lineType=cv2.LINE_AA)
    cv2.ellipse(canvas, (int(cx), int(cy)), (int(rx), int(ry)), 0, 0, 360, PETROL_DARK, th, lineType=cv2.LINE_AA)

    # Enthusiastic dark eyes
    ex_off = r * 0.33
    ey = cy - r * 0.04
    for side in (-1, 1):
        ex, ey_i = int(cx + side * ex_off), int(ey)
        cv2.circle(canvas, (ex, ey_i), int(14 * scale), PETROL_DARK, -1, lineType=cv2.LINE_AA)
        cv2.circle(canvas, (ex + int(4 * scale), ey_i - int(4 * scale)), max(2, int(4 * scale)), (255, 255, 255), -1, lineType=cv2.LINE_AA)

    # Excited brows + big smile
    by = ey - 28 * scale
    bth = max(3, int(round(5.5 * scale)))
    cv2.line(canvas, (int(cx - ex_off - 16 * scale), int(by - 4 * scale)), (int(cx - ex_off + 16 * scale), int(by - 8 * scale)), PETROL_DARK, bth, lineType=cv2.LINE_AA)
    cv2.line(canvas, (int(cx + ex_off - 16 * scale), int(by - 8 * scale)), (int(cx + ex_off + 16 * scale), int(by - 4 * scale)), PETROL_DARK, bth, lineType=cv2.LINE_AA)
    cv2.ellipse(canvas, (int(cx), int(cy + r * 0.44)), (int(24 * scale), int(15 * scale)), 0, 10, 170, PETROL_DARK, max(3, int(5 * scale)), lineType=cv2.LINE_AA)


def _draw_bot_character(canvas: np.ndarray, cx: float, cy: float, scale: float, expression: str, t_sec: float, boil: int) -> None:
    """Clean minimalist vector AI Bot matching the Shorts Studio visual system."""
    bob = math.sin(t_sec * 3.4 + 0.5) * (6.0 * scale)
    cy = cy + bob
    r = 80.0 * scale
    th = max(3, int(round(4.8 * scale)))

    # Soft blue halo
    cv2.circle(canvas, (int(cx), int(cy + r * 0.10)), int(r * 1.44), (218, 236, 250), -1, lineType=cv2.LINE_AA)
    cv2.circle(canvas, (int(cx), int(cy + r * 0.10)), int(r * 1.44), BOT_BLUE, max(2, int(3 * scale)), lineType=cv2.LINE_AA)

    # Antenna
    cv2.line(canvas, (int(cx), int(cy - r * 0.85)), (int(cx), int(cy - r * 1.32)), PETROL_DARK, th, lineType=cv2.LINE_AA)
    cv2.circle(canvas, (int(cx), int(cy - r * 1.38)), max(7, int(12 * scale)), BOT_CYAN, -1, lineType=cv2.LINE_AA)
    cv2.circle(canvas, (int(cx), int(cy - r * 1.38)), max(7, int(12 * scale)), PETROL_DARK, max(2, th - 1), lineType=cv2.LINE_AA)

    # Shoulders + Rounded Screen Head
    sh_y = int(round(cy + r * 2.10))
    cv2.ellipse(canvas, (int(cx), sh_y), (int(r * 1.42), int(r * 0.88)), 0, 180, 360, BOT_BLUE, -1, lineType=cv2.LINE_AA)
    _draw_rounded_card(canvas, cx - r * 0.92, cy - r * 0.85, cx + r * 0.92, cy + r * 0.82, 34 * scale, CARD_WHITE, PETROL_DARK, th, shadow=False)
    _draw_rounded_card(canvas, cx - r * 0.72, cy - r * 0.56, cx + r * 0.72, cy + r * 0.25, 18 * scale, PETROL_DARK, PETROL_DARK, 0, shadow=False)

    for side in (-1, 1):
        ex, ey = int(cx + side * r * 0.30), int(cy - r * 0.16)
        if "shock" in (expression or "").lower():
            d = int(12 * scale)
            cv2.line(canvas, (ex - d, ey - d), (ex + d, ey + d), BRAND_ORANGE, th, lineType=cv2.LINE_AA)
            cv2.line(canvas, (ex + d, ey - d), (ex - d, ey + d), BRAND_ORANGE, th, lineType=cv2.LINE_AA)
        else:
            cv2.circle(canvas, (ex, ey), int(13 * scale), BOT_CYAN, -1, lineType=cv2.LINE_AA)
    cv2.ellipse(canvas, (int(cx), int(cy + r * 0.45)), (int(22 * scale), int(10 * scale)), 0, 15, 165, BOT_BLUE, max(3, int(4.5 * scale)), lineType=cv2.LINE_AA)


# ---------------------------------------------------------------------------
# HIGH-CRAFT VERTICAL 9:16 BEAT RENDERER (NO SUBTITLES — RICH VISUALS!)
# ---------------------------------------------------------------------------
def _render_vertical_beat_frame(
    canvas: np.ndarray,
    beat: Dict[str, Any],
    p: float,
    t_local: float,
    t_global: float,
    total_dur: float,
    boil: int,
    w: int,
    h: int,
    is_experimental: bool,
    example_badge: str,
    sub_txt: str = "",
) -> Image.Image:
    sc = w / 1080.0
    th = max(3, int(round(4.5 * sc)))
    btype = str(beat.get("type") or "dialogue").lower()
    speaker = str(beat.get("speaker") or "shorts_studio").lower()
    expr = str(beat.get("expression") or "thinking").lower()

    f_brand = _load_ar_font(int(34 * sc), bold=True)
    f_tag = _load_ar_font(int(26 * sc), bold=True)
    f_hook = _load_ar_font(int(68 * sc), bold=True)
    f_title = _load_ar_font(int(50 * sc), bold=True)
    f_step = _load_ar_font(int(40 * sc), bold=True)
    f_body = _load_ar_font(int(36 * sc), bold=False)

    # Top sleek progress bar + brand header pill
    prog_w = int(w * min(1.0, t_global / max(0.1, total_dur)))
    cv2.rectangle(canvas, (0, 0), (w, max(8, int(12 * sc))), DOT_GRID, -1)
    cv2.rectangle(canvas, (0, 0), (prog_w, max(8, int(12 * sc))), BRAND_ORANGE, -1)

    _draw_rounded_card(canvas, w * 0.5 - 245 * sc, 46 * sc, w * 0.5 + 245 * sc, 118 * sc, 36 * sc, CARD_WHITE, PETROL_DARK, max(2, int(3.5 * sc)), shadow=False)

    text_ops: List[Tuple[str, float, float, Any, Tuple[int, int, int], int, str]] = [
        ("فتحي تك  |  استوديو الشورتس", w * 0.5, 82 * sc, f_brand, PETROL_DARK, int(460 * sc), "center")
    ]

    # Clean experimental pill when needed
    if is_experimental or (btype == "example" and example_badge):
        bdg = example_badge or "نسخة تجريبية"
        bw, bh, _ = _measure_ar_block(bdg, f_tag, int(560 * sc))
        bx0, by0 = w * 0.5 - bw * 0.5 - 28 * sc, 140 * sc
        bx1, by1 = w * 0.5 + bw * 0.5 + 28 * sc, 140 * sc + bh + 22 * sc
        _draw_rounded_card(canvas, bx0, by0, bx1, by1, 22 * sc, (255, 236, 234), ACCENT_RED, max(2, int(3 * sc)), shadow=False)
        text_ops.append((bdg, w * 0.5, (by0 + by1) * 0.5, f_tag, ACCENT_RED, int(540 * sc), "center"))

    on_screen = str(beat.get("on_screen") or beat.get("title") or "").strip()

    if btype == "hook":
        hp = _ease_out(min(1.0, p / 0.42))
        slide_y = (1.0 - hp) * (60 * sc)
        # Editorial Hook Card with burnt-orange accent strip
        cy_card = 485 * sc + slide_y
        _draw_rounded_card(canvas, 68 * sc, cy_card - 220 * sc, w - 68 * sc, cy_card + 210 * sc, 36 * sc, CARD_WHITE, PETROL_DARK, th + 1, shadow=True)
        # Top orange pill inside card
        _draw_rounded_card(canvas, w * 0.5 - 160 * sc, cy_card - 252 * sc, w * 0.5 + 160 * sc, cy_card - 188 * sc, 28 * sc, BRAND_ORANGE, PETROL_DARK, max(2, int(3 * sc)), shadow=False)
        text_ops.append(("قبل ما تصرف ريال!", w * 0.5, cy_card - 220 * sc, f_tag, (255, 255, 255), int(300 * sc), "center"))
        if on_screen:
            hw, hh, _ = _measure_ar_block(on_screen, f_hook, int(w - 190 * sc))
            _draw_highlighter(canvas, w * 0.5 - hw * 0.48, cy_card + hh * 0.10, w * 0.5 + hw * 0.48, cy_card + hh * 0.48, hp, BRAND_ORANGE, 0.22)
            text_ops.append((on_screen, w * 0.5, cy_card + 10 * sc, f_hook, PETROL_DARK, int(w - 190 * sc), "center"))

        # Big crisp ShortsStudio Hero below (plenty of room without subtitles!)
        _draw_shorts_studio_hero(canvas, w * 0.5, 1215 * sc, 2.25 * sc, expr, t_global, boil, talking=True)

    elif btype == "dialogue":
        sp_p = _ease_out(min(1.0, p / 0.35))
        slide_y = (1.0 - sp_p) * (40 * sc)
        col_b = BOT_BLUE if speaker == "bot" else (BRAND_ORANGE if speaker == "abualfikra" else PETROL_DARK)
        spk_lbl = "فتحي تك" if speaker == "shorts_studio" else ("البوت الذكي" if speaker == "bot" else "المُحاوِر")

        # Clean comic speech card
        by0, by1 = 270 * sc + slide_y, 700 * sc + slide_y
        _draw_rounded_card(canvas, 68 * sc, by0, w - 68 * sc, by1, 36 * sc, CARD_WHITE, col_b, th + 1, shadow=True)
        # Speaker pill badge on top right
        _draw_rounded_card(canvas, w - 340 * sc, by0 - 30 * sc, w - 108 * sc, by0 + 30 * sc, 24 * sc, col_b, PETROL_DARK, max(2, int(3 * sc)), shadow=False)
        text_ops.append((spk_lbl, w - 224 * sc, by0, f_tag, (255, 255, 255), int(210 * sc), "center"))

        # Speech pointer triangle down toward active speaker
        tip_x = int(w * 0.72) if speaker == "shorts_studio" else int(w * 0.28)
        tri = np.array([[tip_x - int(28 * sc), int(by1)], [tip_x + int(28 * sc), int(by1)], [tip_x, int(by1 + 65 * sc)]], dtype=np.int32)
        cv2.fillPoly(canvas, [tri], CARD_WHITE, lineType=cv2.LINE_AA)
        cv2.line(canvas, tuple(tri[0]), tuple(tri[2]), col_b, th + 1, lineType=cv2.LINE_AA)
        cv2.line(canvas, tuple(tri[1]), tuple(tri[2]), col_b, th + 1, lineType=cv2.LINE_AA)

        if on_screen:
            text_ops.append((on_screen, w * 0.5, (by0 + by1) * 0.5 + 16 * sc, f_title, PETROL_DARK, int(w - 200 * sc), "center"))

        # Two-character stage with spacious framing
        f_scale = (1.82 if speaker == "shorts_studio" else 1.48) * sc
        o_scale = (1.76 if speaker != "shorts_studio" else 1.42) * sc
        _draw_shorts_studio_hero(canvas, w * 0.72, 1210 * sc, f_scale, expr if speaker == "shorts_studio" else "skeptical", t_global, boil, talking=(speaker == "shorts_studio"))
        if speaker == "bot" or "بوت" in (on_screen + str(beat.get("spoken", ""))):
            _draw_bot_character(canvas, w * 0.28, 1225 * sc, o_scale, expr if speaker == "bot" else "excited", t_global, boil)
        else:
            _draw_abualfikra(canvas, w * 0.28, 1225 * sc, o_scale, expr if speaker == "abualfikra" else "excited", t_global, boil)

    elif btype == "steps":
        title_s = str(beat.get("title") or on_screen or "3 خطوات استوديو الشورتس:").strip()
        items = list(beat.get("steps") or beat.get("points") or [])[:3]
        if not items and on_screen:
            items = [on_screen]

        tp = _ease_out(min(1.0, p / 0.25))
        tw_m, th_m, _ = _measure_ar_block(title_s, f_title, int(w - 140 * sc))
        _draw_highlighter(canvas, w * 0.5 - tw_m * 0.5 - 22 * sc, 255 * sc + th_m * 0.05, w * 0.5 + tw_m * 0.5 + 22 * sc, 255 * sc + th_m * 0.55, tp, BRAND_ORANGE, 0.26)
        text_ops.append((title_s, w * 0.5, 255 * sc, f_title, PETROL_DARK, int(w - 140 * sc), "center"))

        # Connecting vertical timeline line on the right (RTL!)
        line_x = int(w - 142 * sc)
        if len(items) > 1:
            cv2.line(canvas, (line_x, int(455 * sc)), (line_x, int((455 + (len(items) - 1) * 215) * sc)), BRAND_ORANGE, max(4, int(6 * sc)), lineType=cv2.LINE_AA)

        for idx_i, item_txt in enumerate(items):
            ip = _ease_out(max(0.0, min(1.0, (p - (0.10 + idx_i * 0.22)) / 0.26)))
            if ip <= 0.02:
                continue
            slide_x = (1.0 - ip) * (65 * sc)
            y0 = (375 + idx_i * 215) * sc
            y1 = y0 + 168 * sc
            b_col = BRAND_ORANGE if idx_i == len(items) - 1 else PETROL_DARK
            _draw_rounded_card(canvas, 72 * sc + slide_x, y0, w - 72 * sc + slide_x, y1, 28 * sc, CARD_WHITE, b_col, th, shadow=True)
            # Solid numbered circle badge on the right
            cv2.circle(canvas, (int(line_x + slide_x), int((y0 + y1) * 0.5)), int(40 * sc), b_col, -1, lineType=cv2.LINE_AA)
            text_ops.append((str(idx_i + 1), line_x + slide_x, (y0 + y1) * 0.5, f_title, (255, 255, 255), 80, "center"))
            text_ops.append((str(item_txt), w - 212 * sc + slide_x, (y0 + y1) * 0.5, f_step, PETROL_DARK, int(w - 315 * sc), "right"))

        _draw_shorts_studio_hero(canvas, w * 0.5, 1365 * sc, 1.55 * sc, expr, t_global, boil, talking=True)

    elif btype == "example":
        # Dashboard / Proof Mockup Card UI (looks like a real software/agent proof card!)
        title_s = str(beat.get("title") or on_screen or "مثال عملي").strip()
        items = list(beat.get("points") or beat.get("steps") or [])[:3]
        if not items and on_screen:
            items = [on_screen]

        ep = _ease_out(min(1.0, p / 0.32))
        mx0, my0, mx1, my1 = 68 * sc, 245 * sc, w - 68 * sc, 1020 * sc
        _draw_rounded_card(canvas, mx0, my0, mx1, my1, 34 * sc, CARD_WHITE, PETROL_DARK, th + 1, shadow=True)
        # Mockup window header bar in deep petrol
        _draw_rounded_card(canvas, mx0, my0, mx1, my0 + 115 * sc, 30 * sc, PETROL_DARK, PETROL_DARK, 0, shadow=False)
        # 3 macOS-style window dots on the left
        for di, dcol in enumerate((BRAND_ORANGE, (244, 185, 66), EYE_GREEN)):
            cv2.circle(canvas, (int(mx0 + (46 + di * 36) * sc), int(my0 + 58 * sc)), int(11 * sc), dcol, -1, lineType=cv2.LINE_AA)
        text_ops.append((title_s, mx1 - 45 * sc, my0 + 58 * sc, f_step, (255, 255, 255), int(w - 320 * sc), "right"))

        # Checkmark proof rows inside the dashboard window
        for idx_i, pt in enumerate(items):
            ip = _ease_out(max(0.0, min(1.0, (p - (0.14 + idx_i * 0.22)) / 0.25)))
            if ip <= 0.02:
                continue
            ry0 = my0 + (160 + idx_i * 195) * sc
            ry1 = ry0 + 152 * sc
            _draw_rounded_card(canvas, mx0 + 36 * sc, ry0, mx1 - 36 * sc, ry1, 22 * sc, GREEN_SOFT if idx_i == len(items) - 1 else BG_CREAM, EYE_GREEN if idx_i == len(items) - 1 else PETROL_SOFT, max(2, int(3 * sc)), shadow=False)
            # Green check badge on the right
            cx_chk, cy_chk = int(mx1 - 92 * sc), int((ry0 + ry1) * 0.5)
            cv2.circle(canvas, (cx_chk, cy_chk), int(28 * sc), EYE_GREEN, -1, lineType=cv2.LINE_AA)
            chk_pts = np.array([[cx_chk - int(11 * sc), cy_chk], [cx_chk - int(2 * sc), cy_chk + int(10 * sc)], [cx_chk + int(13 * sc), cy_chk - int(9 * sc)]], dtype=np.int32)
            cv2.polylines(canvas, [chk_pts], False, (255, 255, 255), max(3, int(5 * sc)), lineType=cv2.LINE_AA)
            text_ops.append((str(pt), mx1 - 145 * sc, (ry0 + ry1) * 0.5, f_step, PETROL_DARK, int(w - 330 * sc), "right"))

        _draw_shorts_studio_hero(canvas, w * 0.5, 1375 * sc, 1.55 * sc, expr, t_global, boil, talking=True)

    elif btype == "cta":
        cp = _ease_out(min(1.0, p / 0.42))
        _draw_shorts_studio_hero(canvas, w * 0.5, 590 * sc, 2.05 * sc, "happy", t_global, boil, talking=True)

        # Clean Branded Outro Card (Follow + Soft "تواصل معنا" — NO email clutter)
        _draw_rounded_card(canvas, 68 * sc, 1030 * sc, w - 68 * sc, 1540 * sc, 38 * sc, CARD_WHITE, PETROL_DARK, th + 1, shadow=True)
        cta_txt = on_screen or "قبل ما تصرف ريال… قرّر صح!"
        # Strip any email accidentally placed in on_screen
        cta_txt = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "", cta_txt).strip(" :|-") or "قبل ما تصرف ريال… قرّر صح!"
        text_ops.append((cta_txt, w * 0.5, 1145 * sc, f_title, PETROL_DARK, int(w - 190 * sc), "center"))

        # Burnt orange button pill
        _draw_rounded_card(canvas, 130 * sc, 1255 * sc, w - 130 * sc, 1365 * sc, 34 * sc, BRAND_ORANGE, PETROL_DARK, max(2, int(3.5 * sc)), shadow=False)
        text_ops.append(("تابع «فتحي تك | استوديو الشورتس»", w * 0.5, 1310 * sc, f_step, (255, 255, 255), int(w - 300 * sc), "center"))

        text_ops.append(("عندك فكرة أو مشروع تبي نبنيه صح؟ تواصل معنا", w * 0.5, 1455 * sc, f_body, PETROL_SOFT, int(w - 200 * sc), "center"))

    else:
        # Takeaway / Punchline Quote Card
        tp = _ease_out(min(1.0, p / 0.40))
        _draw_rounded_card(canvas, 68 * sc, 285 * sc, w - 68 * sc, 760 * sc, 38 * sc, CARD_WHITE, BRAND_ORANGE, th + 1, shadow=True)
        # Orange accent bar on right side of quote card
        cv2.rectangle(canvas, (int(w - 92 * sc), int(350 * sc)), (int(w - 76 * sc), int(695 * sc)), BRAND_ORANGE, -1)
        text_ops.append(("الخلاصة:", w - 125 * sc, 355 * sc, f_tag, BRAND_ORANGE, int(240 * sc), "right"))
        if on_screen:
            text_ops.append((on_screen, w * 0.5, 545 * sc, f_hook, PETROL_DARK, int(w - 210 * sc), "center"))
        _draw_shorts_studio_hero(canvas, w * 0.5, 1225 * sc, 2.15 * sc, expr, t_global, boil, talking=True)

    pil = Image.fromarray(canvas, mode="RGB")
    draw = ImageDraw.Draw(pil)
    for txt, x, cy, fnt, fill, mw, al in text_ops:
        _draw_ar_block(draw, txt, x, cy, fnt, fill, max_w=mw, align=al)

    return pil


def render_shorts_studio_day_video(
    day_num: int,
    resolution: str = "1080p",
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        logger.info("%s", f'[ShortsStudioEngineV2:Day{day_num:02d}] {msg}')

    day = get_shorts_studio_day(day_num)
    if not day:
        raise ValueError(f"اليوم {day_num} غير موجود.")
    script = day.get("script_json") if isinstance(day.get("script_json"), dict) else {}
    beats = script.get("beats") or []
    if not beats:
        raise ValueError(f"لا يوجد سكريبت لليوم {day_num} بعد.")

    w, h = (1080, 1920) if resolution == "1080p" else (720, 1280)
    day_dir = SHORTS_STUDIO_OUT_DIR / f"day_{day_num:02d}"
    work_dir = day_dir / f"work_v2_{resolution}"
    work_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = find_ffmpeg()

    update_shorts_studio_day(day_num, status="rendering")
    _log(f"🎙️ توليد الصوت السعودي الطبيعي (Gemini Saudi TTS) لـ {len(beats)} لقطات...")

    beat_audios: List[Path] = []
    beat_timings: List[Dict[str, Any]] = []
    cursor = 0.0
    for idx, b in enumerate(beats, 1):
        spk = str(b.get("speaker") or "shorts_studio").lower()
        mp3_p = work_dir / f"gbeat_{idx:02d}_{spk}.mp3"
        _, dur, _ = synthesize_shorts_studio_line(str(b.get("spoken") or b.get("on_screen") or ""), spk, mp3_p)
        beat_audios.append(mp3_p)
        beat_timings.append({"idx": idx, "beat": b, "start": cursor, "end": cursor + dur, "dur": dur})
        cursor += dur

    total_dur = max(3.0, cursor)

    aud_list = work_dir / "audio_concat.txt"
    aud_list.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in beat_audios) + "\n", encoding="utf-8")
    voice_m4a = work_dir / "voice_full.m4a"
    r_va = subprocess.run(
        [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(aud_list), "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", str(voice_m4a)],
        text=True, encoding="utf-8", errors="replace", capture_output=True,
    )
    if r_va.returncode != 0 or not voice_m4a.exists():
        raise RuntimeError(f"Voice concat failed: {(r_va.stderr or '')[-220:]}")

    sfx_wav = work_dir / "pencil_sfx.wav"
    _synthesize_pencil_sfx_track(total_dur, [bt["start"] for bt in beat_timings], sfx_wav)
    bgm_m4a = work_dir / "bgm.m4a"
    generate_playlist_bgm(total_dur, "drawn_simply", bgm_m4a)

    _log(f"🎨 رندر التصميم البصري الجديد (فتحي تك V2 • {w}x{h} • {total_dur:.1f}ث • بدون ترجمة)...")
    tmp_vid = work_dir / "silent.mp4"
    cmd_pipe = [
        ffmpeg_bin, "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS),
        "-i", "pipe:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(tmp_vid),
    ]
    proc = subprocess.Popen(cmd_pipe, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    paper_base = _make_shorts_studio_brand_bg(w, h)
    total_frames = max(FPS, int(math.ceil(total_dur * FPS)))
    is_exp = bool(day.get("is_experimental") or script.get("is_experimental"))
    exp_badge = str(script.get("example_badge") or ("نسخة تجريبية" if is_exp else ""))

    last_bi = -1
    prev_stage: Optional[np.ndarray] = None
    last_stage: Optional[np.ndarray] = None

    assert proc.stdin is not None
    try:
        for f_idx in range(total_frames):
            t_g = f_idx / float(FPS)
            boil = f_idx // 5

            active_i = len(beat_timings) - 1
            for i_b, bt in enumerate(beat_timings):
                if bt["start"] <= t_g <= bt["end"] + 0.05:
                    active_i = i_b
                    break
            bt = beat_timings[active_i]
            if active_i != last_bi:
                if last_stage is not None:
                    prev_stage = last_stage.copy()
                last_bi = active_i

            t_loc = max(0.0, t_g - bt["start"])
            draw_p = max(0.0, min(1.0, t_loc / max(0.7, bt["dur"] * 0.72)))

            pil_f = _render_vertical_beat_frame(
                canvas=paper_base.copy(),
                beat=bt["beat"],
                p=draw_p,
                t_local=t_loc,
                t_global=t_g,
                total_dur=total_dur,
                boil=boil,
                w=w,
                h=h,
                is_experimental=is_exp,
                example_badge=exp_badge,
            )
            cur_np = np.array(pil_f, dtype=np.uint8)
            last_stage = cur_np

            if prev_stage is not None and t_loc < 0.18:
                a = _ease_in_out(t_loc / 0.18)
                out_np = cv2.addWeighted(cur_np, a, prev_stage, 1.0 - a, 0)
            else:
                out_np = cur_np
            proc.stdin.write(out_np.tobytes())
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        err_s = (proc.stderr.read() if proc.stderr else b"").decode("utf-8", errors="replace")
        if proc.wait() != 0 or not tmp_vid.exists():
            update_shorts_studio_day(day_num, status="failed")
            raise RuntimeError(f"FFmpeg video pipe failed: {err_s[-240:]}")

    out_mp4 = day_dir / f"shorts_studio_day_{day_num:02d}_9x16_{resolution}.mp4"
    cmd_mux = [
        ffmpeg_bin, "-y",
        "-i", str(tmp_vid),
        "-i", str(voice_m4a),
        "-i", str(sfx_wav),
        "-i", str(bgm_m4a),
        "-filter_complex", "[1:a]volume=1.08[v];[2:a]volume=0.65[s];[3:a]volume=0.09[b];[v][s][b]amix=inputs=3:duration=first:dropout_transition=1[aout]",
        "-map", "0:v:0", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart",
        str(out_mp4),
    ]
    rm = subprocess.run(cmd_mux, text=True, encoding="utf-8", errors="replace", capture_output=True)
    if rm.returncode != 0 or not out_mp4.exists():
        update_shorts_studio_day(day_num, status="failed")
        raise RuntimeError(f"Mux failed: {(rm.stderr or '')[-240:]}")
    try:
        tmp_vid.unlink(missing_ok=True)
    except Exception:
        pass

    rel_path = str(out_mp4.relative_to(ROOT))
    dur_fin = round(measure_media_duration(out_mp4), 1)
    size_mb = round(out_mp4.stat().st_size / (1024 * 1024), 2)
    update_shorts_studio_day(day_num, status="ready", video_path=rel_path)
    _log(f"🎉 اكتمل فيديو فتحي تك V2 اليوم #{day_num} ({dur_fin}ث • {size_mb} MB)")
    return {"ok": True, "day_num": day_num, "video_path": rel_path, "duration_sec": dur_fin, "size_mb": size_mb}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--day", type=int, default=1)
    ap.add_argument("--res", type=str, default="1080p", choices=["720p", "1080p"])
    args = ap.parse_args()
    logger.info("%s", json.dumps(render_shorts_studio_day_video(args.day, resolution=args.res), ensure_ascii=False, indent=2))
