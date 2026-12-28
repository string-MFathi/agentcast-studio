import os
import shutil
from pathlib import Path
import yaml
from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

def load_rules() -> dict:
    rules_path = PROJECT_ROOT / "config" / "director_rules.yaml"
    with open(rules_path, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)

def find_binary(name: str) -> str:
    local_bin = PROJECT_ROOT / "bin" / name
    if local_bin.exists() and os.access(local_bin, os.X_OK):
        return str(local_bin.resolve())
    found = shutil.which(name)
    if not found:
        raise FileNotFoundError(f"Required binary not found: {name}")
    return found

RULES = load_rules()
FFMPEG_BIN = find_binary("ffmpeg")
FFPROBE_BIN = find_binary("ffprobe")
DB_PATH = PROJECT_ROOT / "data" / "studio_memory.db"
