"""Pro Sports Thumbnail Studio — AgentCast Newsroom (Pitch-Green Identity).

Core Guarantee:
  - 100% REAL VERIFIED SUBJECT PHOTOS ONLY (ZERO AI-hallucinated faces).
  - Local foreground person cutout (rembg u2net with smart OpenCV face-centered GrabCut fallback).
  - Sports Poster HDR Clarity + Dual-Tone Rim Lighting (Emerald #10B981 + Gold #FFD166).
  - Generates:
      * 2 A/B YouTube 16:9 Thumbnails (1280x720 JPG < 2MB) for the Full Documentary Episode
        (Version A: Documentary Split-Screen | Version B: Dramatic Hero Cutout).
      * 5 Vertical 9:16 Covers (1080x1920 JPG) for Shorts #1-#5 using real frames/portraits.
  - Exports an interactive preview board (thumbnails_preview.html) and optional Shorts first-frame cover embedder.
"""
from __future__ import annotations

import argparse
import html as _html
import io
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from src.visuals.reels_html_engine import render_html_overlay

load_dotenv(ROOT / ".env", override=True)

ROSTER_PATH = ROOT / "config/series_roster.json"
LONGFORM_ROOT = ROOT / "output/longform"
RELEASES_ROOT = ROOT / "output/production_releases"

_REMBG_REMOVE = None
_REMBG_CHECKED = False


def _bin(name: str) -> str:
    lb = ROOT / "bin" / name
    return str(lb.resolve()) if lb.exists() else (shutil.which(name) or name)


def _probe_dur(path: Path) -> float:
    try:
        out = subprocess.check_output(
            [_bin("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            text=True, stderr=subprocess.DEVNULL, timeout=12,
        ).strip()
        return float(out or 0.0)
    except Exception:
        return 0.0


def _extract_frame(video_path: Path, dst_jpg: Path, frac: float = 0.35) -> Optional[Path]:
    if not video_path or not video_path.exists():
        return None
    dur = _probe_dur(video_path)
    ts = round(max(1.2, min(max(1.5, dur - 1.5), dur * frac)), 2) if dur > 3.0 else 1.0
    try:
        subprocess.run(
            [_bin("ffmpeg"), "-y", "-ss", f"{ts:.2f}", "-i", str(video_path), "-frames:v", "1", "-q:v", "2", str(dst_jpg)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20,
        )
        if dst_jpg.exists() and dst_jpg.stat().st_size > 8000:
            return dst_jpg
    except Exception:
        pass
    return None


# ---------------------------------------------------------------------------
# 1) REAL SUBJECT CUTOUT + SPORTS HDR CLARITY + DUAL RIM LIGHTING (100% LOCAL)
# ---------------------------------------------------------------------------
def _load_rembg():
    global _REMBG_REMOVE, _REMBG_CHECKED
    if not _REMBG_CHECKED:
        _REMBG_CHECKED = True
        try:
            from rembg import remove as _rm
            _REMBG_REMOVE = _rm
        except Exception:
            _REMBG_REMOVE = None
    return _REMBG_REMOVE


def _enhance_sports_hdr(img: Image.Image) -> Image.Image:
    """Applies punchy sports-documentary clarity, contrast & skin micro-detail without altering identity."""
    rgb = img.convert("RGB")
    rgb = ImageEnhance.Contrast(rgb).enhance(1.20)
    rgb = ImageEnhance.Color(rgb).enhance(1.12)
    rgb = ImageEnhance.Sharpness(rgb).enhance(1.45)
    rgb = rgb.filter(ImageFilter.UnsharpMask(radius=2.0, percent=130, threshold=3))
    return rgb


def _opencv_grabcut_fallback(pil_rgb: Image.Image) -> Optional[Image.Image]:
    """Smart face-centered GrabCut cutout if rembg is unavailable."""
    try:
        import cv2
        import numpy as np
        arr = np.array(pil_rgb)
        h, w = arr.shape[:2]
        mask = np.zeros((h, w), np.uint8)
        bgd = np.zeros((1, 65), np.float64)
        fgd = np.zeros((1, 65), np.float64)
        rect = (int(w * 0.14), int(h * 0.04), int(w * 0.72), int(h * 0.94))
        cv2.grabCut(arr, mask, rect, bgd, fgd, 4, cv2.GC_INIT_WITH_RECT)
        fg_mask = np.where((mask == 2) | (mask == 0), 0, 255).astype("uint8")
        # Keep only if cutout captured a meaningful portion of the subject
        cov = float(fg_mask.mean()) / 255.0
        if cov < 0.12 or cov > 0.92:
            return None
        fg_mask = cv2.GaussianBlur(fg_mask, (7, 7), 0)
        rgba = np.dstack([arr, fg_mask])
        return Image.fromarray(rgba, mode="RGBA")
    except Exception:
        return None


def _feathered_portrait_fallback(pil_rgb: Image.Image) -> Image.Image:
    """Clean studio vignette cutout fallback ensuring graceful output under any condition."""
    w, h = pil_rgb.size
    mask = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(mask)
    draw.ellipse((int(w * 0.08), int(h * 0.02), int(w * 0.92), int(h * 1.12)), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(radius=max(16, w // 28)))
    out = pil_rgb.convert("RGBA")
    out.putalpha(mask)
    return out


def make_studio_subject_cutout(
    src_photo: Path,
    out_png: Path,
    rim_left_rgb: Tuple[int, int, int] = (16, 185, 129),   # Emerald Pitch-Green
    rim_right_rgb: Tuple[int, int, int] = (255, 209, 102), # Championship Gold
) -> Path:
    """Cuts out the real person from src_photo, enhances sports HDR clarity, and adds dual-tone rim light."""
    im = ImageOps.exif_transpose(Image.open(src_photo)).convert("RGB")
    # Limit working width to 1100px for crisp speed
    if im.width > 1100:
        im = im.resize((1100, int(im.height * 1100 / im.width)), Image.Resampling.LANCZOS)

    # Trim tiny broadcast borders (bottom/top 4%) before cutout so channel bars don't leak into mask
    bw, bh = im.size
    im = im.crop((int(bw * 0.02), int(bh * 0.03), int(bw * 0.98), int(bh * 0.94)))
    enhanced = _enhance_sports_hdr(im)

    cutout_rgba: Optional[Image.Image] = None
    rembg_fn = _load_rembg()
    if rembg_fn is not None:
        try:
            buf = io.BytesIO()
            enhanced.save(buf, format="PNG")
            raw_out = rembg_fn(buf.getvalue())
            cand = Image.open(io.BytesIO(raw_out)).convert("RGBA")
            alpha = cand.split()[3]
            # Validate non-empty subject coverage
            hist = alpha.histogram()
            fg_pixels = sum(hist[64:])
            cov = fg_pixels / max(1, cand.width * cand.height)
            if 0.08 <= cov <= 0.94:
                cutout_rgba = cand
        except Exception as exc:
            print(f"   ℹ️ تنبيه rembg ({str(exc)[:60]}) — استخدام القص الذكي البديل.")

    if cutout_rgba is None:
        cutout_rgba = _opencv_grabcut_fallback(enhanced) or _feathered_portrait_fallback(enhanced)

    # Crop tightly around non-transparent subject with comfortable glow padding
    alpha = cutout_rgba.split()[3]
    bbox = alpha.getbbox()
    if bbox:
        cutout_rgba = cutout_rgba.crop(bbox)

    pad = 42
    cw, ch = cutout_rgba.size
    canvas = Image.new("RGBA", (cw + pad * 2, ch + pad * 2), (0, 0, 0, 0))
    canvas.paste(cutout_rgba, (pad, pad), cutout_rgba)
    a_full = canvas.split()[3]

    # Build Dual-Tone Outer Studio Rim Glow (Emerald Left + Gold Right)
    glow_left = Image.new("RGBA", canvas.size, (*rim_left_rgb, 0))
    gl_alpha = ImageChops.offset(a_full, -10, -2).filter(ImageFilter.GaussianBlur(radius=18))
    gl_alpha = gl_alpha.point(lambda p: min(255, int(p * 0.92)))
    glow_left.putalpha(gl_alpha)

    glow_right = Image.new("RGBA", canvas.size, (*rim_right_rgb, 0))
    gr_alpha = ImageChops.offset(a_full, 10, -2).filter(ImageFilter.GaussianBlur(radius=16))
    gr_alpha = gr_alpha.point(lambda p: min(255, int(p * 0.78)))
    glow_right.putalpha(gr_alpha)

    # Build subtle inner-edge rim highlight on the subject silhouette
    eroded = a_full.filter(ImageFilter.MinFilter(9))
    edge_only = ImageChops.subtract(a_full, eroded).filter(ImageFilter.GaussianBlur(radius=2.5))
    edge_only = edge_only.point(lambda p: min(255, int(p * 0.65)))
    rim_tint = Image.new("RGBA", canvas.size, (*rim_left_rgb, 0))
    rim_tint.putalpha(edge_only)

    composed = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    composed = Image.alpha_composite(composed, glow_left)
    composed = Image.alpha_composite(composed, glow_right)
    composed = Image.alpha_composite(composed, canvas)
    composed = Image.alpha_composite(composed, rim_tint)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    composed.save(out_png, format="PNG")
    return out_png


def _save_under_2mb_jpg(src_png: Path, dst_jpg: Path) -> Path:
    im = Image.open(src_png).convert("RGB")
    for q in (93, 88, 82, 76):
        im.save(dst_jpg, format="JPEG", quality=q, optimize=True, progressive=True)
        if dst_jpg.stat().st_size < 1_900_000:
            break
    src_png.unlink(missing_ok=True)
    return dst_jpg


# ---------------------------------------------------------------------------
# 2) SMART CTR HOOK GENERATOR (2–4 Punchy Words, Separate from Long YT Title)
# ---------------------------------------------------------------------------
def _sanitize_ar_hook(line: str) -> str:
    s = re.sub(r'["«»\'\n\r]+', " ", (line or "")).strip()
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"(?:^|(?<=\s))زمالك(?=\s|[!؟?.,،:]|$)", "غرفة الأخبار", s)
    for bad, good in (
        ("خديع", "ثعلب هزّ"),
        ("خدعه", "خدعة"),
        ("أسطورة زمالك", "أسطورة غرفة الأخبار"),
        ("اسطورة زمالك", "أسطورة غرفة الأخبار"),
    ):
        s = s.replace(bad, good)
    return s.strip()[:22]


def generate_episode_ctr_hooks(legend: Dict[str, Any], ep_title: str) -> Dict[str, Tuple[str, str]]:
    fb = {"A": ("ثعلب هزّ", "إنجلترا!"), "B": ("أسطورة", "غرفة الأخبار!")} if int(legend.get("ep", 0)) == 1 else {
        "A": ("حكاية أسطورة", _sanitize_ar_hook(legend["name_ar"])),
        "B": ("أسطورة", "غرفة الأخبار!"),
    }
    fl_base = (os.getenv("FREELM_BASE_URL") or os.getenv("FREELLM_BASE_URL") or "http://127.0.0.1:3001/v1").rstrip("/")
    fl_key = (os.getenv("FREELM_API_KEY") or os.getenv("FREELLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()
    headers = {"Authorization": f"Bearer {fl_key}"} if fl_key else {}
    prompt = (
        f"اكتب خطافَين مختلفَين للصور المصغرة (YouTube Thumbnails) لوثائقي عن أسطورة غرفة الأخبار {legend['name_ar']} ({legend.get('nickname','')}).\n"
        f"عنوان الحلقة: {ep_title}\n"
        "قواعد صارمة: كل خطاف سطران فقط (2-4 كلمات عربية/مصرية مألوفة وسليمة 100%). "
        "اكتب دائماً «غرفة الأخبار» بـ (الـ) التعريف وممنوع كتابة «زمالك» بدون (الـ) أو اختراع كلمات غريبة مثل «خديع».\n"
        'أرجع JSON فقط: {"A_line1":"...","A_line2":"...","B_line1":"...","B_line2":"..."}'
    )
    try:
        r = httpx.post(
            f"{fl_base}/chat/completions",
            headers=headers,
            json={
                "model": "auto",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.35,
                "max_tokens": 220,
                "response_format": {"type": "json_object"},
            },
            timeout=20.0,
        )
        if r.status_code == 200:
            m = re.search(r"\{.*\}", r.json()["choices"][0]["message"]["content"] or "", re.S)
            if m:
                d = json.loads(m.group(0))
                if all(d.get(k) for k in ("A_line1", "A_line2", "B_line1", "B_line2")):
                    return {
                        "A": (_sanitize_ar_hook(str(d["A_line1"])), _sanitize_ar_hook(str(d["A_line2"]))),
                        "B": (_sanitize_ar_hook(str(d["B_line1"])), _sanitize_ar_hook(str(d["B_line2"]))),
                    }
    except Exception:
        pass
    return fb


# ---------------------------------------------------------------------------
# 3) HTML/CSS PRO TYPOGRAPHY & COMPOSITING TEMPLATES (16:9 A/B + 9:16 SHORTS)
# ---------------------------------------------------------------------------
def _render_16x9_version_a_split(
    out_jpg: Path,
    cutout_png: Path,
    vintage_photo: Path,
    line1_white: str,
    line2_gold: str,
    kicker_tag: str,
    ep_num: int,
) -> Path:
    """Version A (1280x720): Dramatic Documentary Split-Screen — Vintage Action (Left) vs Real HDR Cutout (Right)."""
    cut_uri = cutout_png.resolve().as_uri()
    vin_uri = vintage_photo.resolve().as_uri()
    tmp_png = out_jpg.with_suffix(".tmp.png")

    doc_html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@800;900&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1280px; height: 720px; overflow: hidden; position: relative;
    font-family: 'Cairo', 'Geeza Pro', sans-serif;
    background: #041711;
  }}
  /* Left Half: High-Contrast Vintage Playing-Era Action */
  .left-half {{
    position: absolute; top: 0; left: 0; width: 52%; height: 100%; overflow: hidden;
  }}
  .left-half img {{
    width: 100%; height: 100%; object-fit: cover; object-position: 50% 25%;
    filter: grayscale(100%) contrast(1.32) brightness(0.76);
    transform: scale(1.06);
  }}
  .left-tint {{
    position: absolute; inset: 0;
    background: linear-gradient(90deg, rgba(4,22,16,0.22) 0%, rgba(4,24,17,0.72) 100%);
  }}
  /* Right Half: Deep Pitch-Green Stadium Energy + Radial Glow */
  .right-half {{
    position: absolute; top: 0; right: 0; width: 54%; height: 100%;
    background: radial-gradient(circle at 52% 42%, #10B981 0%, #064E3B 42%, #03150F 88%);
    clip-path: polygon(8% 0, 100% 0, 100% 100%, 0 100%);
  }}
  .speed-grid {{
    position: absolute; inset: 0; opacity: 0.14;
    background-image: linear-gradient(rgba(167,243,208,0.4) 1px, transparent 1px),
                      linear-gradient(90deg, rgba(167,243,208,0.4) 1px, transparent 1px);
    background-size: 36px 36px;
  }}
  /* Glowing Lightning Split Divider */
  .split-beam {{
    position: absolute; top: -40px; left: 48%; width: 10px; height: 820px;
    background: linear-gradient(180deg, #FFD166, #FFFFFF 50%, #10B981);
    transform: rotate(4.2deg);
    box-shadow: 0 0 28px #10B981, 0 0 55px rgba(255,209,102,0.85);
    z-index: 8;
  }}
  /* Real Subject Cutout Hero (Right side, large & unmistakably recognizable) */
  .hero-subject {{
    position: absolute; bottom: -18px; right: 24px; height: 690px; width: 650px;
    object-fit: contain; object-position: bottom center;
    z-index: 12;
    filter: drop-shadow(-14px 16px 26px rgba(0,0,0,0.85));
  }}
  /* Dark Bottom Scrim for Ultra-Legible 3D Text */
  .bot-scrim {{
    position: absolute; bottom: 0; left: 0; right: 0; height: 320px; z-index: 15;
    background: linear-gradient(0deg, rgba(2,14,10,0.96) 0%, rgba(2,14,10,0.62) 55%, transparent 100%);
  }}
  .top-badge {{
    position: absolute; top: 26px; left: 30px; z-index: 25;
    display: flex; align-items: center; gap: 10px;
    padding: 8px 20px; border-radius: 12px;
    background: rgba(4, 26, 19, 0.90); border: 2px solid #10B981;
    box-shadow: 0 8px 24px rgba(0,0,0,0.55);
  }}
  .stripes {{
    display: flex; flex-direction: column; gap: 3px;
    width: 24px; padding: 4px 3px; border-radius: 4px; background: #FFF;
  }}
  .stripe {{ height: 3.5px; width: 100%; background: #D90429; border-radius: 2px; }}
  .brand-lbl {{ color: #FFF; font-size: 22px; font-weight: 900; }}
  .kicker-pill {{
    position: absolute; top: 26px; right: 30px; z-index: 25;
    padding: 7px 20px; border-radius: 12px;
    background: linear-gradient(90deg, #D90429, #B91C1C);
    border: 2px solid #FFD166; color: #FFF; font-size: 22px; font-weight: 900;
    box-shadow: 0 8px 22px rgba(0,0,0,0.6);
  }}
  /* Massive 3D Arabic CTR Typography (Positioned bottom-left/center, SAFE from YouTube bottom-right clock!) */
  .title-stack {{
    position: absolute; bottom: 32px; left: 36px; right: 170px; z-index: 24;
    display: flex; flex-direction: column; align-items: flex-end; gap: 0px;
  }}
  .t-line1 {{
    font-size: 98px; font-weight: 900; line-height: 1.02; color: #FFFFFF;
    -webkit-text-stroke: 4px #000000;
    paint-order: stroke fill;
    text-shadow: 0 7px 0 #000000, 0 12px 28px rgba(0,0,0,0.92);
  }}
  .t-line2 {{
    font-size: 112px; font-weight: 900; line-height: 1.02; color: #FFD166;
    -webkit-text-stroke: 4.5px #000000;
    paint-order: stroke fill;
    text-shadow: 0 8px 0 #000000, 0 0 32px rgba(16,185,129,0.75), 0 14px 32px rgba(0,0,0,0.95);
  }}
  .outer-frame {{
    position: absolute; inset: 0; border: 7px solid #10B981; z-index: 30; pointer-events: none;
  }}
</style>
</head>
<body>
  <div class="left-half">
    <img src="{vin_uri}" />
    <div class="left-tint"></div>
  </div>
  <div class="right-half"><div class="speed-grid"></div></div>
  <div class="split-beam"></div>
  <img class="hero-subject" src="{cut_uri}" />
  <div class="bot-scrim"></div>
  <div class="top-badge">
    <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
    <div class="brand-lbl">استوديو الأخبار</div>
  </div>
  <div class="kicker-pill">{_html.escape(kicker_tag)} • #{ep_num}</div>
  <div class="title-stack">
    <div class="t-line1">{_html.escape(line1_white)}</div>
    <div class="t-line2">{_html.escape(line2_gold)}</div>
  </div>
  <div class="outer-frame"></div>
</body></html>"""
    render_html_overlay(doc_html, tmp_png, width=1280, height=720, transparent=False)
    return _save_under_2mb_jpg(tmp_png, out_jpg)


def _render_16x9_version_b_hero(
    out_jpg: Path,
    cutout_png: Path,
    bg_photo: Path,
    line1_white: str,
    line2_gold: str,
    sub_pill: str,
) -> Path:
    """Version B (1280x720): Dramatic Spotlight Hero Portrait (Right) + Giant 3D Impact Typography (Left)."""
    cut_uri = cutout_png.resolve().as_uri()
    bg_uri = bg_photo.resolve().as_uri()
    tmp_png = out_jpg.with_suffix(".tmp.png")

    doc_html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@800;900&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1280px; height: 720px; overflow: hidden; position: relative;
    font-family: 'Cairo', 'Geeza Pro', sans-serif;
    background: #03150F;
  }}
  .bg-img {{
    position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover;
    filter: grayscale(75%) blur(5px) brightness(0.32) contrast(1.2);
    transform: scale(1.06);
  }}
  .emerald-aura {{
    position: absolute; inset: 0;
    background:
      radial-gradient(circle at 74% 48%, rgba(16,185,129,0.68) 0%, rgba(6,78,59,0.45) 36%, rgba(3,21,15,0.92) 76%),
      linear-gradient(90deg, rgba(2,14,10,0.92) 0%, rgba(2,14,10,0.42) 55%, transparent 100%);
  }}
  .hero-subject {{
    position: absolute; bottom: -16px; right: 12px; height: 710px; width: 680px;
    object-fit: contain; object-position: bottom center; z-index: 10;
    filter: drop-shadow(-18px 14px 28px rgba(0,0,0,0.88));
  }}
  .left-copy {{
    position: absolute; top: 96px; left: 42px; width: 640px; z-index: 20;
    display: flex; flex-direction: column; align-items: flex-start; gap: 16px;
  }}
  .sub-tag {{
    padding: 8px 24px; border-radius: 12px;
    background: #10B981; color: #03150F; font-size: 26px; font-weight: 900;
    box-shadow: 0 8px 24px rgba(16,185,129,0.5);
  }}
  .t1 {{
    font-size: 104px; font-weight: 900; line-height: 1.04; color: #FFFFFF;
    -webkit-text-stroke: 4px #000000; paint-order: stroke fill;
    text-shadow: 0 8px 0 #000000, 0 14px 30px rgba(0,0,0,0.9);
  }}
  .t2 {{
    font-size: 108px; font-weight: 900; line-height: 1.04; color: #FFE066;
    -webkit-text-stroke: 4.5px #000000; paint-order: stroke fill;
    text-shadow: 0 8px 0 #000000, 0 0 34px rgba(255,224,102,0.45), 0 14px 32px rgba(0,0,0,0.95);
  }}
  .brand-chip {{
    position: absolute; bottom: 28px; left: 42px; z-index: 25;
    display: flex; align-items: center; gap: 10px;
    padding: 8px 22px; border-radius: 999px;
    background: rgba(5, 32, 23, 0.92); border: 2px solid #34D399;
  }}
  .stripes {{
    display: flex; flex-direction: column; gap: 3px;
    width: 24px; padding: 4px 3px; border-radius: 4px; background: #FFF;
  }}
  .stripe {{ height: 3.5px; width: 100%; background: #D90429; border-radius: 2px; }}
  .brand-lbl {{ color: #FFF; font-size: 22px; font-weight: 900; }}
  .outer-frame {{
    position: absolute; inset: 0; border: 7px solid #10B981; z-index: 30; pointer-events: none;
  }}
</style>
</head>
<body>
  <img class="bg-img" src="{bg_uri}" />
  <div class="emerald-aura"></div>
  <img class="hero-subject" src="{cut_uri}" />
  <div class="left-copy">
    <div class="sub-tag">{_html.escape(sub_pill)}</div>
    <div class="t1">{_html.escape(line1_white)}</div>
    <div class="t2">{_html.escape(line2_gold)}</div>
  </div>
  <div class="brand-chip">
    <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
    <div class="brand-lbl">استوديو الأخبار • وثائقي حصري</div>
  </div>
  <div class="outer-frame"></div>
</body></html>"""
    render_html_overlay(doc_html, tmp_png, width=1280, height=720, transparent=False)
    return _save_under_2mb_jpg(tmp_png, out_jpg)


def _render_9x16_short_cover(
    out_jpg: Path,
    bg_photo: Path,
    cutout_png: Optional[Path],
    badge_text: str,
    line1_white: str,
    line2_gold: str,
    bottom_chip: str,
    accent_hex: str = "#10B981",
) -> Path:
    """Renders high-CTR 1080x1920 Vertical Shorts Cover with real subject photo + Pitch-Green glow + 3D Arabic text."""
    bg_uri = bg_photo.resolve().as_uri()
    cut_block = f'<img class="cutout" src="{cutout_png.resolve().as_uri()}" />' if cutout_png and cutout_png.exists() else ""
    tmp_png = out_jpg.with_suffix(".tmp.png")
    bg_blur = "blur(10px) brightness(0.42)" if cutout_png and cutout_png.exists() else "contrast(1.16) saturate(1.15) brightness(0.84)"

    doc_html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@800;900&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px; height: 1920px; overflow: hidden; position: relative;
    font-family: 'Cairo', 'Geeza Pro', sans-serif;
    background: #041711;
  }}
  .bg-real {{
    position: absolute; inset: 0; width: 100%; height: 100%;
    object-fit: cover; object-position: 50% 30%;
    filter: {bg_blur};
    transform: scale(1.04);
  }}
  .green-vignette {{
    position: absolute; inset: 0;
    background:
      radial-gradient(circle at 50% 44%, rgba(16,185,129,0.28) 0%, rgba(4,24,17,0.72) 78%),
      linear-gradient(180deg, rgba(3,20,14,0.88) 0%, transparent 24%, transparent 56%, rgba(3,18,13,0.96) 100%);
  }}
  .cutout {{
    position: absolute; top: 260px; left: 50%; transform: translateX(-50%);
    width: 960px; height: 1120px; object-fit: contain; object-position: bottom center;
    z-index: 10;
    filter: drop-shadow(0 22px 38px rgba(0,0,0,0.86));
  }}
  .top-row {{
    position: absolute; top: 82px; left: 46px; right: 46px; z-index: 22;
    display: flex; justify-content: space-between; align-items: center;
  }}
  .brand-pill {{
    display: flex; align-items: center; gap: 12px;
    padding: 12px 24px; border-radius: 999px;
    background: rgba(5, 32, 23, 0.92); border: 2.5px solid #10B981;
  }}
  .stripes {{
    display: flex; flex-direction: column; gap: 4px;
    width: 28px; padding: 4px 4px; border-radius: 5px; background: #FFF;
  }}
  .stripe {{ height: 4px; width: 100%; background: #D90429; border-radius: 2px; }}
  .brand-txt {{ color: #FFF; font-size: 26px; font-weight: 900; }}
  .cat-pill {{
    padding: 12px 26px; border-radius: 999px;
    background: {accent_hex}; color: #FFFFFF; font-size: 25px; font-weight: 900;
    border: 2px solid #FFFFFF; box-shadow: 0 10px 26px rgba(0,0,0,0.55);
  }}
  .title-zone {{
    position: absolute; bottom: 260px; left: 44px; right: 44px; z-index: 25;
    display: flex; flex-direction: column; align-items: center; text-align: center; gap: 6px;
  }}
  .t1 {{
    font-size: 102px; font-weight: 900; line-height: 1.06; color: #FFFFFF;
    -webkit-text-stroke: 4.5px #000000; paint-order: stroke fill;
    text-shadow: 0 9px 0 #000000, 0 18px 36px rgba(0,0,0,0.94);
  }}
  .t2 {{
    font-size: 110px; font-weight: 900; line-height: 1.06; color: #FFE066;
    -webkit-text-stroke: 5px #000000; paint-order: stroke fill;
    text-shadow: 0 9px 0 #000000, 0 0 36px rgba(16,185,129,0.72), 0 18px 36px rgba(0,0,0,0.96);
  }}
  .bot-chip {{
    position: absolute; bottom: 136px; left: 50%; transform: translateX(-50%); z-index: 25;
    white-space: nowrap;
    padding: 14px 36px; border-radius: 999px;
    background: linear-gradient(90deg, #059669, #10B981);
    border: 3px solid #A7F3D0; color: #03150F;
    font-size: 32px; font-weight: 900;
    box-shadow: 0 14px 36px rgba(0,0,0,0.65);
  }}
  .frame {{
    position: absolute; inset: 0; border: 10px solid #10B981; z-index: 30; pointer-events: none;
  }}
</style>
</head>
<body>
  <img class="bg-real" src="{bg_uri}" />
  <div class="green-vignette"></div>
  {cut_block}
  <div class="top-row">
    <div class="brand-pill">
      <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
      <div class="brand-txt">استوديو الأخبار</div>
    </div>
    <div class="cat-pill">{_html.escape(badge_text)}</div>
  </div>
  <div class="title-zone">
    <div class="t1">{_html.escape(line1_white)}</div>
    <div class="t2">{_html.escape(line2_gold)}</div>
  </div>
  <div class="bot-chip">{_html.escape(bottom_chip)}</div>
  <div class="frame"></div>
</body></html>"""
    render_html_overlay(doc_html, tmp_png, width=1080, height=1920, transparent=False)
    return _save_under_2mb_jpg(tmp_png, out_jpg)


# ---------------------------------------------------------------------------
# 4) SMART REAL-ASSET PICKER + PREVIEW BOARD + OPTIONAL FIRST-FRAME EMBEDDER
# ---------------------------------------------------------------------------
def _pick_verified_legend_photos(ep_dir: Path, work_dir: Path) -> Tuple[Path, Path]:
    """Selects two distinct 100% REAL verified photos of the legend: (crisp_portrait, vintage_action)."""
    cat_p = ep_dir / "verified_media_catalog.json"
    photos: List[Dict[str, Any]] = []
    clips: List[Dict[str, Any]] = []
    if cat_p.exists():
        cat = json.loads(cat_p.read_text(encoding="utf-8"))
        photos = [p for p in (cat.get("verified_photos") or []) if Path(p["path"]).exists()]
        clips = [c for c in (cat.get("verified_clips") or []) if Path(c["path"]).exists()]

    # Best sharp face portrait (high-res tv_interview_older or playing_era_portrait)
    portrait_p: Optional[Path] = None
    for tag in ("tv_interview_older", "playing_era_portrait", "vintage_match_action"):
        hit = next((p for p in photos if p.get("semantic_tag") == tag), None)
        if hit:
            portrait_p = Path(hit["path"])
            break

    # Best distinct vintage playing-era action photo
    vintage_p: Optional[Path] = None
    for tag in ("playing_era_portrait", "vintage_match_action", "team_photo"):
        hit = next((p for p in photos if p.get("semantic_tag") == tag and Path(p["path"]) != portrait_p), None)
        if hit:
            vintage_p = Path(hit["path"])
            break

    # If still missing vintage action still, extract a crisp frame from the top verified playing clip!
    if vintage_p is None and clips:
        for tag in ("playing_era_portrait", "complete_goal", "vintage_match_action"):
            hc = next((c for c in clips if c.get("semantic_tag") == tag), None)
            if hc:
                ext = _extract_frame(Path(hc["path"]), work_dir / "verified_vintage_still.jpg", frac=0.45)
                if ext:
                    vintage_p = ext
                    break

    if portrait_p is None and clips:
        ext = _extract_frame(Path(clips[0]["path"]), work_dir / "verified_portrait_still.jpg", frac=0.40)
        if ext:
            portrait_p = ext

    if portrait_p is None:
        raise FileNotFoundError(f"لا توجد صور حقيقية متحقّقة في {ep_dir} — شغّل visual_curator_agent.py أولاً.")
    if vintage_p is None:
        vintage_p = portrait_p

    return portrait_p, vintage_p


def _find_latest_release_dir(episode_num: int) -> Path:
    if RELEASES_ROOT.exists():
        cands = sorted(RELEASES_ROOT.glob(f"day_{episode_num:02d}_*"), key=lambda p: p.stat().st_mtime, reverse=True)
        if cands:
            return cands[0]
    today = datetime.now().strftime("%Y-%m-%d")
    d = RELEASES_ROOT / f"day_{episode_num:02d}_{today}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _find_short_mp4(release_dir: Path, short_num: int, ep_dir: Path, legend_slug: str, ep_num: int) -> Optional[Path]:
    sdir = release_dir / "shorts"
    if sdir.exists():
        hits = sorted(sdir.glob(f"0{short_num}_*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
        if hits:
            return hits[0]
    if short_num == 5:
        p5 = ep_dir / f"short_05_promo_EP{ep_num:02d}_{legend_slug}_FINAL.mp4"
        if p5.exists():
            return p5
    # Fallback search in output/ for already-rendered shorts
    for pat in (f"*short_0{short_num}*.mp4", f"*0{short_num}_*.mp4"):
        hits = sorted((ROOT / "output").rglob(pat), key=lambda p: p.stat().st_mtime, reverse=True)
        if hits:
            return hits[0]
    return None


def _write_preview_html(thumbs_dir: Path, items: List[Dict[str, str]], legend_name: str, ep_num: int) -> Path:
    cards = []
    for it in items:
        rel = Path(it["path"]).name
        aspect_cls = "wide" if it["ratio"] == "16:9" else "tall"
        cards.append(f"""
        <div class="card {aspect_cls}">
          <img src="{_html.escape(rel)}" />
          <div class="meta">
            <span class="badge">{_html.escape(it['ratio'])} • {_html.escape(it['size_kb'])} KB</span>
            <h3>{_html.escape(it['title'])}</h3>
            <p>{_html.escape(it['file'])}</p>
          </div>
        </div>""")

    page = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<title>معرض الثمنيلات الاحترافية — اليوم #{ep_num} ({_html.escape(legend_name)}) | استوديو الأخبار</title>
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;800;900&display=swap" rel="stylesheet">
<style>
  body {{ margin: 0; padding: 28px 36px; font-family: 'Cairo', sans-serif; background: #041610; color: #ECFDF5; }}
  .hdr {{ padding: 20px 28px; border-radius: 18px; background: linear-gradient(135deg, #064E3B, #06281E); border: 2px solid #10B981; margin-bottom: 26px; }}
  .hdr h1 {{ margin: 0 0 6px; font-size: 28px; }}
  .hdr p {{ margin: 0; color: #A7F3D0; }}
  h2 {{ color: #6EE7B7; border-right: 6px solid #10B981; padding-right: 12px; margin: 26px 0 16px; }}
  .grid-wide {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(480px, 1fr)); gap: 22px; }}
  .grid-tall {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 20px; }}
  .card {{ background: #07261C; border: 2px solid rgba(52,211,153,0.4); border-radius: 18px; overflow: hidden; }}
  .card.wide img {{ width: 100%; aspect-ratio: 16/9; object-fit: cover; display: block; }}
  .card.tall img {{ width: 100%; aspect-ratio: 9/16; object-fit: cover; display: block; }}
  .meta {{ padding: 14px 16px; }}
  .badge {{ display: inline-block; padding: 3px 12px; border-radius: 999px; background: #059669; color: #FFF; font-size: 13px; font-weight: 800; }}
  .meta h3 {{ margin: 8px 0 4px; font-size: 18px; }}
  .meta p {{ margin: 0; color: #9CA3AF; font-size: 12px; direction: ltr; text-align: right; }}
</style>
</head>
<body>
  <div class="hdr">
    <h1>🎨 استوديو الثمنيلات الاحترافية — اليوم #{ep_num} ({_html.escape(legend_name)})</h1>
    <p>صور حقيقية 100% + قص استوديو محلي + إضاءة حواف خضراء وذهبية + خط عربي 3D</p>
  </div>
  <h2>🎬 ثمنيلات الفيديو الكامل (نسختان A/B لـ YouTube Test & Compare • 1280×720)</h2>
  <div class="grid-wide">{''.join(c for c, it in zip(cards, items) if it['ratio'] == '16:9')}</div>
  <h2>📱 أغلفة الـ 5 شورتس العمودية (1080×1920 • الهوية الخضراء الموحدة)</h2>
  <div class="grid-tall">{''.join(c for c, it in zip(cards, items) if it['ratio'] == '9:16')}</div>
</body></html>"""
    out_html = thumbs_dir / "thumbnails_preview.html"
    out_html.write_text(page, encoding="utf-8")
    return out_html


def build_all_thumbnails_for_day(episode_num: int = 1, release_dir: Optional[Path] = None, hero_override: Optional[Tuple[str, str]] = None, split_override: Optional[Tuple[str, str]] = None, short5_override: Optional[Tuple[str, str]] = None) -> Path:
    roster = json.loads(ROSTER_PATH.read_text(encoding="utf-8"))
    legend = next((x for x in roster["legends"] if int(x["ep"]) == episode_num), None)
    if not legend:
        raise ValueError(f"لا توجد حلقة برقم {episode_num}.")

    ep_num = int(legend["ep"])
    ep_dir = LONGFORM_ROOT / legend["slug"]
    rel_dir = release_dir or _find_latest_release_dir(ep_num)
    thumbs_dir = rel_dir / "thumbnails"
    work_dir = thumbs_dir / "_work"
    thumbs_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    ep_script_p = ep_dir / "episode_script.json"
    ep_title = f"{legend['name_ar']}.. {legend.get('nickname', '')}"
    if ep_script_p.exists():
        try:
            ep_title = str(json.loads(ep_script_p.read_text(encoding="utf-8")).get("episode_title") or ep_title)
        except Exception:
            pass

    print(f"🎨 [استوديو الثمنيلات] تجهيز صور حقيقية مقصوصة للحلقة #{ep_num} ({legend['name_ar']}) + الـ 5 شورتس...")
    portrait_p, vintage_p = _pick_verified_legend_photos(ep_dir, work_dir)
    print(f"   📸 صورة الوجه الحقيقية: {portrait_p.name} | لقطة الملعب الأرشيفية: {vintage_p.name}")

    # 1) Create Real Subject Studio Cutout (HDR + Emerald/Gold Rim Lighting)
    hero_cutout = make_studio_subject_cutout(portrait_p, work_dir / "legend_hero_cutout.png")
    hooks = generate_episode_ctr_hooks(legend, ep_title)
    if split_override: hooks['A'] = (_sanitize_ar_hook(split_override[0]), _sanitize_ar_hook(split_override[1]))
    if hero_override: hooks['B'] = (_sanitize_ar_hook(hero_override[0]), _sanitize_ar_hook(hero_override[1]))
    s5_hook = (_sanitize_ar_hook(short5_override[0]), _sanitize_ar_hook(short5_override[1])) if short5_override else hooks['A']

    generated: List[Dict[str, str]] = []

    # 2) Full Episode A/B Thumbnails (16:9 — 1280x720 JPG < 2MB)
    th_a = thumbs_dir / f"EP{ep_num:02d}_{legend['slug']}_THUMB_A_SPLIT.jpg"
    _render_16x9_version_a_split(
        th_a, hero_cutout, vintage_p,
        line1_white=hooks["A"][0], line2_gold=hooks["A"][1],
        kicker_tag="أسماء أثرت في التاريخ", ep_num=ep_num,
    )
    generated.append({"title": f"الفيديو الكامل — نسخة A (Split-Screen): {hooks['A'][0]} {hooks['A'][1]}", "ratio": "16:9", "file": th_a.name, "path": str(th_a), "size_kb": str(round(th_a.stat().st_size / 1024))})
    print(f"   ✅ [16:9 A] {th_a.name} ({round(th_a.stat().st_size/1024)} KB)")

    th_b = thumbs_dir / f"EP{ep_num:02d}_{legend['slug']}_THUMB_B_HERO.jpg"
    _render_16x9_version_b_hero(
        th_b, hero_cutout, vintage_p,
        line1_white=hooks["B"][0], line2_gold=hooks["B"][1],
        sub_pill=f"«{legend.get('nickname') or 'أسطورة غرفة الأخبار'}» • الحلقة #{ep_num}",
    )
    generated.append({"title": f"الفيديو الكامل — نسخة B (Hero Portrait): {hooks['B'][0]} {hooks['B'][1]}", "ratio": "16:9", "file": th_b.name, "path": str(th_b), "size_kb": str(round(th_b.stat().st_size / 1024))})
    print(f"   ✅ [16:9 B] {th_b.name} ({round(th_b.stat().st_size/1024)} KB)")

    # 3) Shorts #1-#5 Vertical Covers (9:16 — 1080x1920 JPG)
    shorts_specs = [
        (1, "🔴 نشرة 11 مساءً", "الأخبار اليومية", "النهارده!", "⚡ ملخص آخر 24 ساعة", "#D90429", True),
        (2, "🏆 توب 5 تاريخي", "أجمل 5 لحظات", "في تاريخ غرفة الأخبار!", "🔥 رقم 1 هتدهشك!", "#059669", False),
        (3, "🥁 صوت المدرج", "زلزال جمهور", "غرفة الأخبار!", "🤍 أهزيج لا تُنسى", "#047857", False),
        (4, "🧠 اختبر معلوماتك", "تحدي غرفة الأخبار", "اتحداك تعرفها؟", "⏳ جاوب في 5 ثواني!", "#059669", False),
        (5, f"🎬 الحلقة #{ep_num}", s5_hook[0], s5_hook[1], "👇 شاهد الحلقة الكاملة", "#059669", True),
    ]

    for s_num, badge, l1, l2, bchip, acc, want_cutout in shorts_specs:
        out_s = thumbs_dir / f"SHORT_0{s_num}_COVER_9x16.jpg"
        s_mp4 = _find_short_mp4(rel_dir, s_num, ep_dir, legend["slug"], ep_num)

        bg_p = vintage_p
        cut_p: Optional[Path] = None

        if s_num == 5:
            bg_p = vintage_p
            cut_p = hero_cutout
        else:
            if s_mp4:
                fr = _extract_frame(s_mp4, work_dir / f"short_0{s_num}_real_frame.jpg", frac=0.38 if s_num != 4 else 0.72)
                if fr:
                    bg_p = fr
            # For Short #1 (News), try to find the newest real entity photo downloaded for today's news!
            if s_num == 1 and want_cutout:
                ent_imgs = sorted((ROOT / "assets/entity_images").glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True) if (ROOT / "assets/entity_images").exists() else []
                if ent_imgs:
                    try:
                        cut_p = make_studio_subject_cutout(ent_imgs[0], work_dir / "short_01_news_cutout.png")
                    except Exception:
                        cut_p = None

        _render_9x16_short_cover(out_s, bg_p, cut_p, badge, l1, l2, bchip, accent_hex=acc)
        generated.append({"title": f"الشورت #{s_num} — {l1} {l2}", "ratio": "9:16", "file": out_s.name, "path": str(out_s), "size_kb": str(round(out_s.stat().st_size / 1024))})
        print(f"   ✅ [9:16 الشورت #{s_num}] {out_s.name} ({round(out_s.stat().st_size/1024)} KB)")

    shutil.rmtree(work_dir, ignore_errors=True)
    preview_html = _write_preview_html(thumbs_dir, generated, legend["name_ar"], ep_num)
    print(f"\n✅ تم إنتاج {len(generated)} ثمنيل احترافي (صور حقيقية 100%) بنجاح!")
    print(f"   🖼️ معرض المعاينة: {preview_html}")
    return preview_html


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", type=int, default=1)
    args = parser.parse_args()
    prev = build_all_thumbnails_for_day(episode_num=args.episode)
    subprocess.run(["open", str(prev)])
