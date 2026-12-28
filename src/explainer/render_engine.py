"""Explainer Phase 4 V2 Engine: Competitor-Grade Full-Bleed 1080p Animated Art + Locked Voice + Ambient BGM."""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from src.explainer.explainer_brain import (
    EPISODES_OUT_DIR,
    _read_vendor_skill_excerpt,
    _update_episode_db,
    call_explainer_llm,
)
from src.explainer.mascot_svg import render_explainer_mascot_svg
from src.explainer.voice_engine import (
    find_ffmpeg,
    generate_playlist_bgm,
    synthesize_english_scene_audio,
)
from src.db.postgres_store import init_schema

PLAYLIST_THEMES = {
    "what_if": {
        "bg": "#1E1442",
        "bg2": "#0F0826",
        "accent": "#FF7A3D",
        "secondary": "#38BDF8",
        "text": "#F8FAFC",
        "muted": "#C7D2FE",
        "caption_bg": "rgba(12, 7, 30, 0.78)",
        "light_paper": False,
        "badge": "WHAT IF...?",
    },
    "drawn_simply": {
        "bg": "#FFF6E5",
        "bg2": "#F4E4C4",
        "accent": "#FF7A3D",
        "secondary": "#1E1442",
        "text": "#1E1442",
        "muted": "#5B4B3A",
        "caption_bg": "rgba(30, 20, 66, 0.90)",
        "caption_fg": "#FFF6E5",
        "light_paper": True,
        "badge": "DRAWN SIMPLY",
    },
    "strange_but_true": {
        "bg": "#071B2C",
        "bg2": "#020A12",
        "accent": "#2EE6C5",
        "secondary": "#FF7A3D",
        "text": "#ECFDF5",
        "muted": "#94A3B8",
        "caption_bg": "rgba(2, 10, 18, 0.82)",
        "light_paper": False,
        "badge": "STRANGE BUT TRUE",
    },
}

SCENE_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8" />
<link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@600;700;800&family=Space+Grotesk:wght@700&display=swap" rel="stylesheet">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 1920px; height: 1080px; overflow: hidden;
    background: radial-gradient(ellipse at 50% 42%, __BG__ 0%, __BG2__ 100%);
    color: __TEXT__;
    font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, sans-serif;
    position: relative;
  }
  body.paused * { animation-play-state: paused !important; transition: none !important; }

  .bg-texture { position: absolute; inset: 0; __BG_TEX__ pointer-events: none; z-index: 1; }
  .vignette { position: absolute; inset: 0; __VIGNETTE__ pointer-events: none; z-index: 3; }
  #fxCanvas { position: absolute; inset: 0; pointer-events: none; z-index: 2; }

  /* Full-bleed living visual stage with gentle continuous camera motion */
  .camera-rig {
    position: absolute; inset: 0; z-index: 5;
    display: flex; align-items: center; justify-content: center;
    animation: camDrift __CAM_DUR__s ease-in-out forwards;
    transform-origin: center center;
  }
  .art-canvas {
    width: 1920px; height: 1080px;
    display: flex; align-items: center; justify-content: center;
    __ART_FILTER__
  }
  .art-canvas svg { width: 100%; height: 100%; overflow: visible; }

  /* Subtle non-intrusive brand mark (zero overlap with art) */
  .watermark {
    position: absolute; top: 34px; left: 42px; z-index: 14;
    display: flex; align-items: center; gap: 10px; opacity: 0.72;
  }
  .wm-dot {
    width: 26px; height: 26px; border-radius: 8px; background: __ACCENT__;
    color: __BG2__; font-family: 'Space Grotesk', sans-serif;
    font-weight: 800; font-size: 16px; display: flex; align-items: center; justify-content: center;
  }
  .wm-text { font-family: 'Space Grotesk', sans-serif; font-weight: 700; font-size: 17px; letter-spacing: 0.6px; color: __TEXT__; }

  /* Sleek kinetic stamp: enters cleanly once, fades softly so it never crowds the art */
  .kinetic-stamp {
    position: absolute; top: 38px; left: 50%; transform: translateX(-50%);
    background: __ACCENT__; color: __BADGE_FG__;
    font-family: 'Space Grotesk', sans-serif; font-weight: 700; font-size: 24px;
    letter-spacing: 2px; text-transform: uppercase;
    padding: 8px 26px; border-radius: 999px;
    box-shadow: 0 10px 30px rgba(0,0,0,0.28); z-index: 15;
    opacity: 0;
    animation: stampLife __STAMP_DUR__s cubic-bezier(0.22, 1, 0.36, 1) 0.25s forwards;
  }

  /* Compact, proportional Explainer mascot tucked cleanly in lower-right */
  .mascot-wrap {
    position: absolute; right: 34px; bottom: 34px; z-index: 16;
    transform: scale(0.72); transform-origin: bottom right;
    filter: drop-shadow(0 12px 24px rgba(0,0,0,0.32));
    animation: mascotIn 0.7s ease-out both;
  }

  /* Clean YouTube-grade centered subtitles */
  .caption-wrap {
    position: absolute; left: 190px; right: 210px; bottom: 44px; z-index: 17;
    display: flex; justify-content: center; pointer-events: none;
  }
  .caption-pill {
    background: __CAP_BG__; color: __CAP_FG__;
    padding: 15px 30px; border-radius: 16px;
    border-bottom: 3px solid __ACCENT__;
    font-size: 31px; font-weight: 700; line-height: 1.35; text-align: center;
    box-shadow: 0 14px 36px rgba(0,0,0,0.34);
    max-width: 1420px; min-height: 70px;
    display: flex; align-items: center; justify-content: center;
  }

  .progress-line { position: absolute; left: 0; right: 0; bottom: 0; height: 5px; background: rgba(255,255,255,0.12); z-index: 20; }
  .progress-fill { height: 100%; width: __PROGRESS__%; background: __ACCENT__; }

  @keyframes camDrift {
    0% { transform: scale(1.00) translate(0px, 0px); }
    100% { transform: scale(1.055) translate(__PAN_X__px, __PAN_Y__px); }
  }
  @keyframes stampLife {
    0% { opacity: 0; transform: translate(-50%, -14px) scale(0.90); }
    12% { opacity: 1; transform: translate(-50%, 0px) scale(1.00); }
    82% { opacity: 0.96; transform: translate(-50%, 0px) scale(1.00); }
    100% { opacity: 0; transform: translate(-50%, -8px) scale(0.96); }
  }
  @keyframes mascotIn { from { opacity: 0; transform: scale(0.65) translateY(20px); } to { opacity: 1; transform: scale(0.72) translateY(0); } }
  @keyframes revealUp { from { opacity: 0; transform: translateY(26px) scale(0.94); } to { opacity: 1; transform: translateY(0) scale(1); } }
  @keyframes floatSlow { 0%, 100% { transform: translateY(0px); } 50% { transform: translateY(-14px); } }
  @keyframes pulseGlow { 0%, 100% { opacity: 0.76; transform: scale(1); } 50% { opacity: 1; transform: scale(1.07); } }
  @keyframes spinSlow { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
  @keyframes popIn { from { opacity: 0; transform: scale(0.55); } to { opacity: 1; transform: scale(1); } }
  @keyframes mascotBob { 0%, 100% { transform: translateY(0px); } 50% { transform: translateY(-8px); } }
  @keyframes blink { 0%, 92%, 100% { transform: scaleY(1); } 96% { transform: scaleY(0.1); } }

  .reveal-1 { opacity: 0; animation: revealUp 0.85s cubic-bezier(0.22, 1, 0.36, 1) 0.10s forwards; transform-box: fill-box; transform-origin: center; }
  .reveal-2 { opacity: 0; animation: revealUp 0.85s cubic-bezier(0.22, 1, 0.36, 1) __REV2__s forwards; transform-box: fill-box; transform-origin: center; }
  .reveal-3 { opacity: 0; animation: revealUp 0.85s cubic-bezier(0.22, 1, 0.36, 1) __REV3__s forwards; transform-box: fill-box; transform-origin: center; }
  .reveal-4 { opacity: 0; animation: revealUp 0.85s cubic-bezier(0.22, 1, 0.36, 1) __REV4__s forwards; transform-box: fill-box; transform-origin: center; }
  .float-slow { animation: floatSlow 4.0s ease-in-out infinite; transform-box: fill-box; transform-origin: center; }
  .pulse-glow { animation: pulseGlow 2.6s ease-in-out infinite; transform-box: fill-box; transform-origin: center; }
  .spin-slow { animation: spinSlow 26s linear infinite; transform-box: fill-box; transform-origin: center; }
  .pop-in { animation: popIn 0.85s cubic-bezier(0.34, 1.56, 0.64, 1) both; transform-box: fill-box; transform-origin: center; }
  .mascot-bob { animation: mascotBob 3.1s ease-in-out infinite; }
  .mascot-eyes { animation: blink 4.6s infinite; transform-box: fill-box; transform-origin: center; }
</style>
</head>
<body class="paused">
  <!-- Shared SVG filters for competitor-grade hand-drawn ink & cinematic neon glow -->
  <svg width="0" height="0" style="position:absolute;">
    <defs>
      <filter id="hand-ink" x="-5%" y="-5%" width="110%" height="110%">
        <feTurbulence type="fractalNoise" baseFrequency="0.025" numOctaves="3" result="noise" />
        <feDisplacementMap in="SourceGraphic" in2="noise" scale="2.4" xChannelSelector="R" yChannelSelector="G" />
      </filter>
      <filter id="neon-glow" x="-15%" y="-15%" width="130%" height="130%">
        <feGaussianBlur stdDeviation="5" result="blur" />
        <feMerge>
          <feMergeNode in="blur" />
          <feMergeNode in="SourceGraphic" />
        </feMerge>
      </filter>
    </defs>
  </svg>

  <div class="bg-texture"></div>
  <canvas id="fxCanvas" width="1920" height="1080"></canvas>
  <div class="vignette"></div>

  <div class="camera-rig">
    <div class="art-canvas" id="artFrame">
      __BESPOKE_SVG__
    </div>
  </div>

  <div class="watermark">
    <div class="wm-dot">C</div>
    <div class="wm-text">Explainer</div>
  </div>

  __KINETIC_STAMP_HTML__

  <div class="mascot-wrap">__MASCOT_SVG__</div>
  <div class="caption-wrap"><div class="caption-pill" id="captionBar">__FIRST_CAPTION__</div></div>
  <div class="progress-line"><div class="progress-fill"></div></div>

<script>
const CAPTIONS = __CAPTIONS_JSON__;
const SCENE_DUR = __SCENE_DUR__;
const IS_SPACE = __IS_SPACE__;
const IS_DRAWN = __IS_DRAWN__;
const ACCENT = "__ACCENT__";
const SECONDARY = "__SECONDARY__";
let START_TS = null;

function prepareStrokeDraw() {
  const selector = IS_DRAWN
    ? "#artFrame path, #artFrame line, #artFrame polyline, #artFrame circle, #artFrame rect, #artFrame ellipse"
    : "#artFrame .draw-line";
  const els = Array.from(document.querySelectorAll(selector));
  const total = Math.max(1, els.length);
  const spread = Math.max(2.0, SCENE_DUR * (IS_DRAWN ? 0.72 : 0.45));
  els.forEach((el, idx) => {
    try {
      const len = el.getTotalLength ? el.getTotalLength() : 0;
      if (len > 14) {
        el.dataset.strokeLen = String(len);
        el.dataset.strokeDelay = ((idx / total) * spread).toFixed(2);
        el.dataset.strokeDur = Math.max(0.75, Math.min(2.1, len / 340)).toFixed(2);
        el.style.strokeDasharray = len;
        el.style.strokeDashoffset = len;
      }
    } catch (e) {}
  });
}
prepareStrokeDraw();

window.__START_SCENE__ = function() {
  document.body.classList.remove("paused");
  START_TS = performance.now();
  const els = document.querySelectorAll("#artFrame [data-stroke-len]");
  els.forEach(el => {
    el.style.transition = `stroke-dashoffset ${el.dataset.strokeDur}s ease-out ${el.dataset.strokeDelay}s`;
    requestAnimationFrame(() => { el.style.strokeDashoffset = "0"; });
  });
  updateCaption();
};

function updateCaption() {
  if (START_TS === null) return;
  const elapsed = (performance.now() - START_TS) / 1000.0;
  let active = (CAPTIONS.length && CAPTIONS[0].text) || "";
  for (const c of CAPTIONS) {
    if (elapsed >= c.start) { active = c.text; }
  }
  const bar = document.getElementById("captionBar");
  if (active) { bar.style.opacity = "1"; bar.textContent = active; }
  requestAnimationFrame(updateCaption);
}

(function initCanvas() {
  const cv = document.getElementById("fxCanvas");
  const ctx = cv.getContext("2d");
  if (IS_DRAWN) return;
  const count = IS_SPACE ? 95 : 34;
  const pts = Array.from({length: count}, (_, i) => ({
    x: Math.random() * 1920,
    y: Math.random() * 1080,
    r: IS_SPACE ? (1.0 + Math.random() * 2.8) : (6 + Math.random() * 34),
    vx: (Math.random() - 0.5) * (IS_SPACE ? 0.55 : 0.42),
    vy: (Math.random() - 0.5) * (IS_SPACE ? 0.40 : 0.30),
    c: i % 3 === 0 ? SECONDARY : ACCENT,
    a: IS_SPACE ? (0.20 + Math.random() * 0.65) : (0.04 + Math.random() * 0.08),
  }));
  function tick() {
    ctx.clearRect(0, 0, 1920, 1080);
    for (const p of pts) {
      p.x = (p.x + p.vx + 1920) % 1920;
      p.y = (p.y + p.vy + 1080) % 1080;
      ctx.beginPath();
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fillStyle = p.c;
      ctx.globalAlpha = p.a;
      ctx.fill();
    }
    requestAnimationFrame(tick);
  }
  tick();
})();
</script>
</body>
</html>"""


def _sanitize_and_validate_svg(raw_text: str, min_primitives: int = 10) -> Optional[str]:
    m = re.search(r"<svg\b[^>]*>[\s\S]*?</svg>", raw_text or "", flags=re.I)
    if not m:
        return None
    svg = m.group(0)
    svg = re.sub(r"<script[\s\S]*?</script>", "", svg, flags=re.I)
    svg = re.sub(r"\son\w+\s*=\s*['\"][^'\"]*['\"]", "", svg, flags=re.I)
    if "viewBox" not in svg:
        svg = re.sub(r"<svg\b", '<svg viewBox="0 0 1920 1080"', svg, count=1, flags=re.I)
    primitives = re.findall(r"<(?:path|circle|rect|ellipse|polygon|line|polyline)\b", svg, flags=re.I)
    if len(primitives) < min_primitives:
        return None
    return svg


def _fallback_scene_svg(scene: Dict[str, Any], theme: Dict[str, Any], pkey: str) -> str:
    label = html.escape(str(scene.get("chapter_label") or f"Scene {scene.get('scene_id', 1)}")[:34])
    acc = theme["accent"]
    sec = theme["secondary"]
    txt = theme["text"]
    cls = "draw-line" if pkey == "drawn_simply" else "float-slow"
    return (
        f'<svg viewBox="0 0 1920 1080" xmlns="http://www.w3.org/2000/svg">'
        f'<g class="reveal-1">'
        f'<circle cx="960" cy="480" r="290" fill="none" stroke="{acc}" stroke-width="5" stroke-dasharray="16 14" class="spin-slow" opacity="0.55"/>'
        f'<circle cx="960" cy="480" r="210" fill="{sec}" opacity="0.14" class="pulse-glow"/>'
        f'</g>'
        f'<g class="reveal-2 {cls}">'
        f'<rect x="610" y="365" width="700" height="230" rx="36" fill="none" stroke="{acc}" stroke-width="6"/>'
        f'<circle cx="670" cy="425" r="18" fill="{acc}"/>'
        f'<circle cx="1250" cy="535" r="20" fill="{sec}"/>'
        f'<text x="960" y="495" text-anchor="middle" fill="{txt}" font-size="48" font-weight="800" font-family="Space Grotesk, sans-serif">{label}</text>'
        f'</g></svg>'
    )


def _generate_bespoke_scene_svg(
    episode_code: str,
    scene: Dict[str, Any],
    pkey: str,
    theme: Dict[str, Any],
    art_cache_path: Path,
    diagram_rules: str,
) -> str:
    if art_cache_path.exists() and art_cache_path.stat().st_size > 800:
        cached = _sanitize_and_validate_svg(art_cache_path.read_text(encoding="utf-8", errors="ignore"), min_primitives=10)
        if cached:
            return cached

    style_brief = {
        "what_if": (
            "COMPETITOR STANDARD: Kurzgesagt — In a Nutshell (Premium Flat Vector Editorial Illustration).\n"
            "- Palette on deep indigo (#1E1442): vibrant coral orange (#FF7A3D), electric sky (#38BDF8), solar yellow (#FDE047), soft violet (#A78BFA), rose (#F43F5E), teal (#2DD4BF), warm cream (#FFF6E5).\n"
            "- TECHNIQUE: Rich layered flat geometric forms WITH crisp 2-tone cel-shading (lit half + darker shadow half), clean rounded silhouettes, subtle glowing halos/rings, and detailed storytelling props (globes, cables, satellites, cities, humans, icons).\n"
            "- CHOREOGRAPHY: Organize elements into 3-4 semantic <g> groups with classes 'reveal-1' (main world/setting), 'reveal-2' (primary action/subject), 'reveal-3' (cause/effect arrows, signals, or consequences), and 'reveal-4' (subtle floating accents). Put 'float-slow', 'pulse-glow', or 'spin-slow' on moving sub-elements."
        ),
        "drawn_simply": (
            "COMPETITOR STANDARD: 100SekundenPhysik / MinutePhysics (Hand-Drawn Whiteboard/Sketchbook Explainer).\n"
            "- Palette on warm cream paper (#FFF6E5): dark ink (#1E1442, stroke-width 4 to 6, stroke-linecap='round', stroke-linejoin='round', mostly fill='none'), orange ink highlights (#FF7A3D), soft translucent yellow/orange highlighter strokes (opacity='0.28'), and gentle slate shading (#64748B).\n"
            "- TECHNIQUE: Expressive minimalist stick figures, hand-drawn stars/planets/objects, curved directional arrows, dashed physics rays, and clean schematic sketches — drawn cleanly so every path animates live via stroke-dashoffset.\n"
            "- CHOREOGRAPHY: Place shapes in logical left-to-right storytelling order (Problem -> Mechanism -> Insight) so the automatic line-drawing animation unfolds the explanation step by step!"
        ),
        "strange_but_true": (
            "COMPETITOR STANDARD: Cinematic (Cinematic Sci-Fi & Dark Mystery Editorial Art).\n"
            "- Palette on deep cosmic navy (#071B2C): glowing electric teal (#2EE6C5), deep cyan (#0EA5E9), stark ice white (#E2E8F0), subtle danger orange (#FF7A3D), and dramatic dark silhouette layers (#0B2942, #103A5C).\n"
            "- TECHNIQUE: Cinematic composition with radial/linear SVG gradients, volumetric light beams (translucent cones), glowing neural/orbital paths (apply filter='url(#neon-glow)' on key accents), translucent glassmorphic spheres/organs/devices, and dramatic scale contrast.\n"
            "- CHOREOGRAPHY: Group into 'reveal-1' (atmospheric backdrop/silhouettes), 'reveal-2' (hero glowing 3D-style subject), 'reveal-3' (data waves, neural pulses with class='draw-line'), and 'pulse-glow'/'float-slow' on focal elements."
        ),
    }.get(pkey, "Clean high-craft editorial vector illustration.")

    prompt = (
        f"You are an Art Director creating ONE full-screen 16:9 animated SVG scene (viewBox=\"0 0 1920 1080\") for Explainer episode '{episode_code}', Scene {scene.get('scene_id')}.\n\n"
        f"{style_brief}\n\n"
        f"ANTI-SLOP & DIAGRAM DESIGN RULES:\n{diagram_rules[:600]}\n\n"
        f"SCENE CHAPTER: {scene.get('chapter_label')}\n"
        f"VISUAL STORY TO ILLUSTRATE: {scene.get('visual_direction')}\n"
        f"NARRATION BEING SPOKEN: {scene.get('narration_en')}\n\n"
        "STRICT COMPOSITION & QUALITY RULES (CRITICAL):\n"
        "1. Return ONLY raw <svg viewBox=\"0 0 1920 1080\" xmlns=\"http://www.w3.org/2000/svg\">...</svg>. No markdown fences, no commentary.\n"
        "2. TRANSPARENT BACKGROUND: Do NOT draw a full-bleed 1920x1080 opaque rectangle (the animated canvas gradient is behind the SVG).\n"
        "3. NO UI CHROME OR DUPLICATE BADGES: NEVER draw corner pills, title banners, video headers, subtitles, watermarks, or the Explainer mascot.\n"
        "4. SAFE VISUAL STAGE: Compose the main rich artwork centered across x=160..1760 and y=135..875 (leave bottom y>895 clear for subtitles and top-left x<260,y<100 clear for watermark).\n"
        "5. RICHNESS: Craft 22 to 55 clean, purposeful vector elements so it looks like a real illustrated YouTube video — NOT a minimalist icon or empty circle!\n"
        "6. MINIMAL TEXT: Use pure visuals first. Only include 0 to 3 ultra-short diagram labels (1-2 words like '200ms', 'ATM', 'DAY 3') in 'Space Grotesk, sans-serif' with high contrast — NEVER write full sentences."
    )

    for attempt in range(3):
        try:
            raw_svg, _ = call_explainer_llm(
                prompt,
                agent_name=f"ExplainerArtDirectorV2:{episode_code}:S{scene.get('scene_id')}",
                expect_json=False,
                temperature=0.40 if attempt == 0 else 0.52,
                max_tokens=4500,
            )
            cleaned = _sanitize_and_validate_svg(str(raw_svg), min_primitives=10)
            if cleaned:
                art_cache_path.write_text(cleaned, encoding="utf-8")
                return cleaned
        except Exception:
            pass
        time.sleep(4.0 * (attempt + 1))

    fb = _fallback_scene_svg(scene, theme, pkey)
    art_cache_path.write_text(fb, encoding="utf-8")
    return fb


def _split_caption_chunks(narration: str, total_dur: float) -> List[Dict[str, Any]]:
    words = (narration or "").replace("*", "").split()
    if not words:
        return [{"start": 0.0, "end": total_dur, "text": ""}]
    chunks: List[str] = []
    buf: List[str] = []
    for w in words:
        buf.append(w)
        if len(buf) >= 10 or (len(buf) >= 5 and w.endswith((".", "?", "!", "—", ":"))):
            chunks.append(" ".join(buf))
            buf = []
    if buf:
        chunks.append(" ".join(buf))

    total_chars = max(1, sum(len(c) for c in chunks))
    timeline: List[Dict[str, Any]] = []
    t = 0.0
    for idx, c in enumerate(chunks):
        seg = total_dur * (len(c) / total_chars)
        timeline.append({"start": 0.0 if idx == 0 else round(t, 2), "end": round(t + seg, 2), "text": c})
        t += seg
    return timeline


def _build_scene_html(
    episode_title: str,
    scene: Dict[str, Any],
    scene_idx: int,
    total_scenes: int,
    duration_sec: float,
    pkey: str,
    theme: Dict[str, Any],
    bespoke_svg: str,
) -> str:
    mascot_svg = render_explainer_mascot_svg(
        expression=str(scene.get("mascot_expression") or "curious_thinking"),
        accent=theme["accent"],
        light_paper=theme["light_paper"],
    )
    captions = _split_caption_chunks(str(scene.get("narration_en") or ""), duration_sec)
    first_cap = html.escape(captions[0]["text"] if captions else "")
    on_screen = html.escape(str(scene.get("on_screen_text") or "").strip()[:36])
    progress_pct = str(round((scene_idx / max(1, total_scenes)) * 100, 1))

    if theme["light_paper"]:
        bg_tex = "background-image: radial-gradient(rgba(30,20,66,0.055) 1.1px, transparent 1.1px); background-size: 26px 26px;"
        vignette = "background: radial-gradient(ellipse at center, transparent 58%, rgba(180,145,95,0.22) 100%);"
        art_filter = "filter: url(#hand-ink);"
    elif pkey == "strange_but_true":
        bg_tex = "background-image: radial-gradient(circle at 50% 0%, rgba(46,230,197,0.14) 0%, transparent 55%), radial-gradient(circle at 80% 85%, rgba(14,165,233,0.10) 0%, transparent 50%);"
        vignette = "background: radial-gradient(ellipse at center, transparent 48%, rgba(0,0,0,0.62) 100%);"
        art_filter = ""
    else:
        bg_tex = "background-image: radial-gradient(circle at 18% 20%, rgba(255,122,61,0.10) 0%, transparent 45%), radial-gradient(circle at 84% 72%, rgba(56,189,248,0.10) 0%, transparent 48%);"
        vignette = "background: radial-gradient(ellipse at center, transparent 55%, rgba(6,3,18,0.50) 100%);"
        art_filter = ""

    pan_x = -14 if (scene_idx % 2 == 0) else 14
    pan_y = -8 if (scene_idx % 3 == 0) else 8
    stamp_dur = f"{min(4.2, max(2.6, duration_sec * 0.35)):.2f}"

    replacements = {
        "__BG__": theme["bg"],
        "__BG2__": theme["bg2"],
        "__TEXT__": theme["text"],
        "__ACCENT__": theme["accent"],
        "__SECONDARY__": theme["secondary"],
        "__BG_TEX__": bg_tex,
        "__VIGNETTE__": vignette,
        "__ART_FILTER__": art_filter,
        "__CAM_DUR__": f"{duration_sec + 0.5:.2f}",
        "__PAN_X__": str(pan_x),
        "__PAN_Y__": str(pan_y),
        "__STAMP_DUR__": stamp_dur,
        "__BADGE_FG__": "#FFF6E5" if theme["light_paper"] else "#0B061B",
        "__CAP_BG__": theme["caption_bg"],
        "__CAP_FG__": theme.get("caption_fg", theme["text"]),
        "__PROGRESS__": progress_pct,
        "__REV2__": f"{max(0.8, duration_sec * 0.22):.2f}",
        "__REV3__": f"{max(1.8, duration_sec * 0.46):.2f}",
        "__REV4__": f"{max(2.8, duration_sec * 0.68):.2f}",
        "__KINETIC_STAMP_HTML__": f'<div class="kinetic-stamp">{on_screen}</div>' if on_screen else "",
        "__BESPOKE_SVG__": bespoke_svg,
        "__MASCOT_SVG__": mascot_svg,
        "__FIRST_CAPTION__": first_cap,
        "__CAPTIONS_JSON__": json.dumps(captions, ensure_ascii=False),
        "__SCENE_DUR__": f"{duration_sec:.2f}",
        "__IS_SPACE__": "true" if pkey == "strange_but_true" else "false",
        "__IS_DRAWN__": "true" if pkey == "drawn_simply" else "false",
    }
    out = SCENE_HTML_TEMPLATE
    for k, v in replacements.items():
        out = out.replace(k, v)
    return out


def _record_html_scene_to_mp4(html_path: Path, audio_mp3: Path, duration_sec: float, out_mp4: Path, ffmpeg_bin: str) -> None:
    worker = ROOT / "src/explainer/_record_scene_worker.py"
    env = os.environ.copy()
    env["HOME"] = str(Path.home())
    cmd = [
        sys.executable,
        str(worker),
        "--html", str(html_path),
        "--audio", str(audio_mp3),
        "--duration", f"{duration_sec:.3f}",
        "--out", str(out_mp4),
        "--ffmpeg", str(ffmpeg_bin),
    ]
    res = subprocess.run(cmd, cwd=str(ROOT), env=env, text=True, capture_output=True, timeout=max(240, int(duration_sec * 10)))
    if res.returncode != 0 or not out_mp4.exists():
        err = ((res.stderr or "") + "\n" + (res.stdout or "")).strip().splitlines()
        raise RuntimeError(" | ".join(err[-4:])[-320:] or f"Scene recorder exited with {res.returncode}")


def render_explainer_episode(episode_code: str, log_cb: Optional[Callable[[str], None]] = None) -> Dict[str, Any]:
    """Renders a V2 competitor-grade 1080p English episode (Locked Voice + Full-Bleed Art + Ambient BGM)."""
    init_schema()
    ffmpeg_bin = find_ffmpeg()

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        print(f"[ExplainerRenderV2:{episode_code}] {msg}", flush=True)

    ep_dir = EPISODES_OUT_DIR / episode_code
    script_p = ep_dir / "episode_script.json"
    if not script_p.exists():
        raise FileNotFoundError(f"السكريبت غير موجود لـ {episode_code}. شغّل المرحلة 3 أولاً.")

    script = json.loads(script_p.read_text(encoding="utf-8"))
    pkey = str(script.get("playlist_key") or "what_if")
    if pkey in ("drawn_simply", "strange_but_true", "what_if"):
        if pkey == "drawn_simply":
            from src.explainer.whiteboard_explainer_engine import render_drawn_episode
            res = render_drawn_episode(episode_code, log_cb=log_cb, resolution="1080p", crf=20)
        else:
            from src.explainer.cinematic_explainer_engine import render_cinematic_episode
            res = render_cinematic_episode(episode_code, log_cb=log_cb, resolution="1080p", crf=20)
        try:
            _log("🖼️ توليد 2 ثمنيل احترافي للحلقة (أسلوب المنافس)...")
            from src.explainer.thumbnail_studio import generate_explainer_episode_thumbnails
            res["thumbnails"] = generate_explainer_episode_thumbnails(episode_code)
        except Exception as tex:
            _log(f"⚠️ تعذر توليد الثمنيلين تلقائياً: {str(tex)[:140]}")
        try:
            _log("✂️ تشغيل إيجنت الشورتس الفيرال (2 شورت عمودي + خاتمة ثانيتين)...")
            from src.explainer.viral_shorts_agent import generate_explainer_viral_shorts
            res["viral_shorts"] = generate_explainer_viral_shorts(episode_code, log_cb=log_cb)
        except Exception as sex:
            _log(f"⚠️ تعذر توليد الشورتين تلقائياً: {str(sex)[:140]}")
        return res
    theme = PLAYLIST_THEMES.get(pkey, PLAYLIST_THEMES["what_if"])
    scenes = script.get("scenes") or []
    if not scenes:
        raise ValueError("السكريبت لا يحتوي على مشاهد.")

    ep_title = str(script.get("final_title_en") or episode_code)
    scenes_dir = ep_dir / "render_scenes_v2"
    scenes_dir.mkdir(parents=True, exist_ok=True)
    diagram_rules = _read_vendor_skill_excerpt("diagram-design", 900)

    _update_episode_db(episode_code, status="rendering")
    _log(f"🚀 بدء محرك V2 للحلقة {episode_code} ({len(scenes)} مشاهد • ستايل {theme['badge']} كامل الشاشة)...")

    scene_mp4s: List[Path] = []
    total_dur = 0.0

    try:
        for idx, sc in enumerate(scenes, 1):
            sid = int(sc.get("scene_id") or idx)
            tag = f"v2_scene_{sid:02d}"
            mp3_p = scenes_dir / f"{tag}.mp3"
            svg_p = scenes_dir / f"{tag}_art.svg"
            html_p = scenes_dir / f"{tag}.html"
            mp4_p = scenes_dir / f"{tag}.mp4"

            _log(f"🎙️ [{idx}/{len(scenes)}] توليد الصوت الإنجليزي الموحّد للمشهد {sid}: {sc.get('chapter_label', '')}...")
            _, dur = synthesize_english_scene_audio(str(sc.get("narration_en") or ""), mp3_p, playlist_key=pkey)
            total_dur += dur

            _log(f"🎨 [{idx}/{len(scenes)}] تصميم لوحة 1920×1080 V2 للمشهد {sid} (~{dur:.1f}ث)...")
            bespoke_svg = _generate_bespoke_scene_svg(episode_code, sc, pkey, theme, svg_p, diagram_rules)
            time.sleep(2.2)

            html_str = _build_scene_html(ep_title, sc, idx, len(scenes), dur, pkey, theme, bespoke_svg)
            html_p.write_text(html_str, encoding="utf-8")

            _log(f"🎥 [{idx}/{len(scenes)}] تسجيل حركة 1080p متزامنة من الثانية 0 للمشهد {sid}...")
            _record_html_scene_to_mp4(html_p, mp3_p, dur, mp4_p, ffmpeg_bin)
            scene_mp4s.append(mp4_p)

        _log("🧩 تجميع المشاهد ودمج موسيقى الخلفية السينمائية الهادئة (Ambient BGM)...")
        concat_file = scenes_dir / "concat_list.txt"
        concat_file.write_text(
            "\n".join(f"file '{p.resolve().as_posix()}'" for p in scene_mp4s) + "\n",
            encoding="utf-8",
        )
        raw_master = scenes_dir / f"{episode_code}_raw_concat.mp4"
        final_mp4 = ep_dir / f"{episode_code}_1080p_V2_FINAL.mp4"

        res_cat = subprocess.run(
            [
                ffmpeg_bin, "-y",
                "-f", "concat", "-safe", "0", "-i", str(concat_file),
                "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                str(raw_master),
            ],
            text=True, capture_output=True,
        )
        if res_cat.returncode != 0 or not raw_master.exists():
            raise RuntimeError(f"FFmpeg concat failed: {(res_cat.stderr or '')[-300:]}")

        # Synthesize & gently mix playlist-matched Ambient BGM beneath voiceover
        try:
            bgm_m4a = scenes_dir / f"{episode_code}_bgm.m4a"
            generate_playlist_bgm(total_dur, pkey, bgm_m4a)
            res_mix = subprocess.run(
                [
                    ffmpeg_bin, "-y",
                    "-i", str(raw_master),
                    "-i", str(bgm_m4a),
                    "-filter_complex",
                    "[0:a]volume=1.90[v];[1:a]volume=0.22[b];[v][b]amix=inputs=2:duration=first:dropout_transition=2[aout]",
                    "-map", "0:v:0", "-map", "[aout]",
                    "-c:v", "copy",
                    "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
                    "-movflags", "+faststart",
                    str(final_mp4),
                ],
                text=True, capture_output=True,
            )
            if res_mix.returncode != 0 or not final_mp4.exists():
                raise RuntimeError((res_mix.stderr or "")[-200:])
            bgm_note = "+ BGM"
        except Exception as bgm_err:
            _log(f"⚠️ تعذر دمج الـ BGM ({str(bgm_err)[:100]}) — التصدير بالصوت النظيف فقط.")
            raw_master.replace(final_mp4)
            bgm_note = ""

        rel_video = str(final_mp4.relative_to(ROOT))
        size_mb = round(final_mp4.stat().st_size / (1024 * 1024), 2)
        note_txt = f"فيديو V2 1080p جاهز ({len(scenes)} مشاهد • {total_dur:.0f} ث • {size_mb} MB {bgm_note})".strip()
        _update_episode_db(episode_code, status="ready", video_path=rel_video, notes=note_txt)
        _log(f"🎉 اكتمل إنتاج {final_mp4.name} بنجاح ({total_dur:.0f} ث • {size_mb} MB {bgm_note}) — جاهز للمشاهدة!")
        return {
            "episode_code": episode_code,
            "video_path": rel_video,
            "duration_sec": round(total_dur, 1),
            "size_mb": size_mb,
        }
    except Exception as exc:
        _update_episode_db(episode_code, status="failed", notes=f"خطأ في رندر V2: {str(exc)[:240]}")
        _log(f"❌ فشل رندر V2: {str(exc)[:260]}")
        raise


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", type=str, default="CUR-WI-001")
    args = ap.parse_args()
    print(json.dumps(render_explainer_episode(args.episode), ensure_ascii=False, indent=2))
