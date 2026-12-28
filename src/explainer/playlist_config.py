"""Single source of truth for approved Explainer playlist durations, pacing, and visual mix targets."""
from __future__ import annotations

from typing import Any, Dict

PLAYLIST_BLUEPRINTS: Dict[str, Dict[str, Any]] = {
    "strange_but_true": {
        "display_name": "Strange but True",
        "competitor_style": "Cinematic Mystery",
        "formats": {
            "single_deep": {
                "min_minutes": 8,
                "max_minutes": 10,
                "target_minutes": 9.0,
                "word_count_range": (1200, 1500),
                "chapters_range": (5, 6),
            },
            "compilation": {
                "min_minutes": 12,
                "max_minutes": 16,
                "target_minutes": 14.0,
                "word_count_range": (1800, 2400),
                "chapters_range": (4, 5),
            },
        },
        "default_format": "single_deep",
        "beat_sec_range": (2.2, 5.4),
        "video_mix_target": 0.40,
        "ai_image_mix_target": 0.60,
        "palette": {"bg": "#071B2C", "accent": "#2EE6C5"},
    },
    "what_if": {
        "display_name": "What If…?",
        "competitor_style": "Dinge Erklärt – Kurzgesagt",
        "formats": {
            "standard": {
                "min_minutes": 10,
                "max_minutes": 12,
                "target_minutes": 11.0,
                "word_count_range": (1500, 1800),
                "chapters_range": (5, 6),
            },
        },
        "default_format": "standard",
        "beat_sec_range": (2.8, 4.2),
        "video_mix_target": 0.0,
        "ai_image_mix_target": 1.0,
        "palette": {"bg": "#0F1035", "accent": "#FF6B6B"},
    },
    "drawn_simply": {
        "display_name": "Drawn Simply",
        "competitor_style": "100SekundenPhysik",
        "formats": {
            "standard": {
                "min_minutes": 10,
                "max_minutes": 13,
                "target_minutes": 11.5,
                "word_count_range": (1450, 1900),
                "chapters_range": (5, 7),
            },
        },
        "default_format": "standard",
        "beat_sec_range": (3.5, 6.0),
        "video_mix_target": 0.0,
        "ai_image_mix_target": 1.0,
        "palette": {"bg": "#FFF6E5", "accent": "#FF7A00"},
    },
}


def get_playlist_blueprint(playlist_key: str, format_mode: str | None = None) -> Dict[str, Any]:
    cfg = PLAYLIST_BLUEPRINTS.get(playlist_key) or PLAYLIST_BLUEPRINTS["strange_but_true"]
    fmode = format_mode or cfg["default_format"]
    fmt = cfg["formats"].get(fmode) or cfg["formats"][cfg["default_format"]]
    return {
        "playlist_key": playlist_key,
        "display_name": cfg["display_name"],
        "competitor_style": cfg["competitor_style"],
        "format_mode": fmode,
        **fmt,
        "beat_sec_range": cfg["beat_sec_range"],
        "video_mix_target": cfg["video_mix_target"],
        "ai_image_mix_target": cfg["ai_image_mix_target"],
        "palette": cfg["palette"],
    }


if __name__ == "__main__":
    import json
    print(json.dumps(PLAYLIST_BLUEPRINTS, ensure_ascii=False, indent=2))
