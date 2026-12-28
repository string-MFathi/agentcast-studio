"""Modern HTML/CSS Reels Graphics Engine (1080x1920 transparent PNG overlays).

Drives local Google Chrome directly via Chrome DevTools Protocol (CDP) — zero Node.js / Playwright dependency.
Reused across all 5 Short formats (Community Pulse, Silhouette Quiz, Split-Screen VS, News, Comedy).
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
import websocket

BROWSER_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
]


def _find_chrome() -> str:
    for p in BROWSER_CANDIDATES:
        if os.path.exists(p):
            return p
    for name in ("google-chrome", "chromium", "chromium-browser"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("لم يتم العثور على Google Chrome على الجهاز.")


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def render_html_overlay(
    html: str,
    out_png: Path,
    width: int = 1080,
    height: int = 1920,
    transparent: bool = True,
) -> Path:
    """Renders an HTML/CSS string to a crisp (optionally transparent) PNG using local Chrome CDP."""
    out_png = Path(out_png)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    chrome_bin = _find_chrome()

    tmp_dir = Path(tempfile.mkdtemp(prefix="reels_cdp_"))
    profile_dir = tmp_dir / "profile"
    html_file = tmp_dir / "overlay.html"
    html_file.write_text(html, encoding="utf-8")

    port = _free_port()
    cmd = [
        chrome_bin,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--no-default-browser-check",
        "--hide-scrollbars",
        "--mute-audio",
        "--force-device-scale-factor=1",
        f"--window-size={width},{height}",
        f"--remote-debugging-port={port}",
        "--remote-allow-origins=*",
        f"--user-data-dir={profile_dir}",
        "about:blank",
    ]

    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ws: Optional[websocket.WebSocket] = None
    try:
        ws_url = None
        deadline = time.time() + 12.0
        while time.time() < deadline:
            if proc.poll() is not None:
                raise RuntimeError("أغلق Chrome بشكل غير متوقع قبل فتح منفذ CDP.")
            try:
                r = httpx.get(f"http://127.0.0.1:{port}/json/list", timeout=1.5)
                if r.status_code == 200:
                    for item in r.json():
                        if item.get("type") == "page" and item.get("webSocketDebuggerUrl"):
                            ws_url = item["webSocketDebuggerUrl"]
                            break
                    if ws_url:
                        break
            except Exception:
                pass
            time.sleep(0.2)

        if not ws_url:
            raise RuntimeError("تعذر الاتصال بـ Chrome DevTools Protocol محلياً.")

        ws = websocket.create_connection(ws_url, timeout=25)
        cid = 0

        def cdp(method: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
            nonlocal cid
            cid += 1
            my_id = cid
            ws.send(json.dumps({"id": my_id, "method": method, "params": params or {}}))
            while True:
                msg = json.loads(ws.recv())
                if msg.get("id") == my_id:
                    if "error" in msg:
                        raise RuntimeError(f"CDP {method} error: {msg['error']}")
                    return msg.get("result") or {}

        cdp("Page.enable")
        cdp("Emulation.setDeviceMetricsOverride", {
            "width": width,
            "height": height,
            "deviceScaleFactor": 1,
            "mobile": False,
        })
        if transparent:
            cdp("Emulation.setDefaultBackgroundColorOverride", {
                "color": {"r": 0, "g": 0, "b": 0, "a": 0}
            })

        cdp("Page.navigate", {"url": html_file.resolve().as_uri()})
        cdp("Runtime.evaluate", {
            "expression": (
                "new Promise(resolve => {"
                "  const finish = () => Promise.race(["
                "    (document.fonts ? document.fonts.ready : Promise.resolve()),"
                "    new Promise(r => setTimeout(r, 2200))"
                "  ]).then(() => setTimeout(resolve, 250));"
                "  if (document.readyState === 'complete') finish();"
                "  else window.addEventListener('load', finish, { once: true });"
                "  setTimeout(resolve, 3500);"
                "})"
            ),
            "awaitPromise": True,
        })

        shot = cdp("Page.captureScreenshot", {"format": "png", "fromSurface": True})
        out_png.write_bytes(base64.b64decode(shot["data"]))
        return out_png
    finally:
        if ws is not None:
            try:
                ws.close()
            except Exception:
                pass
        try:
            proc.terminate()
            proc.wait(timeout=3)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        shutil.rmtree(tmp_dir, ignore_errors=True)


def render_community_pulse_overlay(
    out_png: Path,
    badge_title: str = "صوت المدرج",
    badge_sub: str = "الوايت نايتس • غرفة الأخبار",
    channel_name: str = "استوديو الأخبار",
) -> Path:
    """Minimal, cinema-grade transparent overlay that keeps 95% of the screen pure fan footage."""
    html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;900&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px;
    height: 1920px;
    background: transparent;
    font-family: 'Cairo', 'Geeza Pro', 'Arial', sans-serif;
    overflow: hidden;
    position: relative;
  }}
  .top-scrim {{
    position: absolute; top: 0; left: 0; right: 0; height: 280px;
    background: linear-gradient(180deg, rgba(0,0,0,0.62) 0%, rgba(0,0,0,0.0) 100%);
  }}
  .bottom-scrim {{
    position: absolute; bottom: 0; left: 0; right: 0; height: 420px;
    background: linear-gradient(0deg, rgba(0,0,0,0.72) 0%, rgba(0,0,0,0.0) 100%);
  }}
  .brand-pill {{
    position: absolute;
    top: 78px;
    right: 48px;
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 14px 26px;
    border-radius: 999px;
    background: rgba(12, 12, 16, 0.62);
    border: 1.5px solid rgba(255, 255, 255, 0.24);
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.48);
  }}
  .stripes {{
    display: flex;
    flex-direction: column;
    gap: 5px;
    width: 34px;
    padding: 6px 5px;
    border-radius: 8px;
    background: #FFFFFF;
  }}
  .stripe {{
    height: 5px;
    width: 100%;
    border-radius: 3px;
    background: #10B981;
  }}
  .brand-text {{
    color: #FFFFFF;
    font-size: 28px;
    font-weight: 900;
    letter-spacing: 0.3px;
    text-shadow: 0 2px 10px rgba(0,0,0,0.6);
  }}
  .live-tag {{
    position: absolute;
    top: 86px;
    left: 48px;
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 20px;
    border-radius: 999px;
    background: rgba(16, 185, 129, 0.88);
    border: 1px solid rgba(255,255,255,0.28);
    box-shadow: 0 8px 24px rgba(16, 185, 129, 0.45);
  }}
  .dot {{
    width: 12px; height: 12px; border-radius: 50%;
    background: #FFFFFF;
    box-shadow: 0 0 10px #FFFFFF;
  }}
  .live-text {{
    color: #FFFFFF;
    font-size: 22px;
    font-weight: 900;
  }}
  .lower-badge {{
    position: absolute;
    bottom: 245px;
    right: 48px;
    max-width: 780px;
    padding: 20px 30px;
    border-radius: 22px;
    background: rgba(10, 10, 14, 0.64);
    border-right: 6px solid #10B981;
    border-top: 1px solid rgba(255,255,255,0.16);
    border-bottom: 1px solid rgba(255,255,255,0.12);
    border-left: 1px solid rgba(255,255,255,0.12);
    box-shadow: 0 16px 40px rgba(0,0,0,0.52);
  }}
  .badge-title {{
    color: #FFFFFF;
    font-size: 40px;
    font-weight: 900;
    line-height: 1.2;
    margin-bottom: 4px;
  }}
  .badge-sub {{
    color: rgba(255,255,255,0.84);
    font-size: 24px;
    font-weight: 700;
  }}
</style>
</head>
<body>
  <div class="top-scrim"></div>
  <div class="bottom-scrim"></div>

  <div class="brand-pill">
    <div class="stripes">
      <div class="stripe"></div>
      <div class="stripe"></div>
    </div>
    <div class="brand-text">{channel_name}</div>
  </div>

  <div class="live-tag">
    <div class="dot"></div>
    <div class="live-text">1911 • UWK</div>
  </div>

  <div class="lower-badge">
    <div class="badge-title">{badge_title}</div>
    <div class="badge-sub">{badge_sub}</div>
  </div>
</body>
</html>"""
    return render_html_overlay(html, out_png, width=1080, height=1920, transparent=True)



def render_anchor_circle_pip(
    anchor_img_path: Path,
    out_png: Path,
    size: int = 230,
    circle_px: int = 178,
) -> Path:
    """Half-size sleek circular anchor PiP (~178px) with ~80% subtle veiled clarity."""
    img_uri = Path(anchor_img_path).resolve().as_uri()
    html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@800;900&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {size}px;
    height: {size}px;
    background: transparent;
    display: flex;
    align-items: center;
    justify-content: center;
    font-family: 'Cairo', 'Geeza Pro', sans-serif;
    position: relative;
    overflow: hidden;
  }}
  .ring-outer {{
    width: {circle_px + 12}px;
    height: {circle_px + 12}px;
    border-radius: 50%;
    padding: 5px;
    background: linear-gradient(135deg, #10B981 0%, #FFFFFF 52%, #10B981 100%);
    box-shadow: 0 10px 26px rgba(0, 0, 0, 0.65), 0 0 18px rgba(16, 185, 129, 0.50);
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .ring-inner {{
    width: {circle_px}px;
    height: {circle_px}px;
    border-radius: 50%;
    overflow: hidden;
    border: 3px solid #0B0B0F;
    background: #141418;
    position: relative;
  }}
  /* ~80% clarity: soft artistic broadcast veil so identity is stylishly softened */
  .ring-inner img {{
    width: 100%;
    height: 100%;
    object-fit: cover;
    object-position: 50% 24%;
    transform: scale(1.16);
    filter: blur(1.7px) contrast(1.06) brightness(0.90) saturate(0.86);
  }}
  .veil {{
    position: absolute;
    inset: 0;
    border-radius: 50%;
    background: radial-gradient(circle at 50% 42%, rgba(10,12,18,0.08) 25%, rgba(8,10,16,0.34) 100%);
    pointer-events: none;
  }}
  .on-air-pill {{
    position: absolute;
    bottom: 10px;
    left: 50%;
    transform: translateX(-50%);
    display: flex;
    align-items: center;
    gap: 5px;
    padding: 2px 11px;
    border-radius: 999px;
    background: #10B981;
    border: 1.5px solid #FFFFFF;
    color: #FFFFFF;
    font-size: 12px;
    font-weight: 900;
    letter-spacing: 0.6px;
    box-shadow: 0 4px 12px rgba(0,0,0,0.55);
    white-space: nowrap;
  }}
  .dot {{
    width: 6px; height: 6px; border-radius: 50%; background: #FFFFFF;
  }}
</style>
</head>
<body>
  <div class="ring-outer">
    <div class="ring-inner">
      <img src="{img_uri}" alt="Anchor" />
      <div class="veil"></div>
    </div>
  </div>
  <div class="on-air-pill"><span class="dot"></span>ON AIR</div>
</body>
</html>"""
    return render_html_overlay(html, out_png, width=size, height=size, transparent=True)


def render_news_card_overlay(
    out_png: Path,
    headline: str,
    subtitle_text: str,
    story_index: int = 0,
    total_stories: int = 4,
    story_badge: str = "تفصيلة 1 من 4",
    channel_name: str = "استوديو الأخبار",
    bulletin_tag: str = "نشرة الـ 11 مساءً",
) -> Path:
    """Broadcast-grade 1080x1920 transparent HTML/CSS overlay:
    - ZERO source labels; replaced with sleek 4-point progress counter.
    - Enlarged bottom news box (720px wide) showing full spoken news text clearly.
    - Clean bottom-right space reserved for half-size circular anchor PiP (x=790..1020, y=1480..1710).
    """
    import html as _html
    h_esc = _html.escape(headline)
    sub_esc = _html.escape(subtitle_text)
    sb_esc = _html.escape(story_badge)

    # Build 4-point visual tracker (active/done/upcoming)
    dots_html = []
    for n in range(1, total_stories + 1):
        if story_index == 0:
            cls = "pt-idle"
        elif story_index > total_stories or n < story_index:
            cls = "pt-done"
        elif n == story_index:
            cls = "pt-active"
        else:
            cls = "pt-idle"
        dots_html.append(f'<div class="pt {cls}">{n}</div>')
    tracker_markup = "".join(dots_html)

    # Auto-fit subtitle font size so full news detail fits comfortably inside the enlarged box
    sub_len = len(subtitle_text)
    sub_font = 33 if sub_len <= 115 else (29 if sub_len <= 155 else 26)

    html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;800;900&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px;
    height: 1920px;
    background: transparent;
    font-family: 'Cairo', 'Geeza Pro', 'Arial', sans-serif;
    overflow: hidden;
    position: relative;
  }}
  .top-scrim {{
    position: absolute; top: 0; left: 0; right: 0; height: 460px;
    background: linear-gradient(180deg, rgba(6,6,10,0.88) 0%, rgba(6,6,10,0.40) 62%, rgba(6,6,10,0.0) 100%);
  }}
  .bottom-scrim {{
    position: absolute; bottom: 0; left: 0; right: 0; height: 740px;
    background: linear-gradient(0deg, rgba(6,6,10,0.94) 0%, rgba(6,6,10,0.62) 55%, rgba(6,6,10,0.0) 100%);
  }}
  .top-bar {{
    position: absolute;
    top: 70px;
    left: 44px;
    right: 44px;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .brand-pill {{
    display: flex; align-items: center; gap: 14px;
    padding: 12px 24px; border-radius: 999px;
    background: rgba(12, 12, 18, 0.80);
    border: 1.5px solid rgba(255,255,255,0.25);
    box-shadow: 0 10px 28px rgba(0,0,0,0.45);
  }}
  .stripes {{
    display: flex; flex-direction: column; gap: 5px;
    width: 32px; padding: 5px 4px; border-radius: 7px; background: #FFFFFF;
  }}
  .stripe {{ height: 5px; width: 100%; border-radius: 3px; background: #D90429; }}
  .brand-text {{ color: #FFFFFF; font-size: 27px; font-weight: 900; }}
  .bulletin-pill {{
    display: flex; align-items: center; gap: 10px;
    padding: 12px 24px; border-radius: 999px;
    background: linear-gradient(90deg, #10B981, #B00220);
    border: 1.5px solid rgba(255,255,255,0.32);
    color: #FFFFFF; font-size: 24px; font-weight: 900;
    box-shadow: 0 10px 26px rgba(16, 185, 129, 0.45);
  }}
  /* Headline card with 4-point visual tracker (NO source label) */
  .headline-card {{
    position: absolute;
    top: 175px;
    left: 44px;
    right: 44px;
    padding: 20px 26px;
    border-radius: 24px;
    background: rgba(10, 10, 16, 0.80);
    border-right: 7px solid #10B981;
    border-top: 1px solid rgba(255,255,255,0.18);
    border-bottom: 1px solid rgba(255,255,255,0.12);
    border-left: 1px solid rgba(255,255,255,0.12);
    box-shadow: 0 18px 42px rgba(0,0,0,0.55);
  }}
  .meta-row {{
    display: flex; align-items: center; justify-content: space-between;
    gap: 14px; margin-bottom: 12px;
  }}
  .story-num {{
    padding: 5px 18px; border-radius: 12px;
    background: #10B981; color: #FFFFFF; font-size: 22px; font-weight: 900;
  }}
  .points-tracker {{
    display: flex; align-items: center; gap: 10px; direction: rtl;
  }}
  .tracker-label {{
    color: rgba(255,255,255,0.78); font-size: 19px; font-weight: 800; margin-left: 4px;
  }}
  .pt {{
    width: 34px; height: 34px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 19px; font-weight: 900;
  }}
  .pt-active {{
    background: #10B981; color: #FFFFFF;
    border: 2px solid #FFFFFF;
    box-shadow: 0 0 14px rgba(16, 185, 129, 0.85);
    transform: scale(1.12);
  }}
  .pt-done {{
    background: #FFD166; color: #111116;
    border: 1.5px solid #FFFFFF;
  }}
  .pt-idle {{
    background: rgba(255,255,255,0.12); color: rgba(255,255,255,0.65);
    border: 1px solid rgba(255,255,255,0.22);
  }}
  .headline-text {{
    color: #FFFFFF; font-size: 40px; font-weight: 900; line-height: 1.26;
    text-shadow: 0 3px 14px rgba(0,0,0,0.65);
  }}
  /* Enlarged Bottom News Ticker Box (720px wide, clean space on right for 178px circle PiP) */
  .subtitle-box {{
    position: absolute;
    left: 44px;
    bottom: 205px;
    width: 724px;
    min-height: 235px;
    padding: 24px 28px;
    border-radius: 26px;
    background: rgba(8, 8, 14, 0.86);
    border: 1.5px solid rgba(255,255,255,0.22);
    border-right: 7px solid #10B981;
    border-bottom: 4px solid rgba(16, 185, 129, 0.75);
    box-shadow: 0 18px 42px rgba(0,0,0,0.60);
    display: flex;
    flex-direction: column;
    justify-content: center;
    text-align: right;
  }}
  .subtitle-text {{
    color: #FFFFFF;
    font-size: {sub_font}px;
    font-weight: 900;
    line-height: 1.46;
    text-shadow: 0 2px 10px rgba(0,0,0,0.72);
  }}
</style>
</head>
<body>
  <div class="top-scrim"></div>
  <div class="bottom-scrim"></div>

  <div class="top-bar">
    <div class="brand-pill">
      <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
      <div class="brand-text">{channel_name}</div>
    </div>
    <div class="bulletin-pill">🔴 {bulletin_tag}</div>
  </div>

  <div class="headline-card">
    <div class="meta-row">
      <span class="story-num">{sb_esc}</span>
      <div class="points-tracker">
        <span class="tracker-label">أهم {total_stories} تفاصيل</span>
        {tracker_markup}
      </div>
    </div>
    <div class="headline-text">{h_esc}</div>
  </div>

  <div class="subtitle-box">
    <div class="subtitle-text">{sub_esc}</div>
  </div>
</body>
</html>"""
    return render_html_overlay(html, out_png, width=1080, height=1920, transparent=True)



def render_top5_moment_overlay(
    out_png: Path,
    rank: int,
    moment_title: str,
    theme_title: str = "أهم 5 لحظات تاريخية للزمالك",
    channel_name: str = "استوديو الأخبار",
    is_widescreen: bool = True,
) -> Path:
    """Broadcast-grade 1080x1920 transparent HTML/CSS overlay for Short #2.
    Leaves the central 70% (1080x1344, y=246..1590) 100% open & bright for cropped football action.
    """
    import html as _html
    m_esc = _html.escape(moment_title)
    t_esc = _html.escape(theme_title)
    is_num1 = (rank == 1)

    dots = []
    for n in (5, 4, 3, 2, 1):
        if n == rank:
            cls = "dot-num1" if n == 1 else "dot-active"
        elif n > rank:
            cls = "dot-done"
        else:
            cls = "dot-idle"
        dots.append(f'<div class="rk-dot {cls}">{n}</div>')
    dots_html = "".join(dots)

    accent = "#FFD166" if is_num1 else "#10B981"
    rank_bg = (
        "linear-gradient(135deg, #FFD166 0%, #F4A261 52%, #10B981 100%)"
        if is_num1
        else "linear-gradient(135deg, #10B981 0%, #9B031E 100%)"
    )
    rank_color = "#111116" if is_num1 else "#FFFFFF"
    rank_label = "👑 اللحظة رقم 1" if is_num1 else f"المركز رقم {rank}"
    title_font = 36 if len(moment_title) <= 44 else (31 if len(moment_title) <= 68 else 27)

    html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;800;900&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px;
    height: 1920px;
    background: transparent;
    font-family: 'Cairo', 'Geeza Pro', 'Arial', sans-serif;
    overflow: hidden;
    position: relative;
  }}
  /* Dark frames strictly OUTSIDE the 70% video viewport (y=246..1590 stays 100% untouched) */
  .top-band {{
    position: absolute; top: 0; left: 0; right: 0; height: 246px;
    background: linear-gradient(180deg, rgba(6,6,12,0.92) 0%, rgba(6,6,12,0.78) 100%);
  }}
  .bottom-band {{
    position: absolute; top: 1590px; left: 0; right: 0; bottom: 0;
    background: linear-gradient(0deg, rgba(6,6,12,0.95) 0%, rgba(6,6,12,0.82) 100%);
  }}
  .frame-line-top {{
    position: absolute; top: 242px; left: 0; right: 0; height: 4px;
    background: linear-gradient(90deg, transparent 0%, {accent} 18%, #FFFFFF 50%, {accent} 82%, transparent 100%);
    box-shadow: 0 0 14px rgba(16, 185, 129, 0.7);
  }}
  .frame-line-bot {{
    position: absolute; top: 1590px; left: 0; right: 0; height: 4px;
    background: linear-gradient(90deg, transparent 0%, {accent} 18%, #FFFFFF 50%, {accent} 82%, transparent 100%);
    box-shadow: 0 0 14px rgba(16, 185, 129, 0.7);
  }}
  .top-bar {{
    position: absolute;
    top: 42px;
    left: 36px;
    right: 36px;
    display: flex;
    align-items: center;
    justify-content: space-between;
  }}
  .brand-pill {{
    display: flex; align-items: center; gap: 12px;
    padding: 8px 20px; border-radius: 999px;
    background: rgba(14, 14, 22, 0.88);
    border: 1.5px solid rgba(255,255,255,0.26);
  }}
  .stripes {{
    display: flex; flex-direction: column; gap: 4px;
    width: 28px; padding: 4px 4px; border-radius: 6px; background: #FFFFFF;
  }}
  .stripe {{ height: 4px; width: 100%; border-radius: 2px; background: #D90429; }}
  .brand-text {{ color: #FFFFFF; font-size: 24px; font-weight: 900; }}
  .theme-pill {{
    padding: 8px 20px; border-radius: 999px;
    background: rgba(16, 185, 129, 0.92);
    border: 1.5px solid rgba(255,255,255,0.32);
    color: #FFFFFF; font-size: 21px; font-weight: 900;
    max-width: 640px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  /* Compact Countdown Banner snugly above y=242 */
  .rank-banner {{
    position: absolute;
    top: 112px;
    left: 36px;
    right: 36px;
    height: 114px;
    padding: 12px 22px;
    border-radius: 20px;
    background: rgba(12, 12, 20, 0.86);
    border: 1.5px solid rgba(255,255,255,0.18);
    border-right: 6px solid {accent};
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
  }}
  .rank-left {{
    display: flex; align-items: center; gap: 16px;
  }}
  .rank-circle {{
    width: 72px; height: 72px; border-radius: 18px;
    background: {rank_bg}; color: {rank_color};
    font-size: 40px; font-weight: 900;
    display: flex; align-items: center; justify-content: center;
    border: 2px solid #FFFFFF;
    box-shadow: 0 8px 20px rgba(16, 185, 129, 0.50);
  }}
  .rank-label {{
    color: {"#FFD166" if is_num1 else "#FFFFFF"};
    font-size: 28px; font-weight: 900; line-height: 1.15;
  }}
  .rank-sub {{
    color: rgba(255,255,255,0.74); font-size: 18px; font-weight: 700;
  }}
  .rk-track {{
    display: flex; align-items: center; gap: 8px; direction: ltr;
  }}
  .rk-dot {{
    width: 36px; height: 36px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 19px; font-weight: 900;
  }}
  .dot-active {{
    background: #10B981; color: #FFFFFF; border: 2px solid #FFFFFF;
    box-shadow: 0 0 12px rgba(16,185,129,0.85); transform: scale(1.12);
  }}
  .dot-num1 {{
    background: #FFD166; color: #111116; border: 2px solid #FFFFFF;
    box-shadow: 0 0 16px rgba(255,209,102,0.95); transform: scale(1.16);
  }}
  .dot-done {{
    background: rgba(255,255,255,0.28); color: #FFFFFF; border: 1px solid rgba(255,255,255,0.4);
  }}
  .dot-idle {{
    background: rgba(255,255,255,0.09); color: rgba(255,255,255,0.5); border: 1px solid rgba(255,255,255,0.18);
  }}
  /* Compact Moment Card right below the 70% video (y=1608..1744, safe above Shorts UI) */
  .moment-card {{
    position: absolute;
    top: 1608px;
    left: 36px;
    right: 120px;
    padding: 14px 22px;
    border-radius: 20px;
    background: rgba(12, 12, 20, 0.88);
    border: 1.5px solid rgba(255,255,255,0.18);
    border-right: 6px solid {accent};
  }}
  .crowd-chip {{
    display: inline-flex; align-items: center; gap: 6px;
    padding: 3px 14px; border-radius: 999px;
    background: rgba(16, 185, 129, 0.24);
    border: 1px solid rgba(16, 185, 129, 0.72);
    color: #FFD166; font-size: 17px; font-weight: 800;
    margin-bottom: 6px;
  }}
  .moment-title {{
    color: #FFFFFF;
    font-size: {title_font}px;
    font-weight: 900;
    line-height: 1.28;
    text-shadow: 0 2px 10px rgba(0,0,0,0.7);
  }}
</style>
</head>
<body>
  <div class="top-band"></div>
  <div class="bottom-band"></div>
  <div class="frame-line-top"></div>
  <div class="frame-line-bot"></div>

  <div class="top-bar">
    <div class="brand-pill">
      <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
      <div class="brand-text">{channel_name}</div>
    </div>
    <div class="theme-pill">🏆 {t_esc}</div>
  </div>

  <div class="rank-banner">
    <div class="rank-left">
      <div class="rank-circle">#{rank}</div>
      <div>
        <div class="rank-label">{rank_label}</div>
        <div class="rank-sub">أرشيف غرفة الأخبار • 1911</div>
      </div>
    </div>
    <div class="rk-track">
      {dots_html}
    </div>
  </div>

  <div class="moment-card">
    <div class="crowd-chip">🔊 بصوت وهتاف جمهور غرفة الأخبار لحظة الهدف</div>
    <div class="moment-title">{m_esc}</div>
  </div>
</body>
</html>"""
    return render_html_overlay(html, out_png, width=1080, height=1920, transparent=True)


def render_quiz_frame_overlay(
    out_png: Path,
    question: str,
    choices: list,
    correct_index: int,
    fact_text: str,
    category: str = "اختبر معلوماتك",
    phase: str = "question",
    countdown_num: int = 5,
    channel_name: str = "استوديو الأخبار",
) -> Path:
    """Renders crisp 1080x1920 transparent HTML/CSS broadcast quiz cards for Short #4."""
    import html as _html
    q_esc = _html.escape(question)
    cat_esc = _html.escape(category)
    fact_esc = _html.escape(fact_text)
    letters = ["أ", "ب", "ج"]

    choice_rows = []
    for i, ch in enumerate(choices[:3]):
        ch_esc = _html.escape(str(ch))
        if phase in ("reveal", "cta"):
            if i == correct_index:
                cls = "opt opt-correct"
                badge = "✓"
            else:
                cls = "opt opt-dim"
                badge = letters[i]
        else:
            cls = "opt opt-normal"
            badge = letters[i]
        choice_rows.append(
            f'<div class="{cls}">'
            f'  <div class="opt-letter">{badge}</div>'
            f'  <div class="opt-text">{ch_esc}</div>'
            f'</div>'
        )
    choices_html = "".join(choice_rows)

    if phase == "question":
        mid_html = (
            '<div class="timer-pill">'
            '<span class="pulse-dot"></span>'
            '<span>اقرأ السؤال.. العدّ التنازلي يبدأ الآن!</span>'
            '</div>'
        )
    elif phase == "countdown":
        pct = int(round((countdown_num / 5.0) * 100))
        urgent_cls = "urgent" if countdown_num <= 2 else ""
        mid_html = (
            f'<div class="cd-wrap {urgent_cls}">'
            f'  <div class="cd-circle">{countdown_num}</div>'
            f'  <div class="cd-bar-outer"><div class="cd-bar-fill" style="width: {pct}%;"></div></div>'
            f'  <div class="cd-hint">اختر إجابتك قبل انتهاء الوقت!</div>'
            f'</div>'
        )
    else:
        mid_html = (
            '<div class="reveal-pill">'
            '<span>🏆 الإجابة الصحيحة • بصوت مدرجات غرفة الأخبار</span>'
            '</div>'
        )

    bottom_html = ""
    if phase == "reveal":
        bottom_html = (
            '<div class="fact-card">'
            '  <div class="fact-tag">✨ المعلومة الذهبية</div>'
            f'  <div class="fact-text">{fact_esc}</div>'
            '</div>'
        )
    elif phase == "cta":
        bottom_html = (
            '<div class="fact-card fact-compact">'
            '  <div class="fact-tag">✨ المعلومة الذهبية</div>'
            f'  <div class="fact-text">{fact_esc}</div>'
            '</div>'
            '<div class="cta-banner">'
            '👇 هل عرفت الإجابة قبل انتهاء العدّ؟ اكتب «نعم» أو «لا» في التعليقات!'
            '</div>'
        )

    q_font = 44 if len(question) <= 58 else 38

    html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;800;900&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px;
    height: 1920px;
    background: transparent;
    font-family: 'Cairo', 'Geeza Pro', 'Arial', sans-serif;
    overflow: hidden;
    position: relative;
  }}
  .full-vignette {{
    position: absolute; inset: 0;
    background: linear-gradient(180deg, rgba(4,22,16,0.86) 0%, rgba(4,22,16,0.52) 45%, rgba(4,22,16,0.92) 100%);
  }}
  .top-bar {{
    position: absolute; top: 72px; left: 44px; right: 44px;
    display: flex; align-items: center; justify-content: space-between;
  }}
  .brand-pill {{
    display: flex; align-items: center; gap: 14px;
    padding: 11px 24px; border-radius: 999px;
    background: rgba(12, 12, 20, 0.84);
    border: 1.5px solid rgba(255,255,255,0.28);
    box-shadow: 0 10px 26px rgba(0,0,0,0.48);
  }}
  .stripes {{
    display: flex; flex-direction: column; gap: 5px;
    width: 32px; padding: 5px 4px; border-radius: 7px; background: #FFFFFF;
  }}
  .stripe {{ height: 5px; width: 100%; border-radius: 3px; background: #D90429; }}
  .brand-text {{ color: #FFFFFF; font-size: 27px; font-weight: 900; }}
  .cat-pill {{
    padding: 11px 24px; border-radius: 999px;
    background: linear-gradient(90deg, #10B981, #A3031F);
    border: 1.5px solid rgba(255,255,255,0.34);
    color: #FFFFFF; font-size: 24px; font-weight: 900;
    box-shadow: 0 10px 26px rgba(16, 185, 129, 0.45);
  }}
  .quiz-stage {{
    position: absolute;
    top: 205px;
    left: 48px;
    right: 48px;
    display: flex;
    flex-direction: column;
    gap: 28px;
  }}
  .question-card {{
    padding: 32px 34px;
    border-radius: 30px;
    background: rgba(12, 13, 22, 0.86);
    border: 2px solid rgba(255,255,255,0.22);
    border-right: 9px solid #10B981;
    box-shadow: 0 22px 52px rgba(0,0,0,0.62);
    text-align: center;
  }}
  .q-kicker {{
    display: inline-block;
    padding: 4px 20px; border-radius: 999px;
    background: rgba(255, 209, 102, 0.16);
    border: 1px solid rgba(255, 209, 102, 0.65);
    color: #FFD166; font-size: 22px; font-weight: 900;
    margin-bottom: 14px;
  }}
  .q-text {{
    color: #FFFFFF;
    font-size: {q_font}px;
    font-weight: 900;
    line-height: 1.38;
    text-shadow: 0 4px 14px rgba(0,0,0,0.65);
  }}
  .timer-pill {{
    align-self: center;
    display: inline-flex; align-items: center; gap: 12px;
    padding: 12px 30px; border-radius: 999px;
    background: rgba(16, 18, 30, 0.88);
    border: 1.5px solid rgba(255, 209, 102, 0.6);
    color: #FFD166; font-size: 25px; font-weight: 900;
  }}
  .pulse-dot {{
    width: 14px; height: 14px; border-radius: 50%; background: #10B981;
    box-shadow: 0 0 12px #10B981;
  }}
  .cd-wrap {{
    display: flex; flex-direction: column; align-items: center; gap: 14px;
  }}
  .cd-circle {{
    width: 124px; height: 124px; border-radius: 50%;
    background: linear-gradient(135deg, #10B981 0%, #8C021A 100%);
    border: 5px solid #FFFFFF;
    color: #FFFFFF; font-size: 66px; font-weight: 900;
    display: flex; align-items: center; justify-content: center;
    box-shadow: 0 0 36px rgba(16, 185, 129, 0.85), 0 14px 30px rgba(0,0,0,0.6);
  }}
  .cd-wrap.urgent .cd-circle {{
    background: linear-gradient(135deg, #FFD166 0%, #10B981 100%);
    color: #111116;
    box-shadow: 0 0 44px rgba(255, 209, 102, 0.95);
    transform: scale(1.08);
  }}
  .cd-bar-outer {{
    width: 72%; height: 16px; border-radius: 999px;
    background: rgba(255,255,255,0.16); overflow: hidden;
    border: 1px solid rgba(255,255,255,0.22);
  }}
  .cd-bar-fill {{
    height: 100%; border-radius: 999px;
    background: linear-gradient(90deg, #FFD166, #10B981);
  }}
  .cd-hint {{
    color: rgba(255,255,255,0.88); font-size: 22px; font-weight: 800;
  }}
  .reveal-pill {{
    align-self: center;
    padding: 12px 34px; border-radius: 999px;
    background: linear-gradient(90deg, #06D6A0, #049E76);
    border: 2px solid #FFFFFF;
    color: #071A14; font-size: 26px; font-weight: 900;
    box-shadow: 0 0 28px rgba(6, 214, 160, 0.65);
  }}
  .options-stack {{
    display: flex; flex-direction: column; gap: 20px;
  }}
  .opt {{
    display: flex; align-items: center; gap: 22px;
    padding: 22px 28px;
    border-radius: 24px;
    box-shadow: 0 14px 32px rgba(0,0,0,0.52);
  }}
  .opt-normal {{
    background: rgba(14, 16, 26, 0.88);
    border: 2px solid rgba(255,255,255,0.24);
  }}
  .opt-correct {{
    background: linear-gradient(90deg, rgba(6, 214, 160, 0.96), rgba(4, 158, 118, 0.96));
    border: 3px solid #FFFFFF;
    box-shadow: 0 0 36px rgba(6, 214, 160, 0.78), 0 16px 36px rgba(0,0,0,0.58);
    transform: scale(1.03);
  }}
  .opt-dim {{
    background: rgba(6, 36, 26, 0.56);
    border: 1.5px solid rgba(255,255,255,0.10);
    opacity: 0.45;
  }}
  .opt-letter {{
    width: 64px; height: 64px; border-radius: 18px; flex-shrink: 0;
    display: flex; align-items: center; justify-content: center;
    font-size: 32px; font-weight: 900;
    background: #10B981; color: #FFFFFF;
    border: 2px solid rgba(255,255,255,0.45);
  }}
  .opt-correct .opt-letter {{
    background: #FFFFFF; color: #048A67; border-color: #FFFFFF; font-size: 38px;
  }}
  .opt-text {{
    color: #FFFFFF; font-size: 37px; font-weight: 900; line-height: 1.2;
  }}
  .opt-correct .opt-text {{
    color: #061D17;
  }}
  .bottom-zone {{
    position: absolute;
    left: 48px;
    right: 48px;
    bottom: 205px;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }}
  .fact-card {{
    padding: 24px 28px;
    border-radius: 26px;
    background: rgba(5, 29, 21, 0.90);
    border: 2px solid rgba(255, 209, 102, 0.65);
    border-right: 8px solid #FFD166;
    box-shadow: 0 18px 44px rgba(0,0,0,0.65);
  }}
  .fact-compact {{
    padding: 18px 24px;
  }}
  .fact-tag {{
    color: #FFD166; font-size: 22px; font-weight: 900; margin-bottom: 8px;
  }}
  .fact-text {{
    color: #FFFFFF; font-size: 30px; font-weight: 800; line-height: 1.44;
  }}
  .cta-banner {{
    padding: 18px 26px;
    border-radius: 22px;
    background: linear-gradient(90deg, #10B981, #B00220);
    border: 2px solid #FFFFFF;
    color: #FFFFFF;
    font-size: 27px;
    font-weight: 900;
    text-align: center;
    box-shadow: 0 14px 34px rgba(16, 185, 129, 0.55);
  }}
</style>
</head>
<body>
  <div class="full-vignette"></div>

  <div class="top-bar">
    <div class="brand-pill">
      <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
      <div class="brand-text">{channel_name}</div>
    </div>
    <div class="cat-pill">🧠 {cat_esc}</div>
  </div>

  <div class="quiz-stage">
    <div class="question-card">
      <div class="q-kicker">اختبر معلوماتك • 3 اختيارات</div>
      <div class="q-text">{q_esc}</div>
    </div>

    {mid_html}

    <div class="options-stack">
      {choices_html}
    </div>
  </div>

  <div class="bottom-zone">
    {bottom_html}
  </div>
</body>
</html>"""
    return render_html_overlay(html, out_png, width=1080, height=1920, transparent=True)
