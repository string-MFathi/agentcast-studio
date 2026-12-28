"""Explainer Pro Thumbnail Studio V2: Competitor-Grade Thumbnails (A/B) matching 100SekundenPhysik & Cinematic Mystery."""
from __future__ import annotations

import argparse
import inspect
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", override=True)

from src.explainer.cf_image_gen import generate_cloudflare_flux_image, is_cloudflare_configured
from src.explainer.explainer_brain import EPISODES_OUT_DIR, call_explainer_llm
from src.explainer.whiteboard_explainer_engine import (
    ACCENT_ORANGE,
    ACCENT_RED,
    INK_DARK,
    _draw_explainer_mascot,
    _draw_sketch_vignette,
    _load_font,
    _pick_vignette_subject,
    _sketch_arrow,
)

W, H = 1280, 720


def _load_heavy_display_font(size: int) -> ImageFont.FreeTypeFont:
    """Loads ultra-bold chunky display typography matching 100SekundenPhysik & Cinematic Mystery."""
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Black.ttf",
        "/System/Library/Fonts/Supplemental/Impact.ttf",
        "/Library/Fonts/Arial Black.ttf",
        "/System/Library/Fonts/Supplemental/DIN Condensed Bold.ttf",
        "/System/Library/Fonts/HelveticaNeue.ttc",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    ]
    for fp in candidates:
        p = Path(fp)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except Exception:
                continue
    return _load_font(size, "bold")


def _wrap_lines(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> List[str]:
    words = (text or "").split()
    if not words:
        return []
    lines: List[str] = []
    cur = words[0]
    for w in words[1:]:
        cand = f"{cur} {w}"
        bb = draw.textbbox((0, 0), cand, font=font)
        if (bb[2] - bb[0]) <= max_w:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def _draw_stroked_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    x: float,
    y: float,
    font: ImageFont.FreeTypeFont,
    fill: Tuple[int, int, int],
    stroke_fill: Tuple[int, int, int] = (0, 0, 0),
    stroke_w: int = 10,
    shadow_offset: Tuple[int, int] = (6, 8),
) -> None:
    if shadow_offset != (0, 0):
        draw.text(
            (x + shadow_offset[0], y + shadow_offset[1]),
            text,
            font=font,
            fill=(0, 0, 0),
            stroke_width=stroke_w,
            stroke_fill=(0, 0, 0),
        )
    draw.text((x, y), text, font=font, fill=fill, stroke_width=stroke_w, stroke_fill=stroke_fill)


def _draw_chunky_top_headline(
    draw: ImageDraw.ImageDraw,
    text: str,
    y_center: int,
    max_w: int = 1160,
    base_fill: Tuple[int, int, int] = (18, 22, 32),
    highlight_last_color: Optional[Tuple[int, int, int]] = None,
) -> None:
    """Draws ultra-bold 100SekundenPhysik-style centered top headline with optional accent keyword."""
    clean = " ".join((text or "").split()).strip()
    if not clean:
        return
    fsize = 116 if len(clean) <= 11 else (98 if len(clean) <= 17 else (82 if len(clean) <= 24 else 68))
    font = _load_heavy_display_font(fsize)
    while fsize > 54:
        bb = draw.textbbox((0, 0), clean, font=font, stroke_width=2)
        if (bb[2] - bb[0]) <= max_w:
            break
        fsize -= 6
        font = _load_heavy_display_font(fsize)

    words = clean.split()
    bb_all = draw.textbbox((0, 0), clean, font=font, stroke_width=2)
    total_w = bb_all[2] - bb_all[0]
    total_h = bb_all[3] - bb_all[1]
    x = (W - total_w) * 0.5
    y = y_center - total_h * 0.5 - bb_all[1]

    if highlight_last_color and len(words) >= 2:
        prefix = " ".join(words[:-1]) + " "
        last_w = words[-1]
        draw.text((x, y), prefix, font=font, fill=base_fill, stroke_width=2, stroke_fill=base_fill)
        pw = draw.textbbox((0, 0), prefix, font=font, stroke_width=2)[2]
        draw.text((x + pw, y), last_w, font=font, fill=highlight_last_color, stroke_width=2, stroke_fill=highlight_last_color)
    else:
        draw.text((x, y), clean, font=font, fill=base_fill, stroke_width=2, stroke_fill=base_fill)


def _extract_clean_whiteboard_art(raw_path: Path, max_w: int, max_h: int) -> Tuple[np.ndarray, np.ndarray]:
    """Extracts crisp black ink + vivid orange/red accents from a whiteboard FLUX image,
    auto-trimming empty margins and eliminating ANY grey/white background residue.
    """
    im = Image.open(raw_path).convert("RGB")
    im = ImageEnhance.Contrast(im).enhance(1.30)
    im = ImageEnhance.Color(im).enhance(1.35)
    im = ImageEnhance.Sharpness(im).enhance(1.35)
    arr = np.array(im, dtype=np.uint8)

    # Trim outer 2% border safety
    hh, ww = arr.shape[:2]
    m_x, m_y = max(4, int(ww * 0.02)), max(4, int(hh * 0.02))
    arr = arr[m_y : hh - m_y, m_x : ww - m_x]

    # Identify real drawing pixels (dark ink OR vivid color saturation, excluding white/light paper)
    r = arr[:, :, 0].astype(np.float32)
    g = arr[:, :, 1].astype(np.float32)
    b = arr[:, :, 2].astype(np.float32)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)

    is_ink = (lum < 218.0) | (sat > 38.0)
    # Remove isolated noise specks
    mask_u8 = (is_ink.astype(np.uint8) * 255)
    ys, xs = np.where(mask_u8 > 0)
    if len(xs) > 40 and len(ys) > 40:
        x0, x1 = max(0, int(xs.min()) - 8), min(arr.shape[1], int(xs.max()) + 8)
        y0, y1 = max(0, int(ys.min()) - 8), min(arr.shape[0], int(ys.max()) + 8)
        arr = arr[y0:y1, x0:x1]
        lum = lum[y0:y1, x0:x1]
        sat = sat[y0:y1, x0:x1]

    # Soft high-contrast alpha: pure white (>238 low-sat) -> 0, dark ink or saturated accents -> 1
    ink_alpha = np.clip((238.0 - lum) / 55.0, 0.0, 1.0)
    color_alpha = np.clip((sat - 24.0) / 38.0, 0.0, 1.0)
    alpha = np.maximum(ink_alpha, color_alpha)
    alpha[alpha < 0.12] = 0.0

    # Deepen dark neutral strokes so black ink is crisp charcoal
    dark_neutral = (lum < 155.0) & (sat < 30.0)
    out_rgb = arr.copy()
    out_rgb[dark_neutral] = np.clip(out_rgb[dark_neutral].astype(np.float32) * 0.55, 10, 45).astype(np.uint8)

    # Scale cleanly to dominate the thumbnail frame
    ah, aw = out_rgb.shape[:2]
    scale = min(max_w / max(1, aw), max_h / max(1, ah))
    nw, nh = max(1, int(round(aw * scale))), max(1, int(round(ah * scale)))
    rgb_res = cv2.resize(out_rgb, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC)
    a_res = cv2.resize(alpha.astype(np.float32), (nw, nh), interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_CUBIC)
    return rgb_res, np.clip(a_res, 0.0, 1.0)


def _plan_thumbnail_concepts(episode_code: str, script: Dict[str, Any], pkey: str, cache_p: Path) -> Dict[str, Any]:
    if cache_p.exists():
        try:
            d = json.loads(cache_p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and d.get("hook_a") and d.get("hook_b"):
                return d
        except Exception:
            pass

    ep_title = str(script.get("final_title_en") or episode_code)
    hook = str(script.get("hook_en") or "")
    scenes = script.get("scenes") or []
    summary = " | ".join(f"{s.get('chapter_label', '')}: {str(s.get('narration_en') or '')[:95]}" for s in scenes[:5])

    if pkey == "drawn_simply":
        style_guide = (
            "Channel visual benchmark: 100SekundenPhysik (massive 1M+ view whiteboard thumbnails).\n"
            "- Variant A (`hook_a`): 1 to 2 explosive words (like 'IMPOSSIBLE!', 'CAUGHT!', 'IT WORKS!', 'BROKEN!') paired with ONE big funny/dramatic black-ink cartoon drawing on PURE WHITE #FFFFFF background featuring an expressive white round-headed stickman character reacting with shock/excitement to a giant iconic object/paradox from the episode + ONE bold orange/red focal element.\n"
            "- Variant B (`hook_b`): A short 2 to 4 word curiosity trigger (like 'HOW DOES THIS WORK?', 'WHY PI APPEARS?', 'INFINITE LOOPHOLE?') paired with a DIFFERENT iconic visual metaphor (e.g., giant hourglass, bursting machine, towering impossible stack, or shocked stickman holding a glowing orange/red symbol) on clean whiteboard.\n"
            "- CRITICAL FOR `flux_prompt_a` & `flux_prompt_b`: Describe ONE big bold central cartoon ink drawing with thick black hand-drawn outlines on a PURE SOLID WHITE #FFFFFF background, large expressive stickman character + huge dramatic central prop, 1 vivid orange or red accent, ZERO text, ZERO letters, ZERO numbers, ZERO frames, ZERO grey borders."
        )
    else:
        style_guide = (
            "Channel visual benchmark: Cinematic Mystery cinematic mystery thumbnails (1.5M–4M+ views).\n"
            "- Variant A (`hook_a`): 2 to 3 ultra-punchy uppercase words (like 'WHAT IS THIS?', 'BENEATH THE ICE', 'IMPOSSIBLE SIZE') paired with a hyper-dramatic photorealistic 8K mystery focal object in the center-right (space, deep ocean, glowing crater, cosmic anomaly) so our circular zoom magnifier & yellow arrow highlight the mystery.\n"
            "- Variant B (`hook_b`): 2 to 4 explosive revelation words (like 'IT GOT WORSE', 'NOT HUMAN?', 'THE REAL SCALE') paired with a breathtaking high-contrast fiery orange vs deep blue cosmic/science shock scene.\n"
            "- CRITICAL FOR `flux_prompt_a` & `flux_prompt_b`: Ultra-cinematic 8K photorealistic documentary visual, dramatic rim lighting, extreme scale & contrast, wide horizontal composition, ZERO text, ZERO letters, ZERO watermarks."
        )

    prompt = (
        f"You are a World-Class YouTube Thumbnail Creative Director for 'Explainer'.\n"
        f"Episode Title: {ep_title}\nHook: {hook}\nContent: {summary}\n\n"
        f"{style_guide}\n\n"
        "CRITICAL RULE: Thumbnail text (`hook_a`, `hook_b`) must NEVER repeat the full video title — keep it 1 to 4 explosive curiosity words!\n"
        'Return ONLY valid JSON: {"hook_a":"...","hook_b":"...","flux_prompt_a":"...","flux_prompt_b":"...","vignette_subject":"..."}'
    )
    try:
        res, _ = call_explainer_llm(prompt, agent_name=f"ThumbDirector:{episode_code}", expect_json=True, temperature=0.55, max_tokens=1000)
        plan = res if isinstance(res, dict) else {}
    except Exception:
        plan = {}

    words = [w for w in ep_title.replace("?", "").split() if len(w) > 2][:2]
    fallback_hook = " ".join(words).upper() or "IMPOSSIBLE!"
    out = {
        "hook_a": str(plan.get("hook_a") or fallback_hook).strip()[:26],
        "hook_b": str(plan.get("hook_b") or ("HOW IS THIS REAL?" if pkey == "drawn_simply" else "WHAT IS THIS?")).strip()[:30],
        "flux_prompt_a": str(plan.get("flux_prompt_a") or f"Expressive shocked round-headed stickman cartoon character standing beside a giant glowing orange visual paradox representing {ep_title}").strip(),
        "flux_prompt_b": str(plan.get("flux_prompt_b") or f"Clever minimalist cartoon stickman pulling a giant glowing red-orange lever connected to an impossible scientific machine for {ep_title}").strip(),
        "vignette_subject": str(plan.get("vignette_subject") or _pick_vignette_subject(f"{ep_title} {hook}")).strip(),
    }
    cache_p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def _try_flux(prompt: str, out_jpg: Path, force: bool = False) -> Optional[Path]:
    if force and out_jpg.exists():
        out_jpg.unlink(missing_ok=True)
    if out_jpg.exists() and out_jpg.stat().st_size > 8192:
        return out_jpg
    if not is_cloudflare_configured():
        return None
    try:
        sig = inspect.signature(generate_cloudflare_flux_image)
        kwargs: Dict[str, Any] = {}
        if "steps" in sig.parameters:
            kwargs["steps"] = 6
        if "target_size" in sig.parameters:
            kwargs["target_size"] = (W, H)
        res = generate_cloudflare_flux_image(prompt, out_jpg, **kwargs)
        if out_jpg.exists() and out_jpg.stat().st_size > 8192:
            return out_jpg
        if isinstance(res, tuple) and res[0] and Path(res[0]).exists():
            return Path(res[0])
        if isinstance(res, Path) and res.exists():
            return res
    except Exception as exc:
        print(f"  [WARN][ThumbStudio] FLUX skipped ({str(exc)[:90]}) — using local visual fallback.", flush=True)
    return None


def _extract_hero_frame_from_episode(ep_dir: Path, frac: float = 0.28) -> Optional[Image.Image]:
    cands = sorted(ep_dir.glob("*_FINAL.mp4")) + sorted(ep_dir.rglob("scene_*.mp4"))
    for mp4 in cands:
        cap = cv2.VideoCapture(str(mp4))
        nf = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if nf > 10:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(nf * frac))
            ok, bgr = cap.read()
            cap.release()
            if ok and bgr is not None:
                return Image.fromarray(bgr[:, :, ::-1]).resize((W, H), Image.Resampling.LANCZOS)
        cap.release()
    jpgs = [p for p in ep_dir.rglob("*.jpg") if "THUMB" not in p.name and "QA" not in p.name]
    if jpgs:
        idx = min(len(jpgs) - 1, max(0, int(len(jpgs) * frac)))
        try:
            return Image.open(jpgs[idx]).convert("RGB").resize((W, H), Image.Resampling.LANCZOS)
        except Exception:
            pass
    return None


def _build_drawn_thumb_a(plan: Dict[str, Any], ep_dir: Path, out_jpg: Path, force: bool = False) -> Path:
    """100SekundenPhysik Style A: Pure crisp white canvas, massive chunky black headline, giant bold cartoon ink gag."""
    canvas = np.full((H, W, 3), 255, dtype=np.uint8)
    raw_flux = _try_flux(
        f"Bold minimalist hand-drawn 2D cartoon illustration on PURE SOLID #FFFFFF WHITE background, "
        f"100SekundenPhysik YouTube thumbnail style, very thick black marker ink outlines, big expressive round-headed white stickman character reacting dramatically, "
        f"ONE vivid bright orange-red highlight: {plan['flux_prompt_a']}. "
        f"Large subject filling the center, completely pure solid white background, flat 2D vector ink art, ZERO text, ZERO letters, ZERO numbers, ZERO shading boxes, ZERO borders.",
        ep_dir / "thumbnails" / "_raw_drawn_a.jpg",
        force=force,
    )
    if raw_flux is not None:
        ink_rgb, ink_a = _extract_clean_whiteboard_art(raw_flux, 1080, 520)
        ih, iw = ink_rgb.shape[:2]
        x0 = (W - iw) // 2
        y0 = 178 + (512 - ih) // 2
        roi = canvas[y0 : y0 + ih, x0 : x0 + iw].astype(np.float32)
        a = ink_a[:, :, None]
        canvas[y0 : y0 + ih, x0 : x0 + iw] = np.clip(roi * (1.0 - a) + ink_rgb.astype(np.float32) * a, 0, 255).astype(np.uint8)
    else:
        _draw_sketch_vignette(canvas, plan["vignette_subject"], W * 0.45, H * 0.62, 820, 430, 1.0, 0.5, 5, 19, 0)
        _draw_explainer_mascot(canvas, W * 0.80, H * 0.68, 1.45, "amazed_surprised", 0.0, 0)

    pil = Image.fromarray(canvas, mode="RGB")
    draw = ImageDraw.Draw(pil)
    _draw_chunky_top_headline(draw, plan["hook_a"], y_center=88, max_w=1180, base_fill=(18, 22, 32))
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    pil.save(out_jpg, format="JPEG", quality=94)
    return out_jpg


def _build_drawn_thumb_b(plan: Dict[str, Any], ep_dir: Path, out_jpg: Path, force: bool = False) -> Path:
    """Explainer Brand Style B: Warm cream whiteboard (#FFF6E5) + subtle grid + bold orange-accent question + huge paradox art + curved arrow."""
    canvas = np.full((H, W, 3), (255, 246, 229), dtype=np.uint8)
    for x in range(0, W, 64):
        cv2.line(canvas, (x, 155), (x, H), (239, 228, 208), 1)
    for y in range(155, H, 64):
        cv2.line(canvas, (0, y), (W, y), (239, 228, 208), 1)

    raw_flux = _try_flux(
        f"Clean bold minimalist 2D cartoon ink drawing on PURE SOLID #FFFFFF WHITE background, "
        f"100SekundenPhysik educational YouTube thumbnail art, thick crisp black ink outlines with one bright orange #FF7A00 or crimson red #E63946 highlight: "
        f"{plan['flux_prompt_b']}. Huge clear centered silhouette, pure solid white background, ZERO text, ZERO letters, ZERO numbers, ZERO frames, ZERO grey background.",
        ep_dir / "thumbnails" / "_raw_drawn_b.jpg",
        force=force,
    )
    if raw_flux is not None:
        ink_rgb, ink_a = _extract_clean_whiteboard_art(raw_flux, 1060, 500)
        ih, iw = ink_rgb.shape[:2]
        x0 = (W - iw) // 2
        y0 = 185 + (505 - ih) // 2
        roi = canvas[y0 : y0 + ih, x0 : x0 + iw].astype(np.float32)
        a = ink_a[:, :, None]
        canvas[y0 : y0 + ih, x0 : x0 + iw] = np.clip(roi * (1.0 - a) + ink_rgb.astype(np.float32) * a, 0, 255).astype(np.uint8)
    else:
        _draw_sketch_vignette(canvas, plan["vignette_subject"], W * 0.50, H * 0.62, 820, 420, 1.0, 1.2, 5, 43, 0)

    # Dynamic hand-drawn pointer arrow from upper-right headline down toward the focal paradox
    _sketch_arrow(canvas, (W * 0.84, H * 0.24), (W * 0.67, H * 0.43), 1.0, ACCENT_RED, 9, 88, 0, curve=42.0)

    pil = Image.fromarray(canvas, mode="RGB")
    draw = ImageDraw.Draw(pil)
    draw.rectangle((0, 0, W, 156), fill=(255, 250, 240))
    draw.line((0, 156, W, 156), fill=(255, 122, 0), width=5)
    _draw_chunky_top_headline(
        draw,
        plan["hook_b"],
        y_center=78,
        max_w=1180,
        base_fill=(18, 22, 32),
        highlight_last_color=(235, 98, 0),
    )

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    pil.save(out_jpg, format="JPEG", quality=94)
    return out_jpg


def _punch_cinematic_bg(im: Image.Image) -> Image.Image:
    im = im.convert("RGB").resize((W, H), Image.Resampling.LANCZOS)
    im = ImageEnhance.Contrast(im).enhance(1.24)
    im = ImageEnhance.Color(im).enhance(1.30)
    im = ImageEnhance.Sharpness(im).enhance(1.15)
    arr = np.array(im, dtype=np.float32)
    yy, _ = np.mgrid[0:H, 0:W].astype(np.float32)
    grad_b = np.clip((yy - H * 0.45) / (H * 0.55), 0.0, 1.0) * 0.58
    arr *= (1.0 - grad_b[:, :, None])
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def _fallback_cosmic_bg(seed: int = 11) -> Image.Image:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    cx, cy = W * 0.55, H * 0.48
    dist = np.sqrt(((xx - cx) / 520.0) ** 2 + ((yy - cy) / 380.0) ** 2)
    glow = np.exp(-dist * 1.45)
    img = np.zeros((H, W, 3), dtype=np.float32)
    img[:, :, 0] = 8 + glow * 235
    img[:, :, 1] = 24 + glow * 155
    img[:, :, 2] = 48 + glow * 195
    for _ in range(180):
        sx, sy = int(rng.integers(0, W)), int(rng.integers(0, H))
        cv2.circle(img, (sx, sy), int(rng.integers(1, 3)), (240, 248, 255), -1)
    return Image.fromarray(np.clip(img, 0, 255).astype(np.uint8))


def _build_cinematic_thumb_a(plan: Dict[str, Any], ep_dir: Path, out_jpg: Path, force: bool = False) -> Path:
    """Cinematic Mystery Style A: Full-bleed cinematic mystery + Zoom Loupe + yellow arrow + heavy stroked hook."""
    raw_flux = _try_flux(
        f"Ultra-cinematic 8K photorealistic YouTube thumbnail, Cinematic documentary mystery style, "
        f"extreme visual contrast, dramatic glowing cyan and fiery amber rim lighting, wide full-bleed scene: {plan['flux_prompt_a']}. "
        f"No text, no letters, no watermark, clean dramatic focal point.",
        ep_dir / "thumbnails" / "_raw_st_a.jpg",
        force=force,
    )
    bg = _punch_cinematic_bg(
        Image.open(raw_flux) if raw_flux is not None else (_extract_hero_frame_from_episode(ep_dir, 0.25) or _fallback_cosmic_bg(17))
    )

    src_cx, src_cy = int(W * 0.58), int(H * 0.50)
    loupe_cx, loupe_cy, loupe_r = int(W * 0.23), int(H * 0.52), 182
    crop_half = 88
    crop_box = (max(0, src_cx - crop_half), max(0, src_cy - crop_half), min(W, src_cx + crop_half), min(H, src_cy + crop_half))
    zoomed = ImageEnhance.Contrast(bg.crop(crop_box).resize((loupe_r * 2, loupe_r * 2), Image.Resampling.LANCZOS)).enhance(1.20)

    mask = Image.new("L", (loupe_r * 2, loupe_r * 2), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, loupe_r * 2 - 1, loupe_r * 2 - 1), fill=255)
    bg.paste(zoomed, (loupe_cx - loupe_r, loupe_cy - loupe_r), mask)

    arr = np.array(bg, dtype=np.uint8)
    cv2.line(arr, (loupe_cx + int(loupe_r * 0.65), loupe_cy - int(loupe_r * 0.72)), (src_cx, src_cy), (255, 255, 255), 3, lineType=cv2.LINE_AA)
    cv2.line(arr, (loupe_cx + int(loupe_r * 0.65), loupe_cy + int(loupe_r * 0.72)), (src_cx, src_cy), (255, 255, 255), 3, lineType=cv2.LINE_AA)
    cv2.circle(arr, (loupe_cx, loupe_cy), loupe_r, (255, 255, 255), 8, lineType=cv2.LINE_AA)
    cv2.circle(arr, (src_cx, src_cy), 24, (255, 232, 0), 5, lineType=cv2.LINE_AA)
    cv2.arrowedLine(arr, (src_cx + 125, src_cy - 140), (src_cx + 28, src_cy - 30), (255, 224, 0), 15, tipLength=0.35, line_type=cv2.LINE_AA)

    pil = Image.fromarray(arr, mode="RGB")
    draw = ImageDraw.Draw(pil)
    hook = plan["hook_a"].upper()
    font = _load_heavy_display_font(92 if len(hook) <= 15 else 74)
    lines = _wrap_lines(draw, hook, font, 580)[:2]
    y = 44
    for idx_l, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=font)
        lw, lh = bb[2] - bb[0], bb[3] - bb[1]
        col = (255, 230, 0) if idx_l == len(lines) - 1 and len(lines) > 1 else (255, 255, 255)
        _draw_stroked_text(draw, ln, W - lw - 52, y - bb[1], font, fill=col, stroke_w=12)
        y += lh + 18

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    pil.save(out_jpg, format="JPEG", quality=94)
    return out_jpg


def _build_cinematic_thumb_b(plan: Dict[str, Any], ep_dir: Path, out_jpg: Path, force: bool = False) -> Path:
    """Cinematic Mystery Style B: High-drama saturated full-bleed shock frame + explosive heavy bottom-left headline."""
    raw_flux = _try_flux(
        f"Epic high-drama YouTube documentary thumbnail, glowing fiery orange and deep cosmic blue contrast, "
        f"jaw-dropping visual scale, full-bleed horizontal shot: {plan['flux_prompt_b']}. Photorealistic 8K, ZERO text, ZERO letters, ZERO watermarks.",
        ep_dir / "thumbnails" / "_raw_st_b.jpg",
        force=force,
    )
    bg = _punch_cinematic_bg(
        Image.open(raw_flux) if raw_flux is not None else (_extract_hero_frame_from_episode(ep_dir, 0.68) or _fallback_cosmic_bg(53))
    )

    draw = ImageDraw.Draw(bg)
    hook = plan["hook_b"].upper()
    font = _load_heavy_display_font(98 if len(hook) <= 15 else 80)
    lines = _wrap_lines(draw, hook, font, W - 220)[:2]
    total_h = sum((draw.textbbox((0, 0), ln, font=font)[3] - draw.textbbox((0, 0), ln, font=font)[1]) for ln in lines) + 16 * max(0, len(lines) - 1)
    y = H - total_h - 52
    for idx_l, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=font)
        lh = bb[3] - bb[1]
        col = (255, 224, 0) if idx_l == 0 and len(lines) > 1 else (255, 255, 255)
        _draw_stroked_text(draw, ln, 56, y - bb[1], font, fill=col, stroke_w=12)
        y += lh + 16

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    bg.save(out_jpg, format="JPEG", quality=94)
    return out_jpg


def generate_explainer_episode_thumbnails(episode_code: str, force: bool = False) -> Dict[str, Any]:
    ep_dir = EPISODES_OUT_DIR / episode_code
    script_p = ep_dir / "episode_script.json"
    if not script_p.exists():
        raise FileNotFoundError(f"Episode script not found for {episode_code}.")

    script = json.loads(script_p.read_text(encoding="utf-8"))
    pkey = str(script.get("playlist_key") or "strange_but_true")
    tdir = ep_dir / "thumbnails"
    tdir.mkdir(parents=True, exist_ok=True)
    plan_p = tdir / "thumbnails_plan.json"
    if force:
        for stale in list(tdir.glob("_raw_*.jpg")) + [plan_p]:
            stale.unlink(missing_ok=True)

    plan = _plan_thumbnail_concepts(episode_code, script, pkey, plan_p)
    thumb_a = tdir / f"{episode_code}_THUMB_A.jpg"
    thumb_b = tdir / f"{episode_code}_THUMB_B.jpg"
    if force:
        thumb_a.unlink(missing_ok=True)
        thumb_b.unlink(missing_ok=True)

    if pkey == "drawn_simply":
        if not thumb_a.exists():
            _build_drawn_thumb_a(plan, ep_dir, thumb_a, force=force)
        if not thumb_b.exists():
            _build_drawn_thumb_b(plan, ep_dir, thumb_b, force=force)
        style_label = "100SekundenPhysik Pro (Pure White Gag + Explainer Cream Question)"
    else:
        if not thumb_a.exists():
            _build_cinematic_thumb_a(plan, ep_dir, thumb_a, force=force)
        if not thumb_b.exists():
            _build_cinematic_thumb_b(plan, ep_dir, thumb_b, force=force)
        style_label = "Cinematic Mystery Pro (Full-Bleed Zoom Magnifier + High-Contrast Shock)"

    manifest = {
        "episode_code": episode_code,
        "playlist_key": pkey,
        "style": style_label,
        "thumbnails": [
            {"variant": "A", "hook": plan["hook_a"], "path": str(thumb_a.relative_to(ROOT)), "file_name": thumb_a.name},
            {"variant": "B", "hook": plan["hook_b"], "path": str(thumb_b.relative_to(ROOT)), "file_name": thumb_b.name},
        ],
    }
    (tdir / "thumbnails_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[ThumbStudio:{episode_code}] Generated 2 Pro Thumbnails V2 ({thumb_a.name}, {thumb_b.name})", flush=True)
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", required=True)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    print(json.dumps(generate_explainer_episode_thumbnails(args.episode, force=args.force), ensure_ascii=False, indent=2))
