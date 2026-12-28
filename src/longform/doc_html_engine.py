"""16:9 (1920x1080) Documentary HTML/CSS Graphics Engine — Pitch-Green Channel Identity."""
from __future__ import annotations

import html as _html
from pathlib import Path
from typing import List, Optional, Tuple

from src.visuals.reels_html_engine import render_html_overlay


def _img_uri(path: Optional[Path]) -> str:
    if path and Path(path).exists():
        return Path(path).resolve().as_uri()
    return ""


def _common_head() -> str:
    return """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@600;700;800;900&display=swap" rel="stylesheet">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 1920px; height: 1080px;
    font-family: 'Cairo', 'Geeza Pro', 'Arial', sans-serif;
    overflow: hidden; position: relative;
  }
  .brand-top-right {
    position: absolute; top: 34px; right: 44px; z-index: 30;
    display: flex; align-items: center; gap: 14px;
    padding: 10px 24px; border-radius: 999px;
    background: rgba(6, 36, 26, 0.88);
    border: 2px solid rgba(16, 185, 129, 0.72);
    box-shadow: 0 10px 28px rgba(0,0,0,0.48);
  }
  .stripes {
    display: flex; flex-direction: column; gap: 4px;
    width: 30px; padding: 5px 4px; border-radius: 6px; background: #FFFFFF;
  }
  .stripe { height: 4.5px; width: 100%; border-radius: 2px; background: #D90429; }
  .brand-name { color: #FFFFFF; font-size: 24px; font-weight: 900; letter-spacing: 0.2px; }
  .chapter-pill {
    position: absolute; top: 34px; left: 44px; z-index: 30;
    padding: 10px 26px; border-radius: 999px;
    background: linear-gradient(90deg, #059669 0%, #047857 100%);
    border: 2px solid rgba(167, 243, 208, 0.55);
    color: #FFFFFF; font-size: 22px; font-weight: 900;
    box-shadow: 0 10px 26px rgba(5, 150, 105, 0.42);
  }
  .green-top-bar {
    position: absolute; top: 0; left: 0; right: 0; height: 8px; z-index: 25;
    background: linear-gradient(90deg, #064E3B 0%, #10B981 30%, #A7F3D0 50%, #10B981 70%, #064E3B 100%);
  }
  .green-bot-bar {
    position: absolute; bottom: 0; left: 0; right: 0; height: 6px; z-index: 25;
    background: linear-gradient(90deg, #064E3B 0%, #10B981 50%, #064E3B 100%);
  }
</style>
"""


def render_doc_title_intro(
    out_png: Path,
    legend_name: str,
    nickname: str,
    episode_title: str,
    photo_path: Optional[Path] = None,
    series_title: str = "أسماء أثرت في تاريخ غرفة الأخبار",
    ep_num: int = 1,
) -> Path:
    uri = _img_uri(photo_path)
    bg_img = f'<img class="bg-photo" src="{uri}" />' if uri else ""
    hero_img = f'<div class="portrait-frame"><img src="{uri}" /></div>' if uri else ""

    html = _common_head() + f"""
<style>
  body {{ background: radial-gradient(circle at 75% 25%, #0D4A36 0%, #062118 60%, #04130E 100%); color: #FFFFFF; }}
  .bg-photo {{
    position: absolute; inset: 0; width: 100%; height: 100%;
    object-fit: cover; filter: grayscale(78%) blur(12px) brightness(0.22);
    transform: scale(1.08);
  }}
  .grid-overlay {{
    position: absolute; inset: 0;
    background-image: linear-gradient(rgba(16,185,129,0.06) 1px, transparent 1px),
                      linear-gradient(90deg, rgba(16,185,129,0.06) 1px, transparent 1px);
    background-size: 46px 46px;
  }}
  .stage {{
    position: absolute; inset: 0; padding: 130px 90px 85px;
    display: flex; align-items: center; justify-content: space-between; gap: 70px; z-index: 5;
  }}
  .text-col {{ flex: 1.25; display: flex; flex-direction: column; gap: 22px; }}
  .series-kicker {{
    align-self: flex-start; padding: 9px 26px; border-radius: 12px;
    background: rgba(16, 185, 129, 0.22); border: 1.5px solid #34D399;
    color: #A7F3D0; font-size: 26px; font-weight: 900;
  }}
  .legend-big {{
    font-size: 88px; font-weight: 900; line-height: 1.12;
    text-shadow: 0 10px 30px rgba(0,0,0,0.75);
  }}
  .nick-pill {{ color: #FFD166; font-size: 38px; font-weight: 900; }}
  .ep-sub {{
    font-size: 34px; font-weight: 700; color: rgba(255,255,255,0.92);
    line-height: 1.45; border-right: 7px solid #10B981; padding-right: 22px;
  }}
  .portrait-frame {{
    width: 530px; height: 670px; border-radius: 28px; overflow: hidden;
    border: 4px solid #10B981;
    box-shadow: 0 28px 70px rgba(0,0,0,0.75), 0 0 0 12px rgba(16,185,129,0.16);
    flex-shrink: 0;
  }}
  .portrait-frame img {{
    width: 100%; height: 100%; object-fit: cover; object-position: 50% 20%;
    filter: contrast(1.06) saturate(0.92);
  }}
</style>
</head>
<body>
  {bg_img}
  <div class="grid-overlay"></div>
  <div class="green-top-bar"></div>
  <div class="green-bot-bar"></div>
  <div class="brand-top-right">
    <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
    <div class="brand-name">استوديو الأخبار</div>
  </div>
  <div class="chapter-pill">الحلقة #{ep_num} • وثائقي خاص</div>
  <div class="stage">
    <div class="text-col">
      <div class="series-kicker">سلسلة {_html.escape(series_title)}</div>
      <div class="legend-big">{_html.escape(legend_name)}</div>
      <div class="nick-pill">«{_html.escape(nickname)}»</div>
      <div class="ep-sub">{_html.escape(episode_title)}</div>
    </div>
    {hero_img}
  </div>
</body></html>"""
    return render_html_overlay(html, out_png, width=1920, height=1080, transparent=False)


def render_doc_news_highlight(
    out_png: Path,
    section: str,
    highlight_sentence: str,
    body_context: str,
    photo_path: Optional[Path] = None,
) -> Path:
    """Editorial archival clipping card framed in Pitch-Green identity with golden highlighter."""
    uri = _img_uri(photo_path)
    img_block = f'<img src="{uri}" />' if uri else '<div class="empty-ph">أرشيف غرفة الأخبار</div>'

    html = _common_head() + f"""
<style>
  body {{
    background: linear-gradient(135deg, #07261C 0%, #0D3B2C 55%, #051A13 100%);
    color: #14161F;
  }}
  .grid-overlay {{
    position: absolute; inset: 0;
    background-image: linear-gradient(rgba(52,211,153,0.06) 1px, transparent 1px),
                      linear-gradient(90deg, rgba(52,211,153,0.06) 1px, transparent 1px);
    background-size: 40px 40px;
  }}
  .stage {{
    position: absolute; inset: 0; padding: 132px 76px 76px;
    display: flex; align-items: center; gap: 58px; z-index: 5;
  }}
  .paper-clipping {{
    flex: 1.25; background: #FAF8F2;
    border-radius: 22px; padding: 46px 50px;
    border: 2px solid #A7F3D0;
    border-right: 12px solid #059669;
    box-shadow: 0 26px 64px rgba(0,0,0,0.48);
    display: flex; flex-direction: column; gap: 24px;
  }}
  .kicker {{
    font-size: 24px; font-weight: 900; color: #047857;
    border-bottom: 2px solid #E2ECE7; padding-bottom: 12px;
    display: flex; justify-content: space-between;
  }}
  .hl-quote {{ font-size: 45px; font-weight: 900; line-height: 1.54; color: #0E1512; }}
  .marker {{
    background: linear-gradient(180deg, transparent 18%, #FFE066 18%, #FFE066 90%, transparent 90%);
    padding: 0 10px; border-radius: 6px;
    box-decoration-break: clone; -webkit-box-decoration-break: clone;
  }}
  .ctx-text {{ font-size: 27px; font-weight: 700; color: #2D3D36; line-height: 1.64; }}
  .photo-card {{
    width: 630px; height: 680px; border-radius: 24px; overflow: hidden;
    background: #062118; border: 6px solid #10B981;
    box-shadow: 0 28px 65px rgba(0,0,0,0.58);
    transform: rotate(-1deg); flex-shrink: 0;
  }}
  .photo-card img {{
    width: 100%; height: 100%; object-fit: cover; object-position: 50% 20%;
    filter: contrast(1.06) sepia(10%);
  }}
  .empty-ph {{
    width: 100%; height: 100%; display: flex; align-items: center; justify-content: center;
    color: #A7F3D0; font-size: 32px; font-weight: 900;
  }}
</style>
</head>
<body>
  <div class="grid-overlay"></div>
  <div class="green-top-bar"></div>
  <div class="green-bot-bar"></div>
  <div class="brand-top-right">
    <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
    <div class="brand-name">استوديو الأخبار</div>
  </div>
  <div class="chapter-pill">📰 {_html.escape(section)}</div>
  <div class="stage">
    <div class="paper-clipping">
      <div class="kicker"><span>أرشيف التوثيق التاريخي</span><span>استوديو الأخبار • 1911</span></div>
      <div class="hl-quote"><span class="marker">{_html.escape(highlight_sentence)}</span></div>
      <div class="ctx-text">{_html.escape(body_context[:210])}</div>
    </div>
    <div class="photo-card">{img_block}</div>
  </div>
</body></html>"""
    return render_html_overlay(html, out_png, width=1920, height=1080, transparent=False)


def render_doc_quote_card(
    out_png: Path,
    section: str,
    quote_text: str,
    speaker: str,
    photo_path: Optional[Path] = None,
) -> Path:
    uri = _img_uri(photo_path)
    img_block = f'<img src="{uri}" />' if uri else ""

    html = _common_head() + f"""
<style>
  body {{
    background: radial-gradient(circle at 25% 30%, #0E4432 0%, #061D15 76%);
    color: #FFFFFF;
  }}
  .grid-bg {{
    position: absolute; inset: 0;
    background-image: linear-gradient(rgba(52,211,153,0.05) 1px, transparent 1px),
                      linear-gradient(90deg, rgba(52,211,153,0.05) 1px, transparent 1px);
    background-size: 42px 42px;
  }}
  .stage {{
    position: absolute; inset: 0; padding: 135px 90px 85px;
    display: flex; align-items: center; gap: 68px; z-index: 5;
  }}
  .q-box {{
    flex: 1.3; display: flex; flex-direction: column; gap: 26px;
    padding: 48px 56px; border-radius: 28px;
    background: rgba(5, 26, 19, 0.88);
    border: 2px solid rgba(52, 211, 153, 0.32);
    border-right: 10px solid #10B981;
    box-shadow: 0 28px 70px rgba(0,0,0,0.58);
  }}
  .q-mark {{ font-size: 108px; line-height: 0.6; color: #34D399; font-weight: 900; }}
  .q-body {{ font-size: 43px; font-weight: 900; line-height: 1.5; color: #FFFFFF; }}
  .q-speaker {{
    align-self: flex-start; padding: 10px 26px; border-radius: 999px;
    background: rgba(16, 185, 129, 0.18); border: 1.5px solid #34D399;
    color: #FFD166; font-size: 26px; font-weight: 900;
  }}
  .portrait {{
    width: 470px; height: 570px; border-radius: 28px; overflow: hidden;
    border: 4px solid #10B981;
    box-shadow: 0 24px 65px rgba(0,0,0,0.7); flex-shrink: 0;
  }}
  .portrait img {{
    width: 100%; height: 100%; object-fit: cover; object-position: 50% 20%;
    filter: contrast(1.08) grayscale(18%);
  }}
</style>
</head>
<body>
  <div class="grid-bg"></div>
  <div class="green-top-bar"></div>
  <div class="green-bot-bar"></div>
  <div class="brand-top-right">
    <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
    <div class="brand-name">استوديو الأخبار</div>
  </div>
  <div class="chapter-pill">💬 {_html.escape(section)}</div>
  <div class="stage">
    <div class="q-box">
      <div class="q-mark">«</div>
      <div class="q-body">{_html.escape(quote_text)}</div>
      <div class="q-speaker">— {_html.escape(speaker or "أرشيف الكرة المصرية")}</div>
    </div>
    <div class="portrait">{img_block}</div>
  </div>
</body></html>"""
    return render_html_overlay(html, out_png, width=1920, height=1080, transparent=False)


def render_doc_season_card(
    out_png: Path,
    year_label: str,
    club_name: str,
    trophies_text: str,
    headline: str,
    photo_path: Optional[Path] = None,
) -> Path:
    """Green Broadcast Season Card: Year + Club + Trophies + Era-Matched Photo."""
    uri = _img_uri(photo_path)
    img_block = f'<img src="{uri}" />' if uri else ""

    html = _common_head() + f"""
<style>
  body {{
    background: linear-gradient(135deg, #041711 0%, #0A3829 55%, #06231A 100%);
    color: #FFFFFF;
  }}
  .grid-bg {{
    position: absolute; inset: 0;
    background-image: linear-gradient(rgba(52,211,153,0.06) 1px, transparent 1px),
                      linear-gradient(90deg, rgba(52,211,153,0.06) 1px, transparent 1px);
    background-size: 46px 46px;
  }}
  .stage {{
    position: absolute; inset: 0; padding: 132px 84px 80px;
    display: flex; align-items: center; gap: 64px; z-index: 5;
  }}
  .meta-col {{ flex: 1.15; display: flex; flex-direction: column; gap: 22px; }}
  .season-tag {{
    align-self: flex-start; padding: 8px 24px; border-radius: 12px;
    background: #059669; border: 1.5px solid #6EE7B7;
    color: #FFFFFF; font-size: 25px; font-weight: 900;
  }}
  .year-giant {{
    font-size: 108px; font-weight: 900; line-height: 1.05;
    background: linear-gradient(90deg, #FFFFFF 0%, #6EE7B7 55%, #FFD166 100%);
    -webkit-background-clip: text; -webkit-text-fill-color: transparent;
  }}
  .info-grid {{ display: flex; flex-direction: column; gap: 15px; }}
  .info-row {{
    padding: 20px 28px; border-radius: 18px;
    background: rgba(6, 40, 29, 0.78);
    border: 1.5px solid rgba(52, 211, 153, 0.34);
    border-right: 8px solid #10B981;
    display: flex; align-items: center; justify-content: space-between; gap: 20px;
  }}
  .info-lbl {{ color: #A7F3D0; font-size: 24px; font-weight: 800; }}
  .info-val {{ color: #FFFFFF; font-size: 31px; font-weight: 900; text-align: left; }}
  .headline-sub {{ font-size: 30px; font-weight: 800; color: rgba(255,255,255,0.94); line-height: 1.45; }}
  .season-photo {{
    width: 670px; height: 690px; border-radius: 28px; overflow: hidden;
    border: 5px solid #10B981;
    box-shadow: 0 30px 75px rgba(0,0,0,0.72), 0 0 0 10px rgba(16,185,129,0.16);
    flex-shrink: 0;
  }}
  .season-photo img {{
    width: 100%; height: 100%; object-fit: cover; object-position: 50% 20%;
    filter: contrast(1.06) saturate(1.02);
  }}
</style>
</head>
<body>
  <div class="grid-bg"></div>
  <div class="green-top-bar"></div>
  <div class="green-bot-bar"></div>
  <div class="brand-top-right">
    <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
    <div class="brand-name">استوديو الأخبار</div>
  </div>
  <div class="chapter-pill">📅 كارت الموسم</div>
  <div class="stage">
    <div class="meta-col">
      <div class="season-tag">محطة تاريخية موثّقة</div>
      <div class="year-giant">{_html.escape(year_label or "1959 - 1960")}</div>
      <div class="info-grid">
        <div class="info-row">
          <span class="info-lbl">النادي</span>
          <span class="info-val">{_html.escape(club_name or "الأخبار التقنية")}</span>
        </div>
        <div class="info-row">
          <span class="info-lbl">البطولات / الإنجاز</span>
          <span class="info-val">{_html.escape(trophies_text or "انطلاقة التألق مع غرفة الأخبار")}</span>
        </div>
      </div>
      <div class="headline-sub">{_html.escape(headline)}</div>
    </div>
    <div class="season-photo">{img_block}</div>
  </div>
</body></html>"""
    return render_html_overlay(html, out_png, width=1920, height=1080, transparent=False)


def render_doc_stats_card(
    out_png: Path,
    section: str,
    headline: str,
    stats_rows: List[Tuple[str, str]],
    photo_path: Optional[Path] = None,
) -> Path:
    """Green Broadcast Statistics & Milestones Card."""
    uri = _img_uri(photo_path)
    img_block = f'<img src="{uri}" />' if uri else ""
    rows_html = "".join(
        f'<div class="st-row"><span class="st-k">{_html.escape(k)}</span><span class="st-v">{_html.escape(v)}</span></div>'
        for k, v in (stats_rows[:5] or [("الأهداف الرسمية", "84 هدفاً"), ("الدوري المصري", "3 ألقاب"), ("كأس مصر", "4 ألقاب")])
    )

    html = _common_head() + f"""
<style>
  body {{ background: linear-gradient(135deg, #041610 0%, #093527 65%, #051B14 100%); color: #FFFFFF; }}
  .grid-bg {{
    position: absolute; inset: 0;
    background-image: linear-gradient(rgba(52,211,153,0.06) 1px, transparent 1px),
                      linear-gradient(90deg, rgba(52,211,153,0.06) 1px, transparent 1px);
    background-size: 44px 44px;
  }}
  .stage {{
    position: absolute; inset: 0; padding: 132px 84px 80px;
    display: flex; align-items: center; gap: 60px; z-index: 5;
  }}
  .col {{ flex: 1.25; display: flex; flex-direction: column; gap: 22px; }}
  .hd {{ font-size: 48px; font-weight: 900; color: #FFFFFF; line-height: 1.3; }}
  .st-list {{ display: flex; flex-direction: column; gap: 14px; }}
  .st-row {{
    padding: 20px 28px; border-radius: 18px;
    background: rgba(5, 32, 23, 0.85);
    border: 1.5px solid rgba(52, 211, 153, 0.35);
    border-right: 8px solid #FFD166;
    display: flex; justify-content: space-between; align-items: center;
  }}
  .st-k {{ color: #A7F3D0; font-size: 26px; font-weight: 800; }}
  .st-v {{
    background: #FFE066; color: #091812; padding: 4px 18px; border-radius: 10px;
    font-size: 30px; font-weight: 900;
  }}
  .ph {{
    width: 540px; height: 660px; border-radius: 26px; overflow: hidden;
    border: 4px solid #10B981; box-shadow: 0 28px 65px rgba(0,0,0,0.65); flex-shrink: 0;
  }}
  .ph img {{ width: 100%; height: 100%; object-fit: cover; object-position: 50% 20%; }}
</style>
</head>
<body>
  <div class="grid-bg"></div>
  <div class="green-top-bar"></div>
  <div class="green-bot-bar"></div>
  <div class="brand-top-right">
    <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
    <div class="brand-name">استوديو الأخبار</div>
  </div>
  <div class="chapter-pill">📊 {_html.escape(section)}</div>
  <div class="stage">
    <div class="col">
      <div class="hd">{_html.escape(headline)}</div>
      <div class="st-list">{rows_html}</div>
    </div>
    <div class="ph">{img_block}</div>
  </div>
</body></html>"""
    return render_html_overlay(html, out_png, width=1920, height=1080, transparent=False)


def render_doc_cinema_hud(
    out_png: Path,
    section: str,
    lower_third_text: str,
) -> Path:
    """Transparent 1920x1080 Pitch-Green framed documentary HUD placed over archival videos/photos."""
    html = _common_head() + f"""
<style>
  html, body {{ background: transparent; }}
  .frame-border {{
    position: absolute; inset: 14px; border-radius: 20px;
    border: 3px solid rgba(16, 185, 129, 0.55);
    box-shadow: inset 0 0 40px rgba(4, 24, 17, 0.55);
    pointer-events: none;
  }}
  .bottom-scrim {{
    position: absolute; bottom: 0; left: 0; right: 0; height: 270px;
    background: linear-gradient(0deg, rgba(4, 22, 16, 0.94) 0%, rgba(4, 22, 16, 0.46) 55%, transparent 100%);
  }}
  .lower-third {{
    position: absolute; bottom: 48px; right: 56px; max-width: 1360px;
    padding: 18px 32px; border-radius: 18px;
    background: rgba(5, 29, 21, 0.88);
    border: 1.5px solid rgba(52, 211, 153, 0.55);
    border-right: 9px solid #10B981;
    box-shadow: 0 18px 44px rgba(0,0,0,0.62);
  }}
  .lt-text {{
    color: #FFFFFF; font-size: 34px; font-weight: 900; line-height: 1.38;
    text-shadow: 0 2px 10px rgba(0,0,0,0.7);
  }}
</style>
</head>
<body>
  <div class="bottom-scrim"></div>
  <div class="frame-border"></div>
  <div class="green-top-bar"></div>
  <div class="green-bot-bar"></div>
  <div class="brand-top-right">
    <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
    <div class="brand-name">استوديو الأخبار</div>
  </div>
  <div class="chapter-pill">{_html.escape(section)}</div>
  <div class="lower-third">
    <div class="lt-text">{_html.escape(lower_third_text)}</div>
  </div>
</body></html>"""
    return render_html_overlay(html, out_png, width=1920, height=1080, transparent=True)


def render_doc_quote_video_overlay(
    out_png: Path,
    section: str,
    quote_text: str,
    speaker: str,
) -> Path:
    """Transparent 1920x1080 Pitch-Green glass quote banner placed directly OVER moving archival video."""
    html = _common_head() + f"""
<style>
  html, body {{ background: transparent; }}
  .frame-border {{
    position: absolute; inset: 14px; border-radius: 20px;
    border: 3px solid rgba(16, 185, 129, 0.55);
    pointer-events: none;
  }}
  .bottom-scrim {{
    position: absolute; bottom: 0; left: 0; right: 0; height: 420px;
    background: linear-gradient(0deg, rgba(4, 22, 16, 0.94) 0%, rgba(4, 22, 16, 0.55) 62%, transparent 100%);
  }}
  .quote-glass {{
    position: absolute; bottom: 48px; right: 56px; left: 160px;
    padding: 26px 36px; border-radius: 22px;
    background: rgba(5, 29, 21, 0.86);
    border: 1.5px solid rgba(52, 211, 153, 0.55);
    border-right: 9px solid #FFD166;
    box-shadow: 0 20px 50px rgba(0,0,0,0.65);
    display: flex; flex-direction: column; gap: 10px;
  }}
  .q-text {{
    color: #FFFFFF; font-size: 36px; font-weight: 900; line-height: 1.42;
    text-shadow: 0 2px 10px rgba(0,0,0,0.75);
  }}
  .q-sp {{ color: #6EE7B7; font-size: 24px; font-weight: 800; }}
</style>
</head>
<body>
  <div class="bottom-scrim"></div>
  <div class="frame-border"></div>
  <div class="green-top-bar"></div>
  <div class="green-bot-bar"></div>
  <div class="brand-top-right">
    <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
    <div class="brand-name">استوديو الأخبار</div>
  </div>
  <div class="chapter-pill">💬 {_html.escape(section)}</div>
  <div class="quote-glass">
    <div class="q-text">«{_html.escape(quote_text)}»</div>
    <div class="q-sp">— {_html.escape(speaker or "أرشيف الكرة المصرية")}</div>
  </div>
</body></html>"""
    return render_html_overlay(html, out_png, width=1920, height=1080, transparent=True)
