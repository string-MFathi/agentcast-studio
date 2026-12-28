"""Smart Dynamic Copyright Logo Shield & 1080p Archival Restoration Agent.

Reviews any finished full documentary video at 1 FPS with zero blind spots:
  1) Splits the video into uniform visual intervals by detecting both full-frame scene cuts AND
     corner/edge ROI changes (so a TV logo popping in from 0:55 to 0:59 creates an exact [55, 59] interval).
  2) Sends clean 2x2 contact sheets to Gemini Vision to pinpoint external channel logos (e.g. Newsroom TV,
     ON Time, Maspero, news tickers) while ignoring our own Pitch-Green 'استوديو الأخبار' branding.
  3) Renders sleek Pitch-Green broadcast shield PNGs matching our channel identity and applies them
     ONLY during the exact detected seconds (enable='between(t,start,end)') in a single-pass 1080p
     mastering export with Contrast Adaptive Sharpening (CAS) + BT.709 High-Profile H.264 (CRF 16).
  4) Generates an interactive before/after visual audit board (shield_audit_report.html).
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html as _html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv
from PIL import Image, ImageChops, ImageDraw, ImageStat

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
from src.visuals.reels_html_engine import render_html_overlay

load_dotenv(ROOT / ".env", override=True)

ROSTER_PATH = ROOT / "config/series_roster.json"
LONGFORM_ROOT = ROOT / "output/longform"
RELEASES_ROOT = ROOT / "output/production_releases"


def _bin(name: str) -> str:
    lb = ROOT / "bin" / name
    return str(lb.resolve()) if lb.exists() else (shutil.which(name) or name)


def _probe_video_meta(path: Path) -> Dict[str, Any]:
    raw = subprocess.check_output(
        [
            _bin("ffprobe"), "-v", "error",
            "-show_entries", "format=duration,bit_rate:stream=codec_type,width,height,r_frame_rate",
            "-of", "json", str(path),
        ],
        text=True, stderr=subprocess.DEVNULL, timeout=20,
    )
    d = json.loads(raw)
    dur = float((d.get("format") or {}).get("duration") or 0.0)
    br = int((d.get("format") or {}).get("bit_rate") or 0)
    w, h = 0, 0
    for s in (d.get("streams") or []):
        if s.get("codec_type") == "video" and not w:
            w, h = int(s.get("width") or 0), int(s.get("height") or 0)
    return {"duration": dur, "width": w, "height": h, "bitrate_kbps": round(br / 1000)}


def _discover_vision_models(gem_key: str) -> List[str]:
    if not gem_key:
        return []
    found: List[str] = []
    try:
        r = httpx.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={gem_key}", timeout=12.0)
        if r.status_code == 200:
            for m in (r.json().get("models") or []):
                name = str(m.get("name") or "").replace("models/", "")
                low = name.lower()
                if "generateContent" not in (m.get("supportedGenerationMethods") or []):
                    continue
                if any(bad in low for bad in ("tts", "embedding", "imagen", "veo", "aqa", "robotics", "computer-use", "flash-lite")):
                    continue
                if "gemini" in low:
                    found.append(name)
    except Exception:
        pass
    preferred = ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-flash-latest", "gemini-1.5-flash", "gemini-2.5-pro"]
    return ([p for p in preferred if p in found] + [x for x in found if x not in preferred])[:5]


def _extract_json_obj(raw_txt: str) -> Optional[Dict[str, Any]]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw_txt or "").strip(), flags=re.I)
    i0, i1 = cleaned.find("{"), cleaned.rfind("}")
    if i0 == -1 or i1 <= i0:
        return None
    try:
        return json.loads(cleaned[i0 : i1 + 1], strict=False)
    except Exception:
        try:
            return json.loads(re.sub(r",\s*([}\]])", r"\1", cleaned[i0 : i1 + 1]), strict=False)
        except Exception:
            return None


# ---------------------------------------------------------------------------
# 1) ZERO-BLIND-SPOT 1 FPS SCENE & CORNER-ROI INTERVAL SEGMENTER
# ---------------------------------------------------------------------------
def _roi_diff(im_a: Image.Image, im_b: Image.Image) -> Tuple[float, float]:
    """Computes (full_frame_diff, max_perimeter_corner_diff) between consecutive 1-sec frames."""
    diff = ImageChops.difference(im_a, im_b)
    full_rms = sum(ImageStat.Stat(diff).rms) / 3.0

    w, h = im_a.size
    rois = [
        (0, 0, int(w * 0.30), int(h * 0.28)),          # top-left
        (int(w * 0.70), 0, w, int(h * 0.28)),          # top-right
        (0, int(h * 0.72), int(w * 0.30), h),          # bottom-left
        (int(w * 0.70), int(h * 0.72), w, h),          # bottom-right
        (0, int(h * 0.84), w, h),                      # bottom ticker strip
        (0, 0, w, int(h * 0.16)),                      # top broadcast bar
    ]
    max_edge = 0.0
    for box in rois:
        d_roi = diff.crop(box)
        rms = sum(ImageStat.Stat(d_roi).rms) / 3.0
        if rms > max_edge:
            max_edge = rms
    return full_rms, max_edge


def segment_video_at_1fps(video_path: Path, frames_dir: Path, total_dur: float) -> Tuple[List[Dict[str, Any]], List[Path]]:
    """Extracts 1 fps frames across the entire video and groups visually uniform intervals (max 8s)."""
    frames_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            _bin("ffmpeg"), "-y", "-i", str(video_path),
            "-vf", "fps=1,scale=640:360:flags=lanczos", "-q:v", "3",
            str(frames_dir / "f_%05d.jpg"),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180,
    )
    frame_files = sorted(frames_dir.glob("f_*.jpg"))
    if not frame_files:
        raise RuntimeError("تعذر استخراج فريمات الفحص (1 fps) من الفيديو.")

    # Detect exact seconds where either scene OR any corner/ticker logo changes
    cut_seconds: List[int] = [0]
    prev_im = Image.open(frame_files[0]).convert("RGB").resize((320, 180))
    for sec in range(1, len(frame_files)):
        cur_im = Image.open(frame_files[sec]).convert("RGB").resize((320, 180))
        full_d, edge_d = _roi_diff(prev_im, cur_im)
        if full_d > 15.0 or edge_d > 13.5 or (sec - cut_seconds[-1] >= 8):
            cut_seconds.append(sec)
        prev_im = cur_im

    n_secs = len(frame_files)
    segments: List[Dict[str, Any]] = []
    for idx, st in enumerate(cut_seconds):
        en = cut_seconds[idx + 1] if idx + 1 < len(cut_seconds) else int(round(total_dur))
        en = max(st + 1, min(en, n_secs))
        mid_idx = min(n_secs - 1, st + max(0, (en - st) // 2))
        segments.append({
            "seg_id": idx + 1,
            "start": float(st),
            "end": float(min(total_dur, float(en))),
            "frame_path": frame_files[mid_idx],
            "start_frame_path": frame_files[min(n_secs - 1, st)],
        })
    return segments, frame_files


# ---------------------------------------------------------------------------
# 2) BATCHED GEMINI VISION LOGO & TICKER AUDITOR (2x2 Contact Sheets)
# ---------------------------------------------------------------------------
def _make_2x2_sheet(batch: List[Dict[str, Any]], out_jpg: Path) -> str:
    """Places up to 4 full 640x360 frames in a 1280x720 grid with non-obstructive top-center labels."""
    sheet = Image.new("RGB", (1280, 720), (8, 16, 12))
    draw = ImageDraw.Draw(sheet)
    positions = [(0, 0), (640, 0), (0, 360), (640, 360)]

    for seg, (ox, oy) in zip(batch, positions):
        im = Image.open(seg["frame_path"]).convert("RGB").resize((640, 360))
        sheet.paste(im, (ox, oy))
        # Subtle dividing lines between tiles
        draw.rectangle([ox, oy, ox + 639, oy + 359], outline=(16, 185, 129), width=2)
        # Put tile ID pill dead-center at top (x=250..390) so corners remain 100% unobstructed
        lbl = f"TILE {seg['seg_id']} ({int(seg['start'])}-{int(seg['end'])}s)"
        draw.rectangle([ox + 225, oy + 2, ox + 415, oy + 24], fill=(0, 0, 0))
        draw.text((ox + 236, oy + 6), lbl, fill=(255, 224, 102))

    sheet.save(out_jpg, format="JPEG", quality=85)
    return base64.b64encode(out_jpg.read_bytes()).decode("ascii")


def _audit_batch_with_gemini(
    gem_key: str,
    vision_models: List[str],
    sheet_b64: str,
    batch: List[Dict[str, Any]],
) -> Dict[int, List[Dict[str, Any]]]:
    tile_ids = [s["seg_id"] for s in batch]
    prompt = (
        "You are a STRICT YouTube Copyright & Broadcast Logo Inspector for an Egyptian football documentary channel named 'استوديو الأخبار' (AgentCast Newsroom).\n"
        f"This image is a 2x2 grid containing {len(batch)} video frames labeled TILE {tile_ids} (top-left, top-right, bottom-left, bottom-right).\n\n"
        "YOUR JOB: For EACH tile independently, detect ALL EXTERNAL TV channel logos, watermarks, broadcast live badges, or external news tickers that could trigger a copyright claim/strike!\n\n"
        "STRICT IGNORE LIST (DO NOT FLAG OUR OWN CHANNEL'S OVERLAYS):\n"
        "- IGNORE our own Pitch-Green rounded pill in the TOP-RIGHT corner saying 'استوديو الأخبار' with two tiny red stripes.\n"
        "- IGNORE our own Pitch-Green rounded chapter pill in the TOP-LEFT corner (e.g. 'الافتتاحية', 'كارت الموسم', '💬 ...', '📰 ...').\n"
        "- IGNORE our own Pitch-Green dark emerald lower-third caption box at bottom-right (which has a green left/right border and white Arabic documentary text).\n"
        "- IGNORE full-screen Pitch-Green graphic cards (Title Intro, Season Card, News Clipping Card, Stats Card) that have NO external TV channel logo on them.\n\n"
        "MUST DETECT (EXTERNAL LOGOS & COPYRIGHTED BROADCAST ELEMENTS):\n"
        "- 'Newsroom TV' / 'قناة غرفة الأخبار' logo (usually white/red crest or text, often top-left, top-right, bottom-left, or bottom-right, or 'مباشر' / 'متابع' badge).\n"
        "- ANY other external TV channel logo/watermark (ON Time Sports, Maspero/ماسبيرو, Nile Sport, MBC, CBC, Al-Nahar, Dream, Ten, Mehwar, YouTube channel watermarks, Facebook page logos).\n"
        "- ANY external scrolling news ticker / red or white TV broadcast bar along the very bottom or top edge.\n"
        "- Even partially blurred/semi-transparent external TV logos that are still recognizable.\n\n"
        "COORDINATE SYSTEM (inside EACH individual tile, 0 to 100 percent):\n"
        "- x_pct: left edge % (0=far left, 100=far right)\n"
        "- y_pct: top edge % (0=top, 100=bottom)\n"
        "- w_pct: width % of tile (e.g. 10 to 22 for a corner logo, 95 to 100 for a full-width news ticker)\n"
        "- h_pct: height % of tile (e.g. 7 to 18 for a corner logo or ticker bar)\n\n"
        "Return ONLY valid JSON in this exact schema:\n"
        '{"tiles": [{"tile_id": 1, "detections": [{"zone": "top_left|top_right|bottom_left|bottom_right|bottom_ticker|top_bar|custom", "x_pct": 2, "y_pct": 11, "w_pct": 14, "h_pct": 13, "label": "Newsroom TV logo"}]}]}'
    )

    parts = [
        {"text": prompt},
        {"inlineData": {"mimeType": "image/jpeg", "data": sheet_b64}},
    ]
    dead_models: List[str] = []
    for model in list(vision_models):
        for attempt in range(3):
            try:
                r = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gem_key}",
                    json={"contents": [{"parts": parts}], "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}},
                    timeout=60.0,
                )
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    parsed = _extract_json_obj(txt)
                    if parsed and isinstance(parsed.get("tiles"), list):
                        for dm in dead_models:
                            if dm in vision_models:
                                vision_models.remove(dm)
                        out: Dict[int, List[Dict[str, Any]]] = {}
                        for t in parsed["tiles"]:
                            tid = int(t.get("tile_id") or 0)
                            dets = t.get("detections") or []
                            if tid:
                                out[tid] = dets if isinstance(dets, list) else []
                        return out
                elif r.status_code == 429:
                    time.sleep(3.5 * (attempt + 1))
                    continue
                else:
                    if r.status_code in (400, 403, 404):
                        dead_models.append(model)
                    break
            except Exception:
                time.sleep(2.0)
    return {}


def _is_own_channel_hud(det: Dict[str, Any]) -> bool:
    """Safety guard: never accidentally cover our own Pitch-Green 'استوديو الأخبار' brand pill."""
    lbl = str(det.get("label") or "").lower()
    if any(own in lbl for own in ("استوديو الأخبار", "newsroom", "our channel", "own logo")):
        return True
    x = float(det.get("x_pct") or 0)
    y = float(det.get("y_pct") or 0)
    w = float(det.get("w_pct") or 0)
    h = float(det.get("h_pct") or 0)
    # Our own top-right brand pill lives tightly at x=82..98%, y=2..9%
    if x >= 80 and y <= 8.5 and (y + h) <= 10.5 and w <= 20 and "newsroom tv" not in lbl and "قناة غرفة الأخبار" not in lbl:
        return True
    return False


def _normalize_box_to_1080p(det: Dict[str, Any]) -> Tuple[int, int, int, int, str]:
    """Converts normalized % detection to a generous quantized 1920x1080 pixel box so zero logo pixels peek out."""
    zone = str(det.get("zone") or "custom").lower()
    x_p = max(0.0, min(98.0, float(det.get("x_pct") or 0.0)))
    y_p = max(0.0, min(98.0, float(det.get("y_pct") or 0.0)))
    w_p = max(4.0, min(100.0, float(det.get("w_pct") or 12.0)))
    h_p = max(4.0, min(40.0, float(det.get("h_pct") or 10.0)))

    # If external news ticker spans bottom edge, cover cleanly with a full-width sleek Pitch-Green broadcast strip
    if zone == "bottom_ticker" or (w_p >= 45.0 and y_p >= 78.0):
        bh = max(72, min(136, int(round((h_p + 2.5) * 10.8 / 8.0) * 8)))
        by = max(920, min(1080 - bh, int(round((y_p - 1.0) * 10.8 / 8.0) * 8)))
        # Ensure strip reaches cleanly down to bottom border if very close to bottom
        if 1080 - (by + bh) <= 36:
            bh = 1080 - by
        return (16, by, 1888, bh, "ticker")

    # Add generous +1.8% margin around corner/watermark logos so zero pixels ever leak
    x0 = max(16, int((x_p - 1.6) * 19.2))
    y0 = max(14, int((y_p - 1.6) * 10.8))
    x1 = min(1904, int((x_p + w_p + 1.8) * 19.2))
    y1 = min(1066, int((y_p + h_p + 1.8) * 10.8))

    bw = max(180, x1 - x0)
    bh = max(68, y1 - y0)

    # Quantize onto a clean 40px grid so identical-corner detections share ONE reusable shield PNG
    qx = max(16, min(1904 - bw, int(round(x0 / 40.0) * 40)))
    qy = max(14, min(1066 - bh, int(round(y0 / 40.0) * 40)))
    qw = min(1904 - qx, int(round(bw / 40.0) * 40))
    qh = min(1066 - qy, int(round(bh / 32.0) * 32))
    qw = max(180, qw)
    qh = max(68, qh)
    return (qx, qy, qw, qh, "badge")


def _merge_intervals(intervals: List[Tuple[float, float]], total_dur: float, gap_tol: float = 1.35) -> List[Tuple[float, float]]:
    if not intervals:
        return []
    padded = sorted((max(0.0, round(s - 0.30, 2)), min(total_dur, round(e + 0.35, 2))) for s, e in intervals)
    merged: List[Tuple[float, float]] = [padded[0]]
    for st, en in padded[1:]:
        p_st, p_en = merged[-1]
        if st <= p_en + gap_tol:
            merged[-1] = (p_st, max(p_en, en))
        else:
            merged.append((st, en))
    return merged


# ---------------------------------------------------------------------------
# 3) SLEEK PITCH-GREEN BROADCAST SHIELD PNG RENDERER
# ---------------------------------------------------------------------------
def _render_green_shield_png(out_png: Path, w: int, h: int, kind: str = "badge") -> Path:
    """Renders an opaque Pitch-Green glass shield matching AgentCast Newsroom's visual identity."""
    if kind == "ticker":
        html = f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8" />
        <link href="https://fonts.googleapis.com/css2?family=Cairo:wght@800;900&display=swap" rel="stylesheet">
        <style>
          * {{ box-sizing: border-box; margin: 0; padding: 0; }}
          html, body {{ width: {w}px; height: {h}px; background: transparent; font-family: 'Cairo', sans-serif; overflow: hidden; }}
          .bar {{
            width: 100%; height: 100%;
            background: linear-gradient(90deg, #041A12 0%, #073324 50%, #041A12 100%);
            border-top: 4px solid #10B981;
            border-bottom: 3px solid #064E3B;
            border-radius: 12px;
            display: flex; align-items: center; justify-content: space-between;
            padding: 0 36px;
            box-shadow: 0 -8px 24px rgba(0,0,0,0.65);
          }}
          .left-tag {{ display: flex; align-items: center; gap: 14px; color: #FFFFFF; font-size: {max(22, min(32, int(h*0.36)))}px; font-weight: 900; }}
          .stripes {{ display: flex; flex-direction: column; gap: 3px; width: 24px; padding: 4px 3px; border-radius: 4px; background: #FFF; }}
          .stripe {{ height: 3.5px; background: #D90429; border-radius: 2px; }}
          .right-tag {{ color: #6EE7B7; font-size: {max(18, min(26, int(h*0.30)))}px; font-weight: 800; }}
        </style></head><body>
          <div class="bar">
            <div class="left-tag"><div class="stripes"><div class="stripe"></div><div class="stripe"></div></div><span>استوديو الأخبار • أرشيف التوثيق التاريخي</span></div>
            <div class="right-tag">سلسلة أسماء أثرت في تاريخ غرفة الأخبار</div>
          </div>
        </body></html>"""
    else:
        font_sz = max(16, min(26, int(min(w * 0.10, h * 0.30))))
        lbl = "استوديو الأخبار" if w >= 220 else "أرشيف"
        html = f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8" />
        <link href="https://fonts.googleapis.com/css2?family=Cairo:wght@800;900&display=swap" rel="stylesheet">
        <style>
          * {{ box-sizing: border-box; margin: 0; padding: 0; }}
          html, body {{ width: {w}px; height: {h}px; background: transparent; font-family: 'Cairo', sans-serif; overflow: hidden; }}
          .shield {{
            width: 100%; height: 100%; border-radius: 16px;
            background: linear-gradient(135deg, #062E21 0%, #041A12 100%);
            border: 3px solid #10B981;
            box-shadow: inset 0 1px 0 rgba(167,243,208,0.45), 0 8px 20px rgba(0,0,0,0.65);
            display: flex; align-items: center; justify-content: center; gap: 10px;
            padding: 6px 14px;
          }}
          .stripes {{ display: flex; flex-direction: column; gap: 3px; width: 20px; padding: 3px 3px; border-radius: 4px; background: #FFF; flex-shrink: 0; }}
          .stripe {{ height: 3px; background: #D90429; border-radius: 1px; }}
          .txt {{ color: #ECFDF5; font-size: {font_sz}px; font-weight: 900; white-space: nowrap; }}
        </style></head><body>
          <div class="shield">
            <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
            <div class="txt">{lbl}</div>
          </div>
        </body></html>"""
    return render_html_overlay(html, out_png, width=w, height=h, transparent=True)


# ---------------------------------------------------------------------------
# 4) AUDIT HTML REPORT (Before vs After per Detected Interval)
# ---------------------------------------------------------------------------
def _write_shield_audit_html(
    report_path: Path,
    video_name: str,
    meta_in: Dict[str, Any],
    meta_out: Dict[str, Any],
    shield_events: List[Dict[str, Any]],
) -> Path:
    rows = []
    for ev in shield_events:
        rows.append(f"""
        <tr>
          <td><strong>{ev['start']:.1f}s ← {ev['end']:.1f}s</strong> ({ev['end']-ev['start']:.1f}s)</td>
          <td>{_html.escape(ev['kind'])} ({ev['w']}×{ev['h']} عند {ev['x']},{ev['y']})</td>
          <td>{_html.escape(ev['labels'])}</td>
        </tr>""")

    html_doc = f"""<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8" />
    <title>تقرير الدرع الأخضر وجودة 1080p — {_html.escape(video_name)}</title>
    <link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;800;900&display=swap" rel="stylesheet">
    <style>
      body {{ margin: 0; padding: 28px 36px; font-family: 'Cairo', sans-serif; background: #041610; color: #ECFDF5; }}
      .hdr {{ padding: 20px 26px; border-radius: 18px; background: linear-gradient(135deg, #064E3B, #06281E); border: 2px solid #10B981; margin-bottom: 24px; }}
      .stats {{ display: flex; flex-wrap: wrap; gap: 14px; margin-top: 12px; }}
      .pill {{ padding: 8px 16px; border-radius: 12px; background: rgba(4,20,15,0.75); border: 1.5px solid #34D399; font-weight: 800; }}
      table {{ width: 100%; border-collapse: collapse; background: #07261C; border-radius: 14px; overflow: hidden; }}
      th, td {{ padding: 14px 16px; border-bottom: 1px solid rgba(52,211,153,0.22); text-align: right; }}
      th {{ background: #064E3B; color: #A7F3D0; }}
    </style></head><body>
      <div class="hdr">
        <h1>🛡️ تقرير فحص الحقوق والدرع الأخضر الديناميكي + ماستر 1080p</h1>
        <div class="stats">
          <div class="pill">🎬 الملف: {_html.escape(video_name)}</div>
          <div class="pill">📐 قبل: {meta_in['width']}×{meta_in['height']} ({meta_in['bitrate_kbps']} kbps)</div>
          <div class="pill">✨ بعد الماسترينج: {meta_out['width']}×{meta_out['height']} ({meta_out['bitrate_kbps']} kbps • CRF 16 + CAS)</div>
          <div class="pill">🛡️ فترات الدرع الأخضر المطبّقة: {len(shield_events)} فترة زمنية</div>
        </div>
      </div>
      <table>
        <thead><tr><th>التوقيت الدقيق لظهور الشريط الأخضر</th><th>موقع ومقاس الشريط</th><th>العنصر الخارجي المرصود</th></tr></thead>
        <tbody>{''.join(rows) or '<tr><td colspan="3">لم يتم رصد أي لوجوهات خارجية — تم تطبيق ترميم الجودة 1080p فقط.</td></tr>'}</tbody>
      </table>
    </body></html>"""
    report_path.write_text(html_doc, encoding="utf-8")
    return report_path


# ---------------------------------------------------------------------------
# 5) MAIN ENTRYPOINT: SCAN + DYNAMIC SHIELD + 1080P ARCHIVAL RESTORATION
# ---------------------------------------------------------------------------
def apply_dynamic_copyright_shield_and_master(
    video_path: Path,
    output_path: Optional[Path] = None,
    replace_in_place: bool = True,
) -> Tuple[Path, Path]:
    video_path = Path(video_path).resolve()
    if not video_path.exists():
        raise FileNotFoundError(f"الفيديو غير موجود: {video_path}")

    meta_in = _probe_video_meta(video_path)
    total_dur = meta_in["duration"]
    work_dir = video_path.parent / "_work_copyright_shield"
    frames_dir = work_dir / "frames_1fps"
    shields_dir = work_dir / "shields"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    shields_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 72)
    print(f"🛡️ [الدرع الأخضر الذكي + ترميم 1080p] فحص: {video_path.name}")
    print(f"   📐 الدقة الحالية: {meta_in['width']}×{meta_in['height']} | المدة: {total_dur/60:.2f} دقيقة | البت ريت: {meta_in['bitrate_kbps']} kbps")
    print("=" * 72)

    # 1) 1-FPS Visual & Corner Segmentation
    print("🔍 1/4 مسح الفيديو ثانية بثانية (1 FPS) ورصد تغيّر المشاهد والزوايا...")
    segments, _ = segment_video_at_1fps(video_path, frames_dir, total_dur)
    print(f"   ✅ تم تقسيم الفيديو إلى {len(segments)} فترة زمنية متجانسة بدون ترك أي ثانية.")

    # 2) Batched Gemini Vision Logo Inspection
    gem_key = os.getenv("GEMINI_API_KEY", "").strip()
    vision_models = _discover_vision_models(gem_key)
    print(f"👁️ 2/4 فحص اللوجوهات والشرائط الخارجية عبر Gemini Vision ({vision_models[:2]})...")

    box_buckets: Dict[Tuple[int, int, int, int, str], Dict[str, Any]] = {}
    batch_size = 4
    total_batches = (len(segments) + batch_size - 1) // batch_size

    for b_idx in range(0, len(segments), batch_size):
        batch = segments[b_idx : b_idx + batch_size]
        sheet_p = work_dir / f"sheet_{b_idx // batch_size + 1:03d}.jpg"
        sheet_b64 = _make_2x2_sheet(batch, sheet_p)
        res_map = _audit_batch_with_gemini(gem_key, vision_models, sheet_b64, batch)

        hits_in_batch = 0
        for seg in batch:
            dets = res_map.get(seg["seg_id"]) or []
            for d in dets:
                if _is_own_channel_hud(d):
                    continue
                key = _normalize_box_to_1080p(d)
                lbl = str(d.get("label") or "لوجو قناة خارجية").strip()
                if key not in box_buckets:
                    box_buckets[key] = {"intervals": [], "labels": set()}
                box_buckets[key]["intervals"].append((seg["start"], seg["end"]))
                box_buckets[key]["labels"].add(lbl)
                hits_in_batch += 1

        print(f"   🔎 دفعة {b_idx // batch_size + 1}/{total_batches} ({batch[0]['start']:.0f}s–{batch[-1]['end']:.0f}s): رصد {hits_in_batch} ظهور للوجو/شريط خارجي")
        time.sleep(1.5)

    # 3) Coalesce Intervals & Render Reusable Pitch-Green Broadcast Shields
    shield_specs: List[Dict[str, Any]] = []
    audit_events: List[Dict[str, Any]] = []

    for idx, (box_key, info) in enumerate(box_buckets.items(), 1):
        qx, qy, qw, qh, kind = box_key
        merged = _merge_intervals(info["intervals"], total_dur)
        if not merged:
            continue
        sh_png = _render_green_shield_png(shields_dir / f"shield_{idx:02d}_{kind}.png", qw, qh, kind=kind)
        lbl_str = " / ".join(sorted(info["labels"]))[:80]
        shield_specs.append({"x": qx, "y": qy, "w": qw, "h": qh, "kind": kind, "png": sh_png, "intervals": merged})
        for st, en in merged:
            audit_events.append({"start": st, "end": en, "x": qx, "y": qy, "w": qw, "h": qh, "kind": kind, "labels": lbl_str})

    audit_events.sort(key=lambda e: e["start"])
    print(f"🎨 3/4 تم تصميم {len(shield_specs)} قالب درع أخضر يغطي {len(audit_events)} فترة زمنية بدقة الثانية.")

    # 4) Single-Pass 1080p Archival Restoration (hqdn3d + CAS + unsharp + BT.709 CRF 16) + Dynamic Green Shields
    tmp_out = video_path.parent / f"{video_path.stem}_SHIELDED_1080P_TMP.mp4"
    inputs = ["-i", str(video_path)]
    for sp in shield_specs:
        inputs += ["-loop", "1", "-i", str(sp["png"])]

    # Archival Restoration & Crisp 1080p Upscaling Chain (eliminates 540p softness!)
    fc_lines = [
        "[0:v]scale=1920:1080:flags=lanczos+accurate_rnd,"
        "hqdn3d=1.1:1.1:3.0:3.0,"
        "cas=0.52,"
        "unsharp=5:5:0.55:3:3:0.20,"
        "noise=alls=3:allf=t+u,"
        "setsar=1[v0]"
    ]
    prev_v = "v0"
    for i, sp in enumerate(shield_specs, 1):
        en_expr = "+".join(f"between(t,{st:.2f},{en:.2f})" for st, en in sp["intervals"])
        nxt_v = f"v{i}"
        fc_lines.append(
            f"[{i}:v]format=rgba[sh{i}];"
            f"[{prev_v}][sh{i}]overlay=x={sp['x']}:y={sp['y']}:enable='{en_expr}':shortest=1:format=auto[{nxt_v}]"
        )
        prev_v = nxt_v

    fc_lines.append(f"[{prev_v}]format=yuv420p[vfinal]")
    fc_script = work_dir / "shield_filtergraph.txt"
    fc_script.write_text(";\n".join(fc_lines) + "\n", encoding="utf-8")

    print("🎬 4/4 جاري التصدير النهائي (الدرع الأخضر الديناميكي + ماستر 1920×1080 حاد CRF 16 + BT.709)...")
    subprocess.run(
        [
            _bin("ffmpeg"), "-y",
            *inputs,
            "-filter_complex_script", str(fc_script),
            "-map", "[vfinal]", "-map", "0:a?",
            "-t", f"{total_dur:.2f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "16",
            "-profile:v", "high", "-level", "4.2",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-c:a", "copy",
            "-movflags", "+faststart",
            str(tmp_out),
        ],
        check=True,
    )

    meta_out = _probe_video_meta(tmp_out)
    final_path = output_path or video_path

    if replace_in_place and final_path.resolve() == video_path.resolve():
        backup_orig = video_path.parent / f"{video_path.stem}_PRE_SHIELD_BACKUP.mp4"
        if not backup_orig.exists():
            shutil.copy2(video_path, backup_orig)
        shutil.move(str(tmp_out), str(video_path))
        final_path = video_path
    else:
        shutil.move(str(tmp_out), str(final_path))

    report_p = final_path.parent / "shield_audit_report.html"
    _write_shield_audit_html(report_p, final_path.name, meta_in, meta_out, audit_events)
    shutil.rmtree(work_dir, ignore_errors=True)

    print("\n" + "=" * 72)
    print(f"✅ اكتمل الدرع الأخضر وترميم 1080p بنجاح: {final_path}")
    print(f"   📐 الماستر النهائي: {meta_out['width']}×{meta_out['height']} | البت ريت: {meta_out['bitrate_kbps']} kbps | الفترات المحمية: {len(audit_events)}")
    print(f"   📋 تقرير الفحص التفصيلي: {report_p}")
    print("=" * 72)
    return final_path, report_p


def run_for_episode(episode_num: int = 1) -> Tuple[Path, Path]:
    roster = json.loads(ROSTER_PATH.read_text(encoding="utf-8"))
    legend = next((x for x in roster["legends"] if int(x["ep"]) == episode_num), None)
    if not legend:
        raise ValueError(f"لا توجد حلقة برقم {episode_num}.")

    ep_num = int(legend["ep"])
    ep_dir = LONGFORM_ROOT / legend["slug"]
    master_mp4 = ep_dir / f"EP{ep_num:02d}_{legend['slug']}_PRODUCTION_FINAL.mp4"
    if not master_mp4.exists():
        raise FileNotFoundError(f"الحلقة الكاملة غير موجودة: {master_mp4}")

    # If a pre-shield backup already exists (re-running shield), start clean from the unshielded original
    backup_orig = ep_dir / f"EP{ep_num:02d}_{legend['slug']}_PRODUCTION_FINAL_PRE_SHIELD_BACKUP.mp4"
    if backup_orig.exists():
        shutil.copy2(backup_orig, master_mp4)

    out_mp4, report_p = apply_dynamic_copyright_shield_and_master(master_mp4, replace_in_place=True)

    # Sync updated shielded 1080p master into today's release package if it exists
    if RELEASES_ROOT.exists():
        for rel_d in sorted(RELEASES_ROOT.glob(f"day_{ep_num:02d}_*")):
            dst = rel_d / out_mp4.name
            shutil.copy2(out_mp4, dst)
            shutil.copy2(report_p, rel_d / report_p.name)
            print(f"   📦 تم تحديث نسخة الماستر المحمي داخل مجلد النشر: {dst}")

    return out_mp4, report_p


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", type=int, default=1, help="رقم الحلقة المراد فحصها وحمايتها")
    parser.add_argument("--video", type=str, default=None, help="مسار فيديو مخصص (اختياري)")
    args = parser.parse_args()

    if args.video:
        out_v, rep = apply_dynamic_copyright_shield_and_master(Path(args.video), replace_in_place=True)
    else:
        out_v, rep = run_for_episode(args.episode)
    subprocess.run(["open", str(rep)])
    subprocess.run(["open", str(out_v)])
