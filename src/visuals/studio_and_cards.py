"""Specialized Visual Renderers for AgentCast Newsroom (Auto-Fit RTL, 0 Overflow)."""
from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv
from PIL import Image, ImageDraw

from src.visuals.frame_engine import (
    Z_DARK, Z_GOLD, Z_RED, Z_RED_DEEP, Z_WHITE,
    draw_rtl_fitted, load_font, shape_ar,
)

load_dotenv(dotenv_path=Path(".env"))


def try_generate_ai_art(prompt: str, out_path: Path, size: str = "1024x1024") -> bool:
    if os.getenv("DISABLE_AI_IMAGES", "").lower() in ("1", "true"):
        return False
    base = os.getenv("FREELM_BASE_URL", "http://localhost:3001/v1").rstrip("/")
    key = os.getenv("FREELM_API_KEY", "free")
    model = os.getenv("FREELM_IMAGE_MODEL", "auto")
    try:
        with httpx.Client(timeout=25.0) as client:
            r = client.post(
                f"{base}/images/generations",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": model, "prompt": prompt, "n": 1, "size": size, "response_format": "b64_json"},
            )
            if r.status_code == 200:
                data = r.json().get("data") or []
                if data:
                    item = data[0]
                    if item.get("b64_json"):
                        out_path.write_bytes(base64.b64decode(item["b64_json"]))
                        return True
                    if item.get("url"):
                        img_r = client.get(item["url"], timeout=20.0)
                        if img_r.status_code == 200:
                            out_path.write_bytes(img_r.content)
                            return True
    except Exception:
        pass
    return False


def _draw_anchor_avatar(
    draw: ImageDraw.ImageDraw,
    cx: int,
    cy: int,
    is_female: bool,
    speaking: bool,
    label: str,
) -> None:
    ring_col = Z_RED if speaking else (100, 116, 139)
    fill_bg = (55, 22, 30) if speaking else (30, 41, 59)

    if speaking:
        draw.ellipse([cx - 102, cy - 102, cx + 102, cy + 102], outline=Z_GOLD, width=6)
    draw.ellipse([cx - 90, cy - 90, cx + 90, cy + 90], fill=fill_bg, outline=ring_col, width=5)

    suit_col = (241, 245, 249) if is_female else (15, 23, 42)
    skin_col = (224, 178, 144)
    draw.pieslice([cx - 64, cy + 12, cx + 64, cy + 110], 180, 360, fill=suit_col)
    if not is_female:
        draw.polygon([(cx, cy + 18), (cx - 10, cy + 62), (cx, cy + 78), (cx + 10, cy + 62)], fill=Z_RED)
    else:
        draw.ellipse([cx - 42, cy - 58, cx + 42, cy + 28], fill=(30, 41, 59))
    draw.ellipse([cx - 30, cy - 46, cx + 30, cy + 16], fill=skin_col)

    draw.rounded_rectangle([cx - 105, cy + 92, cx + 105, cy + 142], radius=16, fill=(11, 17, 32), outline=ring_col, width=3)
    draw_rtl_fitted(draw, label, (cx - 100, cy + 94, cx + 100, cy + 140), max_size=24, min_size=16, fill=(*Z_WHITE, 255), max_lines=1)
    if speaking:
        draw.ellipse([cx + 70, cy - 80, cx + 94, cy - 56], fill=(34, 197, 94))


def render_news_studio_slide(
    out_jpg: Path,
    news_title: str,
    news_summary: str,
    ticker_text: str,
    date_str: str,
    active_speaker: str = "anchor_male",
    slide_index: int = 1,
    total_slides: int = 5,
    screen_photo: Optional[Path] = None,
) -> Path:
    W, H = 1080, 1920
    img = Image.new("RGB", (W, H), Z_DARK)
    draw = ImageDraw.Draw(img)

    for y in range(H):
        t = y / H
        draw.line([(0, y), (W, y)], fill=(int(15 + 18 * t), int(23 + 22 * t), int(42 + 28 * t)))

    draw.rectangle([0, 0, 26, H], fill=Z_RED)
    draw.rectangle([38, 0, 54, H], fill=Z_WHITE)
    draw.rectangle([W - 26, 0, W, H], fill=Z_RED)
    draw.rectangle([W - 54, 0, W - 38, H], fill=Z_WHITE)

    # Top Studio Header
    draw.rounded_rectangle([74, 78, W - 74, 190], radius=26, fill=Z_WHITE, outline=Z_RED, width=4)
    draw.rounded_rectangle([92, 98, 290, 170], radius=20, fill=Z_RED)
    draw_rtl_fitted(draw, f"خبر {slide_index}/{total_slides}", (98, 102, 284, 166), max_size=28, min_size=18, fill=(*Z_WHITE, 255), max_lines=1)
    draw_rtl_fitted(draw, "استوديو الأخبار LIVE", (310, 88, W - 92, 138), max_size=36, min_size=24, fill=(*Z_DARK, 255), max_lines=1)
    draw_rtl_fitted(draw, f"نشرة الـ 11 مساءً • {date_str}", (310, 140, W - 92, 184), max_size=24, min_size=16, fill=(*Z_RED_DEEP, 255), max_lines=1)

    # Central Big Studio LED Screen
    sx1, sy1, sx2, sy2 = 90, 235, W - 90, 1085
    draw.rounded_rectangle([sx1 - 10, sy1 - 10, sx2 + 10, sy2 + 10], radius=34, fill=Z_WHITE)
    draw.rounded_rectangle([sx1, sy1, sx2, sy2], radius=28, fill=(14, 24, 44), outline=Z_RED, width=5)

    if screen_photo and screen_photo.exists():
        try:
            with Image.open(screen_photo) as ph:
                ph_rgb = ph.convert("RGB")
                pw, ph_h = sx2 - sx1 - 36, 460
                # Center-crop fit to avoid stretching
                src_ratio = ph_rgb.width / max(1, ph_rgb.height)
                dst_ratio = pw / ph_h
                if src_ratio > dst_ratio:
                    new_w = int(ph_rgb.height * dst_ratio)
                    left = (ph_rgb.width - new_w) // 2
                    ph_rgb = ph_rgb.crop((left, 0, left + new_w, ph_rgb.height))
                else:
                    new_h = int(ph_rgb.width / dst_ratio)
                    top = (ph_rgb.height - new_h) // 2
                    ph_rgb = ph_rgb.crop((0, top, ph_rgb.width, top + new_h))
                ph_rgb = ph_rgb.resize((pw, ph_h), Image.Resampling.LANCZOS)
                img.paste(ph_rgb, (sx1 + 18, sy1 + 18))
            draw_rtl_fitted(draw, news_title, (sx1 + 24, sy1 + 492, sx2 - 24, sy1 + 595), max_size=40, min_size=22, fill=(*Z_GOLD, 255), max_lines=2)
            draw_rtl_fitted(draw, news_summary, (sx1 + 24, sy1 + 605, sx2 - 24, sy2 - 18), max_size=34, min_size=20, fill=(*Z_WHITE, 255), max_lines=4)
        except Exception:
            draw_rtl_fitted(draw, news_title, (sx1 + 28, sy1 + 80, sx2 - 28, sy1 + 310), max_size=48, min_size=24, fill=(*Z_GOLD, 255), max_lines=3)
            draw_rtl_fitted(draw, news_summary, (sx1 + 28, sy1 + 340, sx2 - 28, sy2 - 40), max_size=38, min_size=22, fill=(*Z_WHITE, 255), max_lines=5)
    else:
        draw.rectangle([sx1 + 24, sy1 + 36, sx2 - 24, sy1 + 52], fill=Z_RED)
        draw.rectangle([sx1 + 24, sy1 + 60, sx2 - 24, sy1 + 68], fill=Z_WHITE)
        draw_rtl_fitted(draw, news_title, (sx1 + 28, sy1 + 100, sx2 - 28, sy1 + 340), max_size=50, min_size=24, fill=(*Z_GOLD, 255), max_lines=3)
        draw.line([(sx1 + 120, sy1 + 365), (sx2 - 120, sy1 + 365)], fill=Z_RED, width=4)
        draw_rtl_fitted(draw, news_summary, (sx1 + 28, sy1 + 390, sx2 - 28, sy2 - 40), max_size=38, min_size=22, fill=(*Z_WHITE, 255), max_lines=5)

    # Studio Desk & Dual Anchors
    draw.rounded_rectangle([74, 1345, W - 74, 1515], radius=30, fill=(241, 245, 249), outline=Z_RED, width=4)
    draw.rectangle([140, 1412, W - 140, 1428], fill=Z_RED)
    draw.rectangle([140, 1438, W - 140, 1454], fill=Z_RED)
    draw_rtl_fitted(draw, "أخبار الأخبار التقنية اليوم", (160, 1458, W - 160, 1508), max_size=28, min_size=18, fill=(*Z_DARK, 255), max_lines=1)

    _draw_anchor_avatar(draw, 255, 1245, is_female=False, speaking=(active_speaker == "anchor_male"), label="كريم • مذيع")
    _draw_anchor_avatar(draw, W - 255, 1245, is_female=True, speaking=(active_speaker == "anchor_female"), label="سلمى • مذيعة")

    # Lower-Third Breaking Bar
    by1, by2 = 1565, 1795
    draw.rounded_rectangle([64, by1, W - 64, by2], radius=22, fill=Z_RED_DEEP, outline=Z_WHITE, width=4)
    draw.rounded_rectangle([W - 330, by1 - 34, W - 82, by1 + 24], radius=14, fill=Z_RED, outline=Z_WHITE, width=3)
    draw_rtl_fitted(draw, "أخبار عاجلة", (W - 322, by1 - 30, W - 90, by1 + 20), max_size=28, min_size=18, fill=(*Z_WHITE, 255), max_lines=1)
    draw_rtl_fitted(draw, ticker_text[:95], (84, by1 + 32, W - 84, by2 - 14), max_size=34, min_size=20, fill=(*Z_WHITE, 255), max_lines=3)

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_jpg, quality=93)
    return out_jpg


def render_comic_2d_panel(
    out_jpg: Path,
    scene_title: str,
    speaker_name: str,
    dialogue: str,
    panel_idx: int,
    bg_art: Optional[Path] = None,
) -> Path:
    W, H = 1080, 1920
    palettes = [((254, 243, 199), (220, 38, 38)), ((224, 242, 254), (15, 23, 42)), ((254, 226, 226), (185, 28, 28))]
    bg_col, accent = palettes[panel_idx % len(palettes)]
    img = Image.new("RGB", (W, H), bg_col)
    draw = ImageDraw.Draw(img)

    for x in range(30, W, 60):
        for y in range(30, H, 60):
            draw.ellipse([x - 4, y - 4, x + 4, y + 4], fill=(226, 232, 240))

    draw.rounded_rectangle([68, 90, W - 68, 200], radius=24, fill=Z_DARK, outline=Z_RED, width=6)
    draw_rtl_fitted(draw, f"استوديو الأخبار • {scene_title[:32]}", (84, 98, W - 84, 192), max_size=36, min_size=20, fill=(*Z_GOLD, 255), max_lines=1)

    fx1, fy1, fx2, fy2 = 84, 255, W - 84, 1185
    draw.rectangle([fx1 + 14, fy1 + 14, fx2 + 14, fy2 + 14], fill=Z_DARK)
    draw.rectangle([fx1, fy1, fx2, fy2], fill=Z_WHITE, outline=Z_DARK, width=10)

    if bg_art and bg_art.exists():
        try:
            with Image.open(bg_art) as art:
                art = art.convert("RGB").resize((fx2 - fx1 - 20, fy2 - fy1 - 20), Image.Resampling.LANCZOS)
                img.paste(art, (fx1 + 10, fy1 + 10))
        except Exception:
            pass
    else:
        draw.rectangle([fx1 + 10, fy1 + 10, fx2 - 10, fy2 - 10], fill=(248, 250, 252))
        draw.rectangle([fx1 + 10, fy2 - 220, fx2 - 10, fy2 - 10], fill=(34, 197, 94))
        cx, cy = W // 2, fy1 + 500
        draw.rounded_rectangle([cx - 170, cy + 70, cx + 170, fy2 - 20], radius=60, fill=Z_WHITE, outline=Z_DARK, width=8)
        draw.rectangle([cx - 166, cy + 160, cx + 166, cy + 195], fill=Z_RED)
        draw.rectangle([cx - 166, cy + 210, cx + 166, cy + 245], fill=Z_RED)
        draw.ellipse([cx - 125, cy - 170, cx + 125, cy + 95], fill=(240, 196, 158), outline=Z_DARK, width=8)
        draw.ellipse([cx - 65, cy - 80, cx - 15, cy - 25], fill=Z_WHITE, outline=Z_DARK, width=5)
        draw.ellipse([cx + 15, cy - 80, cx + 65, cy - 25], fill=Z_WHITE, outline=Z_DARK, width=5)
        draw.ellipse([cx - 48, cy - 60, cx - 28, cy - 40], fill=Z_DARK)
        draw.ellipse([cx + 28, cy - 60, cx + 48, cy - 40], fill=Z_DARK)
        draw.arc([cx - 55, cy - 10, cx + 55, cy + 60], 10, 170, fill=Z_DARK, width=7)

    bx1, by1, bx2, by2 = 84, 1265, W - 84, 1700
    draw.polygon([(W // 2 - 40, by1), (W // 2 + 10, by1 - 65), (W // 2 + 55, by1)], fill=Z_WHITE, outline=Z_DARK)
    draw.rounded_rectangle([bx1 + 10, by1 + 10, bx2 + 10, by2 + 10], radius=40, fill=Z_DARK)
    draw.rounded_rectangle([bx1, by1, bx2, by2], radius=40, fill=Z_WHITE, outline=Z_DARK, width=8)

    draw.rounded_rectangle([W - 430, by1 - 32, W - 110, by1 + 32], radius=20, fill=accent, outline=Z_DARK, width=5)
    draw_rtl_fitted(draw, speaker_name, (W - 420, by1 - 28, W - 120, by1 + 28), max_size=28, min_size=18, fill=(*Z_WHITE, 255), max_lines=1)
    draw_rtl_fitted(draw, dialogue, (bx1 + 28, by1 + 42, bx2 - 28, by2 - 24), max_size=42, min_size=22, fill=(*Z_DARK, 255), max_lines=4)

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_jpg, quality=93)
    return out_jpg


def render_debate_vs_slide(
    out_jpg: Path,
    question: str,
    side_a: str,
    side_b: str,
    pct_a: int = 58,
    highlight_side: str = "both",
) -> Path:
    W, H = 1080, 1920
    img = Image.new("RGB", (W, H), Z_DARK)
    draw = ImageDraw.Draw(img)

    draw.rounded_rectangle([64, 90, W - 64, 192], radius=28, fill=Z_RED, outline=Z_WHITE, width=4)
    draw_rtl_fitted(draw, "صح ولا غلط؟ • استوديو الأخبار", (84, 98, W - 84, 184), max_size=40, min_size=24, fill=(*Z_WHITE, 255), max_lines=1)

    draw.rounded_rectangle([64, 240, W - 64, 590], radius=34, fill=Z_WHITE, outline=Z_RED, width=6)
    draw_rtl_fitted(draw, question, (88, 260, W - 88, 570), max_size=44, min_size=22, fill=(*Z_DARK, 255), max_lines=4)

    col_a = (22, 163, 74) if highlight_side in ("both", "a") else (30, 41, 59)
    col_b = (220, 38, 38) if highlight_side in ("both", "b") else (30, 41, 59)

    draw.rounded_rectangle([64, 650, W - 64, 1020], radius=30, fill=col_a, outline=Z_WHITE, width=4)
    draw_rtl_fitted(draw, "الرأي الأول", (W - 340, 672, W - 90, 732), max_size=30, min_size=20, fill=(*Z_GOLD, 255), max_lines=1)
    draw_rtl_fitted(draw, side_a, (90, 745, W - 90, 990), max_size=40, min_size=22, fill=(*Z_WHITE, 255), max_lines=3)

    draw.ellipse([W // 2 - 72, 1005, W // 2 + 72, 1149], fill=Z_GOLD, outline=Z_DARK, width=8)
    draw.text((W // 2, 1077), "VS", font=load_font(48, True), fill=Z_DARK, anchor="mm")

    draw.rounded_rectangle([64, 1135, W - 64, 1505], radius=30, fill=col_b, outline=Z_WHITE, width=4)
    draw_rtl_fitted(draw, "الرأي الثاني", (W - 340, 1157, W - 90, 1217), max_size=30, min_size=20, fill=(*Z_GOLD, 255), max_lines=1)
    draw_rtl_fitted(draw, side_b, (90, 1230, W - 90, 1475), max_size=40, min_size=22, fill=(*Z_WHITE, 255), max_lines=3)

    bar_x1, bar_y1, bar_x2, bar_y2 = 84, 1575, W - 84, 1655
    split_x = bar_x1 + int((bar_x2 - bar_x1) * (pct_a / 100.0))
    draw.rounded_rectangle([bar_x1, bar_y1, bar_x2, bar_y2], radius=24, fill=Z_RED)
    draw.rounded_rectangle([bar_x1, bar_y1, split_x, bar_y2], radius=24, fill=(22, 163, 74))
    draw.text((bar_x1 + 90, (bar_y1 + bar_y2) // 2), f"{pct_a}%", font=load_font(34, True), fill=Z_WHITE, anchor="mm")
    draw.text((bar_x2 - 90, (bar_y1 + bar_y2) // 2), f"{100 - pct_a}%", font=load_font(34, True), fill=Z_WHITE, anchor="mm")

    draw.rounded_rectangle([120, 1705, W - 120, 1805], radius=24, fill=Z_WHITE)
    draw_rtl_fitted(draw, "اكتب رأيك في الكومنتات!", (140, 1715, W - 140, 1795), max_size=36, min_size=22, fill=(*Z_DARK, 255), max_lines=1)

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_jpg, quality=93)
    return out_jpg


def render_legend_thumbnail(
    out_jpg: Path,
    player_name: str,
    nickname: str,
    era: str,
    hook_words: str,
    day_num: int,
    bg_art: Optional[Path] = None,
) -> Path:
    W, H = 1280, 720
    img = Image.new("RGB", (W, H), Z_DARK)

    if bg_art and bg_art.exists():
        try:
            with Image.open(bg_art) as art:
                art = art.convert("RGB")
                # Center-crop to 16:9
                src_r, dst_r = art.width / max(1, art.height), W / H
                if src_r > dst_r:
                    nw = int(art.height * dst_r)
                    left = (art.width - nw) // 2
                    art = art.crop((left, 0, left + nw, art.height))
                else:
                    nh = int(art.width / dst_r)
                    top = (art.height - nh) // 2
                    art = art.crop((0, top, art.width, top + nh))
                img.paste(art.resize((W, H), Image.Resampling.LANCZOS), (0, 0))
        except Exception:
            pass
    else:
        draw = ImageDraw.Draw(img)
        for y in range(H):
            t = y / H
            draw.line([(0, y), (W, y)], fill=(int(15 + 35 * t), int(18 + 8 * t), int(32 + 12 * t)))

    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for x in range(W // 3, W):
        a = int(220 * ((x - W // 3) / (2 * W // 3)))
        od.line([(x, 0), (x, H)], fill=(8, 12, 24, a))
    img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    draw = ImageDraw.Draw(img)

    draw.rectangle([0, 0, 22, H], fill=Z_RED)
    draw.rectangle([30, 0, 44, H], fill=Z_WHITE)
    draw.rectangle([52, 0, 74, H], fill=Z_RED)

    draw.rounded_rectangle([W - 580, 42, W - 44, 114], radius=20, fill=Z_RED, outline=Z_WHITE, width=3)
    draw_rtl_fitted(draw, f"أسماء مؤثرة رقم {day_num} • استوديو الأخبار", (W - 568, 48, W - 56, 108), max_size=30, min_size=18, fill=(*Z_WHITE, 255), max_lines=1)

    draw_rtl_fitted(draw, player_name, (W - 640, 165, W - 44, 340), max_size=92, min_size=46, fill=(*Z_WHITE, 255), max_lines=2, stroke_width=4)
    draw.rounded_rectangle([W - 560, 365, W - 120, 450], radius=22, fill=Z_GOLD)
    draw_rtl_fitted(draw, f"{nickname} • {era}", (W - 548, 372, W - 132, 444), max_size=36, min_size=20, fill=(*Z_DARK, 255), max_lines=1)

    draw.rounded_rectangle([120, 525, W - 44, 665], radius=24, fill=Z_WHITE, outline=Z_RED, width=5)
    draw_rtl_fitted(draw, hook_words, (140, 535, W - 64, 655), max_size=46, min_size=24, fill=(*Z_RED_DEEP, 255), max_lines=2)

    out_jpg.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_jpg, quality=95)
    return out_jpg
