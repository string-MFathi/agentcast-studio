"""Consistent minimalist SVG mascot for Explainer across all 3 playlists."""
from __future__ import annotations


def render_explainer_mascot_svg(expression: str = "curious_thinking", accent: str = "#FF7A3D", light_paper: bool = False) -> str:
    expr = (expression or "curious_thinking").strip().lower()
    body_fill = "#1E1442" if light_paper else "#F8FAFC"
    stroke = "#1E1442" if light_paper else "#0F172A"
    face_bg = "#FFF6E5" if light_paper else "#120B29"
    eye_color = "#1E1442" if light_paper else "#F8FAFC"

    if "amazed" in expr or "surprised" in expr:
        brows = f'<path d="M52 74 Q64 62 76 72" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/><path d="M104 72 Q116 62 128 74" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/>'
        mouth = f'<ellipse cx="90" cy="122" rx="10" ry="12" fill="{accent}" stroke="{stroke}" stroke-width="3"/>'
        pupils = '<circle cx="66" cy="94" r="7" fill="#FF7A3D"/><circle cx="114" cy="94" r="7" fill="#FF7A3D"/>'
        extra = f'<text x="148" y="54" fill="{accent}" font-size="30" font-weight="800" font-family="Space Grotesk, sans-serif">!</text>'
    elif "explaining" in expr or "pointing" in expr:
        brows = f'<path d="M52 78 L76 76" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/><path d="M104 74 Q116 68 128 74" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/>'
        mouth = f'<path d="M74 118 Q90 130 108 116" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/>'
        pupils = f'<circle cx="70" cy="94" r="5" fill="{eye_color}"/><circle cx="118" cy="94" r="5" fill="{eye_color}"/>'
        extra = f'<path d="M148 134 L172 114" stroke="{accent}" stroke-width="7" stroke-linecap="round"/><circle cx="174" cy="112" r="7" fill="{accent}"/>'
    elif "warm" in expr or "inspired" in expr:
        brows = f'<path d="M52 78 Q64 70 76 78" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/><path d="M104 78 Q116 70 128 78" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/>'
        mouth = f'<path d="M70 116 Q90 134 110 116" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/>'
        pupils = f'<path d="M56 95 Q66 85 76 95" stroke="{eye_color}" stroke-width="5" fill="none" stroke-linecap="round"/><path d="M104 95 Q114 85 124 95" stroke="{eye_color}" stroke-width="5" fill="none" stroke-linecap="round"/>'
        extra = f'<polygon points="156,42 160,52 170,55 160,58 156,68 152,58 142,55 152,52" fill="{accent}"/>'
    else:
        brows = f'<path d="M52 78 Q64 73 76 78" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/><path d="M104 72 Q116 64 128 73" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/>'
        mouth = f'<path d="M78 120 Q92 116 104 122" stroke="{accent}" stroke-width="5" fill="none" stroke-linecap="round"/>'
        pupils = f'<circle cx="68" cy="92" r="5.5" fill="{eye_color}"/><circle cx="116" cy="92" r="5.5" fill="{eye_color}"/>'
        extra = f'<text x="144" y="54" fill="{accent}" font-size="30" font-weight="800" font-family="Space Grotesk, sans-serif">?</text>'

    return (
        f'<svg class="explainer-mascot" viewBox="0 0 190 210" width="165" height="182" xmlns="http://www.w3.org/2000/svg">'
        f'<g class="mascot-bob">'
        f'<line x1="90" y1="36" x2="90" y2="16" stroke="{accent}" stroke-width="6" stroke-linecap="round"/>'
        f'<circle cx="90" cy="14" r="9" fill="{accent}" class="mascot-bulb"/>'
        f'<rect x="30" y="38" width="120" height="114" rx="54" fill="{body_fill}" stroke="{accent}" stroke-width="5"/>'
        f'<rect x="44" y="54" width="92" height="82" rx="34" fill="{face_bg}"/>'
        f'<g class="mascot-eyes">{brows}'
        f'<circle cx="66" cy="94" r="11" fill="none" stroke="{accent}" stroke-width="3" opacity="0.5"/>'
        f'<circle cx="114" cy="94" r="11" fill="none" stroke="{accent}" stroke-width="3" opacity="0.5"/>'
        f'{pupils}</g>{mouth}'
        f'<path d="M56 154 C56 184 124 184 124 154" fill="{accent}" opacity="0.92"/>'
        f'<circle cx="90" cy="168" r="7" fill="{face_bg}"/>{extra}'
        f'</g></svg>'
    )
