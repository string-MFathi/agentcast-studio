"""Explainer Dedicated Engine #1 (V4.3 Final): Cinematic Mystery Hybrid Production Engine.
Final Production Locks:
- Single-source playlist blueprint (playlist_config.py)
- HARD REJECT for defective FLUX frames (TEXT/TYPO, BAD_CROP, OFF_TOPIC) -> auto-fallback to Pixabay/Wikimedia/NASA
- Hybrid visual mix target (~40% real Pixabay video / ~60% Cloudflare FLUX) for 8-16 min sustainability
- Episode-wide visual motif tracker preventing repeated metaphors (e.g., metallic gears)
- Max beat duration cap (~5.4s) so long trailing sentences split dynamically
- Rest-first Gemini routing (avoids HTTP 429 stalls on gemini-pro-latest)
- Gentler zoompan (1.07 max) + subtle temporal grain (noise=alls=2:allf=t)
- Automatic JSON Production Scorecard ({episode_code}_QC_REPORT.json)
"""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)

import array
import base64
import inspect
import io
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import textwrap
import time
import wave
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import httpx
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont, ImageStat

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", override=True)

from src.explainer.cf_image_gen import generate_cloudflare_flux_image, is_cloudflare_configured
from src.explainer.voice_engine import measure_media_duration
from src.core.tool_recovery import run_tool_with_recovery
from src.core.episodic_memory import record_episode_memory
from src.explainer.explainer_brain import EPISODES_OUT_DIR, _update_episode_db, call_explainer_llm
from src.explainer.playlist_config import get_playlist_blueprint
from src.explainer.voice_engine import (
    find_ffmpeg,
    generate_playlist_bgm,
    synthesize_english_scene_audio_with_timings,
)
from src.db.postgres_store import init_schema

_DISCOVERED_MODELS: Optional[List[str]] = None
_HTTP_UA = "ExplainerStudio/1.0 (https://github.com/explainer; contact@explainer.local)"
_BLUEPRINT = get_playlist_blueprint("strange_but_true")
_MAX_BEAT_SEC = float(_BLUEPRINT["beat_sec_range"][1])

_MOTIF_PATTERNS: Dict[str, str] = {
    "gears/clockwork": r"\b(gear|gears|cog|cogs|clockwork|mechanical clock|pendulum clock|watch mechanism)\b",
    "padlock": r"\b(padlock|lock|locked|lockout)\b",
    "hourglass": r"\b(hourglass|sandglass)\b",
    "spider": r"\b(spider|arachnid)\b",
    "puppet/strings": r"\b(puppet|marionette|strings)\b",
    "chess": r"\b(chess|chessboard|pawn|knight)\b",
    "pendulum/metronome": r"\b(pendulum|metronome)\b",
    "waveform": r"\b(waveform|sinusoidal|oscilloscope|flatline)\b",
    "power switch": r"\b(power toggle|toggle switch|cancel switch|cancel button)\b",
    "eye macro": r"\b(iris|pupil|eyeball|retina|macro eye)\b",
    "golden key": r"\b(golden key|brass key|keyhole)\b",
    "glowing brain": r"\b(glowing brain|human brain|cerebellum)\b",
    "hand/palm macro": r"\b(hand|hands|palm|palms|fingertip|fingertips|fingers|wrist)\b",
}

_TEXT_TRIGGER_NOUNS = (
    "oscilloscope", "monitor", "screen", "display", "console", "dashboard",
    "control panel", "panel", "equipment", "gauge", "meter", "dial", "keyboard",
    "readout", "badge", "signage", "sign", "poster", "banner", "chart", "graph",
    "interface", "hud", "cancel", "stop", "forbidden", "error", "warning",
    "denied", "label", "labeled", "word", "words", "letter", "letters", "text",
    "written", "typography", "caption", "off", "on", "button",
)


def _detect_motifs(text: str) -> List[str]:
    low = (text or "").lower()
    return [name for name, pat in _MOTIF_PATTERNS.items() if re.search(pat, low)]


def _is_valid_image(data: bytes) -> bool:
    if not data or len(data) < 6000:
        return False
    return data.startswith(b"\x89PNG") or data.startswith(b"\xff\xd8\xff") or data[:4] == b"RIFF"


def _load_font(size: int, bold: bool = True) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/Library/Fonts/Arial Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNS.ttf",
    ]
    for fp in candidates:
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def discover_active_gemini_models(api_key: str) -> List[str]:
    global _DISCOVERED_MODELS
    if _DISCOVERED_MODELS is not None:
        return _DISCOVERED_MODELS

    seed = ["gemini-flash-lite-latest", "gemini-3-flash-preview", "gemini-flash-latest"]
    discovered: List[str] = list(seed)
    excluded_tokens = ("image", "imagen", "tts", "audio", "embedding", "nano-banana", "veo", "aqa", "learnlm", "omni", "customtools")

    try:
        r = httpx.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}", timeout=15.0)
        if r.status_code == 200:
            extras_flash: List[str] = []
            for m in r.json().get("models", []):
                if "generateContent" not in (m.get("supportedGenerationMethods") or []):
                    continue
                short_name = str(m.get("name") or "").replace("models/", "").strip()
                low = short_name.lower()
                if not low.startswith("gemini-") or any(tok in low for tok in excluded_tokens):
                    continue
                if "2.0" in low or "2.5-flash" in low or "1.5" in low or short_name in discovered:
                    continue
                if "flash" in low:
                    extras_flash.append(short_name)
            discovered.extend(sorted(extras_flash, reverse=True)[:3])
        else:
            logger.info("%s", f'  [WARN][ModelDiscovery] HTTP {r.status_code}: {r.text[:140]}')
    except Exception as exc:
        logger.info("%s", f'  [WARN][ModelDiscovery] {type(exc).__name__}: {str(exc)[:120]}')

    _DISCOVERED_MODELS = discovered
    logger.info("%s", f'  [INFO][GeminiModels] Active candidates: {_DISCOVERED_MODELS}')
    return _DISCOVERED_MODELS


def _extract_json_value(text: str) -> Any:
    raw = (text or "").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```$", "", raw).strip()
    cleaned = re.sub(r",\s*([}\]])", r"\1", raw)
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    dec = json.JSONDecoder()
    for m in re.finditer(r"[\{\[]", cleaned):
        try:
            obj, _ = dec.raw_decode(cleaned[m.start():])
            if isinstance(obj, (dict, list)):
                return obj
        except Exception:
            continue
    raise ValueError(f"No JSON found in model output: {raw[:140]}")

def call_gemini_rest_json(
    prompt: str,
    image_bytes: Optional[bytes] = None,
    temperature: float = 0.2,
    max_tokens: int = 2400,
) -> Tuple[Optional[Any], str]:
    load_dotenv(ROOT / ".env", override=True)
    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        logger.info("%s", '  [ERROR][GeminiREST] GEMINI_API_KEY missing in .env')
        return None, "missing_api_key"

    parts: List[Dict[str, Any]] = [{"text": prompt}]
    if image_bytes:
        parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(image_bytes).decode("ascii")}})

    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens, "responseMimeType": "application/json"},
    }

    models = [m for m in discover_active_gemini_models(api_key) if not any(b in m.lower() for b in ("omni", "customtools"))]
    queue = ["gemini-flash-lite-latest", "gemini-flash-lite-latest", "gemini-3-flash-preview"] + [
        m for m in models if m not in ("gemini-flash-lite-latest", "gemini-3-flash-preview")
    ]

    last_err = "no_models"
    for attempt_idx, model in enumerate(queue[:6]):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        try:
            r = httpx.post(url, json=payload, timeout=40.0)
            if r.status_code == 200:
                cands = r.json().get("candidates") or []
                out_parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
                txt_out = "".join(str(p.get("text") or "") for p in out_parts)
                if not txt_out.strip():
                    last_err = f"{model}:200_empty"
                    continue
                return _extract_json_value(txt_out), model
            snippet = r.text.replace("\n", " ")[:120]
            last_err = f"{model}:HTTP_{r.status_code}({snippet})"
            logger.info("%s", f'  [WARN][GeminiREST] {last_err}')
            if r.status_code in (503, 429):
                time.sleep(min(6.0, 2.2 + attempt_idx * 1.4))
        except Exception as exc:
            last_err = f"{model}:{type(exc).__name__}({str(exc)[:90]})"
            logger.info("%s", f'  [WARN][GeminiREST] {last_err}')
            time.sleep(1.0)
    return None, last_err

def _norm_tok(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def align_punctuated_words(
    narration: str,
    timings: Optional[List[Dict[str, Any]]],
    total_dur: float,
) -> List[Dict[str, Any]]:
    orig_words = [w for w in re.sub(r"\s+", " ", (narration or "").replace("*", "")).strip().split(" ") if w]
    if not orig_words:
        return []
    evs = [t for t in (timings or []) if t.get("type") == "WordBoundary" and str(t.get("text") or "").strip()]
    if len(evs) < 3:
        total_chars = max(1, sum(len(w) for w in orig_words))
        out, cur = [], 0.0
        for w in orig_words:
            seg = total_dur * (len(w) / total_chars)
            out.append({"text": w, "start": round(cur, 3), "end": round(cur + seg, 3)})
            cur += seg
        return out

    aligned: List[Dict[str, Any]] = []
    ei, n_evs = 0, len(evs)
    for ow in orig_words:
        wn = _norm_tok(ow)
        if not wn:
            prev_t = aligned[-1]["end"] if aligned else 0.0
            aligned.append({"text": ow, "start": prev_t, "end": prev_t})
            continue
        matched_start: Optional[float] = None
        matched_end: Optional[float] = None
        for look in range(min(4, n_evs - ei)):
            cand_norm = ""
            for span in range(1, min(4, n_evs - (ei + look) + 1)):
                cand_norm += _norm_tok(str(evs[ei + look + span - 1]["text"]))
                if cand_norm == wn or (len(wn) >= 3 and (cand_norm.startswith(wn) or wn.startswith(cand_norm))):
                    matched_start = float(evs[ei + look]["start"])
                    matched_end = float(evs[ei + look + span - 1]["end"])
                    ei = ei + look + span
                    break
            if matched_start is not None:
                break
        if matched_start is None:
            prev_end = aligned[-1]["end"] if aligned else 0.0
            nxt_start = float(evs[ei]["start"]) if ei < n_evs else total_dur
            matched_start = prev_end
            matched_end = max(prev_end + 0.08, min(total_dur, nxt_start))
        aligned.append({"text": ow, "start": round(matched_start, 3), "end": round(matched_end, 3)})

    if aligned:
        aligned[0]["start"] = 0.0
        for i in range(1, len(aligned)):
            if aligned[i]["start"] < aligned[i - 1]["start"]:
                aligned[i]["start"] = aligned[i - 1]["end"]
            if aligned[i]["end"] < aligned[i]["start"]:
                aligned[i]["end"] = aligned[i]["start"] + 0.08
    return aligned


def segment_into_timed_beats(
    synced_words: List[Dict[str, Any]],
    total_dur: float,
    tail_pad: float = 0.45,
) -> List[Dict[str, Any]]:
    """Splits narration into brisk ~2.2s–5.4s beats; prevents overly long trailing holds."""
    scene_end = round(total_dur + tail_pad, 3)
    if not synced_words:
        return [{"beat_id": 1, "start": 0.0, "end": scene_end, "duration": scene_end, "text": ""}]

    raw_beats: List[Dict[str, Any]] = []
    buf: List[Dict[str, Any]] = []
    for i, w in enumerate(synced_words):
        buf.append(w)
        dur_so_far = w["end"] - buf[0]["start"]
        tok = w["text"]
        is_last = i == len(synced_words) - 1
        if (
            is_last
            or (tok.endswith((".", "?", "!")) and dur_so_far >= 2.2)
            or (tok.endswith((",", ";", ":", "—", "-")) and dur_so_far >= 2.9)
            or (dur_so_far >= 4.0 and len(buf) >= 6)
        ):
            raw_beats.append({"start": buf[0]["start"], "end": buf[-1]["end"], "text": " ".join(x["text"] for x in buf)})
            buf = []

    merged: List[Dict[str, Any]] = []
    for b in raw_beats:
        if merged and (b["end"] - b["start"]) < 2.1 and (b["end"] - merged[-1]["start"]) <= _MAX_BEAT_SEC:
            merged[-1]["end"] = b["end"]
            merged[-1]["text"] = (merged[-1]["text"] + " " + b["text"]).strip()
        else:
            merged.append(b)

    if len(merged) >= 2 and (merged[0]["end"] - merged[0]["start"]) < 2.0:
        merged[1]["start"] = merged[0]["start"]
        merged[1]["text"] = (merged[0]["text"] + " " + merged[1]["text"]).strip()
        merged.pop(0)

    # Make strictly contiguous first
    merged[0]["start"] = 0.0
    for i in range(len(merged) - 1):
        mid_cut = round(merged[i + 1]["start"], 3)
        if mid_cut <= merged[i]["start"] + 1.5:
            mid_cut = round(merged[i]["start"] + 1.8, 3)
        merged[i]["end"] = mid_cut
        merged[i + 1]["start"] = mid_cut
    merged[-1]["end"] = scene_end

    # Split any beat exceeding _MAX_BEAT_SEC + 0.1 (e.g., 6.9s / 7.5s trailing beats) into two crisp halves
    final_beats: List[Dict[str, Any]] = []
    for b in merged:
        bdur = b["end"] - b["start"]
        words = b["text"].split()
        if bdur > _MAX_BEAT_SEC + 0.15 and len(words) >= 6:
            half_t = round(b["start"] + bdur * 0.50, 3)
            mid_w = len(words) // 2
            final_beats.append({"start": b["start"], "end": half_t, "text": " ".join(words[:mid_w])})
            final_beats.append({"start": half_t, "end": b["end"], "text": " ".join(words[mid_w:])})
        else:
            final_beats.append(b)

    while len(final_beats) > 7:
        pair_idx = min(range(len(final_beats) - 1), key=lambda k: (final_beats[k + 1]["end"] - final_beats[k]["start"]))
        final_beats[pair_idx]["end"] = final_beats[pair_idx + 1]["end"]
        final_beats[pair_idx]["text"] = (final_beats[pair_idx]["text"] + " " + final_beats[pair_idx + 1]["text"]).strip()
        final_beats.pop(pair_idx + 1)

    for idx, b in enumerate(final_beats, 1):
        b["beat_id"] = idx
        b["duration"] = round(max(1.6, b["end"] - b["start"]), 3)
    return final_beats


def build_punctuated_captions(
    synced_words: List[Dict[str, Any]],
    total_dur: float,
    tail_pad: float = 0.45,
) -> List[Dict[str, Any]]:
    end_ceiling = round(total_dur + tail_pad, 2)
    if not synced_words:
        return []
    lines: List[Dict[str, Any]] = []
    buf: List[Dict[str, Any]] = []
    for i, w in enumerate(synced_words):
        buf.append(w)
        tok = w["text"]
        is_last = i == len(synced_words) - 1
        cur_txt = " ".join(x["text"] for x in buf)
        char_len = len(cur_txt)
        next_tok = synced_words[i + 1]["text"] if not is_last else ""
        hold_for_noun = tok.endswith(("'", '"')) and next_tok.lower().strip(".,?!") in ("button", "switch", "mode", "signal", "lock", "effect")
        if is_last:
            lines.append({"start": round(buf[0]["start"], 2), "end": round(buf[-1]["end"], 2), "text": cur_txt})
            buf = []
        elif tok.endswith((".", "?", "!")) and len(buf) >= 2:
            lines.append({"start": round(buf[0]["start"], 2), "end": round(buf[-1]["end"], 2), "text": cur_txt})
            buf = []
        elif not hold_for_noun and (char_len >= 58 or len(buf) >= 11 or (char_len >= 40 and tok.endswith((",", "—", ":", ";")))):
            lines.append({"start": round(buf[0]["start"], 2), "end": round(buf[-1]["end"], 2), "text": cur_txt})
            buf = []
    if len(lines) >= 2:
        merged = [lines[0]]
        for ln in lines[1:]:
            prev = merged[-1]
            if (not prev["text"].endswith((".", "?", "!"))) and len(ln["text"].split()) <= 3 and len(prev["text"]) + 1 + len(ln["text"]) <= 72:
                prev["text"] = prev["text"] + " " + ln["text"]
                prev["end"] = ln["end"]
            else:
                merged.append(ln)
        lines = merged
    if lines:
        lines[0]["start"] = 0.0
        for i in range(len(lines) - 1):
            lines[i]["end"] = max(lines[i]["end"], lines[i + 1]["start"])
        lines[-1]["end"] = max(lines[-1]["end"] + 0.30, end_ceiling)
    return lines


def _build_numbered_contact_sheet(
    thumbs: List[Tuple[int, Image.Image, str]],
    out_path: Optional[Path] = None,
    badge_pos: str = "top_left",
) -> bytes:
    cols = 2
    cw, ch = 480, 270
    rows = max(1, math.ceil(len(thumbs) / cols))
    sheet = Image.new("RGB", (cols * cw, rows * ch), (10, 14, 24))
    draw = ImageDraw.Draw(sheet)
    f_num = _load_font(34, bold=True)
    f_tag = _load_font(16, bold=False)

    for idx, (num, img, tags) in enumerate(thumbs):
        r, c = divmod(idx, cols)
        x0, y0 = c * cw, r * ch
        tile = img.convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS)
        sheet.paste(tile, (x0, y0))
        draw.rectangle((x0, y0, x0 + cw - 1, y0 + ch - 1), outline=(46, 230, 197), width=2)
        bx0 = (x0 + cw - 82) if badge_pos == "top_right" else (x0 + 10)
        by0 = y0 + 10
        draw.rounded_rectangle((bx0, by0, bx0 + 72, by0 + 48), radius=8, fill=(46, 230, 197))
        draw.text((bx0 + 12, by0 + 4), f"#{num}", font=f_num, fill=(7, 27, 44))
        if tags:
            draw.rectangle((x0 + 2, y0 + ch - 28, x0 + cw - 2, y0 + ch - 2), fill=(7, 27, 44))
            draw.text((x0 + 10, y0 + ch - 24), tags[:56], font=f_tag, fill=(226, 232, 240))

    buf = io.BytesIO()
    sheet.save(buf, format="JPEG", quality=84)
    raw = buf.getvalue()
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(raw)
    return raw

def _vision_pick_candidate(
    sheet_jpg: bytes,
    count: int,
    spoken_phrase: str,
    metaphor_concept: str,
    avoid_visuals: List[str],
    min_rel: int = 7,
) -> Tuple[Optional[int], int, str]:
    avoid_txt = ", ".join(avoid_visuals[-8:]) if avoid_visuals else "none yet"
    prompt = (
        "You are a ruthless Art Director for a dark, cinematic Cinematic Mystery style science-mystery YouTube channel.\n"
        f"Inspect this numbered contact sheet (#1 to #{count}).\n"
        f"EXACT SPOKEN LINE RIGHT NOW: \"{spoken_phrase}\"\n"
        f"INTENDED VISUAL / METAPHOR: {metaphor_concept}\n"
        f"ALREADY USED VISUALS (DO NOT REPEAT): {avoid_txt}\n\n"
        "HARD REJECTION RULES (AUTOMATIC best_index: 0 IF VIOLATED):\n"
        "1. REJECT cozy domestic/lifestyle/commercial clips (breakfast in bed, reading in bed, coffee mugs, romantic couple ads).\n"
        "2. REJECT bright sunny outdoor daytime shots (mountains, parks, beaches, green grass) unless explicitly requested.\n"
        "3. REJECT calm solo yoga, stretching, meditation, or fitness poses for laughter, shock, or tension lines.\n"
        "4. REJECT cheap flat 3D CGI icons/buttons on plain white, gray, or bright studio backgrounds.\n"
        "5. REJECT unrelated aesthetic fillers (sparklers, ocean waves for a pendulum/clock, Colosseum, pets, hikers).\n"
        f"6. Score the best remaining candidate 1-10 for BOTH relevance AND dark cinematic mood. If NO candidate scores >= {min_rel}/10, return best_index: 0.\n"
        'Return ONLY JSON object: {"best_index": 2, "relevance": 8, "visual_summary": "3-word description"}'
    )
    obj, model_or_err = call_gemini_rest_json(prompt, image_bytes=sheet_jpg, temperature=0.1, max_tokens=160)
    if isinstance(obj, dict):
        try:
            idx = int(obj.get("best_index", -1))
            rel = int(obj.get("relevance", 0))
            summary = str(obj.get("visual_summary") or "")[:60]
            if 0 <= idx <= count:
                if idx > 0 and rel < min_rel:
                    return 0, rel, f"Vision/{model_or_err}:Rejected(rel={rel}:{summary})"
                return idx, rel, f"Vision/{model_or_err}(rel={rel}):{summary}"
        except Exception as exc:
            logger.info("%s", f'  [WARN][VisionParse] {exc} | obj={obj}')
    else:
        logger.info("%s", f'  [ERROR][VisionQA] Failed ({model_or_err})')
    return None, 0, f"vision_err({model_or_err})"


def _vision_qa_generated_image(img_path: Path, spoken_phrase: str, metaphor_concept: str) -> Tuple[bool, str, List[str]]:
    try:
        raw = img_path.read_bytes()
    except Exception as exc:
        return True, f"read_skip({exc})", []
    prompt = (
        "Inspect this AI-generated documentary frame strictly for defects.\n"
        f"SPOKEN LINE: \"{spoken_phrase}\"\n"
        f"TARGET VISUAL: {metaphor_concept}\n"
        "Check:\n"
        "1. has_text_or_typo: true if ANY readable, garbled, fake, or misspelled letters/words/numbers appear anywhere inside the image (even tiny panel text like 'LESCOPTTIER', 'CANIEL', '22 Beas', 'OFF', or 'ON').\n"
        "2. too_dark: true if more than 70% of the subject is lost/unreadable in pure black shadows.\n"
        "3. bad_crop: true if the main subject is severely sliced off at top/bottom edges.\n"
        "4. relevant: true if the image clearly fits the spoken line or metaphor (reject empty wet rocks/abstract filler unrelated to the spoken idea!).\n"
        'Return ONLY JSON: {"has_text_or_typo": false, "too_dark": false, "bad_crop": false, "relevant": true, "issue": "short note"}'
    )
    obj, prov = call_gemini_rest_json(prompt, image_bytes=raw, temperature=0.1, max_tokens=160)
    if not isinstance(obj, dict):
        return True, f"qa_skipped({prov})", []
    reasons: List[str] = []
    if bool(obj.get("has_text_or_typo")):
        reasons.append("TEXT/TYPO")
    if bool(obj.get("too_dark")):
        reasons.append("TOO_DARK")
    if bool(obj.get("bad_crop")):
        reasons.append("BAD_CROP")
    if not bool(obj.get("relevant", True)):
        reasons.append("OFF_TOPIC")
    ok = len(reasons) == 0
    issue = str(obj.get("issue") or "")[:60]
    return ok, f"{prov}:{'OK' if ok else '+'.join(reasons)}({issue})", reasons


def _darkness_score(img: Image.Image) -> float:
    mean_lum = float(ImageStat.Stat(img.convert("L")).mean[0])
    if mean_lum > 155:
        return 300.0 + mean_lum
    return abs(mean_lum - 74.0)


def _search_pixabay_candidates(query: str, media_type: str, used_ids: Set[int], limit: int = 8) -> List[Dict[str, Any]]:
    api_key = (os.getenv("PIXABAY_API_KEY") or "").strip()
    if not api_key:
        return []
    out: List[Dict[str, Any]] = []
    try:
        if media_type == "video":
            r = httpx.get(
                "https://pixabay.com/api/videos/",
                params={"key": api_key, "q": query, "per_page": 16, "safesearch": "true"},
                timeout=25.0,
            )
            if r.status_code != 200:
                return []
            for hit in (r.json().get("hits") or []):
                hid = int(hit.get("id") or 0)
                if hid and hid in used_ids:
                    continue
                vids = hit.get("videos") or {}
                cand = next(
                    (vids[k] for k in ("medium", "large", "small") if isinstance(vids.get(k), dict) and vids[k].get("url") and int(vids[k].get("width") or 0) >= 1280),
                    None,
                ) or next(
                    (vids[k] for k in ("medium", "large", "small") if isinstance(vids.get(k), dict) and vids[k].get("url")),
                    None,
                )
                if not cand:
                    continue
                t_url = cand.get("thumbnail") or (vids.get("small") or {}).get("thumbnail") or (vids.get("tiny") or {}).get("thumbnail")
                if not t_url:
                    continue
                tr = httpx.get(t_url, follow_redirects=True, timeout=15.0)
                if tr.status_code == 200 and _is_valid_image(tr.content):
                    im = Image.open(io.BytesIO(tr.content))
                    im.load()
                    out.append({"id": hid, "url": cand["url"], "width": cand.get("width", 1280), "img": im, "tags": str(hit.get("tags") or ""), "media_type": "video", "source": "Pixabay"})
                    if len(out) >= limit:
                        break
        else:
            r = httpx.get(
                "https://pixabay.com/api/",
                params={"key": api_key, "q": query, "image_type": "photo", "orientation": "horizontal", "min_width": 1280, "per_page": 14, "safesearch": "true"},
                timeout=25.0,
            )
            if r.status_code != 200:
                return []
            for hit in (r.json().get("hits") or []):
                hid = int(hit.get("id") or 0) + 900_000_000
                if hid in used_ids:
                    continue
                url = hit.get("largeImageURL") or hit.get("webformatURL")
                t_url = hit.get("webformatURL") or hit.get("previewURL")
                if not url or not t_url:
                    continue
                tr = httpx.get(t_url, follow_redirects=True, timeout=15.0)
                if tr.status_code == 200 and _is_valid_image(tr.content):
                    im = Image.open(io.BytesIO(tr.content))
                    im.load()
                    out.append({"id": hid, "url": url, "width": hit.get("imageWidth", 1280), "img": im, "tags": str(hit.get("tags") or ""), "media_type": "image", "source": "Pixabay"})
                    if len(out) >= limit:
                        break
    except Exception as exc:
        logger.info("%s", f"  [WARN][Pixabay] q='{query}' {type(exc).__name__}: {str(exc)[:90]}")
    return out


def _search_wikimedia_candidates(query: str, used_ids: Set[int], limit: int = 4) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        r = httpx.get(
            "https://commons.wikimedia.org/w/api.php",
            headers={"User-Agent": _HTTP_UA},
            params={"action": "query", "format": "json", "generator": "search", "gsrnamespace": 6, "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": 10, "prop": "imageinfo", "iiprop": "url|size|mime", "iiurlwidth": 1280},
            timeout=20.0,
        )
        if r.status_code != 200:
            return []
        for pid_str, pdata in ((r.json().get("query") or {}).get("pages") or {}).items():
            hid = int(pid_str) + 1_800_000_000
            if hid in used_ids:
                continue
            ii = (pdata.get("imageinfo") or [{}])[0]
            w, h = int(ii.get("width") or 0), int(ii.get("height") or 0)
            if str(ii.get("mime") or "") not in ("image/jpeg", "image/png") or w < 900 or h < 500 or h > w * 1.1:
                continue
            url = ii.get("thumburl") or ii.get("url")
            if not url:
                continue
            tr = httpx.get(url, headers={"User-Agent": _HTTP_UA}, follow_redirects=True, timeout=20.0)
            if tr.status_code == 200 and _is_valid_image(tr.content):
                im = Image.open(io.BytesIO(tr.content))
                im.load()
                out.append({"id": hid, "url": url, "width": w, "img": im, "tags": str(pdata.get("title") or "").replace("File:", "")[:50], "media_type": "image", "source": "Wikimedia", "_raw": tr.content})
                if len(out) >= limit:
                    break
    except Exception as exc:
        logger.info("%s", f"  [WARN][Wikimedia] q='{query}' {type(exc).__name__}: {str(exc)[:80]}")
    return out


def _search_nasa_candidates(query: str, used_ids: Set[int], limit: int = 4) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        r = httpx.get("https://images-api.nasa.gov/search", params={"q": query, "media_type": "image"}, timeout=20.0)
        if r.status_code != 200:
            return []
        for idx, it in enumerate(((r.json().get("collection") or {}).get("items") or [])[:8]):
            nid = abs(hash((it.get("data") or [{}])[0].get("nasa_id", f"{query}_{idx}"))) % 500_000_000 + 2_200_000_000
            if nid in used_ids:
                continue
            links = it.get("links") or []
            href = links[0].get("href") if links else None
            if not href:
                continue
            tr = httpx.get(href, follow_redirects=True, timeout=20.0)
            if tr.status_code == 200 and _is_valid_image(tr.content):
                im = Image.open(io.BytesIO(tr.content))
                im.load()
                out.append({"id": nid, "url": href, "width": im.width, "img": im, "tags": str(((it.get("data") or [{}])[0]).get("title") or "")[:50], "media_type": "image", "source": "NASA", "_raw": tr.content})
                if len(out) >= limit:
                    break
    except Exception as exc:
        logger.info("%s", f"  [WARN][NASA] q='{query}' {type(exc).__name__}: {str(exc)[:80]}")
    return out


def _try_download_candidate(chosen: Dict[str, Any], mp4_p: Path, img_p: Path) -> Optional[Path]:
    if chosen.get("_raw"):
        img_p.write_bytes(chosen["_raw"])
        return img_p
    dl = httpx.get(chosen["url"], headers={"User-Agent": _HTTP_UA}, follow_redirects=True, timeout=75.0)
    min_sz = 80000 if chosen["media_type"] == "video" else 10000
    if dl.status_code == 200 and len(dl.content) > min_sz:
        target = mp4_p if chosen["media_type"] == "video" else img_p
        target.write_bytes(dl.content)
        return target
    logger.info("%s", f"  [WARN][Download] {chosen['source']} HTTP {dl.status_code} ({len(dl.content)} bytes)")
    return None


def _clean_symbol_prompt(raw_p: str, aggressive_no_equipment: bool = False) -> str:
    p = re.sub(r"['\"][^'\"]{1,28}['\"]", "", raw_p or "")
    p = re.sub(r"\blabeled\s+(?:with\s+)?[a-z0-9'\"_-]+", "", p, flags=re.I)
    p = re.sub(r"\bwith\s+(?:the\s+)?(?:word|text|label|letters?)\s+[a-z0-9'\"_-]+", "", p, flags=re.I)
    p = re.sub(r"\bsaying\s+[a-z0-9'\"_-]+", "", p, flags=re.I)
    for bad_w in _TEXT_TRIGGER_NOUNS:
        if not aggressive_no_equipment and bad_w in ("oscilloscope", "monitor", "screen", "display", "console", "dashboard", "panel", "equipment", "gauge", "meter", "dial", "keyboard", "readout", "interface", "button"):
            continue
        p = re.sub(rf"\b{re.escape(bad_w)}\b", "", p, flags=re.I)
    return re.sub(r"\s+", " ", p).strip()


def _acquire_creative_cinematic_shot_raw(
    spoken_phrase: str,
    metaphor_concept: str,
    ai_image_prompt: str,
    stock_queries: List[str],
    media_preference: str,
    shot_stem: Path,
    used_ids: Set[int],
    avoid_visuals: List[str],
    stats: Optional[Dict[str, int]] = None,
) -> Tuple[Path, str, str, str]:
    """V4.3 Hard-Gate Acquisition: defective TEXT/TYPO FLUX frames are rejected and routed to Pixabay/Wikimedia/NASA."""
    shot_stem.parent.mkdir(parents=True, exist_ok=True)
    mp4_p = shot_stem.with_suffix(".mp4")
    img_p = shot_stem.with_suffix(".jpg")
    cs_p = shot_stem.parent / f"{shot_stem.name}_contact.jpg"

    if mp4_p.exists() and mp4_p.stat().st_size > 80000:
        return mp4_p, "video", "cached_video", metaphor_concept[:40]
    if img_p.exists() and img_p.stat().st_size > 12000:
        return img_p, "image", "cached_image", metaphor_concept[:40]

    cf_ready = is_cloudflare_configured()
    clean_queries = [re.sub(r"[^A-Za-z0-9\s-]", " ", str(q)).strip() for q in (stock_queries or []) if str(q).strip()]
    clean_queries = list(dict.fromkeys([q for q in clean_queries if q])) or ["science macro dark"]
    fallback_pool: List[Tuple[Dict[str, Any], str]] = []

    def _inc_stat(k: str) -> None:
        if stats is not None:
            stats[k] = stats.get(k, 0) + 1

    def _generate_vetted_cf(base_prompt: str, tag: str) -> Optional[Tuple[Path, str, str, str]]:
        # Attempt 1: faithful prompt; Attempt 2: strip equipment/screens/buttons that trigger gibberish AI text
        attempts = [
            (
                f"{_clean_symbol_prompt(base_prompt, False)}. Well-lit moody cinematic science documentary photograph, "
                "clearly visible subject with crisp electric teal #2EE6C5 rim lighting and readable surface texture against deep slate-navy background, "
                "photorealistic macro detail, wide centered framing with margin around subject, purely blank smooth unmarked surfaces with zero letters, zero words, zero numbers, no watermark."
            ),
            (
                f"Pure symbolic organic visual metaphor without machines, panels, screens, or devices: {_clean_symbol_prompt(base_prompt, True)}. "
                "Photorealistic well-lit dark navy and electric teal rim-lit cinematic photograph, crisp readable details, centered medium subject, "
                "smooth featureless glass/metal/light geometry only, zero typography, zero letters, zero numbers, no watermark."
            ),
        ]
        for att_i, prm in enumerate(attempts):
            cf_p, cf_note = generate_cloudflare_flux_image(prm, img_p, steps=6 if att_i == 1 else 4)
            if not cf_p:
                if "8007" in cf_note:
                    _inc_stat("nsfw_retries")
                continue
            if "softened" in cf_note:
                _inc_stat("nsfw_retries")
            ok, qa_note, reasons = _vision_qa_generated_image(cf_p, spoken_phrase, metaphor_concept)
            if ok:
                logger.info("%s", f'    ↳ FLUX QA attempt {att_i + 1}: {qa_note}')
                return cf_p, "image", f"{cf_note} [{tag}] [{qa_note}]", metaphor_concept[:40]
            _inc_stat("qa_hard_rejects")
            logger.info("%s", f'    ↳ FLUX QA HARD REJECT attempt {att_i + 1} ({qa_note})')
            # Remove bad image file so it is NEVER cached or accidentally used!
            try:
                cf_p.unlink(missing_ok=True)
            except Exception:
                pass
        _inc_stat("typo_fallbacks")
        logger.info("%s", '    ↳ FLUX failed QA twice — HARD FALLBACK to real Pixabay/Wikimedia/NASA media!')
        return None

    def _run_pool_with_vision(cands: List[Dict[str, Any]], label_q: str, min_rel: int = 7) -> Optional[Tuple[Path, str, str, str]]:
        if not cands:
            return None
        fallback_pool.extend((c, label_q) for c in cands[:3])
        thumbs = [(i + 1, c["img"], f"{c['source']}: {c['tags']}") for i, c in enumerate(cands)]
        sheet_bytes = _build_numbered_contact_sheet(thumbs, out_path=cs_p)
        v_pick, _, qa_note = _vision_pick_candidate(sheet_bytes, len(cands), spoken_phrase, metaphor_concept, avoid_visuals, min_rel=min_rel)
        if v_pick == 0:
            logger.info("%s", f'    ↳ {qa_note} — trying next source/query...')
            return None
        if v_pick and 1 <= v_pick <= len(cands):
            chosen = cands[v_pick - 1]
        elif v_pick is None:
            logger.info("%s", f"    [FALLBACK WARNING] Vision QA unavailable for q='{label_q}' ({qa_note}); picking darkest candidate.")
            chosen = min(cands, key=lambda c: _darkness_score(c["img"]))
        else:
            return None
        saved = _try_download_candidate(chosen, mp4_p, img_p)
        if saved:
            used_ids.add(chosen["id"])
            summary = qa_note.split(":")[-1].strip() if ":" in qa_note else chosen["tags"][:35]
            return saved, chosen["media_type"], f"{chosen['source']}/{chosen['media_type']}({chosen['width']}p, q='{label_q}') [{qa_note}]", summary
        return None

    # Track whether FLUX already failed QA so we don't call FLUX again in Layer 2
    flux_already_failed = False

    if media_preference == "ai_image" and cf_ready:
        hit_cf = _generate_vetted_cf(ai_image_prompt or metaphor_concept, "DirectMetaphor")
        if hit_cf:
            return hit_cf
        flux_already_failed = True

    # Layer 1: Pixabay real motion videos (rel >= 7 allows strong dark B-roll)
    for q in clean_queries:
        hit = _run_pool_with_vision(_search_pixabay_candidates(q, "video", used_ids, limit=8), q, min_rel=7)
        if hit:
            return hit

    # Layer 2: Cloudflare FLUX fallback (only if not already attempted & rejected above)
    if cf_ready and not flux_already_failed:
        hit_cf = _generate_vetted_cf(ai_image_prompt or metaphor_concept, "StockRejectedFallback")
        if hit_cf:
            return hit

    # Layer 3: Pixabay HD Photos
    for q in clean_queries[:2]:
        hit = _run_pool_with_vision(_search_pixabay_candidates(q, "image", used_ids, limit=8), q, min_rel=6)
        if hit:
            return hit

    # Layer 4: Zero-key Wikimedia Commons + NASA scientific photos
    sci_cands: List[Dict[str, Any]] = []
    for q in clean_queries[:2]:
        sci_cands.extend(_search_wikimedia_candidates(q, used_ids, limit=3))
        sci_cands.extend(_search_nasa_candidates(q, used_ids, limit=2))
        if len(sci_cands) >= 6:
            break
    if sci_cands:
        hit = _run_pool_with_vision(sci_cands[:8], f"sci:{clean_queries[0]}", min_rel=6)
        if hit:
            return hit

    # Layer 5: Darkest-frame last-resort fallback from stock pool (zero gibberish AI text!)
    if fallback_pool:
        best_c, best_q = min(fallback_pool, key=lambda item: _darkness_score(item[0]["img"]))
        saved = _try_download_candidate(best_c, mp4_p, img_p)
        if saved:
            used_ids.add(best_c["id"])
            logger.info("%s", f"    [FALLBACK WARNING] Using best pool asset {best_c['source']} q='{best_q}' (clean stock, zero AI typo).")
            return saved, best_c["media_type"], f"{best_c['source']}/{best_c['media_type']}(q='{best_q}') [LOW_REL_CLEAN_FALLBACK]", best_c["tags"][:35]

    cands = _search_pixabay_candidates("abstract science dark", "video", used_ids, limit=4)
    if cands:
        saved = _try_download_candidate(cands[0], mp4_p, img_p)
        if saved:
            used_ids.add(cands[0]["id"])
            return saved, "video", "Pixabay/video(safe_fallback)", "abstract science"

    raise RuntimeError(f"تعذر جلب أي لقطة مطابقة لـ: {clean_queries}")



def _generate_cosmic_recovery_frame(seed_val: int, out_jpg: Path) -> Path:
    """Guaranteed local 1920x1080 dark cinematic-style cosmic backdrop if all external media providers fail."""
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    if out_jpg.exists() and out_jpg.stat().st_size > 15000:
        return out_jpg
    w, h = 1920, 1080
    rng = np.random.default_rng(abs(int(seed_val)) % (2**31 - 1))
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    cx = w * float(rng.uniform(0.32, 0.68))
    cy = h * float(rng.uniform(0.32, 0.65))
    dist = np.sqrt(((xx - cx) / 680.0) ** 2 + ((yy - cy) / 460.0) ** 2)
    glow = np.exp(-dist * 1.35)
    img = np.zeros((h, w, 3), dtype=np.float32)
    # Deep cinematic Cinematic teal + glowing amber/cyan core
    img[:, :, 0] = 6.0 + glow * float(rng.uniform(140, 225))
    img[:, :, 1] = 18.0 + glow * float(rng.uniform(95, 165))
    img[:, :, 2] = 36.0 + glow * float(rng.uniform(135, 210))
    for _ in range(320):
        sx, sy = int(rng.integers(0, w)), int(rng.integers(0, h))
        rad = int(rng.integers(1, 3))
        br = int(rng.integers(170, 255))
        cv2.circle(img, (sx, sy), rad, (br, br, min(255, br + 15)), -1)
    Image.fromarray(np.clip(img, 0, 255).astype(np.uint8)).save(out_jpg, format="JPEG", quality=92)
    return out_jpg


def acquire_creative_cinematic_shot(*args, **kwargs):
    """Tool-Level Error Recovery wrapper around Cinematic media acquisition — NEVER returns None."""
    def _is_valid_shot(val: Any) -> bool:
        if not (isinstance(val, tuple) and len(val) == 4):
            return False
        p = val[0]
        return p is not None and Path(p).exists() and Path(p).stat().st_size > 2048

    def _fallback_shot(reason: str):
        seed_val = abs(hash(f"{args}_{sorted(kwargs.items())}")) % 999999
        fb_dir = Path("output/explainer/_fallback_frames")
        fb_jpg = _generate_cosmic_recovery_frame(seed_val, fb_dir / f"cinematic_recovery_{seed_val:06d}.jpg")
        return fb_jpg, "image", "ToolRecovery/CosmicProcedural", "cosmic mystery"

    res = run_tool_with_recovery(
        tool_name="CinematicMediaAcquire",
        primary_fn=lambda: _acquire_creative_cinematic_shot_raw(*args, **kwargs),
        validator=_is_valid_shot,
        fallback_fn=_fallback_shot,
        max_retries=2,
        backoff_sec=1.5,
    )
    return res.value


def _call_director_llm(prompt: str, agent_name: str) -> Tuple[Optional[Any], str]:
    """REST-first routing to active gemini-flash-lite-latest with 2400 tokens for longform stability."""
    res, prov = call_gemini_rest_json(prompt, temperature=0.42, max_tokens=2400)
    if res is not None:
        return res, f"GeminiREST/{prov}"
    logger.info("%s", f'  [WARN][DirectorLLM] Direct REST failed ({prov}) -> falling back to call_explainer_llm...')
    try:
        sig = inspect.signature(call_explainer_llm)
        kwargs: Dict[str, Any] = {}
        for k, v in (("agent_name", agent_name), ("expect_json", True), ("temperature", 0.42), ("max_tokens", 2400)):
            if k in sig.parameters:
                kwargs[k] = v
        out, fb_prov = call_explainer_llm(prompt, **kwargs)
        if isinstance(out, str):
            out = _extract_json_value(out)
        return out, str(fb_prov)
    except Exception as exc:
        logger.info("%s", f'  [ERROR][DirectorLLM] Both REST & call_explainer_llm failed: {str(exc)[:180]}')
        return None, str(exc)[:120]

def _extract_beats_list(res: Any) -> Optional[List[Dict[str, Any]]]:
    if isinstance(res, list) and all(isinstance(x, dict) for x in res):
        return res
    if isinstance(res, dict):
        for key in ("beats", "shots", "plan", "scenes", "items"):
            val = res.get(key)
            if isinstance(val, list) and val:
                return [x for x in val if isinstance(x, dict)]
        for val in res.values():
            if isinstance(val, list) and val and isinstance(val[0], dict):
                return val
    return None


def _enforce_hybrid_video_mix(cleaned: List[Dict[str, Any]], target_ratio: float = 0.40) -> List[Dict[str, Any]]:
    """Ensures every scene assigns realistic action/object beats to 'video' so long episodes blend real motion."""
    if len(cleaned) < 2:
        return cleaned
    desired_videos = max(1, int(round(len(cleaned) * target_ratio)))
    cur_videos = sum(1 for item in cleaned if item["media_preference"] == "video")
    if cur_videos >= desired_videos:
        return cleaned

    # Pick beats most likely to succeed in real stock video (avoid pure internal brain/switch metaphors)
    abstract_terms = ("cerebellum", "axon", "synapse", "padlock", "neural pathway", "cancel", "switch", "biometric", "glowing brain")
    scored = []
    for idx, item in enumerate(cleaned):
        if item["media_preference"] == "video":
            continue
        blob = (item["metaphor_concept"] + " " + " ".join(item["queries"])).lower()
        penalty = 5 if any(t in blob for t in abstract_terms) else 0
        q_ok = 0 if (item["queries"] and len(item["queries"][0].split()) <= 3) else 2
        scored.append((penalty + q_ok, idx))
    scored.sort()
    for _, idx in scored[: (desired_videos - cur_videos)]:
        cleaned[idx]["media_preference"] = "video"
    return cleaned


def plan_creative_beat_visuals(
    episode_code: str,
    scene: Dict[str, Any],
    beats: List[Dict[str, Any]],
    cache_json: Path,
    prior_visuals: List[str],
    used_motifs: Dict[str, int],
) -> List[Dict[str, Any]]:
    if cache_json.exists():
        try:
            cached = json.loads(cache_json.read_text(encoding="utf-8"))
            if isinstance(cached, list) and len(cached) == len(beats) and cached[0].get("director_source") not in (None, "fallback"):
                return cached
        except Exception as exc:
            logger.info("%s", f'  [WARN][PlanCache] {exc}')

    beats_manifest = "\n".join(
        f"Beat {b['beat_id']} [{b['start']:.2f}s -> {b['end']:.2f}s] ({b['duration']:.1f}s): \"{b['text']}\""
        for b in beats
    )
    avoid_prev = ", ".join(prior_visuals[-10:]) if prior_visuals else "none"
    banned_motifs = [m for m, cnt in used_motifs.items() if (m in ("glowing brain", "hand/palm macro") and cnt >= 2) or (m not in ("glowing brain", "hand/palm macro") and cnt >= 1)]
    banned_txt = ", ".join(banned_motifs) if banned_motifs else "none yet"

    prompt = (
        f"You are the Creative Visual Director for Explainer's 'Strange but True' documentary (Cinematic Mystery style) — Episode {episode_code}, Scene {scene.get('scene_id')}.\n"
        f"SCENE TOPIC: {scene.get('chapter_label')}\n"
        f"ALREADY USED VISUALS (DO NOT REPEAT): {avoid_prev}\n"
        f"BANNED MOTIFS ALREADY SHOWN IN THIS EPISODE (DO NOT USE AGAIN!): {banned_txt}\n\n"
        f"EXACT TIMED SPOKEN BEATS:\n{beats_manifest}\n\n"
        "MISSION:\n"
        "Assign EVERY beat a concrete, unforgettable visual locked to the spoken line.\n"
        "HYBRID MEDIA MIX RULE (CRITICAL FOR 8-16 MIN EPISODES):\n"
        "- Mark ~40% of beats (concrete real-world actions, hands, laboratories, robotics, people reacting in moody light, clocks, nature/microscope motion) as media_preference: 'video'.\n"
        "- Mark ~60% of beats (internal neurology, abstract metaphors, impossible sci-fi visuals) as media_preference: 'ai_image'.\n\n"
        "STRICT QUALITY RULES:\n"
        "1. NEVER repeat a motif listed in BANNED MOTIFS (never show gears/clockwork twice, and avoid repeated close-up hands/palms!).\n"
        "2. BANNED CLICHES: wet empty slate rocks, sparklers, yoga/stretching, beaches/waves, Roman arches, pets, hikers, breakfast-in-bed ads, flat 3D CGI icons on white/gray backgrounds.\n"
        "3. In 'ai_image_prompt': NEVER include ANY machines/screens/oscilloscopes/monitors/dials/control panels with text or words intended to be printed! Describe pure organic/physical/geometric shapes (e.g., glowing wave line floating in dark glass, red padlock over teal neurons, blank circular glowing ring).\n"
        "4. Stock queries: 2-3 short concrete English words that actually exist on Pixabay Video.\n"
        "5. CALLOUT: Punchy 1-3 word uppercase badge ONLY on 1 or 2 peak beats ('' on all other beats).\n\n"
        "Return ONLY JSON object:\n"
        '{"beats": [{"beat_id": 1, "metaphor_concept": "...", "media_preference": "video", "ai_image_prompt": "...", "queries": ["q1", "q2", "q3"], "callout": ""}]}'
    )

    res, prov = _call_director_llm(prompt, agent_name=f"CinematicDirectorV43:{episode_code}:S{scene.get('scene_id')}")
    items = _extract_beats_list(res)
    if items and len(items) >= len(beats):
        logger.info("%s", f'  [OK][DirectorLLM] Planned {len(beats)} creative beats via {prov}')
        cleaned: List[Dict[str, Any]] = []
        for idx, b in enumerate(beats):
            it = items[idx]
            qs = it.get("queries") or [it.get("query", "science macro")]
            if isinstance(qs, str):
                qs = [qs]
            cleaned.append({
                "beat_id": b["beat_id"],
                "metaphor_concept": str(it.get("metaphor_concept") or b["text"][:80]),
                "media_preference": "video" if str(it.get("media_preference")).lower() == "video" else "ai_image",
                "ai_image_prompt": str(it.get("ai_image_prompt") or it.get("metaphor_concept") or b["text"][:100]),
                "queries": [str(x).strip() for x in qs if str(x).strip()][:3] or ["science macro"],
                "callout": str(it.get("callout") or "").strip()[:32],
                "director_source": prov,
            })
        cleaned = _enforce_hybrid_video_mix(cleaned, target_ratio=float(_BLUEPRINT["video_mix_target"]))
        cache_json.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2), encoding="utf-8")
        return cleaned

    logger.info("%s", f'  [ERROR][DirectorLLM] Failed to produce {len(beats)} beats (prov={prov}) -> using fallback!')
    fallback = []
    for idx, b in enumerate(beats):
        kws = [w for w in re.findall(r"[A-Za-z]{4,}", b["text"]) if w.lower() not in {"this", "that", "your", "with", "from", "just", "right", "same", "thing", "have", "does"}]
        q1 = " ".join(kws[:2]) if kws else "science dark"
        fallback.append({
            "beat_id": b["beat_id"],
            "metaphor_concept": b["text"][:90],
            "media_preference": "video" if idx % 2 == 0 else "ai_image",
            "ai_image_prompt": f"well-lit dark cinematic macro visual illustrating: {b['text'][:100]}",
            "queries": [q1, "microscope cells", "neural circuit"],
            "callout": str(scene.get("on_screen_text") or "")[:30] if idx == 0 else "",
            "director_source": "fallback",
        })
    return fallback


def _synthesize_scene_sfx_wav(out_wav: Path, scene_dur: float, cut_times: List[float], opening_thump: bool = True, thump_amp: float = 0.45) -> Path:
    sr = 44100
    n_samples = max(sr, int(round(scene_dur * sr)))
    buf = array.array("f", [0.0] * (n_samples * 2))
    if opening_thump:
        t_len = min(int(1.25 * sr), n_samples)
        phase = 0.0
        for i in range(t_len):
            t = i / sr
            phase += 2.0 * math.pi * max(36.0, 88.0 - 44.0 * t) / sr
            val = thump_amp * math.sin(phase) * math.exp(-2.8 * t) * min(1.0, t / 0.015)
            buf[i * 2] += val
            buf[i * 2 + 1] += val

    rng = random.Random(42)
    lp_l = lp_r = 0.0
    for ct in cut_times:
        w_dur = 0.34
        start_i = max(0, int(round((ct - w_dur * 0.55) * sr)))
        end_i = min(n_samples, start_i + int(round(w_dur * sr)))
        span = max(1, end_i - start_i)
        for j in range(span):
            u = j / span
            env = (math.sin(math.pi * u) ** 2) * 0.14
            alpha = 0.04 + 0.16 * math.sin(math.pi * u)
            lp_l += alpha * (rng.uniform(-1.0, 1.0) - lp_l)
            lp_r += alpha * (rng.uniform(-1.0, 1.0) - lp_r)
            idx = (start_i + j) * 2
            buf[idx] += lp_l * env * (1.0 - 0.35 * u)
            buf[idx + 1] += lp_r * env * (0.65 + 0.35 * u)

    pcm = array.array("h", [max(-32767, min(32767, int(v * 32767))) for v in buf])
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out_wav


def _save_scaled_overlay(img: Image.Image, out_png: Path, width: int, height: int) -> Path:
    if img.size != (width, height):
        img = img.resize((width, height), Image.Resampling.LANCZOS)
    img.save(out_png)
    return out_png


def _make_watermark_png(out_png: Path, width: int, height: int) -> Path:
    img = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    draw.rounded_rectangle((46, 38, 76, 68), radius=7, fill=(46, 230, 197, 215))
    draw.text((54, 41), "C", font=_load_font(20, bold=True), fill=(7, 27, 44, 255))
    draw.text((88, 42), "EXPLAINER  |  STRANGE BUT TRUE", font=_load_font(20, bold=True), fill=(226, 232, 240, 180))
    return _save_scaled_overlay(img, out_png, width, height)


def _make_callout_png(label: str, out_png: Path, width: int, height: int) -> Path:
    img = Image.new("RGBA", (1920, 1080), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    txt = label.strip().upper()[:34]
    f_lbl = _load_font(34, bold=True)
    bbox = draw.textbbox((0, 0), txt, font=f_lbl)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 28, 16
    x0, y0 = 64, 118
    x1, y1 = x0 + tw + pad_x * 2 + 10, y0 + th + pad_y * 2
    draw.rounded_rectangle((x0, y0, x1, y1), radius=10, fill=(7, 27, 44, 218))
    draw.rectangle((x0, y0 + 4, x0 + 7, y1 - 4), fill=(46, 230, 197, 255))
    draw.text((x0 + pad_x + 6, y0 + pad_y - 2), txt, font=f_lbl, fill=(236, 253, 245, 255))
    return _save_scaled_overlay(img, out_png, width, height)


def _make_subtitle_png(text: str, out_png: Path, width: int, height: int) -> Path:
    img = Image.new("RGBA", (1920, 170), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    f_sub = _load_font(36, bold=True)
    wrapped = textwrap.wrap(text.strip(), width=60)[:2]
    lines = wrapped or [""]
    line_h = 46
    max_w = max((draw.textbbox((0, 0), ln, font=f_sub)[2] - draw.textbbox((0, 0), ln, font=f_sub)[0]) for ln in lines)
    box_w = min(1680, max_w + 68)
    box_h = len(lines) * line_h + 30
    x0 = (1920 - box_w) // 2
    y0 = (170 - box_h) // 2
    draw.rounded_rectangle((x0, y0, x0 + box_w, y0 + box_h), radius=14, fill=(4, 15, 26, 214))
    draw.rectangle((x0 + 24, y0 + box_h - 4, x0 + box_w - 24, y0 + box_h), fill=(46, 230, 197, 235))
    for i, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=f_sub)
        tx = (1920 - (bb[2] - bb[0])) // 2
        ty = y0 + 13 + i * line_h
        draw.text((tx + 2, ty + 2), ln, font=f_sub, fill=(0, 0, 0, 195))
        draw.text((tx, ty), ln, font=f_sub, fill=(248, 250, 252, 255))
    return _save_scaled_overlay(img, out_png, width, int(round(170 * height / 1080)))


def render_cinematic_scene_v3(
    beat_shots: List[Dict[str, Any]],
    audio_mp3: Path,
    synced_words: List[Dict[str, Any]],
    duration_sec: float,
    out_mp4: Path,
    bgm_m4a: Optional[Path] = None,
    resolution: str = "1080p",
    thump_volume: float = 0.50,
    crf: int = 20,
) -> Path:
    ffmpeg_bin = find_ffmpeg()
    n = len(beat_shots)
    assert n >= 1
    W, H = (1280, 720) if resolution == "720p" else (1920, 1080)
    tail_pad = 0.45
    scene_dur = round(sum(float(b["duration"]) for b in beat_shots), 3)
    min_bdur = min(float(b["duration"]) for b in beat_shots)
    xfade_dur = round(min(0.16, min_bdur * 0.22), 2) if n > 1 else 0.0

    cut_times: List[float] = []
    acc = 0.0
    for i in range(n - 1):
        acc += float(beat_shots[i]["duration"])
        cut_times.append(acc)

    with tempfile.TemporaryDirectory(prefix="cinematic_v43_") as td:
        tdir = Path(td)
        wm_png = _make_watermark_png(tdir / "wm.png", W, H)
        caps = build_punctuated_captions(synced_words, duration_sec, tail_pad=tail_pad)
        cap_pngs = [(_make_subtitle_png(c["text"], tdir / f"cap_{i:02d}.png", W, H), c["start"], c["end"]) for i, c in enumerate(caps)]
        sfx_wav = _synthesize_scene_sfx_wav(tdir / "sfx.wav", scene_dur, cut_times, opening_thump=True, thump_amp=thump_volume)

        callout_pngs: List[Tuple[Path, float, float]] = []
        for idx, bs in enumerate(beat_shots):
            ct = str(bs.get("callout") or "").strip()
            if ct:
                c_st = round(float(bs["start"]) + 0.15, 2)
                c_en = round(min(float(bs["end"]) - 0.15, c_st + 2.8), 2)
                if c_en > c_st + 0.5:
                    callout_pngs.append((_make_callout_png(ct, tdir / f"call_{idx:02d}.png", W, H), c_st, c_en))

        cmd: List[str] = [ffmpeg_bin, "-y"]
        idx_cursor = 0
        clip_lens: List[float] = []

        for i, bs in enumerate(beat_shots):
            clen = float(bs["duration"]) + (xfade_dur if i < n - 1 else 0.0)
            clip_lens.append(clen)
            path, atype = Path(bs["path"]), str(bs["asset_type"])
            if atype == "video":
                cmd.extend(["-stream_loop", "-1", "-t", f"{clen + 0.15:.3f}", "-i", str(path)])
            else:
                cmd.extend(["-loop", "1", "-t", f"{clen + 0.15:.3f}", "-i", str(path)])
            idx_cursor += 1

        vo_idx = idx_cursor; cmd.extend(["-i", str(audio_mp3)]); idx_cursor += 1
        sfx_idx = idx_cursor; cmd.extend(["-i", str(sfx_wav)]); idx_cursor += 1
        bgm_idx = None
        if bgm_m4a and bgm_m4a.exists():
            bgm_idx = idx_cursor; cmd.extend(["-i", str(bgm_m4a)]); idx_cursor += 1
        wm_idx = idx_cursor; cmd.extend(["-i", str(wm_png)]); idx_cursor += 1

        call_entries: List[Tuple[int, float, float]] = []
        for cp, st, en in callout_pngs:
            cmd.extend(["-i", str(cp)]); call_entries.append((idx_cursor, st, en)); idx_cursor += 1

        cap_entries: List[Tuple[int, float, float]] = []
        for cp, st, en in cap_pngs:
            cmd.extend(["-i", str(cp)]); cap_entries.append((idx_cursor, st, en)); idx_cursor += 1

        vf: List[str] = []
        zw, zh = int(W * 1.12), int(H * 1.12)
        for i, bs in enumerate(beat_shots):
            clen = clip_lens[i]
            frames = max(30, int(round((clen + 0.06) * 30)))
            if bs["asset_type"] == "video":
                vf.append(
                    f"[{i}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
                    f"eq=contrast=1.08:saturation=0.90:brightness=-0.05,"
                    f"setsar=1,fps=30,trim=duration={clen:.3f},setpts=PTS-STARTPTS,settb=AVTB,format=yuv420p[v{i}]"
                )
            else:
                mode = i % 4
                if mode == 0:
                    zp = f"zoompan=z='min(zoom+0.0006,1.07)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps=30"
                elif mode == 1:
                    zp = f"zoompan=z='if(eq(on,1),1.07,max(zoom-0.0006,1.0))':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps=30"
                elif mode == 2:
                    zp = f"zoompan=z='1.06':d={frames}:x='(iw-iw/zoom)*(on/{frames})':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps=30"
                else:
                    zp = f"zoompan=z='1.06':d={frames}:x='(iw-iw/zoom)*(1-on/{frames})':y='ih/2-(ih/zoom/2)':s={W}x{H}:fps=30"
                vf.append(
                    f"[{i}:v]scale={zw}:{zh}:force_original_aspect_ratio=increase,crop={zw}:{zh},"
                    f"{zp},eq=contrast=1.05:saturation=1.06:brightness=0.04:gamma=1.22,"
                    f"format=yuv420p,noise=alls=2:allf=t,setsar=1,trim=duration={clen:.3f},setpts=PTS-STARTPTS,settb=AVTB[v{i}]"
                )

        if n == 1:
            cur_v = "[v0]"
        else:
            cur_v = "[v0]"
            cum_offset = 0.0
            transitions = ("fade", "fadeblack", "dissolve", "smoothleft")
            for i in range(1, n):
                cum_offset += float(beat_shots[i - 1]["duration"])
                nxt = f"[xf{i}]"
                vf.append(f"{cur_v}[v{i}]xfade=transition={transitions[(i - 1) % len(transitions)]}:duration={xfade_dur:.2f}:offset={cum_offset:.3f}{nxt}")
                cur_v = nxt

        fade_out_st = max(0.3, scene_dur - 0.35)
        vf.append(
            f"{cur_v}colorbalance=rs=-0.03:gs=0.02:bs=0.05:rm=-0.01:gm=0.01:bm=0.03,"
            f"vignette=PI/6.5,fade=t=in:st=0:d=0.22,fade=t=out:st={fade_out_st:.2f}:d=0.28[graded]"
        )
        cur_v = "[graded]"
        vf.append(f"{cur_v}[{wm_idx}:v]overlay=0:0[vwm]"); cur_v = "[vwm]"

        for ci, (c_idx, st, en) in enumerate(call_entries):
            nxt = f"[vcall{ci}]"
            vf.append(f"{cur_v}[{c_idx}:v]overlay=0:0:enable='between(t,{st:.2f},{en:.2f})'{nxt}")
            cur_v = nxt

        sub_y = int(round(875 * H / 1080))
        for ci, (c_idx, st, en) in enumerate(cap_entries):
            nxt = f"[vc{ci}]"
            vf.append(f"{cur_v}[{c_idx}:v]overlay=0:{sub_y}:enable='between(t,{st:.2f},{en:.2f})'{nxt}")
            cur_v = nxt

        if bgm_idx is not None:
            vf.append(f"[{vo_idx}:a]apad=pad_dur={tail_pad:.2f},volume=1.95[vo];[{sfx_idx}:a]volume=0.80[sx];[{bgm_idx}:a]volume=0.28[bg];[vo][sx][bg]amix=inputs=3:duration=first:dropout_transition=2[aout]")
        else:
            vf.append(f"[{vo_idx}:a]apad=pad_dur={tail_pad:.2f},volume=1.95[vo];[{sfx_idx}:a]volume=0.80[sx];[vo][sx]amix=inputs=2:duration=first:dropout_transition=1[aout]")

        cmd.extend([
            "-filter_complex", ";".join(vf),
            "-map", cur_v, "-map", "[aout]",
            "-t", f"{scene_dur:.2f}",
            "-c:v", "libx264", "-preset", "fast", "-crf", str(crf if resolution == "1080p" else max(crf + 2, 22)), "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart",
            str(out_mp4),
        ])
        res = subprocess.run(cmd, text=True, encoding="utf-8", errors="replace", capture_output=True)
        if res.returncode != 0 or not out_mp4.exists():
            raise RuntimeError(f"FFmpeg Cinematic V4.3 render failed: {(res.stderr or '')[-420:]}")
    return out_mp4


def _build_episode_qa_sheet(scene_mp4s: List[Path], out_jpg: Path, ffmpeg_bin: str) -> Optional[Path]:
    thumbs: List[Tuple[int, Image.Image, str]] = []
    with tempfile.TemporaryDirectory(prefix="cinematic_qa_") as td:
        tdir = Path(td)
        for i, mp4 in enumerate(scene_mp4s, 1):
            fp = tdir / f"s_{i:02d}.jpg"
            subprocess.run([ffmpeg_bin, "-y", "-ss", "2.5", "-i", str(mp4), "-vframes", "1", "-q:v", "3", str(fp)], text=True, encoding="utf-8", errors="replace", capture_output=True)
            if fp.exists():
                im = Image.open(fp)
                im.load()
                thumbs.append((i, im, mp4.stem))
    if not thumbs:
        return None
    _build_numbered_contact_sheet(thumbs, out_path=out_jpg, badge_pos="top_right")
    return out_jpg


def render_cinematic_episode(
    episode_code: str,
    log_cb: Optional[Callable[[str], None]] = None,
    resolution: str = "1080p",
    crf: int = 20,
) -> Dict[str, Any]:
    init_schema()
    ffmpeg_bin = find_ffmpeg()

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        logger.info("%s", f'[CinematicV4.3:{episode_code}] {msg}')

    ep_dir = EPISODES_OUT_DIR / episode_code
    script_p = ep_dir / "episode_script.json"
    if not script_p.exists():
        raise FileNotFoundError(f"السكريبت غير موجود لـ {episode_code}.")

    script = json.loads(script_p.read_text(encoding="utf-8"))
    scenes = script.get("scenes") or []
    if not scenes:
        raise ValueError("السكريبت لا يحتوي على مشاهد.")

    work_dir = ep_dir / f"cinematic_v4_{resolution}"
    work_dir.mkdir(parents=True, exist_ok=True)
    _update_episode_db(episode_code, status="rendering")
    _log(f"🚀 بدء Cinematic Mystery V4.3 Final للحلقة {episode_code} ({len(scenes)} مشاهد • {resolution} • Hard QA Gate + Hybrid Mix)...")

    used_ids: Set[int] = set()
    used_visuals: List[str] = []
    used_motifs: Dict[str, int] = {}
    stats: Dict[str, int] = {"qa_hard_rejects": 0, "nsfw_retries": 0, "typo_fallbacks": 0}
    scene_mp4s: List[Path] = []
    all_beat_durs: List[float] = []
    real_video_beats = 0
    ai_image_beats = 0
    total_dur = 0.0

    try:
        for idx, sc in enumerate(scenes, 1):
            sid = int(sc.get("scene_id") or idx)
            sdir = work_dir / f"scene_{sid:02d}"
            sdir.mkdir(parents=True, exist_ok=True)

            mp3_p = sdir / "voice.mp3"
            plan_p = sdir / "beats_visual_plan.json"
            scene_mp4 = sdir / f"scene_{sid:02d}_{resolution}.mp4"
            narration = str(sc.get("narration_en") or "")

            if scene_mp4.exists() and scene_mp4.stat().st_size > 150_000:
                try:
                    cached_mp4_dur = measure_media_duration(scene_mp4)
                    expected_min = (measure_media_duration(mp3_p) - 1.5) if (mp3_p.exists() and mp3_p.stat().st_size > 2048) else 2.0
                except Exception as _cache_exc:
                    _log(f"⚠️ تعذر التحقق من كاش المشهد {sid}: {_cache_exc}")
                    cached_mp4_dur = 0.0
                    expected_min = 9999.0
                if cached_mp4_dur >= max(2.0, expected_min):
                    _log(f"⚡ [{idx}/{len(scenes)}] تخطّي المشهد {sid} (ملف {resolution} جاهز في الكاش: {cached_mp4_dur:.1f}ث)")
                    scene_mp4s.append(scene_mp4)
                    total_dur += cached_mp4_dur
                    all_beat_durs.append(4.0)
                    if plan_p.exists():
                        try:
                            cached_plan = json.loads(plan_p.read_text(encoding="utf-8"))
                            if isinstance(cached_plan, list):
                                for vp in cached_plan:
                                    mc = str(vp.get("metaphor_concept") or "").strip()
                                    if mc:
                                        used_visuals.append(mc)
                                        for m in _detect_motifs(mc):
                                            used_motifs[m] = used_motifs.get(m, 0) + 1
                                    if vp.get("media_preference") == "stock_video":
                                        real_video_beats += 1
                                    else:
                                        ai_image_beats += 1
                        except Exception:
                            pass
                    continue

            _log(f"🎙️ [{idx}/{len(scenes)}] الصوت وتوقيت الجُمل للمشهد {sid}: {sc.get('chapter_label', '')}...")
            _, dur, raw_timings = synthesize_english_scene_audio_with_timings(narration, mp3_p, playlist_key="strange_but_true")
            synced_words = align_punctuated_words(narration, raw_timings, dur)
            beats = segment_into_timed_beats(synced_words, dur, tail_pad=0.45)
            total_dur += sum(b["duration"] for b in beats)

            _log(f"🧠 [{idx}/{len(scenes)}] خطة بصرية هجينة لـ {len(beats)} جُمل (منع تكرار الرموز)...")
            visual_plan = plan_creative_beat_visuals(episode_code, sc, beats, plan_p, used_visuals, used_motifs)

            beat_shots: List[Dict[str, Any]] = []
            for b, vp in zip(beats, visual_plan):
                asset_p, atype, provider, summary = acquire_creative_cinematic_shot(
                    spoken_phrase=b["text"],
                    metaphor_concept=vp["metaphor_concept"],
                    ai_image_prompt=vp.get("ai_image_prompt", ""),
                    stock_queries=vp["queries"],
                    media_preference=vp.get("media_preference", "ai_image"),
                    shot_stem=sdir / f"beat_{b['beat_id']:02d}",
                    used_ids=used_ids,
                    avoid_visuals=used_visuals,
                    stats=stats,
                )
                used_visuals.append(summary or vp["metaphor_concept"][:30])
                for m_name in _detect_motifs(f"{vp['metaphor_concept']} {vp.get('ai_image_prompt', '')} {summary} {provider}"):
                    used_motifs[m_name] = used_motifs.get(m_name, 0) + 1
                all_beat_durs.append(float(b["duration"]))
                if atype == "video":
                    real_video_beats += 1
                else:
                    ai_image_beats += 1
                _log(f"   🎬 جملة {b['beat_id']}/{len(beats)} [{b['start']:.1f}s–{b['end']:.1f}s] ({atype}): {provider}")
                beat_shots.append({**b, "path": str(asset_p), "asset_type": atype, "callout": vp.get("callout", "")})

            _log(f"🎞️ [{idx}/{len(scenes)}] مونتاج المشهد {sid} (zoom 1.07 + grain خفيف + Whoosh)...")
            render_cinematic_scene_v3(
                beat_shots=beat_shots, audio_mp3=mp3_p, synced_words=synced_words,
                duration_sec=dur, out_mp4=scene_mp4, bgm_m4a=None, resolution=resolution,
                thump_volume=0.50 if idx == 1 else 0.22,
                crf=crf,
            )
            scene_mp4s.append(scene_mp4)

        _log("🧩 تجميع الحلقة الكاملة ودمج Dm Space Drone المتصل...")
        concat_file = work_dir / "concat_list.txt"
        concat_file.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in scene_mp4s) + "\n", encoding="utf-8")
        raw_master = work_dir / f"{episode_code}_raw_{resolution}.mp4"
        final_mp4 = ep_dir / f"{episode_code}_{resolution}_CINEMATIC_V4_FINAL.mp4"

        res_cat = subprocess.run(
            [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file), "-c:v", "libx264", "-preset", "fast", "-crf", str(crf if resolution == "1080p" else max(crf + 2, 22)), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", str(raw_master)],
            text=True, encoding="utf-8", errors="replace", capture_output=True,
        )
        if res_cat.returncode != 0 or not raw_master.exists():
            raise RuntimeError(f"FFmpeg concat failed: {(res_cat.stderr or '')[-320:]}")

        bgm_m4a = work_dir / f"{episode_code}_continuous_bgm.m4a"
        generate_playlist_bgm(total_dur, "strange_but_true", bgm_m4a)

        res_mix = subprocess.run(
            [ffmpeg_bin, "-y", "-i", str(raw_master), "-i", str(bgm_m4a), "-filter_complex", "[0:a]volume=1.05[v];[1:a]volume=0.28[b];[v][b]amix=inputs=2:duration=first:dropout_transition=2[aout]", "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-movflags", "+faststart", str(final_mp4)],
            text=True, encoding="utf-8", errors="replace", capture_output=True,
        )
        if res_mix.returncode != 0 or not final_mp4.exists():
            raise RuntimeError(f"FFmpeg BGM mix failed: {(res_mix.stderr or '')[-260:]}")

        qa_sheet = _build_episode_qa_sheet(scene_mp4s, ep_dir / f"{episode_code}_QA_CONTACT_SHEET.jpg", ffmpeg_bin)
        total_beats = max(1, real_video_beats + ai_image_beats)
        video_pct = round(100.0 * real_video_beats / total_beats, 1)
        repeated_motifs = {k: v for k, v in used_motifs.items() if (k in ("glowing brain", "hand/palm macro") and v > 2) or (k not in ("glowing brain", "hand/palm macro") and v > 1)}
        max_b = round(max(all_beat_durs), 2) if all_beat_durs else 0.0
        min_b = round(min(all_beat_durs), 2) if all_beat_durs else 0.0
        size_mb = round(final_mp4.stat().st_size / (1024 * 1024), 2)

        qc_report = {
            "episode_code": episode_code,
            "engine_version": "CinematicExplainer_V4.4_Longform",
            "duration_sec": round(total_dur, 1),
            "size_mb": size_mb,
            "total_beats": total_beats,
            "real_video_beats": real_video_beats,
            "ai_image_beats": ai_image_beats,
            "real_video_ratio_pct": video_pct,
            "min_beat_dur_sec": min_b,
            "max_beat_dur_sec": max_b,
            "qa_hard_rejects": stats["qa_hard_rejects"],
            "typo_fallbacks_to_stock": stats["typo_fallbacks"],
            "nsfw_soften_retries": stats["nsfw_retries"],
            "repeated_motifs": repeated_motifs,
            "video_path": str(final_mp4.relative_to(ROOT)),
            "qa_sheet": str(qa_sheet.relative_to(ROOT)) if qa_sheet else None,
            "approved_future_durations": _BLUEPRINT,
        }
        qc_path = ep_dir / f"{episode_code}_QC_REPORT.json"
        qc_path.write_text(json.dumps(qc_report, ensure_ascii=False, indent=2), encoding="utf-8")

        try:
            record_episode_memory("explainer_1080p", episode_code, title=str(script.get("final_title_en") or episode_code), hook_text=str(script.get("hook_en") or ""), critic_score=float(script.get("critic_score") or 0), metrics={"duration_sec": round(total_dur, 1), "size_mb": size_mb, "video_pct": video_pct}, lesson_summary="Cinematic V4.3 completed with Tool-Level Error Recovery")
        except Exception:
            pass
        note_txt = f"Cinematic Mystery V4.3 Final ({resolution}) جاهز ({total_dur:.0f} ث • {size_mb} MB • Video {video_pct}% • MaxBeat {max_b}s)"
        _update_episode_db(episode_code, status="ready", video_path=str(final_mp4.relative_to(ROOT)), notes=note_txt)
        _log(f"🎉 اكتمل {final_mp4.name} ({total_dur:.0f} ث • {size_mb} MB) | تقرير الجودة: {qc_path.name}")
        return qc_report
    except Exception as exc:
        _update_episode_db(episode_code, status="failed", notes=f"خطأ Cinematic V4.3: {str(exc)[:240]}")
        _log(f"❌ فشل محرك Cinematic V4.3: {str(exc)[:260]}")
        raise


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", type=str, default="CUR-ST-001")
    ap.add_argument("--res", type=str, default="1080p", choices=["720p", "1080p"])
    ap.add_argument("--crf", type=int, default=20)
    args = ap.parse_args()
    logger.info("%s", json.dumps(render_cinematic_episode(args.episode, resolution=args.res, crf=args.crf), ensure_ascii=False, indent=2))
