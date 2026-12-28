"""Explainer V3 Multi-Shot AI Visual Engine: Gemini Image/Nano-Banana -> Pollinations Fallback + 30fps FFmpeg Motion."""
from __future__ import annotations

import base64
import os
import subprocess
import time
import urllib.parse
from pathlib import Path
from typing import List, Tuple

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT / ".env", override=True)

PLAYLIST_STYLE_PROMPTS = {
    "what_if": (
        "Kurzgesagt In a Nutshell style flat vector editorial illustration, "
        "rich layered geometric shapes with crisp 2-tone cel shading, "
        "vibrant coral orange (#FF7A3D), electric sky blue (#38BDF8), solar yellow (#FDE047) on deep cosmic indigo (#1E1442), "
        "cinematic wide 16:9 composition, clean modern science YouTube aesthetic, ultra crisp, NO text, NO letters, NO watermark"
    ),
    "drawn_simply": (
        "100SekundenPhysik and MinutePhysics style hand-drawn explainer illustration on warm cream sketchbook paper (#FFF6E5), "
        "clean black ink pen lines (#1E1442) with warm coral orange (#FF7A3D) marker highlights, "
        "minimalist charming science whiteboard sketch, wide 16:9 composition, NO text, NO letters, NO watermark"
    ),
    "strange_but_true": (
        "Cinematic style cinematic dark mystery 3D digital art, "
        "deep space navy (#071B2C) atmosphere with glowing electric teal (#2EE6C5) volumetric light beams, "
        "dramatic sci-fi lighting, ultra detailed editorial realism, wide 16:9 composition, NO text, NO letters, NO watermark"
    ),
}

GEMINI_IMAGE_MODELS = (
    "gemini-2.5-flash-image",
    "gemini-3.1-flash-image-preview",
    "gemini-3.1-flash-image",
    "gemini-3.1-flash-lite-image",
    "gemini-nano-banana-3",
    "gemini-nano-banana-2.1",
    "nano-banana-pro-preview",
    "gemini-3-pro-image-preview",
    "gemini-3-pro-image",
)


def _is_valid_image(data: bytes) -> bool:
    if not data or len(data) < 15000:
        return False
    return data.startswith(b"\x89PNG") or data.startswith(b"\xff\xd8\xff") or data[:4] == b"RIFF"


def _try_gemini_image(prompt: str, api_key: str) -> Tuple[bytes | None, str]:
    last_err = ""
    for model in GEMINI_IMAGE_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        payload = {
            "contents": [{"parts": [{"text": f"Generate a 16:9 widescreen illustration: {prompt}"}]}],
            "generationConfig": {"responseModalities": ["IMAGE"]},
        }
        try:
            r = httpx.post(url, json=payload, timeout=75.0)
            if r.status_code == 200:
                cands = r.json().get("candidates") or []
                parts = ((cands[0].get("content") or {}).get("parts") or []) if cands else []
                for p in parts:
                    inline = p.get("inlineData") or p.get("inline_data") or {}
                    if inline.get("data"):
                        raw = base64.b64decode(inline["data"])
                        if _is_valid_image(raw):
                            return raw, f"Gemini/{model}"
            elif r.status_code in (429, 503):
                last_err = f"{model}:{r.status_code}"
                time.sleep(2.0)
        except Exception as exc:
            last_err = f"{model}:{str(exc)[:40]}"
    return None, last_err


def _try_pollinations(prompt: str, seed: int = 42) -> Tuple[bytes | None, str]:
    encoded = urllib.parse.quote(prompt, safe="")
    url = f"https://image.pollinations.ai/prompt/{encoded}?width=1280&height=720&nologo=true&seed={seed}"
    for attempt in range(2):
        try:
            r = httpx.get(
                url,
                headers={"User-Agent": "Mozilla/5.0"},
                follow_redirects=True,
                timeout=90.0,
            )
            if r.status_code == 200 and _is_valid_image(r.content):
                return r.content, "Pollinations/1280x720"
        except Exception:
            time.sleep(2.0 * (attempt + 1))
    return None, "pollinations_failed"


def generate_shot_image(
    shot_prompt: str,
    playlist_key: str,
    out_path: Path,
    seed: int = 101,
) -> Tuple[Path, str]:
    """Generates one 16:9 competitor-grade illustration using Gemini Image -> Pollinations fallback."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists() and out_path.stat().st_size > 15000:
        return out_path, "cached"

    style = PLAYLIST_STYLE_PROMPTS.get(playlist_key, PLAYLIST_STYLE_PROMPTS["what_if"])
    full_prompt = f"{shot_prompt}. {style}"
    gem_key = (os.getenv("GEMINI_API_KEY") or "").strip()

    if gem_key:
        raw, label = _try_gemini_image(full_prompt, gem_key)
        if raw:
            out_path.write_bytes(raw)
            return out_path, label

    raw, label = _try_pollinations(full_prompt, seed=seed)
    if raw:
        out_path.write_bytes(raw)
        return out_path, label

    raise RuntimeError(f"فشل توليد صورة اللقطة ({label}): {shot_prompt[:80]}")


def render_multishot_scene_mp4(
    shot_images: List[Path],
    audio_mp3: Path,
    duration_sec: float,
    out_mp4: Path,
    ffmpeg_bin: str,
    bgm_m4a: Path | None = None,
) -> Path:
    """Animates multiple 16:9 shots with 30fps Ken Burns motion + xfade transitions + audio."""
    n = len(shot_images)
    assert n >= 1, "At least 1 shot image is required"
    xfade_dur = 0.55 if n > 1 else 0.0
    shot_dur = (duration_sec + xfade_dur * (n - 1)) / n
    frames = max(30, int(round(shot_dur * 30)))

    cmd: List[str] = [ffmpeg_bin, "-y"]
    for img in shot_images:
        cmd.extend(["-loop", "1", "-t", f"{shot_dur:.3f}", "-i", str(img)])
    cmd.extend(["-i", str(audio_mp3)])
    if bgm_m4a and bgm_m4a.exists():
        cmd.extend(["-i", str(bgm_m4a)])

    v_filters: List[str] = []
    for i in range(n):
        if i % 3 == 0:
            zp = f"zoompan=z='min(zoom+0.0007,1.12)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080:fps=30"
        elif i % 3 == 1:
            zp = f"zoompan=z='if(eq(on,1),1.12,max(zoom-0.0007,1.0))':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=1920x1080:fps=30"
        else:
            zp = f"zoompan=z='1.10':d={frames}:x='(iw-iw/zoom)*(on/{frames})':y='ih/2-(ih/zoom/2)':s=1920x1080:fps=30"
        v_filters.append(
            f"[{i}:v]scale=2400:1350:force_original_aspect_ratio=increase,crop=2400:1350,{zp},settb=AVTB,fps=30,format=yuv420p[v{i}]"
        )

    if n == 1:
        v_out = "[v0]"
    else:
        cur = "[v0]"
        for i in range(1, n):
            offset = max(0.2, i * (shot_dur - xfade_dur))
            nxt = f"[xf{i}]"
            v_filters.append(f"{cur}[v{i}]xfade=transition=fade:duration={xfade_dur:.2f}:offset={offset:.3f}{nxt}")
            cur = nxt
        v_out = cur

    a_idx = n
    if bgm_m4a and bgm_m4a.exists():
        b_idx = n + 1
        v_filters.append(f"[{a_idx}:a]volume=1.85[va];[{b_idx}:a]volume=0.22[ba];[va][ba]amix=inputs=2:duration=first:dropout_transition=1[aout]")
        a_map = "[aout]"
    else:
        a_map = f"{a_idx}:a:0"

    cmd.extend([
        "-filter_complex", ";".join(v_filters),
        "-map", v_out,
        "-map", a_map,
        "-t", f"{duration_sec + 0.15:.2f}",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
        "-movflags", "+faststart",
        str(out_mp4),
    ])
    res = subprocess.run(cmd, text=True, capture_output=True)
    if res.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"FFmpeg V3 render failed: {(res.stderr or '')[-360:]}")
    return out_mp4
