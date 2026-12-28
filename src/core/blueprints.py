"""Skill #10: Reusable Declarative Agent Skills & Channel Blueprints Registry."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent.parent.parent
BLUEPRINTS_DIR = ROOT / "blueprints"

DEFAULT_BLUEPRINTS: Dict[str, Dict[str, Any]] = {
    "explainer_1080p": {
        "blueprint_id": "explainer_1080p",
        "archetype": "explainer_1080p",
        "channel": "Demo Explainer Studio",
        "language": "en-US",
        "format": "16:9_longform_plus_9x16_short",
        "visual_benchmark": "clean_whiteboard_explainer",
        "voice_chain": [
            "en-US-AndrewMultilingualNeural",
            "en-US-AndrewNeural",
            "en-US-ChristopherNeural",
        ],
        "llm_chain": ["gemini", "freellmapi", "ollama"],
        "image_chain": ["cloudflare_flux_whiteboard", "procedural_ink_sketch"],
        "critic_min_score": 84,
        "guardrails": [
            "Zero text/letters inside generated FLUX whiteboard drawings",
            "Pure bright background — never add dark pillarbox sidebars",
            "Lock narrator voice per episode across all scenes",
        ],
    },
    "shorts_studio": {
        "blueprint_id": "shorts_studio",
        "archetype": "shorts_studio",
        "channel": "Demo Shorts Studio",
        "language": "ar-EG",
        "format": "9x16_vertical_short",
        "visual_benchmark": "high_contrast_kinetic_cards",
        "voice_chain": ["gemini_batched_tts", "ar-EG-ShakirNeural", "local_offline_tts"],
        "llm_chain": ["gemini", "mistral", "groq", "ollama"],
        "image_chain": ["procedural_motion_cards"],
        "critic_min_score": 84,
        "guardrails": [
            "Synthesize all beats in 1 batched TTS call and split via FFmpeg silencedetect",
            "Enforce BLOCKED_BRANDS regex check before render",
            "Keep total runtime under 58 seconds with clear hook in first 3 seconds",
        ],
    },
    "newsroom_hitl": {
        "blueprint_id": "newsroom_hitl",
        "archetype": "newsroom_hitl",
        "channel": "Demo Newsroom HITL",
        "language": "en-US",
        "format": "16:9_daily_brief_plus_shorts",
        "visual_benchmark": "broadcast_news_deck",
        "rss_feeds": [
            "https://hnrss.org/frontpage",
            "https://feeds.arstechnica.com/arstechnica/technology-lab",
        ],
        "voice_chain": ["en-US-AndrewNeural", "local_offline_tts"],
        "llm_chain": ["gemini", "mistral", "groq", "ollama"],
        "critic_min_score": 84,
        "guardrails": [
            "Pause LangGraph at human_news_approval interrupt() before rendering",
            "Require explicit operator selection via Command(resume=...)",
            "Never publish unverified claims or single-source rumors",
        ],
    },
}


def ensure_default_blueprints() -> List[str]:
    BLUEPRINTS_DIR.mkdir(parents=True, exist_ok=True)
    written: List[str] = []
    for bp_id, payload in DEFAULT_BLUEPRINTS.items():
        fp = BLUEPRINTS_DIR / f"{bp_id}.json"
        if not fp.exists():
            fp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            written.append(bp_id)
    return written


def load_blueprint(blueprint_id: str) -> Dict[str, Any]:
    ensure_default_blueprints()
    fp = BLUEPRINTS_DIR / f"{blueprint_id}.json"
    if not fp.exists():
        raise FileNotFoundError(f"Blueprint not found: {blueprint_id}")
    return json.loads(fp.read_text(encoding="utf-8"))


def list_blueprints() -> List[Dict[str, Any]]:
    ensure_default_blueprints()
    out: List[Dict[str, Any]] = []
    for fp in sorted(BLUEPRINTS_DIR.glob("*.json")):
        try:
            out.append(json.loads(fp.read_text(encoding="utf-8")))
        except Exception:
            continue
    return out
