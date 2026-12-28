#!/usr/bin/env python3
"""Scaffold a new channel blueprint from an AgentCast Studio Open-Core archetype."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BLUEPRINTS_DIR = ROOT / "blueprints"
VALID_ARCHETYPES = ("explainer_1080p", "shorts_studio", "newsroom_hitl")


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", value.strip().lower()).strip("_")
    if not slug:
        raise ValueError("Channel name must contain at least one alphanumeric character.")
    return slug


def create_channel(
    name: str,
    archetype: str,
    language: str | None = None,
    out_dir: Path | None = None,
) -> Path:
    if archetype not in VALID_ARCHETYPES:
        raise ValueError(f"Unsupported archetype '{archetype}'. Choose from: {', '.join(VALID_ARCHETYPES)}")

    template_path = BLUEPRINTS_DIR / f"{archetype}.json"
    data = json.loads(template_path.read_text(encoding="utf-8"))

    slug = slugify(name)
    data["blueprint_id"] = slug
    data["archetype"] = archetype
    data["channel"] = name.strip()
    if language:
        data["language"] = language.strip()

    target_dir = out_dir or BLUEPRINTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{slug}.json"
    target_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a new AgentCast Studio channel blueprint.")
    parser.add_argument("--name", required=True, help="Display name for your channel (e.g. 'Tech Weekly')")
    parser.add_argument("--archetype", required=True, choices=VALID_ARCHETYPES, help="Base production archetype")
    parser.add_argument("--language", default=None, help="Optional BCP-47 language code (e.g. en-US, ar-EG)")
    args = parser.parse_args()

    out = create_channel(args.name, args.archetype, language=args.language)
    print(f"Created channel blueprint: {out}")


if __name__ == "__main__":
    main()
