"""Explainer Drawn Simply Engine V1.3 Final (100SekundenPhysik Style): Smooth Whiteboard Canvas + 16 Coded Science Vignettes + Chapter Rhythm."""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)

import argparse
import inspect
import json
import math
import os
import re
import subprocess
import sys
import time
import wave
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", override=True)

from src.explainer.cf_image_gen import generate_cloudflare_flux_image, is_cloudflare_configured
from src.explainer.explainer_brain import EPISODES_OUT_DIR, _update_episode_db, call_explainer_llm
from src.explainer.playlist_config import get_playlist_blueprint
from src.explainer.voice_engine import (
    find_ffmpeg,
    generate_playlist_bgm,
    measure_media_duration,
    synthesize_english_scene_audio_with_timings,
)

ENGINE_VERSION = "DrawnSimply_V1.3_Final"
FPS = 24

# Core Palette (RGB)
PAPER_BG = (255, 246, 229)      # #FFF6E5 warm cream paper
INK_DARK = (28, 36, 52)         # #1C2434 warm fountain-pen ink
INK_SOFT = (94, 107, 128)       # #5E6B80 pencil / secondary ink
ACCENT_ORANGE = (255, 122, 0)   # #FF7A00 brand highlight / marker
ACCENT_TEAL = (15, 118, 110)    # #0F766E secondary educational accent
ACCENT_RED = (214, 54, 56)      # #D63638 paradox / alert accent
ACCENT_BLUE = (37, 99, 235)     # #2563EB physics / vector accent
CREAM_CARD = (255, 250, 240)
GRID_DOT = (224, 212, 190)

ALLOWED_TEMPLATES = (
    "sketch_vignette",
    "starfield_sim",
    "comparison_split",
    "flow_chain",
    "equation_hero",
    "chart_draw",
    "scale_balance",
    "concept_radial",
    "ink_sketch_hero",
)

VIGNETTE_SUBJECTS = (
    "night_sky_observer",
    "telescope",
    "sun_glare",
    "expanding_universe",
    "light_wave",
    "atom",
    "planet_orbit",
    "black_hole",
    "clock_time",
    "brain_spark",
    "dna_helix",
    "rocket_launch",
    "ai_network",
    "virus_cell",
    "earth_climate",
    "magnet_field",
)

_FONT_CACHE: Dict[Tuple[str, int], ImageFont.FreeTypeFont] = {}
_PAPER_CACHE: Dict[Tuple[int, int], np.ndarray] = {}
_MEASURE_DRAW = ImageDraw.Draw(Image.new("RGB", (1, 1)))
_CF_QUOTA_EXHAUSTED = False


def _load_font(size: int, style: str = "body") -> ImageFont.FreeTypeFont:
    key = (style, max(10, int(size)))
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]

    candidates_map = {
        "hand": [
            "/System/Library/Fonts/Supplemental/ChalkboardSE.ttc",
            "/System/Library/Fonts/Noteworthy.ttc",
            "/System/Library/Fonts/MarkerFelt.ttc",
            "/System/Library/Fonts/Avenir Next.ttc",
            "/System/Library/Fonts/HelveticaNeue.ttc",
        ],
        "bold": [
            "/System/Library/Fonts/Avenir Next.ttc",
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/Library/Fonts/Arial Bold.ttf",
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        ],
        "body": [
            "/System/Library/Fonts/Avenir Next.ttc",
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
        ],
        "mono": [
            "/System/Library/Fonts/Menlo.ttc",
            "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
            "/System/Library/Fonts/Avenir Next.ttc",
        ],
    }
    for fp in candidates_map.get(style, candidates_map["body"]):
        if Path(fp).exists():
            try:
                idx = 1 if (style == "bold" and fp.endswith(".ttc")) else 0
                f = ImageFont.truetype(fp, key[1], index=idx)
                _FONT_CACHE[key] = f
                return f
            except Exception:
                try:
                    f = ImageFont.truetype(fp, key[1])
                    _FONT_CACHE[key] = f
                    return f
                except Exception:
                    continue
    f = ImageFont.load_default()
    _FONT_CACHE[key] = f
    return f


def _make_paper_bg(w: int, h: int) -> np.ndarray:
    if (w, h) in _PAPER_CACHE:
        return _PAPER_CACHE[(w, h)]

    rng = np.random.default_rng(1002026)
    base = np.zeros((h, w, 3), dtype=np.float32)
    base[:, :, 0] = PAPER_BG[0]
    base[:, :, 1] = PAPER_BG[1]
    base[:, :, 2] = PAPER_BG[2]

    noise = rng.normal(0.0, 2.4, size=(h, w, 1)).astype(np.float32)
    base += noise

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx - w * 0.5) / (w * 0.5)
    ny = (yy - h * 0.5) / (h * 0.5)
    rad = np.clip(nx * nx * 0.7 + ny * ny * 0.9, 0.0, 1.8)
    base -= (rad * 9.0)[:, :, None]

    img = np.clip(base, 0, 255).astype(np.uint8)

    step = max(28, int(round(48 * (w / 1920.0))))
    r_dot = max(1, int(round(1.4 * (w / 1920.0))))
    for y in range(step, h - step, step):
        for x in range(step, w - step, step):
            cv2.circle(img, (x, y), r_dot, GRID_DOT, -1, lineType=cv2.LINE_AA)

    _PAPER_CACHE[(w, h)] = img
    return img


def _ease_out(t: float) -> float:
    t = max(0.0, min(1.0, float(t)))
    return 1.0 - (1.0 - t) ** 3


def _ease_in_out(t: float) -> float:
    t = max(0.0, min(1.0, float(t)))
    return t * t * (3.0 - 2.0 * t)


def _resample_polyline(pts: List[Tuple[float, float]], step_px: float = 12.0) -> List[Tuple[float, float]]:
    if len(pts) < 2:
        return pts
    out = [pts[0]]
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        d = math.hypot(x1 - x0, y1 - y0)
        n = max(1, int(math.ceil(d / max(4.0, step_px))))
        for k in range(1, n + 1):
            u = k / n
            out.append((x0 + (x1 - x0) * u, y0 + (y1 - y0) * u))
    return out


def _sketch_polyline(
    canvas: np.ndarray,
    pts: List[Tuple[float, float]],
    progress: float = 1.0,
    color: Tuple[int, int, int] = INK_DARK,
    thickness: int = 4,
    seed: int = 1,
    boil: int = 0,
    wobble: float = 1.5,
    show_tip: bool = False,
) -> Optional[Tuple[int, int]]:
    if progress <= 0.005 or len(pts) < 2:
        return None
    dense = _resample_polyline(pts, step_px=13.0)
    cut = max(2, int(round(len(dense) * min(1.0, progress))))
    sub = dense[:cut]
    if len(sub) < 2:
        return None

    rng = np.random.default_rng(seed * 9973 + (boil % 3) * 313)
    arr1 = []
    arr2 = []
    n_sub = len(sub)
    for idx, (x, y) in enumerate(sub):
        edge_damp = 0.25 if (idx == 0 or idx == n_sub - 1) else 1.0
        jx = float(rng.uniform(-wobble, wobble)) * edge_damp
        jy = float(rng.uniform(-wobble, wobble)) * edge_damp
        arr1.append([int(round(x + jx)), int(round(y + jy))])
        arr2.append([
            int(round(x + jx * 0.5 + float(rng.uniform(-wobble * 0.9, wobble * 0.9)))),
            int(round(y + jy * 0.5 + float(rng.uniform(-wobble * 0.9, wobble * 0.9)))),
        ])

    p1 = np.array(arr1, dtype=np.int32).reshape((-1, 1, 2))
    p2 = np.array(arr2, dtype=np.int32).reshape((-1, 1, 2))
    soft_col = tuple(int(c * 0.72 + bg * 0.28) for c, bg in zip(color, PAPER_BG))
    cv2.polylines(canvas, [p2], False, soft_col, max(1, thickness - 1), lineType=cv2.LINE_AA)
    cv2.polylines(canvas, [p1], False, color, max(1, thickness), lineType=cv2.LINE_AA)

    tip = (int(arr1[-1][0]), int(arr1[-1][1]))
    if show_tip and 0.03 < progress < 0.97:
        cv2.circle(canvas, tip, max(4, thickness + 2), ACCENT_ORANGE, -1, lineType=cv2.LINE_AA)
        cv2.circle(canvas, tip, max(2, thickness), PAPER_BG, -1, lineType=cv2.LINE_AA)
    return tip


def _sketch_line(
    canvas: np.ndarray,
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    progress: float = 1.0,
    color: Tuple[int, int, int] = INK_DARK,
    thickness: int = 4,
    seed: int = 1,
    boil: int = 0,
    wobble: float = 1.5,
    show_tip: bool = False,
) -> Optional[Tuple[int, int]]:
    return _sketch_polyline(canvas, [p0, p1], progress, color, thickness, seed, boil, wobble, show_tip)


def _sketch_circle(
    canvas: np.ndarray,
    center: Tuple[float, float],
    rx: float,
    ry: Optional[float] = None,
    progress: float = 1.0,
    color: Tuple[int, int, int] = INK_DARK,
    thickness: int = 4,
    seed: int = 7,
    boil: int = 0,
    wobble: float = 1.6,
    fill_color: Optional[Tuple[int, int, int]] = None,
    fill_alpha: float = 0.0,
    overshoot_deg: float = 18.0,
) -> None:
    if progress <= 0.01:
        return
    ry = rx if ry is None else ry
    cx, cy = center
    if fill_color is not None and fill_alpha > 0.01:
        overlay = canvas.copy()
        cv2.ellipse(
            overlay,
            (int(round(cx)), int(round(cy))),
            (max(2, int(round(rx * min(1.0, progress)))), max(2, int(round(ry * min(1.0, progress))))),
            0, 0, 360, fill_color, -1, lineType=cv2.LINE_AA,
        )
        a = fill_alpha * min(1.0, progress)
        cv2.addWeighted(overlay, a, canvas, 1.0 - a, 0, canvas)

    steps = 44
    max_ang = math.radians(360.0 + overshoot_deg)
    pts = []
    for i in range(steps + 1):
        a = -math.pi * 0.5 + max_ang * (i / steps)
        dr = 1.0 + 0.022 * math.sin(a * 3.0 + seed)
        pts.append((cx + rx * dr * math.cos(a), cy + ry * dr * math.sin(a)))
    _sketch_polyline(canvas, pts, progress, color, thickness, seed, boil, wobble, show_tip=(progress < 0.96))


def _sketch_box(
    canvas: np.ndarray,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    progress: float = 1.0,
    color: Tuple[int, int, int] = INK_DARK,
    thickness: int = 4,
    seed: int = 11,
    boil: int = 0,
    fill_color: Optional[Tuple[int, int, int]] = CREAM_CARD,
    fill_alpha: float = 0.85,
) -> None:
    if progress <= 0.01:
        return
    if fill_color is not None and fill_alpha > 0.01:
        ov = canvas.copy()
        cv2.rectangle(ov, (int(x0), int(y0)), (int(x1), int(y1)), fill_color, -1)
        a = fill_alpha * min(1.0, progress * 1.4)
        cv2.addWeighted(ov, a, canvas, 1.0 - a, 0, canvas)

    ov_ext = max(3.0, thickness * 1.1)
    edges = [
        ((x0 - ov_ext, y0), (x1 + ov_ext, y0)),
        ((x1, y0 - ov_ext), (x1, y1 + ov_ext)),
        ((x1 + ov_ext, y1), (x0 - ov_ext, y1)),
        ((x0, y1 + ov_ext), (x0, y0 - ov_ext)),
    ]
    for i, (a, b) in enumerate(edges):
        ep = max(0.0, min(1.0, (progress * 4.0) - i))
        if ep > 0.01:
            _sketch_line(canvas, a, b, ep, color, thickness, seed + i * 17, boil, wobble=1.4, show_tip=(ep < 0.95))


def _sketch_arrow(
    canvas: np.ndarray,
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    progress: float = 1.0,
    color: Tuple[int, int, int] = ACCENT_ORANGE,
    thickness: int = 4,
    seed: int = 23,
    boil: int = 0,
    curve: float = 0.0,
) -> None:
    if progress <= 0.01:
        return
    x0, y0 = p0
    x1, y1 = p1
    mx, my = (x0 + x1) * 0.5, (y0 + y1) * 0.5
    dx, dy = x1 - x0, y1 - y0
    dist = max(1.0, math.hypot(dx, dy))
    nx, ny = -dy / dist, dx / dist
    cx, cy = mx + nx * curve, my + ny * curve

    pts = []
    for i in range(17):
        u = i / 16.0
        bx = (1 - u) ** 2 * x0 + 2 * (1 - u) * u * cx + u ** 2 * x1
        by = (1 - u) ** 2 * y0 + 2 * (1 - u) * u * cy + u ** 2 * y1
        pts.append((bx, by))

    shaft_p = min(1.0, progress / 0.82)
    _sketch_polyline(canvas, pts, shaft_p, color, thickness, seed, boil, wobble=1.3, show_tip=(shaft_p < 0.96))

    if progress > 0.80:
        hp = min(1.0, (progress - 0.80) / 0.20)
        tx, ty = pts[-1][0] - pts[-3][0], pts[-1][1] - pts[-3][1]
        ang = math.atan2(ty, tx)
        head_len = max(14.0, thickness * 4.2)
        h1 = (x1 - head_len * math.cos(ang - 0.52), y1 - head_len * math.sin(ang - 0.52))
        h2 = (x1 - head_len * math.cos(ang + 0.52), y1 - head_len * math.sin(ang + 0.52))
        _sketch_line(canvas, (x1, y1), h1, hp, color, thickness, seed + 51, boil, wobble=0.9)
        _sketch_line(canvas, (x1, y1), h2, hp, color, thickness, seed + 71, boil, wobble=0.9)


def _draw_highlighter(
    canvas: np.ndarray,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    progress: float = 1.0,
    color: Tuple[int, int, int] = ACCENT_ORANGE,
    alpha: float = 0.26,
) -> None:
    if progress <= 0.01 or x1 <= x0 or y1 <= y0:
        return
    cx1 = x0 + (x1 - x0) * _ease_out(progress)
    ov = canvas.copy()
    skew = max(4, int((y1 - y0) * 0.16))
    poly = np.array([
        [int(x0 + skew), int(y0)],
        [int(cx1 + skew), int(y0)],
        [int(cx1 - skew), int(y1)],
        [int(x0 - skew), int(y1)],
    ], dtype=np.int32)
    cv2.fillConvexPoly(ov, poly, color, lineType=cv2.LINE_AA)
    cv2.addWeighted(ov, alpha, canvas, 1.0 - alpha, 0, canvas)


def _draw_mini_icon(
    canvas: np.ndarray,
    icon_name: str,
    cx: float,
    cy: float,
    r: float,
    progress: float,
    color: Tuple[int, int, int],
    thickness: int,
    seed: int,
    boil: int,
) -> None:
    nm = (icon_name or "star").lower()
    if any(k in nm for k in ("moon", "night", "dark", "void", "shadow", "reality")):
        _sketch_circle(canvas, (cx, cy), r * 0.78, r * 0.78, progress, color, thickness, seed, boil, fill_color=INK_DARK, fill_alpha=0.14)
        cv2.circle(canvas, (int(cx + r * 0.34), int(cy - r * 0.18)), max(4, int(r * 0.60)), CREAM_CARD, -1, lineType=cv2.LINE_AA)
        _sketch_circle(canvas, (cx + r * 0.34, cy - r * 0.18), r * 0.60, r * 0.60, progress * 0.65, color, max(2, thickness - 1), seed + 5, boil)
    elif any(k in nm for k in ("star", "sun", "light", "bright", "blind", "glow")):
        _sketch_circle(canvas, (cx, cy), r * 0.44, r * 0.44, progress, color, thickness, seed, boil, fill_color=ACCENT_ORANGE, fill_alpha=0.22)
        for k in range(8):
            ang = k * math.pi / 4.0
            p0 = (cx + r * 0.62 * math.cos(ang), cy + r * 0.62 * math.sin(ang))
            p1 = (cx + r * 1.02 * math.cos(ang), cy + r * 1.02 * math.sin(ang))
            _sketch_line(canvas, p0, p1, progress, color, max(2, thickness - 1), seed + k * 7, boil)
    elif any(k in nm for k in ("inf", "forever", "space", "universe", "math")):
        pts = []
        for i in range(41):
            t = 2.0 * math.pi * (i / 40.0)
            denom = 1.0 + math.sin(t) ** 2
            x = cx + (r * 1.15 * math.cos(t)) / denom
            y = cy + (r * 0.95 * math.sin(t) * math.cos(t)) / denom
            pts.append((x, y))
        _sketch_polyline(canvas, pts, progress, color, thickness, seed, boil)
    elif any(k in nm for k in ("clock", "time", "age", "year")):
        _sketch_circle(canvas, (cx, cy), r * 0.86, r * 0.86, progress, color, thickness, seed, boil)
        _sketch_line(canvas, (cx, cy), (cx, cy - r * 0.52), progress, color, thickness, seed + 3, boil)
        _sketch_line(canvas, (cx, cy), (cx + r * 0.42, cy + r * 0.18), progress, ACCENT_ORANGE, thickness, seed + 5, boil)
    elif any(k in nm for k in ("check", "yes", "true", "safe")):
        _sketch_polyline(canvas, [(cx - r * 0.58, cy), (cx - r * 0.14, cy + r * 0.48), (cx + r * 0.68, cy - r * 0.52)], progress, ACCENT_TEAL, thickness + 1, seed, boil)
    elif any(k in nm for k in ("cross", "no", "false", "stop", "danger")):
        _sketch_line(canvas, (cx - r * 0.52, cy - r * 0.52), (cx + r * 0.52, cy + r * 0.52), progress, ACCENT_RED, thickness + 1, seed, boil)
        _sketch_line(canvas, (cx + r * 0.52, cy - r * 0.52), (cx - r * 0.52, cy + r * 0.52), progress, ACCENT_RED, thickness + 1, seed + 9, boil)
    elif any(k in nm for k in ("earth", "planet", "world", "globe")):
        _sketch_circle(canvas, (cx, cy), r * 0.84, r * 0.84, progress, color, thickness, seed, boil, fill_color=ACCENT_BLUE, fill_alpha=0.14)
        _sketch_polyline(canvas, [(cx - r * 0.80, cy), (cx, cy + r * 0.20), (cx + r * 0.80, cy)], progress, color, max(2, thickness - 1), seed + 4, boil)
        _sketch_polyline(canvas, [(cx - r * 0.20, cy - r * 0.80), (cx + r * 0.18, cy), (cx - r * 0.14, cy + r * 0.80)], progress, color, max(2, thickness - 1), seed + 8, boil)
    elif any(k in nm for k in ("bolt", "energy", "fast", "speed", "power")):
        pts = [(cx + r * 0.15, cy - r * 0.88), (cx - r * 0.42, cy + r * 0.05), (cx + r * 0.08, cy + r * 0.05), (cx - r * 0.18, cy + r * 0.90)]
        _sketch_polyline(canvas, pts, progress, ACCENT_ORANGE, thickness + 1, seed, boil)
    else:
        _sketch_circle(canvas, (cx, cy), r * 0.78, r * 0.78, progress, color, thickness, seed, boil, fill_color=ACCENT_ORANGE, fill_alpha=0.12)
        _sketch_line(canvas, (cx, cy - r * 0.34), (cx, cy + r * 0.12), progress, ACCENT_ORANGE, thickness + 1, seed + 1, boil)
        if progress > 0.7:
            cv2.circle(canvas, (int(cx), int(cy + r * 0.38)), max(3, thickness), ACCENT_ORANGE, -1, lineType=cv2.LINE_AA)


# ---------------------------------------------------------------------------
# 16 CODED HAND-DRAWN SCIENCE VIGNETTES (Covers Physics, Space, Bio, AI, Climate)
# ---------------------------------------------------------------------------
def _pick_vignette_subject(text: str) -> str:
    low = (text or "").lower()
    if any(k in low for k in ("dna", "gene", "helix", "evolution", "mutate", "protein")):
        return "dna_helix"
    if any(k in low for k in ("virus", "cell", "immune", "bacteria", "body", "fat", "disease", "biology")):
        return "virus_cell"
    if any(k in low for k in ("ai", "algorithm", "neural", "computer", "internet", "robot", "network", "machine")):
        return "ai_network"
    if any(k in low for k in ("rocket", "launch", "mission", "mars", "spacecraft", "voyager", "apollo")):
        return "rocket_launch"
    if any(k in low for k in ("climate", "earth", "ocean", "warming", "carbon", "atmosphere", "forest")):
        return "earth_climate"
    if any(k in low for k in ("magnet", "field", "force", "charge", "electromagnetic", "compass")):
        return "magnet_field"
    if any(k in low for k in ("telescope", "lens", "observatory")):
        return "telescope"
    if any(k in low for k in ("night", "look up", "dark sky", "stare", "peaceful", "moon", "stargaz")):
        return "night_sky_observer"
    if any(k in low for k in ("sun", "burn", "bright", "glare", "blinding")):
        return "sun_glare"
    if any(k in low for k in ("expand", "stretch", "big bang", "fabric", "inflation")):
        return "expanding_universe"
    if any(k in low for k in ("wave", "redshift", "wavelength", "spectrum", "infrared", "photon", "frequency")):
        return "light_wave"
    if any(k in low for k in ("atom", "electron", "quantum", "particle", "proton")):
        return "atom"
    if any(k in low for k in ("black hole", "singularity", "event horizon", "gravity")):
        return "black_hole"
    if any(k in low for k in ("clock", "time", "age", "billion years", "finite", "history")):
        return "clock_time"
    if any(k in low for k in ("brain", "mind", "neuron", "think", "illusion", "memory")):
        return "brain_spark"
    if any(k in low for k in ("orbit", "planet", "solar")):
        return "planet_orbit"
    return "night_sky_observer"


def _draw_sketch_vignette(
    canvas: np.ndarray,
    subject: str,
    cx: float,
    cy: float,
    w_box: float,
    h_box: float,
    p: float,
    t_local: float,
    th: int,
    seed: int,
    boil: int,
) -> None:
    sc = min(w_box / 920.0, h_box / 500.0)
    # Gentle organic vertical breath on vignette
    cy = cy + math.sin(t_local * 1.4) * (3.5 * sc)
    x0, y0 = cx - w_box * 0.5, cy - h_box * 0.5
    x1, y1 = cx + w_box * 0.5, cy + h_box * 0.5

    if subject == "night_sky_observer":
        ov = canvas.copy()
        cv2.rectangle(ov, (int(x0 + 18 * sc), int(y0 + 14 * sc)), (int(x1 - 18 * sc), int(y1 - 14 * sc)), (236, 233, 224), -1)
        cv2.addWeighted(ov, 0.55 * min(1.0, p * 2.0), canvas, 1.0 - 0.55 * min(1.0, p * 2.0), 0, canvas)
        _sketch_box(canvas, x0 + 18 * sc, y0 + 14 * sc, x1 - 18 * sc, y1 - 14 * sc, _ease_out(min(1.0, p / 0.30)), INK_DARK, th, seed + 1, boil, fill_color=None, fill_alpha=0.0)

        hill_y = y1 - 90 * sc
        hill_pts = [
            (x0 + 22 * sc, hill_y + 18 * sc),
            (cx - 180 * sc, hill_y - 26 * sc),
            (cx, hill_y - 44 * sc),
            (cx + 210 * sc, hill_y - 16 * sc),
            (x1 - 22 * sc, hill_y + 22 * sc),
        ]
        _sketch_polyline(canvas, hill_pts, _ease_out(min(1.0, p / 0.38)), INK_DARK, th + 1, seed + 5, boil)

        ox, oy = cx - 40 * sc, hill_y - 46 * sc
        op = _ease_out(max(0.0, min(1.0, (p - 0.12) / 0.35)))
        _sketch_circle(canvas, (ox, oy - 54 * sc), 20 * sc, 20 * sc, op, INK_DARK, th, seed + 9, boil, fill_color=CREAM_CARD, fill_alpha=0.95)
        _sketch_line(canvas, (ox, oy - 34 * sc), (ox, oy + 14 * sc), op, INK_DARK, th, seed + 10, boil)
        _sketch_line(canvas, (ox, oy + 14 * sc), (ox - 16 * sc, oy + 46 * sc), op, INK_DARK, th, seed + 11, boil)
        _sketch_line(canvas, (ox, oy + 14 * sc), (ox + 16 * sc, oy + 46 * sc), op, INK_DARK, th, seed + 12, boil)
        _sketch_line(canvas, (ox, oy - 18 * sc), (ox + 26 * sc, oy - 36 * sc), op, INK_DARK, th, seed + 13, boil)
        _sketch_line(canvas, (ox - 12 * sc, oy - 30 * sc), (ox + 14 * sc, oy - 30 * sc), op, ACCENT_ORANGE, th + 2, seed + 14, boil)

        mp = _ease_out(max(0.0, min(1.0, (p - 0.25) / 0.35)))
        mx, my = x1 - 155 * sc, y0 + 105 * sc
        _sketch_circle(canvas, (mx, my), 46 * sc, 46 * sc, mp, INK_DARK, th, seed + 20, boil, fill_color=ACCENT_ORANGE, fill_alpha=0.22)
        if mp > 0.4:
            cv2.circle(canvas, (int(mx + 22 * sc), int(my - 12 * sc)), int(38 * sc), (244, 239, 226), -1, lineType=cv2.LINE_AA)

        if p > 0.30:
            gp = _ease_out((p - 0.30) / 0.45)
            _sketch_line(canvas, (ox + 18 * sc, oy - 64 * sc), (cx - 180 * sc, y0 + 70 * sc), gp, ACCENT_ORANGE, max(2, th - 1), seed + 30, boil)
            _sketch_line(canvas, (ox + 22 * sc, oy - 62 * sc), (cx + 185 * sc, y0 + 82 * sc), gp, ACCENT_ORANGE, max(2, th - 1), seed + 31, boil)

        star_coords = [
            (x0 + 120 * sc, y0 + 80 * sc, 11 * sc),
            (x0 + 255 * sc, y0 + 135 * sc, 8 * sc),
            (cx - 95 * sc, y0 + 74 * sc, 13 * sc),
            (cx + 45 * sc, y0 + 120 * sc, 9 * sc),
            (cx + 180 * sc, y0 + 85 * sc, 12 * sc),
            (x0 + 170 * sc, y0 + 225 * sc, 7 * sc),
            (x1 - 245 * sc, y0 + 215 * sc, 10 * sc),
            (cx + 260 * sc, y0 + 185 * sc, 8 * sc),
            (x0 + 340 * sc, y0 + 190 * sc, 6 * sc),
        ]
        for idx_s, (sx, sy, sr) in enumerate(star_coords):
            sp = max(0.0, min(1.0, (p - (0.28 + idx_s * 0.05)) / 0.18))
            if sp > 0.05:
                pulse = 1.0 + 0.12 * math.sin(t_local * 4.0 + idx_s)
                col = ACCENT_ORANGE if idx_s % 3 == 0 else INK_DARK
                r_cur = sr * sp * pulse
                cv2.line(canvas, (int(sx - r_cur), int(sy)), (int(sx + r_cur), int(sy)), col, max(2, th - 1), lineType=cv2.LINE_AA)
                cv2.line(canvas, (int(sx), int(sy - r_cur)), (int(sx), int(sy + r_cur)), col, max(2, th - 1), lineType=cv2.LINE_AA)
                cv2.circle(canvas, (int(sx), int(sy)), max(2, int(r_cur * 0.35)), col, -1, lineType=cv2.LINE_AA)

    elif subject == "dna_helix":
        pts1, pts2 = [], []
        n_pts = 48
        for i in range(n_pts):
            u = i / (n_pts - 1)
            x = x0 + 95 * sc + (w_box - 190 * sc) * u
            ph = u * 3.0 * math.pi + t_local * 0.6
            pts1.append((x, cy + 98 * sc * math.sin(ph)))
            pts2.append((x, cy - 98 * sc * math.sin(ph)))
        _sketch_polyline(canvas, pts1, _ease_out(min(1.0, p / 0.65)), INK_DARK, th + 2, seed + 1, boil)
        _sketch_polyline(canvas, pts2, _ease_out(min(1.0, p / 0.65)), ACCENT_TEAL, th + 2, seed + 2, boil)
        if p > 0.25:
            rp = _ease_out((p - 0.25) / 0.55)
            for k in range(3, n_pts - 2, 4):
                col = ACCENT_ORANGE if k % 8 == 3 else INK_SOFT
                _sketch_line(canvas, pts1[k], pts2[k], rp, col, max(2, th - 1), seed + 20 + k, boil)

    elif subject == "virus_cell":
        _sketch_circle(canvas, (cx, cy), 125 * sc, 125 * sc, _ease_out(min(1.0, p / 0.45)), INK_DARK, th + 2, seed + 1, boil, fill_color=ACCENT_TEAL, fill_alpha=0.14)
        _sketch_circle(canvas, (cx - 22 * sc, cy - 12 * sc), 46 * sc, 38 * sc, _ease_out(max(0.0, (p - 0.2) / 0.4)), ACCENT_ORANGE, th, seed + 2, boil, fill_color=ACCENT_ORANGE, fill_alpha=0.20)
        for k in range(12):
            ang = k * (2.0 * math.pi / 12.0) + t_local * 0.15
            sp = _ease_out(max(0.0, min(1.0, (p - 0.28 - (k % 3) * 0.06) / 0.35)))
            p0 = (cx + 125 * sc * math.cos(ang), cy + 125 * sc * math.sin(ang))
            p1 = (cx + 178 * sc * math.cos(ang), cy + 178 * sc * math.sin(ang))
            _sketch_line(canvas, p0, p1, sp, ACCENT_RED if k % 2 == 0 else INK_DARK, th, seed + 20 + k, boil)
            if sp > 0.75:
                cv2.circle(canvas, (int(p1[0]), int(p1[1])), max(5, int(10 * sc)), ACCENT_ORANGE if k % 2 == 0 else INK_DARK, -1, lineType=cv2.LINE_AA)

    elif subject == "ai_network":
        layers = [
            [(cx - 280 * sc, cy - 110 * sc), (cx - 280 * sc, cy), (cx - 280 * sc, cy + 110 * sc)],
            [(cx, cy - 145 * sc), (cx, cy - 48 * sc), (cx, cy + 48 * sc), (cx, cy + 145 * sc)],
            [(cx + 280 * sc, cy - 75 * sc), (cx + 280 * sc, cy + 75 * sc)],
        ]
        lp = _ease_out(min(1.0, p / 0.55))
        for li in range(len(layers) - 1):
            for idx_a, a in enumerate(layers[li]):
                for idx_b, b in enumerate(layers[li + 1]):
                    col = ACCENT_ORANGE if (idx_a + idx_b) % 3 == 0 else INK_SOFT
                    _sketch_line(canvas, a, b, lp, col, max(2, th - 1), seed + li * 40 + idx_a * 7 + idx_b, boil, wobble=0.9)
        np_p = _ease_out(max(0.0, (p - 0.18) / 0.50))
        for li, lyr in enumerate(layers):
            for ni, pt in enumerate(lyr):
                col = ACCENT_ORANGE if li == 2 else (ACCENT_BLUE if li == 1 else INK_DARK)
                _sketch_circle(canvas, pt, 26 * sc, 26 * sc, np_p, col, th, seed + 100 + li * 10 + ni, boil, fill_color=CREAM_CARD, fill_alpha=0.96)

    elif subject == "rocket_launch":
        lift = _ease_out(p) * 34 * sc
        ry = cy + 25 * sc - lift
        bp = _ease_out(min(1.0, p / 0.52))
        body = [
            (cx, ry - 155 * sc),
            (cx + 54 * sc, ry - 55 * sc),
            (cx + 54 * sc, ry + 95 * sc),
            (cx - 54 * sc, ry + 95 * sc),
            (cx - 54 * sc, ry - 55 * sc),
            (cx, ry - 155 * sc),
        ]
        _sketch_polyline(canvas, body, bp, INK_DARK, th + 2, seed + 1, boil)
        _sketch_circle(canvas, (cx, ry - 20 * sc), 24 * sc, 24 * sc, bp, ACCENT_BLUE, th, seed + 2, boil, fill_color=ACCENT_BLUE, fill_alpha=0.22)
        _sketch_polyline(canvas, [(cx - 54 * sc, ry + 35 * sc), (cx - 102 * sc, ry + 115 * sc), (cx - 54 * sc, ry + 95 * sc)], bp, ACCENT_ORANGE, th, seed + 3, boil)
        _sketch_polyline(canvas, [(cx + 54 * sc, ry + 35 * sc), (cx + 102 * sc, ry + 115 * sc), (cx + 54 * sc, ry + 95 * sc)], bp, ACCENT_ORANGE, th, seed + 4, boil)
        if p > 0.35:
            fp = _ease_out((p - 0.35) / 0.45)
            flick = 1.0 + 0.14 * math.sin(t_local * 14.0)
            flame = [(cx - 28 * sc, ry + 100 * sc), (cx, ry + (185 * flick) * sc), (cx + 28 * sc, ry + 100 * sc)]
            _sketch_polyline(canvas, flame, fp, ACCENT_ORANGE, th + 2, seed + 8, boil)

    elif subject == "earth_climate":
        _sketch_circle(canvas, (cx, cy), 148 * sc, 148 * sc, _ease_out(min(1.0, p / 0.45)), ACCENT_BLUE, th + 2, seed + 1, boil, fill_color=ACCENT_BLUE, fill_alpha=0.14)
        _sketch_polyline(canvas, [(cx - 95 * sc, cy - 35 * sc), (cx - 25 * sc, cy - 75 * sc), (cx + 45 * sc, cy - 25 * sc), (cx + 15 * sc, cy + 55 * sc), (cx - 65 * sc, cy + 45 * sc)], _ease_out(max(0.0, (p - 0.15) / 0.45)), ACCENT_TEAL, th, seed + 3, boil)
        _sketch_circle(canvas, (cx, cy), 186 * sc, 186 * sc, _ease_out(max(0.0, (p - 0.30) / 0.45)), ACCENT_ORANGE, max(2, th - 1), seed + 6, boil)
        if p > 0.45:
            ap = _ease_out((p - 0.45) / 0.35)
            _sketch_arrow(canvas, (cx - 265 * sc, cy - 115 * sc), (cx - 165 * sc, cy - 72 * sc), ap, ACCENT_RED, th, seed + 11, boil)
            _sketch_arrow(canvas, (cx + 265 * sc, cy - 115 * sc), (cx + 165 * sc, cy - 72 * sc), ap, ACCENT_RED, th, seed + 12, boil)

    elif subject == "magnet_field":
        _sketch_box(canvas, cx - 150 * sc, cy - 48 * sc, cx, cy + 48 * sc, _ease_out(min(1.0, p / 0.35)), ACCENT_RED, th + 1, seed + 1, boil, fill_color=ACCENT_RED, fill_alpha=0.18)
        _sketch_box(canvas, cx, cy - 48 * sc, cx + 150 * sc, cy + 48 * sc, _ease_out(min(1.0, p / 0.35)), ACCENT_BLUE, th + 1, seed + 2, boil, fill_color=ACCENT_BLUE, fill_alpha=0.18)
        fp = _ease_out(max(0.0, (p - 0.25) / 0.55))
        for k, rad_y in enumerate((115 * sc, 185 * sc)):
            _sketch_circle(canvas, (cx, cy), 220 * sc + k * 65 * sc, rad_y, fp, INK_SOFT, max(2, th - 1), seed + 10 + k, boil)

    elif subject == "sun_glare":
        r_sun = 125 * sc
        _sketch_circle(canvas, (cx, cy), r_sun, r_sun, _ease_out(min(1.0, p / 0.45)), ACCENT_ORANGE, th + 2, seed + 1, boil, fill_color=(255, 200, 75), fill_alpha=0.35)
        _sketch_circle(canvas, (cx, cy), r_sun * 0.72, r_sun * 0.72, _ease_out(max(0.0, (p - 0.15) / 0.45)), INK_DARK, th, seed + 2, boil)
        for k in range(16):
            ang = k * (2.0 * math.pi / 16.0) + t_local * 0.12
            rp = _ease_out(max(0.0, min(1.0, (p - 0.25 - (k % 4) * 0.05) / 0.40)))
            r0 = r_sun * 1.15
            r1 = r_sun * (1.75 if k % 2 == 0 else 1.48)
            _sketch_line(canvas, (cx + r0 * math.cos(ang), cy + r0 * math.sin(ang)), (cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)), rp, ACCENT_ORANGE if k % 2 == 0 else INK_DARK, th, seed + 20 + k, boil)

    elif subject == "expanding_universe":
        stretch = 1.0 + 0.16 * _ease_out(p)
        for i in range(-2, 3):
            y_g = cy + i * 70 * sc * stretch
            _sketch_line(canvas, (cx - 260 * sc * stretch, y_g), (cx + 260 * sc * stretch, y_g), _ease_out(min(1.0, p / 0.55)), INK_SOFT, max(2, th - 1), seed + 10 + i, boil)
            x_g = cx + i * 110 * sc * stretch
            _sketch_line(canvas, (x_g, cy - 170 * sc * stretch), (x_g, cy + 170 * sc * stretch), _ease_out(min(1.0, p / 0.55)), INK_SOFT, max(2, th - 1), seed + 30 + i, boil)
        ap = _ease_out(max(0.0, (p - 0.35) / 0.45))
        for ang in (0.0, math.pi * 0.5, math.pi, -math.pi * 0.5, 0.78, -0.78, 2.35, -2.35):
            _sketch_arrow(canvas, (cx + 75 * sc * math.cos(ang), cy + 55 * sc * math.sin(ang)), (cx + 230 * sc * math.cos(ang), cy + 165 * sc * math.sin(ang)), ap, ACCENT_ORANGE, th, seed + int(ang * 10) + 99, boil)

    elif subject == "light_wave":
        pts = []
        for i in range(65):
            u = i / 64.0
            x = x0 + 60 * sc + (w_box - 120 * sc) * u
            phase = 2.0 * math.pi * (6.2 * u - 2.3 * (u ** 2))
            y = cy + 95 * sc * math.sin(phase)
            pts.append((x, y))
        _sketch_line(canvas, (x0 + 50 * sc, cy), (x1 - 50 * sc, cy), _ease_out(min(1.0, p / 0.30)), INK_SOFT, max(2, th - 1), seed + 1, boil)
        half = len(pts) // 2
        _sketch_polyline(canvas, pts[: half + 1], _ease_out(min(1.0, p / 0.55)), ACCENT_BLUE, th + 2, seed + 5, boil)
        _sketch_polyline(canvas, pts[half:], _ease_out(max(0.0, (p - 0.35) / 0.55)), ACCENT_RED, th + 2, seed + 9, boil, show_tip=True)

    elif subject == "atom":
        _sketch_circle(canvas, (cx, cy), 34 * sc, 34 * sc, _ease_out(min(1.0, p / 0.30)), ACCENT_ORANGE, th + 1, seed + 1, boil, fill_color=ACCENT_ORANGE, fill_alpha=0.30)
        for idx_o, tilt in enumerate((0.0, 1.05, -1.05)):
            op = _ease_out(max(0.0, min(1.0, (p - 0.15 - idx_o * 0.14) / 0.45)))
            pts = []
            for k in range(45):
                a = 2.0 * math.pi * (k / 44.0)
                ex, ey = 215 * sc * math.cos(a), 72 * sc * math.sin(a)
                rx = ex * math.cos(tilt) - ey * math.sin(tilt)
                ry = ex * math.sin(tilt) + ey * math.cos(tilt)
                pts.append((cx + rx, cy + ry))
            _sketch_polyline(canvas, pts, op, INK_DARK, th, seed + 20 + idx_o * 7, boil)
            if op > 0.7:
                ea = t_local * 2.4 + idx_o * 2.1
                ex, ey = 215 * sc * math.cos(ea), 72 * sc * math.sin(ea)
                rx = ex * math.cos(tilt) - ey * math.sin(tilt)
                ry = ex * math.sin(tilt) + ey * math.cos(tilt)
                cv2.circle(canvas, (int(cx + rx), int(cy + ry)), max(6, int(11 * sc)), ACCENT_BLUE, -1, lineType=cv2.LINE_AA)

    elif subject == "black_hole":
        _sketch_circle(canvas, (cx, cy), 195 * sc, 56 * sc, _ease_out(min(1.0, p / 0.50)), ACCENT_ORANGE, th + 2, seed + 2, boil, fill_color=ACCENT_ORANGE, fill_alpha=0.16)
        _sketch_circle(canvas, (cx, cy), 86 * sc, 86 * sc, _ease_out(max(0.0, (p - 0.15) / 0.45)), INK_DARK, th + 2, seed + 5, boil, fill_color=INK_DARK, fill_alpha=0.92)
        ap = _ease_out(max(0.0, (p - 0.45) / 0.40))
        _sketch_arrow(canvas, (cx - 290 * sc, cy - 135 * sc), (cx - 115 * sc, cy - 60 * sc), ap, ACCENT_BLUE, th, seed + 12, boil, curve=35 * sc)
        _sketch_arrow(canvas, (cx + 290 * sc, cy + 135 * sc), (cx + 115 * sc, cy + 60 * sc), ap, ACCENT_BLUE, th, seed + 15, boil, curve=35 * sc)

    elif subject == "clock_time":
        _sketch_circle(canvas, (cx, cy), 155 * sc, 155 * sc, _ease_out(min(1.0, p / 0.42)), INK_DARK, th + 2, seed + 1, boil, fill_color=CREAM_CARD, fill_alpha=0.92)
        for k in range(12):
            a = k * (2.0 * math.pi / 12.0)
            _sketch_line(canvas, (cx + 128 * sc * math.cos(a), cy + 128 * sc * math.sin(a)), (cx + 146 * sc * math.cos(a), cy + 146 * sc * math.sin(a)), _ease_out(min(1.0, p / 0.50)), INK_DARK, max(2, th - 1), seed + 10 + k, boil)
        hp = _ease_out(max(0.0, (p - 0.30) / 0.45))
        _sketch_line(canvas, (cx, cy), (cx, cy - 95 * sc), hp, INK_DARK, th + 2, seed + 30, boil)
        _sketch_line(canvas, (cx, cy), (cx + 78 * sc, cy + 32 * sc), hp, ACCENT_ORANGE, th + 1, seed + 31, boil)

    elif subject == "telescope":
        tp = _ease_out(min(1.0, p / 0.48))
        px, py = cx - 40 * sc, cy + 25 * sc
        _sketch_line(canvas, (px, py), (px - 85 * sc, y1 - 35 * sc), tp, INK_DARK, th + 1, seed + 1, boil)
        _sketch_line(canvas, (px, py), (px + 75 * sc, y1 - 35 * sc), tp, INK_DARK, th + 1, seed + 2, boil)
        _sketch_line(canvas, (px, py), (px - 5 * sc, y1 - 30 * sc), tp, INK_DARK, th, seed + 3, boil)
        tube = [(px - 95 * sc, py + 25 * sc), (px + 125 * sc, py - 95 * sc), (px + 145 * sc, py - 52 * sc), (px - 82 * sc, py + 54 * sc), (px - 95 * sc, py + 25 * sc)]
        _sketch_polyline(canvas, tube, tp, INK_DARK, th + 1, seed + 7, boil)
        if p > 0.40:
            sp = _ease_out((p - 0.40) / 0.45)
            _sketch_arrow(canvas, (px + 150 * sc, py - 82 * sc), (cx + 260 * sc, y0 + 75 * sc), sp, ACCENT_ORANGE, th, seed + 15, boil)
            _draw_mini_icon(canvas, "star", cx + 295 * sc, y0 + 62 * sc, 42 * sc, sp, ACCENT_ORANGE, th, seed + 19, boil)

    elif subject == "brain_spark":
        bp = _ease_out(min(1.0, p / 0.50))
        _sketch_circle(canvas, (cx - 65 * sc, cy), 105 * sc, 130 * sc, bp, INK_DARK, th + 1, seed + 1, boil, fill_color=CREAM_CARD, fill_alpha=0.92)
        _sketch_circle(canvas, (cx + 65 * sc, cy), 105 * sc, 130 * sc, bp, INK_DARK, th + 1, seed + 2, boil, fill_color=CREAM_CARD, fill_alpha=0.92)
        _sketch_line(canvas, (cx, cy - 118 * sc), (cx, cy + 118 * sc), bp, INK_SOFT, th, seed + 3, boil)
        if p > 0.42:
            sp = _ease_out((p - 0.42) / 0.45)
            nodes = [(cx - 75 * sc, cy - 40 * sc), (cx + 70 * sc, cy - 35 * sc), (cx - 45 * sc, cy + 45 * sc), (cx + 55 * sc, cy + 40 * sc)]
            for i in range(len(nodes)):
                cv2.circle(canvas, (int(nodes[i][0]), int(nodes[i][1])), max(6, int(10 * sc)), ACCENT_ORANGE, -1, lineType=cv2.LINE_AA)
                if i < len(nodes) - 1:
                    _sketch_line(canvas, nodes[i], nodes[i + 1], sp, ACCENT_ORANGE, th, seed + 20 + i, boil)

    else:
        _sketch_circle(canvas, (cx, cy), 54 * sc, 54 * sc, _ease_out(min(1.0, p / 0.35)), ACCENT_ORANGE, th + 1, seed + 1, boil, fill_color=(255, 200, 75), fill_alpha=0.35)
        _sketch_circle(canvas, (cx, cy), 255 * sc, 120 * sc, _ease_out(max(0.0, (p - 0.12) / 0.50)), INK_SOFT, th, seed + 3, boil)
        if p > 0.35:
            ang = -0.6 + t_local * 0.9
            px, py = cx + 255 * sc * math.cos(ang), cy + 120 * sc * math.sin(ang)
            _sketch_circle(canvas, (px, py), 26 * sc, 26 * sc, 1.0, ACCENT_BLUE, th, seed + 9, boil, fill_color=ACCENT_BLUE, fill_alpha=0.28)


def _draw_explainer_mascot(
    canvas: np.ndarray,
    cx: float,
    cy: float,
    scale: float,
    expression: str,
    t_sec: float,
    boil: int,
) -> None:
    bob = math.sin(t_sec * 2.6) * (5.0 * scale)
    cy = cy + bob
    r = 45.0 * scale
    th = max(2, int(round(3.6 * scale)))

    ov = canvas.copy()
    cv2.ellipse(ov, (int(cx), int(cy + r * 1.48 - bob * 0.6)), (int(r * 0.92), int(r * 0.22)), 0, 0, 360, (215, 200, 175), -1)
    cv2.addWeighted(ov, 0.55, canvas, 0.45, 0, canvas)

    _sketch_circle(canvas, (cx, cy + r * 0.92), r * 0.62, r * 0.52, 1.0, INK_DARK, th, 401, boil, wobble=0.9, fill_color=CREAM_CARD, fill_alpha=0.96)
    _sketch_line(canvas, (cx - r * 0.44, cy + r * 0.52), (cx + r * 0.44, cy + r * 0.52), 1.0, ACCENT_ORANGE, th + 2, 405, boil, wobble=0.8)
    _sketch_circle(canvas, (cx, cy), r, r * 0.95, 1.0, INK_DARK, th, 411, boil, wobble=1.0, fill_color=(255, 252, 245), fill_alpha=0.98)

    _sketch_polyline(canvas, [(cx, cy - r * 0.95), (cx + r * 0.14, cy - r * 1.32), (cx + r * 0.34, cy - r * 1.24)], 1.0, INK_DARK, max(2, th - 1), 417, boil, wobble=0.7)
    cv2.circle(canvas, (int(cx + r * 0.38), int(cy - r * 1.22)), max(4, int(6.2 * scale)), ACCENT_ORANGE, -1, lineType=cv2.LINE_AA)

    expr = (expression or "curious_thinking").lower()
    ex_off = r * 0.30
    ey = cy - r * 0.08
    er = max(3, int(round(5.0 * scale)))

    if "amazed" in expr or "surprised" in expr:
        cv2.circle(canvas, (int(cx - ex_off), int(ey)), int(er * 1.45), INK_DARK, max(2, th - 1), lineType=cv2.LINE_AA)
        cv2.circle(canvas, (int(cx + ex_off), int(ey)), int(er * 1.45), INK_DARK, max(2, th - 1), lineType=cv2.LINE_AA)
        cv2.circle(canvas, (int(cx - ex_off), int(ey)), max(2, er // 2), INK_DARK, -1, lineType=cv2.LINE_AA)
        cv2.circle(canvas, (int(cx + ex_off), int(ey)), max(2, er // 2), INK_DARK, -1, lineType=cv2.LINE_AA)
        _sketch_circle(canvas, (cx, cy + r * 0.30), r * 0.15, r * 0.19, 1.0, INK_DARK, max(2, th - 1), 423, boil, wobble=0.6)
        _sketch_line(canvas, (cx - r * 1.15, cy - r * 0.8), (cx - r * 1.05, cy - r * 0.45), 1.0, ACCENT_ORANGE, th, 425, boil, wobble=0.5)
    elif "warm" in expr or "inspired" in expr:
        _sketch_polyline(canvas, [(cx - ex_off - er, ey + 2), (cx - ex_off, ey - er), (cx - ex_off + er, ey + 2)], 1.0, INK_DARK, th, 431, boil, wobble=0.5)
        _sketch_polyline(canvas, [(cx + ex_off - er, ey + 2), (cx + ex_off, ey - er), (cx + ex_off + er, ey + 2)], 1.0, INK_DARK, th, 433, boil, wobble=0.5)
        _sketch_polyline(canvas, [(cx - r * 0.25, cy + r * 0.22), (cx, cy + r * 0.38), (cx + r * 0.25, cy + r * 0.22)], 1.0, INK_DARK, th, 435, boil, wobble=0.5)
    elif "pointing" in expr or "explaining" in expr:
        cv2.circle(canvas, (int(cx - ex_off), int(ey)), er, INK_DARK, -1, lineType=cv2.LINE_AA)
        cv2.circle(canvas, (int(cx + ex_off), int(ey)), er, INK_DARK, -1, lineType=cv2.LINE_AA)
        _sketch_polyline(canvas, [(cx - r * 0.20, cy + r * 0.25), (cx + r * 0.04, cy + r * 0.34), (cx + r * 0.24, cy + r * 0.23)], 1.0, INK_DARK, th, 441, boil, wobble=0.5)
        _sketch_polyline(canvas, [(cx - r * 0.55, cy + r * 0.85), (cx - r * 1.25, cy + r * 0.42)], 1.0, INK_DARK, th, 443, boil, wobble=0.7)
    else:
        cv2.circle(canvas, (int(cx - ex_off), int(ey)), er, INK_DARK, -1, lineType=cv2.LINE_AA)
        cv2.circle(canvas, (int(cx + ex_off), int(ey)), er, INK_DARK, -1, lineType=cv2.LINE_AA)
        _sketch_line(canvas, (cx - ex_off - er, ey - r * 0.24), (cx - ex_off + er, ey - r * 0.28), 1.0, INK_DARK, max(2, th - 1), 451, boil, wobble=0.4)
        _sketch_line(canvas, (cx + ex_off - er, ey - r * 0.34), (cx + ex_off + er, ey - r * 0.20), 1.0, INK_DARK, max(2, th - 1), 453, boil, wobble=0.4)
        _sketch_line(canvas, (cx - r * 0.16, cy + r * 0.28), (cx + r * 0.16, cy + r * 0.24), 1.0, INK_DARK, th, 455, boil, wobble=0.5)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, max_w: int) -> List[str]:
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


def _measure_wrapped(text: str, font: ImageFont.FreeTypeFont, max_w: int, line_gap: int = 8) -> Tuple[int, int, List[str]]:
    lines = _wrap_text(_MEASURE_DRAW, text, font, max_w)
    if not lines:
        return 0, 0, []
    ws, hs = [], []
    for ln in lines:
        bb = _MEASURE_DRAW.textbbox((0, 0), ln, font=font)
        ws.append(bb[2] - bb[0])
        hs.append(bb[3] - bb[1])
    return max(ws), sum(hs) + line_gap * (len(lines) - 1), lines


def _draw_text_block(
    draw: ImageDraw.ImageDraw,
    text: str,
    x: float,
    cy: float,
    font: ImageFont.FreeTypeFont,
    fill: Tuple[int, int, int],
    max_w: int = 1200,
    align: str = "center",
    line_gap: int = 8,
) -> None:
    lines = _wrap_text(draw, text, font, max_w)
    if not lines:
        return
    sizes = [draw.textbbox((0, 0), ln, font=font) for ln in lines]
    hs = [b[3] - b[1] for b in sizes]
    ws = [b[2] - b[0] for b in sizes]
    total_h = sum(hs) + line_gap * (len(lines) - 1)
    y = cy - total_h * 0.5
    for ln, lw, lh, bb in zip(lines, ws, hs, sizes):
        tx = (x - lw * 0.5) if align == "center" else x
        draw.text((tx, y - bb[1]), ln, font=font, fill=fill)
        y += lh + line_gap


def _generate_flux_ink_sketch(prompt: str, out_jpg: Path) -> Optional[Path]:
    global _CF_QUOTA_EXHAUSTED
    if out_jpg.exists() and out_jpg.stat().st_size > 4096:
        return out_jpg
    if _CF_QUOTA_EXHAUSTED or not is_cloudflare_configured():
        return None

    full_prompt = (
        f"Minimalist black fountain-pen ink illustration on pure solid white paper background, "
        f"100SekundenPhysik educational whiteboard line-art style, clean crisp dark ink contours, "
        f"single centered subject: {prompt}. "
        f"High contrast black lines on pure #FFFFFF white background, subtle single orange accent, "
        f"NO text, NO letters, NO words, NO numbers, NO watermarks, NO dark background."
    )
    try:
        sig = inspect.signature(generate_cloudflare_flux_image)
        kwargs: Dict[str, Any] = {}
        if "steps" in sig.parameters:
            kwargs["steps"] = 4
        if "target_size" in sig.parameters:
            kwargs["target_size"] = (1280, 720)
        res = generate_cloudflare_flux_image(full_prompt, out_jpg, **kwargs)
        if out_jpg.exists() and out_jpg.stat().st_size > 4096:
            return out_jpg
        if isinstance(res, Path) and res.exists():
            return res
        _CF_QUOTA_EXHAUSTED = True
    except Exception as exc:
        if "429" in str(exc) or "neuron" in str(exc).lower():
            _CF_QUOTA_EXHAUSTED = True
        logger.info("%s", f'  [WARN][DrawnSimply] FLUX ink sketch unavailable -> using coded vignette ({str(exc)[:90]})')
    return None


def _prepare_ink_layer(img_path: Path, box_w: int, box_h: int) -> Tuple[np.ndarray, np.ndarray]:
    pil_im = Image.open(img_path).convert("RGB")
    pil_im.thumbnail((box_w, box_h), Image.Resampling.LANCZOS)
    arr = np.array(pil_im, dtype=np.float32)

    gray = 0.299 * arr[:, :, 0] + 0.587 * arr[:, :, 1] + 0.114 * arr[:, :, 2]
    alpha = np.clip((236.0 - gray) / 145.0, 0.0, 1.0)
    sat = np.max(arr, axis=2) - np.min(arr, axis=2)
    alpha = np.maximum(alpha, np.clip((sat - 35.0) / 120.0, 0.0, 0.92))

    is_neutral = (sat < 28.0)[:, :, None]
    ink_rgb = np.where(is_neutral, np.array(INK_DARK, dtype=np.float32), arr)
    return np.clip(ink_rgb, 0, 255).astype(np.uint8), alpha.astype(np.float32)


def _split_scene_into_timed_beats(
    narration: str,
    total_dur: float,
    timings: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    raw = re.sub(r"\s+", " ", (narration or "").strip())
    if not raw:
        return [{"idx": 1, "text": "Stay curious.", "start": 0.0, "end": total_dur}]

    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw) if s.strip()]
    chunks: List[str] = []
    for s in sents:
        words = s.split()
        if len(words) > 20:
            sub_parts = [p.strip() for p in re.split(r"(?<=,|;|—)\s+", s) if p.strip()]
            buf = ""
            for sp in sub_parts:
                if not buf:
                    buf = sp
                elif len((buf + " " + sp).split()) <= 16:
                    buf = buf + " " + sp
                else:
                    chunks.append(buf)
                    buf = sp
            if buf:
                chunks.append(buf)
        elif chunks and len(words) < 6 and len((chunks[-1] + " " + s).split()) <= 18:
            chunks[-1] = chunks[-1] + " " + s
        else:
            chunks.append(s)

    while len(chunks) > 6:
        best_i = min(range(len(chunks) - 1), key=lambda i: len(chunks[i].split()) + len(chunks[i + 1].split()))
        chunks[best_i] = chunks[best_i] + " " + chunks[best_i + 1]
        chunks.pop(best_i + 1)

    word_events = [t for t in (timings or []) if t.get("type") == "WordBoundary" and t.get("text")]
    total_words = max(1, sum(len(re.findall(r"[A-Za-z0-9']+", c)) for c in chunks))

    beats: List[Dict[str, Any]] = []
    w_cursor = 0
    prev_end = 0.0
    for i, ch in enumerate(chunks, 1):
        wc = max(1, len(re.findall(r"[A-Za-z0-9']+", ch)))
        if word_events and len(word_events) >= total_words * 0.7:
            en_i = min(len(word_events) - 1, w_cursor + wc - 1)
            st = prev_end if i > 1 else 0.0
            en = float(word_events[en_i]["end"]) if i < len(chunks) else total_dur
            en = max(st + 1.8, min(total_dur, en))
        else:
            st = prev_end
            en = total_dur if i == len(chunks) else min(total_dur, st + total_dur * (wc / total_words))
        w_cursor += wc
        prev_end = en
        beats.append({"idx": i, "text": ch, "start": round(st, 3), "end": round(en, 3)})

    if beats:
        beats[-1]["end"] = round(total_dur, 3)
    return beats


def _build_subtitle_chunks(narration: str, total_dur: float, timings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Splits punctuated narration cleanly and bridges short breath gaps (<= 0.45s) so captions never flicker."""
    raw = re.sub(r"\s+", " ", (narration or "").strip())
    if not raw:
        return []

    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", raw) if s.strip()]
    phrases: List[str] = []
    for s in sents:
        if len(s.split()) <= 10 and len(s) <= 58:
            phrases.append(s)
            continue
        clauses = [c.strip() for c in re.split(r"(?<=,|;|—)\s+", s) if c.strip()]
        for cl in clauses:
            words = cl.split()
            if len(words) <= 10 and len(cl) <= 58:
                phrases.append(cl)
            else:
                n_parts = max(2, math.ceil(len(words) / 8.0))
                step = math.ceil(len(words) / n_parts)
                for k in range(0, len(words), step):
                    phrases.append(" ".join(words[k : k + step]))

    word_events = [t for t in (timings or []) if t.get("type") == "WordBoundary" and t.get("text")]
    total_words = max(1, sum(len(re.findall(r"[A-Za-z0-9']+", p)) for p in phrases))

    out: List[Dict[str, Any]] = []
    w_cursor = 0
    prev_end = 0.0
    for idx_p, ph in enumerate(phrases):
        wc = max(1, len(re.findall(r"[A-Za-z0-9']+", ph)))
        if word_events and len(word_events) >= total_words * 0.7:
            st_i = min(len(word_events) - 1, w_cursor)
            en_i = min(len(word_events) - 1, w_cursor + wc - 1)
            st = max(prev_end, float(word_events[st_i]["start"]) - 0.04) if idx_p > 0 else 0.0
            en = min(total_dur, float(word_events[en_i]["end"]) + 0.14) if idx_p < len(phrases) - 1 else total_dur
            en = max(st + 0.45, en)
        else:
            st = prev_end
            en = total_dur if idx_p == len(phrases) - 1 else min(total_dur, st + total_dur * (wc / total_words))
        w_cursor += wc
        prev_end = en
        out.append({"start": round(st, 3), "end": round(en, 3), "text": ph})

    # Bridge short pauses (<= 0.45s) so subtitles stay silky-continuous without blink
    for i in range(len(out) - 1):
        gap = out[i + 1]["start"] - out[i]["end"]
        if 0.0 < gap <= 0.45:
            out[i]["end"] = out[i + 1]["start"]
    return out


def _fallback_beat_plan(beat_text: str, beat_idx: int, scene_label: str) -> Dict[str, Any]:
    low = beat_text.lower()
    if beat_idx == 1 and any(k in low for k in ("look up", "night sky", "peaceful", "dark")):
        return {
            "template": "sketch_vignette",
            "title": "A Dark, Peaceful Sky",
            "subtitle": "Look up on any clear night...",
            "sketch_subject": "night_sky_observer",
            "expression": "curious_thinking",
        }
    if any(k in low for k in ("star", "sky", "trillion", "infinite", "galaxy", "universe")):
        return {
            "template": "starfield_sim",
            "title": scene_label or "Night Sky Paradox",
            "subtitle": "Every line of sight meets a star",
            "count": 135 if ("trillion" in low or "infinite" in low or "bright" in low) else 48,
            "fill_bright": ("bright" in low or "sun" in low),
            "show_rays": ("line of sight" in low or "hit" in low or "bright" in low),
            "expression": "amazed_surprised" if "bright" in low else "explaining_pointing",
        }
    if any(k in low for k in ("vs", "instead", "but", "however", "compare", "unlike", "why isn")):
        return {
            "template": "comparison_split",
            "title": scene_label or "The Paradox",
            "left_title": "What We Expect",
            "left_items": ["Infinite stars", "Blinding bright sky"],
            "left_icon": "sun",
            "right_title": "What We See",
            "right_items": ["Deep dark night", "Tiny scattered specks"],
            "right_icon": "moon",
            "highlight_side": "right",
            "expression": "curious_thinking",
        }
    return {
        "template": "sketch_vignette",
        "title": scene_label or "Key Concept",
        "subtitle": beat_text[:68],
        "sketch_subject": _pick_vignette_subject(beat_text),
        "expression": "explaining_pointing",
    }


def _plan_drawn_scene_beats(
    episode_code: str,
    scene: Dict[str, Any],
    beats: List[Dict[str, Any]],
    plan_cache_path: Path,
    allow_flux_sketch: bool = True,
) -> List[Dict[str, Any]]:
    if plan_cache_path.exists():
        try:
            cached = json.loads(plan_cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, list) and len(cached) == len(beats):
                return cached
        except Exception:
            pass

    beats_brief = "\n".join(
        f"Beat {b['idx']} [{b['start']:.1f}s-{b['end']:.1f}s]: \"{b['text']}\""
        for b in beats
    )
    subjects_csv = "|".join(VIGNETTE_SUBJECTS)
    prompt = (
        "You are the Lead Whiteboard & Physics Animator for 'Explainer — Drawn Simply' (100SekundenPhysik style: warm cream paper, crisp dark ink, orange highlighter).\n"
        f"Scene {scene.get('scene_id')}: {scene.get('chapter_label', '')}\n"
        f"Scene Visual Direction: {scene.get('visual_direction', '')}\n"
        f"Beats to animate sequentially:\n{beats_brief}\n\n"
        "For EACH beat, pick the BEST visual template from:\n"
        f"1. `sketch_vignette`: {{title, subtitle (<= 55 chars), sketch_subject ({subjects_csv}), expression}}\n"
        "2. `starfield_sim`: {title, subtitle, count (30-180), fill_bright (bool), show_rays (bool), expression}\n"
        "3. `comparison_split`: {title, left_title, left_items (2-3 short items <= 30 chars each), left_icon (star|sun|moon|inf|clock|earth|check|cross|bolt|question), right_title, right_items (2-3 short items <= 30 chars each), right_icon, highlight_side ('left'|'right'), expression}\n"
        "4. `flow_chain`: {title, steps (3 or 4 short labels <= 22 chars each), highlight_last (bool), caption_note, expression}\n"
        "5. `equation_hero`: {title, hero_text (<= 24 chars), sub_note (<= 60 chars), left_callout, right_callout, expression}\n"
        "6. `chart_draw`: {title, curve_type ('exponential'|'linear_up'|'linear_down'|'bell'|'plateau'|'bars'), x_label, y_label, callout, expression}\n"
        "7. `scale_balance`: {title, left_label, right_label, tilt ('left'|'right'|'even'), caption_note, expression}\n"
        "8. `concept_radial`: {title, center_label (<= 18 chars, DIFFERENT from title), nodes (3-4 short concrete labels <= 22 chars), expression}\n"
        "Allowed `expression` values: curious_thinking | explaining_pointing | amazed_surprised | warm_inspired.\n\n"
        "RULES:\n"
        "- Prefer `sketch_vignette` for vivid concrete science scenes.\n"
        "- In `comparison_split`, ALWAYS pick matching semantic icons (e.g. `sun` for bright/heat, `moon` for dark/night/void, `check` vs `cross`).\n"
        "- Keep ALL titles and labels crisp, short (2-5 words), and NEVER duplicate the exact same text twice on screen.\n\n"
        'Return ONLY valid JSON: {"beats": [ { "beat_idx": 1, "template": "...", "expression": "...", ...fields } ]}'
    )

    expr_cycle = ("curious_thinking", "explaining_pointing", "amazed_surprised", "warm_inspired")
    planned: List[Dict[str, Any]] = []
    try:
        res, mod = call_explainer_llm(
            prompt,
            agent_name=f"DrawnSimplyDirector:{episode_code}:S{int(scene.get('scene_id') or 1):02d}",
            expect_json=True,
            temperature=0.35,
            max_tokens=2200,
        )
        raw_list = (res.get("beats") if isinstance(res, dict) else None) or []
        logger.info("%s", f'  [OK][DrawnDirector] Planned {len(raw_list)} whiteboard beats via {mod}')
        for i, b in enumerate(beats):
            item = raw_list[i] if i < len(raw_list) and isinstance(raw_list[i], dict) else _fallback_beat_plan(b["text"], i + 1, str(scene.get("chapter_label") or ""))
            tpl = str(item.get("template") or "").strip()
            if tpl not in ALLOWED_TEMPLATES or (tpl == "ink_sketch_hero" and not allow_flux_sketch):
                item = _fallback_beat_plan(b["text"], i + 1, str(scene.get("chapter_label") or ""))
            merged = dict(item)
            merged["beat_idx"] = b["idx"]
            merged["text"] = b["text"]
            merged["start"] = b["start"]
            merged["end"] = b["end"]
            if not str(merged.get("expression") or "").strip():
                merged["expression"] = expr_cycle[i % len(expr_cycle)]
            planned.append(merged)
    except Exception as exc:
        logger.info("%s", f'  [WARN][DrawnDirector] Fallback templates used: {str(exc)[:120]}')
        for i, b in enumerate(beats):
            fb = _fallback_beat_plan(b["text"], i + 1, str(scene.get("chapter_label") or ""))
            fb.update({"beat_idx": b["idx"], "text": b["text"], "start": b["start"], "end": b["end"]})
            planned.append(fb)

    plan_cache_path.write_text(json.dumps(planned, ensure_ascii=False, indent=2), encoding="utf-8")
    return planned


def _render_template_frame(
    canvas: np.ndarray,
    beat: Dict[str, Any],
    p: float,
    t_local: float,
    boil: int,
    w: int,
    h: int,
    scene_seed: int,
    prev_beat: Optional[Dict[str, Any]] = None,
    ink_asset: Optional[Tuple[np.ndarray, np.ndarray]] = None,
) -> Image.Image:
    sc = w / 1920.0
    th = max(2, int(round(4.0 * sc)))
    tpl = str(beat.get("template") or "sketch_vignette")
    seed = int(beat.get("beat_idx") or 1) * 37 + scene_seed

    sx0, sy0 = int(110 * sc), int(125 * sc)
    sx1, sy1 = int(1660 * sc), int(870 * sc)
    scx, scy = (sx0 + sx1) * 0.5, (sy0 + sy1) * 0.5
    sw, sh = sx1 - sx0, sy1 - sy0

    text_ops: List[Tuple[str, float, float, ImageFont.FreeTypeFont, Tuple[int, int, int], int, str]] = []
    f_title = _load_font(int(50 * sc), "hand")
    f_h2 = _load_font(int(36 * sc), "bold")
    f_body = _load_font(int(30 * sc), "body")
    f_small = _load_font(int(24 * sc), "body")
    f_hero = _load_font(int(74 * sc), "hand")

    title = str(beat.get("title") or "").strip()
    if title:
        title_p = _ease_out(min(1.0, p / 0.28))
        tw_m, th_m, _ = _measure_wrapped(title, f_title, int(sw * 0.84))
        hl_pad_x = 22 * sc
        ty_c = sy0 + 22 * sc
        _draw_highlighter(
            canvas,
            scx - tw_m * 0.5 - hl_pad_x,
            ty_c - th_m * 0.14,
            scx + tw_m * 0.5 + hl_pad_x,
            ty_c + th_m * 0.56,
            title_p,
            ACCENT_ORANGE,
            0.22,
        )
        ul_half = max(140 * sc, tw_m * 0.5 + 26 * sc)
        _sketch_line(canvas, (scx - ul_half, ty_c + th_m * 0.62 + 8 * sc), (scx + ul_half, ty_c + th_m * 0.62 + 8 * sc), title_p, INK_DARK, max(2, th - 1), seed + 1, boil)
        text_ops.append((title, scx, ty_c, f_title, INK_DARK, int(sw * 0.84), "center"))

    if tpl == "starfield_sim":
        continuing = (prev_beat is not None and str(prev_beat.get("template") or "") == "starfield_sim")
        base_p = 1.0 if continuing else _ease_out(min(1.0, p / 0.25))
        obs_p = 1.0 if continuing else _ease_out(min(1.0, p / 0.30))

        bx0, by0 = sx0 + 40 * sc, sy0 + 98 * sc
        bx1, by1 = sx1 - 40 * sc, sy1 - 40 * sc
        fill_bright = bool(beat.get("fill_bright", False))
        show_rays = bool(beat.get("show_rays", True))
        prev_count = max(0, int(prev_beat.get("count") or 0)) if continuing else 0
        n_stars = max(prev_count + 20, min(200, int(beat.get("count") or 90)))

        if fill_bright and p > 0.22:
            glow_a = min(0.46, ((p - 0.22) / 0.72) * 0.46)
            ov = canvas.copy()
            cv2.rectangle(ov, (int(bx0), int(by0)), (int(bx1), int(by1)), (255, 198, 70), -1)
            cv2.addWeighted(ov, glow_a, canvas, 1.0 - glow_a, 0, canvas)

        sf_seed = scene_seed * 17 + 5
        _sketch_box(canvas, bx0, by0, bx1, by1, base_p, INK_DARK, th, sf_seed, boil, fill_color=None, fill_alpha=0.0)

        hz_y = by1 - 78 * sc
        hz_pts = [(bx0 + (bx1 - bx0) * (k / 16.0), hz_y - math.sin(math.pi * k / 16.0) * 28 * sc) for k in range(17)]
        _sketch_polyline(canvas, hz_pts, base_p, INK_DARK, th, sf_seed + 9, boil)

        ox, oy = (bx0 + bx1) * 0.5, hz_y - 34 * sc
        _sketch_circle(canvas, (ox, oy - 36 * sc), 14 * sc, 14 * sc, obs_p, INK_DARK, max(2, th - 1), sf_seed + 12, boil)
        _sketch_line(canvas, (ox, oy - 22 * sc), (ox, oy + 12 * sc), obs_p, INK_DARK, max(2, th - 1), sf_seed + 13, boil)
        _sketch_line(canvas, (ox, oy + 12 * sc), (ox - 12 * sc, oy + 32 * sc), obs_p, INK_DARK, max(2, th - 1), sf_seed + 14, boil)
        _sketch_line(canvas, (ox, oy + 12 * sc), (ox + 12 * sc, oy + 32 * sc), obs_p, INK_DARK, max(2, th - 1), sf_seed + 15, boil)

        rng = np.random.default_rng(sf_seed * 41 + 9)
        star_progress = max(0.0, min(1.0, (p - (0.04 if continuing else 0.14)) / 0.78))
        visible_n = prev_count + int(round((n_stars - prev_count) * (star_progress ** 1.25)))
        ray_targets: List[Tuple[float, float]] = []
        for k in range(n_stars):
            sx = float(rng.uniform(bx0 + 36 * sc, bx1 - 36 * sc))
            sy = float(rng.uniform(by0 + 32 * sc, hz_y - 85 * sc))
            sr = float(rng.uniform(3.2, 8.2)) * sc
            if k < visible_n:
                col = ACCENT_ORANGE if (k % 3 == 0 or fill_bright) else INK_DARK
                cv2.circle(canvas, (int(sx), int(sy)), max(2, int(sr * 0.55)), col, -1, lineType=cv2.LINE_AA)
                if k % 5 == 0:
                    cv2.line(canvas, (int(sx - sr * 1.4), int(sy)), (int(sx + sr * 1.4), int(sy)), col, max(1, int(2 * sc)), lineType=cv2.LINE_AA)
                    cv2.line(canvas, (int(sx), int(sy - sr * 1.4)), (int(sx), int(sy + sr * 1.4)), col, max(1, int(2 * sc)), lineType=cv2.LINE_AA)
                if k < 9:
                    ray_targets.append((sx, sy))

        if show_rays and p > (0.12 if continuing else 0.35):
            rp = _ease_out((p - (0.12 if continuing else 0.35)) / 0.45)
            for idx_r, (rx, ry) in enumerate(ray_targets[:7]):
                _sketch_line(canvas, (ox, oy - 36 * sc), (rx, ry), rp, ACCENT_ORANGE, max(2, int(2.5 * sc)), sf_seed + 80 + idx_r, boil, wobble=0.9)

        sub = str(beat.get("subtitle") or beat.get("highlight_word") or "").strip()
        if sub and p > 0.38:
            sub_w, sub_h, _ = _measure_wrapped(sub, f_body, int(sw * 0.75))
            sy_c = by1 - 33 * sc
            _draw_highlighter(canvas, scx - sub_w * 0.5 - 18 * sc, sy_c - sub_h * 0.20, scx + sub_w * 0.5 + 18 * sc, sy_c + sub_h * 0.58, (p - 0.38) / 0.35, ACCENT_ORANGE, 0.28)
            text_ops.append((sub, scx, sy_c, f_body, INK_DARK, int(sw * 0.75), "center"))

    elif tpl == "comparison_split":
        l_items = [str(x) for x in (beat.get("left_items") or [])][:3]
        r_items = [str(x) for x in (beat.get("right_items") or [])][:3]
        max_items = max(1, len(l_items), len(r_items))

        card_h = min(sy1 - sy0 - 120 * sc, (275 + max_items * 98) * sc)
        top_y = (sy0 + 95 * sc + sy1 - 25 * sc) * 0.5 - card_h * 0.5
        bot_y = top_y + card_h
        mid_x = scx

        _sketch_line(canvas, (mid_x, top_y + 12 * sc), (mid_x, bot_y - 12 * sc), _ease_out(min(1.0, p / 0.35)), INK_SOFT, max(2, th - 1), seed + 2, boil)
        _sketch_circle(canvas, (mid_x, (top_y + bot_y) * 0.5), 32 * sc, 32 * sc, _ease_out(min(1.0, p / 0.40)), ACCENT_ORANGE, th, seed + 3, boil, fill_color=PAPER_BG, fill_alpha=0.98)
        text_ops.append(("VS", mid_x, (top_y + bot_y) * 0.5, f_small, ACCENT_ORANGE, 80, "center"))

        hl_side = str(beat.get("highlight_side") or "right").lower()
        l_title = str(beat.get("left_title") or "Expectation")
        r_title = str(beat.get("right_title") or "Reality")
        l_icon = str(beat.get("left_icon") or l_title)
        r_icon = str(beat.get("right_icon") or r_title)
        if l_icon.lower() in ("question", "other", ""):
            l_icon = f"{l_title} {' '.join(l_items)}"
        if r_icon.lower() in ("question", "other", ""):
            r_icon = f"{r_title} {' '.join(r_items)}"

        sides = [
            ("left", sx0 + 34 * sc, mid_x - 52 * sc, l_title, l_items, l_icon),
            ("right", mid_x + 52 * sc, sx1 - 34 * sc, r_title, r_items, r_icon),
        ]
        for s_idx, (sname, x0, x1, stitle, items, icon) in enumerate(sides):
            sp = _ease_out(max(0.0, min(1.0, (p - s_idx * 0.16) / 0.40)))
            cx = (x0 + x1) * 0.5
            col = ACCENT_ORANGE if sname == hl_side else INK_DARK
            _sketch_box(canvas, x0, top_y, x1, bot_y, sp, col, th, seed + 20 + s_idx * 19, boil, fill_color=CREAM_CARD, fill_alpha=0.88)
            _draw_mini_icon(canvas, icon, cx, top_y + 84 * sc, 46 * sc, sp, col, th, seed + 60 + s_idx * 13, boil)
            if sp > 0.22:
                st_w, st_h, _ = _measure_wrapped(stitle, f_h2, int((x1 - x0) * 0.84))
                sty = top_y + 172 * sc
                if sname == hl_side:
                    _draw_highlighter(canvas, cx - st_w * 0.5 - 14 * sc, sty - st_h * 0.18, cx + st_w * 0.5 + 14 * sc, sty + st_h * 0.56, sp, ACCENT_ORANGE, 0.26)
                text_ops.append((stitle, cx, sty, f_h2, INK_DARK, int((x1 - x0) * 0.84), "center"))
            for j, it in enumerate(items):
                ip = max(0.0, min(1.0, (p - (0.28 + s_idx * 0.14 + j * 0.11)) / 0.22))
                if ip > 0.15:
                    iy = top_y + (262 + j * 94) * sc
                    dot_x = x0 + 52 * sc
                    cv2.circle(canvas, (int(dot_x), int(iy)), max(5, int(6.5 * sc)), col, -1, lineType=cv2.LINE_AA)
                    text_ops.append((it, dot_x + 24 * sc, iy, f_body, INK_DARK, int((x1 - dot_x) - 56 * sc), "left"))

    elif tpl == "flow_chain":
        steps = [str(s) for s in (beat.get("steps") or ["Cause", "Chain Reaction", "Result"])][:4]
        n = max(2, len(steps))
        gap = 72 * sc
        box_w = min(330 * sc, (sw - 40 * sc - gap * (n - 1)) / n)
        box_h = 220 * sc
        total_w = n * box_w + (n - 1) * gap
        start_x = scx - total_w * 0.5
        by0 = scy - box_h * 0.5 + 15 * sc
        by1 = by0 + box_h

        for i, label in enumerate(steps):
            sp = _ease_out(max(0.0, min(1.0, (p - i * (0.72 / n)) / 0.28)))
            bx0 = start_x + i * (box_w + gap)
            bx1 = bx0 + box_w
            is_last = (i == n - 1) and bool(beat.get("highlight_last", True))
            col = ACCENT_ORANGE if is_last else INK_DARK
            _sketch_box(canvas, bx0, by0, bx1, by1, sp, col, th, seed + i * 29, boil, fill_color=CREAM_CARD, fill_alpha=0.90)
            if sp > 0.2:
                _sketch_circle(canvas, (bx0 + 36 * sc, by0 + 36 * sc), 22 * sc, 22 * sc, sp, col, max(2, th - 1), seed + i * 31, boil, fill_color=ACCENT_ORANGE if is_last else PAPER_BG, fill_alpha=0.25)
                text_ops.append((str(i + 1), bx0 + 36 * sc, by0 + 35 * sc, f_small, INK_DARK, 60, "center"))
                text_ops.append((label, (bx0 + bx1) * 0.5, (by0 + by1) * 0.5 + 14 * sc, f_body, INK_DARK, int(box_w * 0.84), "center"))
            if i < n - 1:
                ap = _ease_out(max(0.0, min(1.0, (p - (i + 0.55) * (0.72 / n)) / 0.22)))
                _sketch_arrow(canvas, (bx1 + 8 * sc, (by0 + by1) * 0.5), (bx1 + gap - 8 * sc, (by0 + by1) * 0.5), ap, ACCENT_ORANGE, th, seed + 100 + i * 11, boil, curve=-18 * sc)

        note = str(beat.get("caption_note") or "").strip()
        if note and p > 0.65:
            text_ops.append((note, scx, by1 + 78 * sc, f_body, INK_SOFT, int(sw * 0.82), "center"))

    elif tpl == "equation_hero":
        hero = str(beat.get("hero_text") or beat.get("title") or "E = mc²").strip()
        sub = str(beat.get("sub_note") or "").strip()
        l_call = str(beat.get("left_callout") or "").strip()
        r_call = str(beat.get("right_callout") or "").strip()

        hw, hh, _ = _measure_wrapped(hero, f_hero, int(sw * 0.82))
        hp = _ease_out(min(1.0, p / 0.42))
        _draw_highlighter(canvas, scx - hw * 0.5 - 28 * sc, scy - hh * 0.16, scx + hw * 0.5 + 28 * sc, scy + hh * 0.54, hp, ACCENT_ORANGE, 0.24)
        _sketch_circle(canvas, (scx, scy - 6 * sc), max(260 * sc, hw * 0.58 + 65 * sc), max(105 * sc, hh * 0.72 + 45 * sc), _ease_out(max(0.0, (p - 0.20) / 0.45)), ACCENT_ORANGE, th + 1, seed + 7, boil, overshoot_deg=24.0)
        text_ops.append((hero, scx, scy - 6 * sc, f_hero, INK_DARK, int(sw * 0.82), "center"))

        if sub and p > 0.42:
            text_ops.append((sub, scx, scy + 178 * sc, f_h2, INK_SOFT, int(sw * 0.80), "center"))
        if l_call and p > 0.52:
            ap = _ease_out((p - 0.52) / 0.30)
            _sketch_arrow(canvas, (sx0 + 180 * sc, scy + 245 * sc), (scx - 220 * sc, scy + 88 * sc), ap, INK_DARK, th, seed + 33, boil, curve=-35 * sc)
            text_ops.append((l_call, sx0 + 210 * sc, scy + 275 * sc, f_small, INK_DARK, int(420 * sc), "center"))
        if r_call and p > 0.62:
            ap = _ease_out((p - 0.62) / 0.30)
            _sketch_arrow(canvas, (sx1 - 180 * sc, scy + 245 * sc), (scx + 220 * sc, scy + 88 * sc), ap, ACCENT_TEAL, th, seed + 45, boil, curve=35 * sc)
            text_ops.append((r_call, sx1 - 210 * sc, scy + 275 * sc, f_small, ACCENT_TEAL, int(420 * sc), "center"))

    elif tpl == "chart_draw":
        gx0, gy0 = sx0 + 160 * sc, sy0 + 125 * sc
        gx1, gy1 = sx1 - 140 * sc, sy1 - 95 * sc
        ax_p = _ease_out(min(1.0, p / 0.30))
        _sketch_arrow(canvas, (gx0, gy1), (gx0, gy0), ax_p, INK_DARK, th, seed + 2, boil)
        _sketch_arrow(canvas, (gx0, gy1), (gx1, gy1), ax_p, INK_DARK, th, seed + 4, boil)

        ctype = str(beat.get("curve_type") or "exponential").lower()
        cp = _ease_out(max(0.0, min(1.0, (p - 0.22) / 0.58)))
        gw, gh = gx1 - gx0 - 40 * sc, gy1 - gy0 - 45 * sc

        if ctype == "bars":
            heights = [0.22, 0.42, 0.68, 0.94]
            bw = gw / (len(heights) * 1.7)
            for idx_b, hv in enumerate(heights):
                bp = _ease_out(max(0.0, min(1.0, (cp * len(heights)) - idx_b)))
                bx0 = gx0 + 55 * sc + idx_b * (bw * 1.55)
                by_top = gy1 - gh * hv * bp
                col = ACCENT_ORANGE if idx_b == len(heights) - 1 else INK_DARK
                _sketch_box(canvas, bx0, by_top, bx0 + bw, gy1 - 3 * sc, bp, col, th, seed + 20 + idx_b * 7, boil, fill_color=col, fill_alpha=0.20)
            peak_pt = (gx0 + 55 * sc + 3 * (bw * 1.55) + bw * 0.5, gy1 - gh * 0.94)
        else:
            pts = []
            for i in range(33):
                u = i / 32.0
                if ctype == "linear_up":
                    v = 0.08 + 0.85 * u
                elif ctype == "linear_down":
                    v = 0.92 - 0.80 * u
                elif ctype == "bell":
                    v = 0.08 + 0.84 * math.exp(-((u - 0.5) ** 2) / 0.055)
                elif ctype == "plateau":
                    v = 0.08 + 0.82 * (1.0 - math.exp(-5.0 * u))
                else:
                    v = 0.06 + 0.88 * (u ** 2.6)
                pts.append((gx0 + 20 * sc + gw * u, gy1 - 15 * sc - gh * v))
            _sketch_polyline(canvas, pts, cp, ACCENT_ORANGE, th + 2, seed + 19, boil, show_tip=True)
            peak_pt = pts[16] if ctype == "bell" else pts[-2]

        text_ops.append((str(beat.get("x_label") or "Time / Distance"), (gx0 + gx1) * 0.5, gy1 + 44 * sc, f_small, INK_SOFT, int(gw), "center"))
        text_ops.append((str(beat.get("y_label") or "Intensity"), gx0 - 20 * sc, gy0 - 28 * sc, f_small, INK_SOFT, int(280 * sc), "center"))

        callout = str(beat.get("callout") or "").strip()
        if callout and p > 0.65:
            cap = _ease_out((p - 0.65) / 0.25)
            _sketch_circle(canvas, peak_pt, 18 * sc, 18 * sc, cap, ACCENT_RED, th, seed + 61, boil)
            tx = min(gx1 - 120 * sc, max(gx0 + 180 * sc, peak_pt[0] - 180 * sc))
            ty = max(gy0 + 45 * sc, peak_pt[1] - 70 * sc)
            _sketch_arrow(canvas, (tx, ty + 20 * sc), (peak_pt[0] - 18 * sc, peak_pt[1] - 8 * sc), cap, ACCENT_RED, max(2, th - 1), seed + 63, boil, curve=-20 * sc)
            text_ops.append((callout, tx, ty - 10 * sc, f_body, ACCENT_RED, int(420 * sc), "center"))

    elif tpl == "scale_balance":
        tilt_mode = str(beat.get("tilt") or "right").lower()
        target_ang = -0.22 if tilt_mode == "left" else (0.22 if tilt_mode == "right" else 0.0)
        ang = target_ang * _ease_in_out(max(0.0, min(1.0, (p - 0.25) / 0.50)))
        piv = (scx, scy + 115 * sc)
        beam_half = 420 * sc

        fp = _ease_out(min(1.0, p / 0.30))
        tri = [(piv[0], piv[1]), (piv[0] - 68 * sc, piv[1] + 125 * sc), (piv[0] + 68 * sc, piv[1] + 125 * sc), (piv[0], piv[1])]
        _sketch_polyline(canvas, tri, fp, INK_DARK, th, seed + 3, boil)

        lx = piv[0] - beam_half * math.cos(ang)
        ly = piv[1] - beam_half * math.sin(ang)
        rx = piv[0] + beam_half * math.cos(ang)
        ry = piv[1] + beam_half * math.sin(ang)
        bp = _ease_out(max(0.0, min(1.0, (p - 0.12) / 0.32)))
        _sketch_line(canvas, (lx, ly), (rx, ry), bp, INK_DARK, th + 2, seed + 9, boil)

        l_lbl = str(beat.get("left_label") or "Side A")
        r_lbl = str(beat.get("right_label") or "Side B")
        for idx_s, (px, py, lbl, is_heavy) in enumerate([(lx, ly, l_lbl, tilt_mode == "left"), (rx, ry, r_lbl, tilt_mode == "right")]):
            col = ACCENT_ORANGE if is_heavy else INK_DARK
            _sketch_line(canvas, (px, py), (px - 60 * sc, py + 110 * sc), bp, col, max(2, th - 1), seed + 20 + idx_s * 7, boil)
            _sketch_line(canvas, (px, py), (px + 60 * sc, py + 110 * sc), bp, col, max(2, th - 1), seed + 23 + idx_s * 7, boil)
            _sketch_line(canvas, (px - 95 * sc, py + 110 * sc), (px + 95 * sc, py + 110 * sc), bp, col, th + 1, seed + 25 + idx_s * 7, boil)
            if p > 0.30:
                if is_heavy:
                    lw_m, lh_m, _ = _measure_wrapped(lbl, f_h2, int(360 * sc))
                    _draw_highlighter(canvas, px - lw_m * 0.5 - 14 * sc, py - 60 * sc - lh_m * 0.18, px + lw_m * 0.5 + 14 * sc, py - 60 * sc + lh_m * 0.56, (p - 0.30) / 0.35, ACCENT_ORANGE, 0.25)
                text_ops.append((lbl, px, py - 60 * sc, f_h2, INK_DARK, int(360 * sc), "center"))

        note = str(beat.get("caption_note") or "").strip()
        if note and p > 0.62:
            text_ops.append((note, scx, sy1 - 24 * sc, f_body, INK_SOFT, int(sw * 0.80), "center"))

    elif tpl == "ink_sketch_hero" and ink_asset is not None:
        ink_rgb, ink_alpha = ink_asset
        ih, iw = ink_rgb.shape[:2]
        frame_w, frame_h = int(iw + 40 * sc), int(ih + 40 * sc)
        fx0 = int(scx - frame_w * 0.5)
        fy0 = int(scy - frame_h * 0.5 + 20 * sc)
        fx1, fy1 = fx0 + frame_w, fy0 + frame_h

        rev = _ease_out(max(0.0, min(1.0, (p - 0.08) / 0.68)))
        iy0, ix0 = int(fy0 + 20 * sc), int(fx0 + 20 * sc)
        iy1, ix1 = min(h, iy0 + ih), min(w, ix0 + iw)
        rh, rw = max(0, iy1 - iy0), max(0, ix1 - ix0)
        if rh > 0 and rw > 0 and rev > 0.01:
            yy, xx = np.mgrid[0:rh, 0:rw].astype(np.float32)
            diag = (xx / max(1.0, rw) * 0.65 + yy / max(1.0, rh) * 0.35)
            mask = np.clip((rev * 1.18 - diag) * 6.0, 0.0, 1.0)
            a = (ink_alpha[:rh, :rw] * mask)[:, :, None]
            roi = canvas[iy0:iy1, ix0:ix1].astype(np.float32)
            blended = roi * (1.0 - a) + ink_rgb[:rh, :rw].astype(np.float32) * a
            canvas[iy0:iy1, ix0:ix1] = np.clip(blended, 0, 255).astype(np.uint8)

        _sketch_box(canvas, fx0, fy0, fx1, fy1, _ease_out(min(1.0, p / 0.35)), INK_DARK, th, seed + 13, boil, fill_color=None, fill_alpha=0.0)
        callout = str(beat.get("callout_label") or beat.get("subtitle") or "").strip()
        if callout and p > 0.55:
            cw_m, ch_m, _ = _measure_wrapped(callout, f_body, int(sw * 0.80))
            cy_c = fy1 + 36 * sc
            _draw_highlighter(canvas, scx - cw_m * 0.5 - 16 * sc, cy_c - ch_m * 0.18, scx + cw_m * 0.5 + 16 * sc, cy_c + ch_m * 0.56, (p - 0.55) / 0.30, ACCENT_ORANGE, 0.26)
            text_ops.append((callout, scx, cy_c, f_body, INK_DARK, int(sw * 0.80), "center"))

    elif tpl == "concept_radial":
        center_lbl = str(beat.get("center_label") or "Core Principle").strip()
        if center_lbl.lower() == title.lower():
            center_lbl = "Key Factor"
        nodes = [str(x) for x in (beat.get("nodes") or []) if str(x).strip()][:4]
        if len(nodes) < 2:
            nodes = ["Scale", "Light", "Distance"]
        _sketch_circle(canvas, (scx, scy + 15 * sc), 160 * sc, 94 * sc, _ease_out(min(1.0, p / 0.32)), ACCENT_ORANGE, th + 1, seed + 5, boil, fill_color=CREAM_CARD, fill_alpha=0.92)
        text_ops.append((center_lbl, scx, scy + 15 * sc, f_h2, INK_DARK, int(275 * sc), "center"))

        angles = [-2.45, -0.68, 0.68, 2.45][: len(nodes)]
        for i, (nlbl, ang) in enumerate(zip(nodes, angles)):
            np_p = _ease_out(max(0.0, min(1.0, (p - (0.24 + i * 0.14)) / 0.28)))
            rx = scx + 430 * sc * math.cos(ang)
            ry = scy + 15 * sc + 240 * sc * math.sin(ang)
            sx_a = scx + 166 * sc * math.cos(ang)
            sy_a = scy + 15 * sc + 98 * sc * math.sin(ang)
            ex_a = scx + 280 * sc * math.cos(ang)
            ey_a = scy + 15 * sc + 162 * sc * math.sin(ang)
            _sketch_arrow(canvas, (sx_a, sy_a), (ex_a, ey_a), np_p, INK_DARK, th, seed + 30 + i * 9, boil, curve=14 * sc)
            _sketch_box(canvas, rx - 155 * sc, ry - 50 * sc, rx + 155 * sc, ry + 50 * sc, np_p, INK_DARK, th, seed + 60 + i * 11, boil, fill_color=CREAM_CARD, fill_alpha=0.92)
            if np_p > 0.25:
                text_ops.append((nlbl, rx, ry, f_body, INK_DARK, int(285 * sc), "center"))

    else:
        subj = str(beat.get("sketch_subject") or "").strip()
        if subj not in VIGNETTE_SUBJECTS:
            subj = _pick_vignette_subject(f"{beat.get('sketch_prompt', '')} {beat.get('title', '')} {beat.get('text', '')}")
        vw, vh = 1040 * sc, 495 * sc
        _draw_sketch_vignette(canvas, subj, scx, scy + 20 * sc, vw, vh, p, t_local, th, seed + 13, boil)
        sub = str(beat.get("subtitle") or beat.get("callout_label") or "").strip()
        if sub and sub.lower() != title.lower() and p > 0.42:
            sw_m, sh_m, _ = _measure_wrapped(sub, f_body, int(sw * 0.78))
            sy_c = sy1 - 24 * sc
            _draw_highlighter(canvas, scx - sw_m * 0.5 - 16 * sc, sy_c - sh_m * 0.18, scx + sw_m * 0.5 + 16 * sc, sy_c + sh_m * 0.56, (p - 0.42) / 0.35, ACCENT_ORANGE, 0.24)
            text_ops.append((sub, scx, sy_c, f_body, INK_DARK, int(sw * 0.78), "center"))

    pil_img = Image.fromarray(canvas, mode="RGB")
    draw = ImageDraw.Draw(pil_img)
    for txt, tx, cy, fnt, fill, mw, al in text_ops:
        _draw_text_block(draw, txt, tx, cy, fnt, fill, max_w=mw, align=al)
    return pil_img


def _synthesize_pencil_sfx_track(
    duration_sec: float,
    beat_starts: List[float],
    out_wav: Path,
    sr: int = 44100,
) -> Path:
    n_samples = max(sr, int(round(duration_sec * sr)))
    buf = np.zeros(n_samples, dtype=np.float32)
    rng = np.random.default_rng(7712)

    for b_idx, st in enumerate(beat_starts):
        burst_len = int(0.75 * sr)
        i0 = int(round(st * sr))
        i1 = min(n_samples, i0 + burst_len)
        ln = i1 - i0
        if ln <= 100:
            continue
        t = np.linspace(0.0, ln / sr, ln, dtype=np.float32)
        white = rng.normal(0.0, 1.0, size=ln).astype(np.float32)
        hp = white - np.concatenate([[0.0], white[:-1]]) * 0.88
        kernel = np.ones(9, dtype=np.float32) / 9.0
        bp = np.convolve(hp, kernel, mode="same")
        sin_env = np.maximum(0.0, np.sin(np.pi * np.clip(t / max(1e-6, ln / sr), 0.0, 1.0)))
        env = (sin_env ** 1.4) * (0.55 + 0.45 * np.maximum(0.0, np.sin(2.0 * np.pi * (8.5 + (b_idx % 3)) * t)))
        buf[i0:i1] += bp * env * 0.040

    buf = np.nan_to_num(buf, nan=0.0, posinf=0.0, neginf=0.0)
    pcm = np.clip(buf * 32767.0, -32767.0, 32767.0).astype(np.int16)
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())
    return out_wav


def render_drawn_scene(
    episode_code: str,
    scene: Dict[str, Any],
    scene_dir: Path,
    playlist_badge: str,
    playlist_key: str,
    scene_index: int = 1,
    total_scenes: int = 1,
    resolution: str = "1080p",
    crf: int = 20,
    allow_flux_sketch: bool = True,
) -> Tuple[Path, float, List[Dict[str, Any]], List[Tuple[str, Image.Image]]]:
    scene_dir.mkdir(parents=True, exist_ok=True)
    w, h = (1920, 1080) if resolution == "1080p" else (1280, 720)
    sc = w / 1920.0
    sid = int(scene.get("scene_id") or scene_index)

    mp3_p = scene_dir / f"scene_{sid:02d}.mp3"
    plan_p = scene_dir / f"scene_{sid:02d}_beats_plan.json"
    out_mp4 = scene_dir / f"scene_{sid:02d}_{resolution}.mp4"
    sfx_wav = scene_dir / f"scene_{sid:02d}_pencil.wav"

    narration = str(scene.get("narration_en") or "").strip()
    _, dur, timings = synthesize_english_scene_audio_with_timings(narration, mp3_p, playlist_key=playlist_key)
    beats = _split_scene_into_timed_beats(narration, dur, timings)
    sub_chunks = _build_subtitle_chunks(narration, dur, timings)
    planned = _plan_drawn_scene_beats(episode_code, scene, beats, plan_p, allow_flux_sketch=allow_flux_sketch)

    ink_assets: Dict[int, Tuple[np.ndarray, np.ndarray]] = {}
    for b in planned:
        if b.get("template") == "ink_sketch_hero":
            sprompt = str(b.get("sketch_prompt") or b.get("title") or "").strip()
            sk_jpg = scene_dir / f"scene_{sid:02d}_beat_{int(b['beat_idx']):02d}_ink.jpg"
            got = _generate_flux_ink_sketch(sprompt, sk_jpg)
            if got is not None:
                ink_assets[int(b["beat_idx"])] = _prepare_ink_layer(got, int(920 * sc), int(500 * sc))
            else:
                b["template"] = "sketch_vignette"
                b["sketch_subject"] = _pick_vignette_subject(f"{sprompt} {b.get('title', '')} {b.get('text', '')}")

    qa_thumbs: List[Tuple[str, Image.Image]] = []
    if out_mp4.exists() and out_mp4.stat().st_size > 24000:
        cap = cv2.VideoCapture(str(out_mp4))
        total_f = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 1)
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(total_f * 0.55))
        ok, bgr = cap.read()
        cap.release()
        if ok and bgr is not None:
            qa_thumbs.append((f"S{sid:02d}: {str(scene.get('chapter_label') or '')[:24]}", Image.fromarray(bgr[:, :, ::-1])))
        return out_mp4, dur, planned, qa_thumbs

    _synthesize_pencil_sfx_track(dur, [float(b["start"]) for b in planned], sfx_wav)

    ffmpeg_bin = find_ffmpeg()
    tmp_video = scene_dir / f"scene_{sid:02d}_{resolution}_silent.mp4"
    cmd_pipe = [
        ffmpeg_bin, "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS),
        "-i", "pipe:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf if resolution == "1080p" else max(crf + 2, 22)),
        "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(tmp_video),
    ]
    proc = subprocess.Popen(cmd_pipe, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    paper_base = _make_paper_bg(w, h)
    total_frames = max(FPS, int(math.ceil(dur * FPS)))
    f_badge = _load_font(int(22 * sc), "bold")
    f_chap = _load_font(int(22 * sc), "hand")
    f_page = _load_font(int(19 * sc), "mono")
    f_sub = _load_font(int(30 * sc), "bold")
    default_expr = str(scene.get("mascot_expression") or "curious_thinking")
    chap_lbl = str(scene.get("chapter_label") or f"Scene {sid}").strip()

    capture_frames = {
        int(round((float(b["start"]) + float(b["end"])) * 0.62 * FPS)): f"S{sid:02d} B{b['beat_idx']} ({b['template']})"
        for b in planned
    }

    last_beat_idx = -1
    prev_beat_last_stage: Optional[np.ndarray] = None
    last_rendered_stage: Optional[np.ndarray] = None

    assert proc.stdin is not None
    try:
        for f_idx in range(total_frames):
            t_sec = f_idx / float(FPS)
            boil = f_idx // 5

            active_i = len(planned) - 1
            for idx_b, b in enumerate(planned):
                if float(b["start"]) <= t_sec <= float(b["end"]) + 0.05:
                    active_i = idx_b
                    break
            active_b = planned[active_i]
            prev_b = planned[active_i - 1] if active_i > 0 else None

            if active_i != last_beat_idx:
                if last_rendered_stage is not None:
                    prev_beat_last_stage = last_rendered_stage.copy()
                last_beat_idx = active_i

            b_dur = max(0.6, float(active_b["end"]) - float(active_b["start"]))
            t_local = max(0.0, t_sec - float(active_b["start"]))
            draw_prog = max(0.0, min(1.0, t_local / max(0.8, b_dur * 0.72)))

            canvas = paper_base.copy()
            pil_stage = _render_template_frame(
                canvas=canvas,
                beat=active_b,
                p=draw_prog,
                t_local=t_local,
                boil=boil,
                w=w,
                h=h,
                scene_seed=sid,
                prev_beat=prev_b,
                ink_asset=ink_assets.get(int(active_b["beat_idx"])),
            )
            stage_np = np.array(pil_stage, dtype=np.uint8)
            last_rendered_stage = stage_np

            continuing_starfield = (
                prev_b is not None
                and str(prev_b.get("template") or "") == "starfield_sim"
                and str(active_b.get("template") or "") == "starfield_sim"
            )
            if prev_beat_last_stage is not None and not continuing_starfield and t_local < 0.24:
                a_tr = _ease_in_out(t_local / 0.24)
                frame_np = cv2.addWeighted(stage_np, a_tr, prev_beat_last_stage, 1.0 - a_tr, 0)
            else:
                frame_np = stage_np.copy()

            # Overall episode progress bar across scenes
            ep_prog = ((scene_index - 1) + min(1.0, t_sec / max(0.1, dur))) / max(1, total_scenes)
            prog_w = int(w * min(1.0, ep_prog))
            cv2.rectangle(frame_np, (0, 0), (prog_w, max(4, int(7 * sc))), ACCENT_ORANGE, -1)
            cv2.line(frame_np, (int(70 * sc), int(86 * sc)), (int(w - 70 * sc), int(86 * sc)), GRID_DOT, max(1, int(2 * sc)), lineType=cv2.LINE_AA)

            cur_expr = str(active_b.get("expression") or default_expr)
            _draw_explainer_mascot(
                frame_np,
                cx=w - 135 * sc,
                cy=h - 195 * sc,
                scale=sc * 1.02,
                expression=cur_expr,
                t_sec=t_sec,
                boil=boil,
            )

            pil_final = Image.fromarray(frame_np, mode="RGB")
            d_fin = ImageDraw.Draw(pil_final)

            d_fin.text((int(72 * sc), int(36 * sc)), f"EXPLAINER  |  {playlist_badge.upper()}", font=f_badge, fill=INK_SOFT)
            cb = d_fin.textbbox((0, 0), chap_lbl, font=f_chap)
            d_fin.text((int(w - 72 * sc - (cb[2] - cb[0])), int(36 * sc)), chap_lbl, font=f_chap, fill=ACCENT_ORANGE)
            # Notebook page number bottom-left
            d_fin.text((int(72 * sc), int(h - 52 * sc)), f"p.{sid:02d}/{total_scenes:02d}", font=f_page, fill=INK_SOFT)

            sub_txt = ""
            for ch in sub_chunks:
                if float(ch["start"]) <= t_sec <= float(ch["end"]) + 0.04:
                    sub_txt = str(ch["text"])
                    break
            if sub_txt:
                sb = d_fin.textbbox((0, 0), sub_txt, font=f_sub)
                sw_t, sh_t = sb[2] - sb[0], sb[3] - sb[1]
                pad_x, pad_y = int(26 * sc), int(12 * sc)
                rx0 = int(w * 0.5 - sw_t * 0.5 - pad_x)
                ry0 = int(h - 88 * sc - sh_t * 0.5 - pad_y)
                rx1 = int(w * 0.5 + sw_t * 0.5 + pad_x)
                ry1 = int(h - 88 * sc + sh_t * 0.5 + pad_y)
                d_fin.rounded_rectangle((rx0, ry0, rx1, ry1), radius=int(14 * sc), fill=INK_DARK)
                d_fin.text((int(w * 0.5 - sw_t * 0.5), int(h - 88 * sc - sh_t * 0.5 - sb[1])), sub_txt, font=f_sub, fill=(255, 250, 240))

            if f_idx in capture_frames:
                qa_thumbs.append((capture_frames[f_idx], pil_final.copy()))

            proc.stdin.write(pil_final.tobytes())
    finally:
        try:
            proc.stdin.close()
        except Exception:
            pass
        stderr_out = (proc.stderr.read() if proc.stderr else b"").decode("utf-8", errors="replace")
        ret = proc.wait()
        if ret != 0 or not tmp_video.exists():
            raise RuntimeError(f"FFmpeg video pipe failed for scene {sid}: {stderr_out[-260:]}")

    cmd_mux = [
        ffmpeg_bin, "-y",
        "-i", str(tmp_video),
        "-i", str(mp3_p),
        "-i", str(sfx_wav),
        "-filter_complex", "[1:a]volume=1.0[v];[2:a]volume=0.85[s];[v][s]amix=inputs=2:duration=first:dropout_transition=1[aout]",
        "-map", "0:v:0", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart",
        str(out_mp4),
    ]
    res_m = subprocess.run(cmd_mux, text=True, encoding="utf-8", errors="replace", capture_output=True)
    if res_m.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"FFmpeg mux failed for scene {sid}: {(res_m.stderr or '')[-260:]}")
    try:
        tmp_video.unlink(missing_ok=True)
    except Exception:
        pass

    return out_mp4, dur, planned, qa_thumbs


def _save_qa_contact_sheet(thumbs: List[Tuple[str, Image.Image]], out_jpg: Path) -> Path:
    if not thumbs:
        return out_jpg
    cols = 2
    cw, ch = 640, 360
    rows = max(1, math.ceil(len(thumbs) / cols))
    sheet = Image.new("RGB", (cols * cw, rows * ch), INK_DARK)
    draw = ImageDraw.Draw(sheet)
    f_lbl = _load_font(20, "bold")
    for idx, (label, im) in enumerate(thumbs):
        r, c = divmod(idx, cols)
        x0, y0 = c * cw, r * ch
        tile = im.convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS)
        sheet.paste(tile, (x0, y0))
        draw.rectangle((x0, y0, x0 + cw - 1, y0 + ch - 1), outline=ACCENT_ORANGE, width=2)
        draw.rectangle((x0 + 2, y0 + ch - 34, x0 + cw - 2, y0 + ch - 2), fill=INK_DARK)
        draw.text((x0 + 12, y0 + ch - 29), f"#{idx + 1} {label[:56]}", font=f_lbl, fill=PAPER_BG)
    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_jpg, format="JPEG", quality=88)
    return out_jpg


def render_drawn_episode(
    episode_code: str,
    log_cb: Optional[Callable[[str], None]] = None,
    resolution: str = "1080p",
    crf: int = 20,
    sample_scene: Optional[int] = None,
    allow_flux_sketch: bool = True,
) -> Dict[str, Any]:
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        logger.info("%s", f'[DrawnSimplyV1.3:{episode_code}] {msg}')

    ep_dir = EPISODES_OUT_DIR / episode_code
    script_p = ep_dir / "episode_script.json"
    if not script_p.exists():
        raise FileNotFoundError(f"السكريبت غير موجود لـ {episode_code}. شغّل عقل Explainer أولاً.")

    script = json.loads(script_p.read_text(encoding="utf-8"))
    pkey = str(script.get("playlist_key") or "drawn_simply")
    badge = "DRAWN SIMPLY"
    all_scenes = script.get("scenes") or []
    if not all_scenes:
        raise ValueError("السكريبت لا يحتوي على مشاهد.")

    if sample_scene is not None:
        scenes = [s for s in all_scenes if int(s.get("scene_id") or 0) == int(sample_scene)]
        if not scenes:
            scenes = [all_scenes[0]]
        _log(f"🧪 وضع العينة السريعة V1.3 Final: رندر المشهد #{scenes[0].get('scene_id')} فقط ({resolution})...")
    else:
        scenes = all_scenes
        _update_episode_db(episode_code, status="rendering")
        _log(f"🚀 بدء محرك Drawn Simply V1.3 Final للحلقة {episode_code} ({len(scenes)} مشهد • {resolution})...")

    work_dir = ep_dir / f"drawn_v1_{resolution}"
    work_dir.mkdir(parents=True, exist_ok=True)

    scene_mp4s: List[Path] = []
    all_qa_thumbs: List[Tuple[str, Image.Image]] = []
    template_counts: Dict[str, int] = {}
    total_dur = 0.0
    total_beats = 0

    try:
        for idx, sc_obj in enumerate(scenes, 1):
            sid = int(sc_obj.get("scene_id") or idx)
            _log(f"✏️ [{idx}/{len(scenes)}] رسم وتحريك المشهد {sid}: {sc_obj.get('chapter_label', '')}...")
            s_mp4, s_dur, s_beats, s_thumbs = render_drawn_scene(
                episode_code=episode_code,
                scene=sc_obj,
                scene_dir=work_dir / f"scene_{sid:02d}",
                playlist_badge=badge,
                playlist_key="drawn_simply",
                scene_index=idx,
                total_scenes=len(scenes),
                resolution=resolution,
                crf=crf,
                allow_flux_sketch=allow_flux_sketch,
            )
            scene_mp4s.append(s_mp4)
            total_dur += s_dur
            total_beats += len(s_beats)
            for b in s_beats:
                tname = str(b.get("template") or "other")
                template_counts[tname] = template_counts.get(tname, 0) + 1
            if sample_scene is not None:
                all_qa_thumbs.extend(s_thumbs)
            elif s_thumbs:
                all_qa_thumbs.append(s_thumbs[len(s_thumbs) // 2])

        ffmpeg_bin = find_ffmpeg()
        bgm_m4a = work_dir / ("sample_bgm.m4a" if sample_scene else "episode_bgm.m4a")
        generate_playlist_bgm(total_dur, "drawn_simply", bgm_m4a)

        if sample_scene is not None:
            out_mp4 = ep_dir / f"{episode_code}_DRAWN_SAMPLE_S{int(sample_scene):02d}_{resolution}.mp4"
            qa_jpg = ep_dir / f"{episode_code}_DRAWN_SAMPLE_S{int(sample_scene):02d}_QA_SHEET.jpg"
            src_video = scene_mp4s[0]
        else:
            out_mp4 = ep_dir / f"{episode_code}_{resolution}_DRAWN_V1_FINAL.mp4"
            qa_jpg = ep_dir / f"{episode_code}_DRAWN_QA_CONTACT_SHEET.jpg"
            concat_txt = work_dir / "concat_list.txt"
            concat_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in scene_mp4s) + "\n", encoding="utf-8")
            src_video = work_dir / "merged_no_bgm.mp4"
            r_cat = subprocess.run(
                [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(src_video)],
                text=True, encoding="utf-8", errors="replace", capture_output=True,
            )
            if r_cat.returncode != 0 or not src_video.exists():
                raise RuntimeError(f"Concat failed: {(r_cat.stderr or '')[-240:]}")

        r_bgm = subprocess.run(
            [
                ffmpeg_bin, "-y",
                "-i", str(src_video),
                "-i", str(bgm_m4a),
                "-filter_complex", "[0:a]volume=1.0[main];[1:a]volume=0.11[bg];[main][bg]amix=inputs=2:duration=first:dropout_transition=2[aout]",
                "-map", "0:v:0", "-map", "[aout]",
                "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-shortest", "-movflags", "+faststart",
                str(out_mp4),
            ],
            text=True, encoding="utf-8", errors="replace", capture_output=True,
        )
        if r_bgm.returncode != 0 or not out_mp4.exists():
            raise RuntimeError(f"BGM mix failed: {(r_bgm.stderr or '')[-240:]}")

        _save_qa_contact_sheet(all_qa_thumbs[:16], qa_jpg)
        size_mb = round(out_mp4.stat().st_size / (1024 * 1024), 2)
        final_dur = round(measure_media_duration(out_mp4), 1)

        report = {
            "episode_code": episode_code,
            "engine_version": ENGINE_VERSION,
            "playlist_key": pkey,
            "sample_scene": sample_scene,
            "resolution": resolution,
            "duration_sec": final_dur,
            "size_mb": size_mb,
            "scenes_rendered": len(scenes),
            "total_beats": total_beats,
            "template_mix": template_counts,
            "video_path": str(out_mp4.relative_to(ROOT)),
            "qa_sheet": str(qa_jpg.relative_to(ROOT)),
            "approved_blueprint": get_playlist_blueprint("drawn_simply"),
        }
        rep_p = ep_dir / (f"{episode_code}_DRAWN_SAMPLE_QC.json" if sample_scene else f"{episode_code}_DRAWN_QC_REPORT.json")
        rep_p.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

        if sample_scene is None:
            _update_episode_db(
                episode_code,
                status="ready",
                video_path=report["video_path"],
                notes=f"Drawn Simply V1.3 Final ({resolution}) جاهز ({int(final_dur)} ث • {size_mb} MB • {total_beats} لوحة مرسومة)",
            )

        _log(f"🎉 اكتمل {out_mp4.name} ({final_dur}ث • {size_mb} MB) | لوحة QA: {qa_jpg.name}")
        return report
    except Exception as exc:
        if sample_scene is None:
            _update_episode_db(episode_code, status="failed", notes=f"خطأ في Drawn Simply V1.3: {str(exc)[:220]}")
        _log(f"❌ فشل محرك Drawn Simply V1.3: {str(exc)[:260]}")
        raise


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", type=str, default="CUR-DS-001")
    ap.add_argument("--res", type=str, default="720p", choices=["720p", "1080p"])
    ap.add_argument("--crf", type=int, default=20)
    ap.add_argument("--sample-scene", type=int, default=None)
    ap.add_argument("--no-flux", action="store_true")
    args = ap.parse_args()
    out = render_drawn_episode(
        args.episode,
        resolution=args.res,
        crf=args.crf,
        sample_scene=args.sample_scene,
        allow_flux_sketch=not args.no_flux,
    )
    logger.info("%s", json.dumps(out, ensure_ascii=False, indent=2))
