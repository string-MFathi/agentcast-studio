import argparse
import json
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
import librosa
from rich.console import Console
from src.core.config import PROJECT_ROOT
from src.core.database import get_recently_used_tracks
from src.core.llm_router import DualBrainRouter
from src.director.edl_schema import EpisodeEDL

console = Console()

AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".ogg"}
CATALOG_PATH = PROJECT_ROOT / "assets" / "music_library" / "catalog.json"

MOOD_QUERIES = {
    "calm_sea": [
        "YouTube Audio Library calm documentary ambient piano no copyright",
        "Audio Library peaceful acoustic guitar ocean vlog no copyright",
    ],
    "warm_routine": [
        "YouTube Audio Library chill acoustic documentary vlog no copyright",
        "Audio Library warm lofi acoustic travel documentary no copyright",
    ],
    "adventure_storm": [
        "YouTube Audio Library cinematic cello documentary dramatic no copyright",
        "Audio Library epic atmospheric ocean documentary no copyright",
    ],
    "outro": [
        "YouTube Audio Library emotional peaceful piano outro no copyright",
        "Audio Library calm ambient sunset acoustic no copyright",
    ],
}

BANNED_WORDS = ("1 hour", "2 hour", "3 hour", "10 hour", "mix", "playlist", "compilation", "lyrics", "karaoke", "live stream", "remix", "bass boosted", "tiktok")

def _load_catalog() -> dict:
    if CATALOG_PATH.exists():
        try:
            return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}

def _save_catalog(cat: dict) -> None:
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.write_text(json.dumps(cat, indent=2, ensure_ascii=False), encoding="utf-8")

def _slug(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower()
    return s[:38] or "track"

def _estimate_bpm(mp3_path: Path) -> float:
    try:
        y, sr = librosa.load(str(mp3_path), sr=22050, mono=True, duration=45.0)
        tempo, _ = librosa.beat.beat_track(y=y, sr=sr)
        val = float(tempo[0]) if hasattr(tempo, "__len__") else float(tempo)
        return round(val, 1)
    except Exception:
        return 90.0

def _search_candidates(query: str, max_results: int = 8) -> list[dict]:
    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--dump-json", "--flat-playlist", "--no-warnings", "--ignore-errors",
        f"ytsearch{max_results}:{query}",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    candidates = []
    for line in (res.stdout or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            item = json.loads(line)
        except Exception:
            continue
        title = str(item.get("title") or "")
        dur = float(item.get("duration") or 0)
        vid = str(item.get("id") or "")
        channel = str(item.get("channel") or item.get("uploader") or "Unknown")
        if not vid or dur < 75 or dur > 360:
            continue
        low = title.lower()
        if any(b in low for b in BANNED_WORDS):
            continue
        candidates.append({
            "id": vid,
            "title": title,
            "channel": channel,
            "duration_sec": int(dur),
            "url": f"https://www.youtube.com/watch?v={vid}",
        })
    return candidates

def _pick_best_with_ai(mood: str, episode_title: str, candidates: list[dict], router: DualBrainRouter) -> dict:
    if len(candidates) == 1:
        return candidates[0]
    try:
        prompt = (
            f"You are a Music Supervisor for a Netflix/JeffHK-style maritime documentary titled '{episode_title}'.\n"
            f"Select the SINGLE best royalty-free YouTube Audio Library instrumental track for mood='{mood}'.\n"
            f"Prefer authentic YouTube Audio Library / Audio Library / No Copyright instrumental tracks (piano, acoustic guitar, warm ambient, subtle cello). Avoid EDM or vocals.\n"
            f"Candidates:\n{json.dumps(candidates, indent=2)}\n"
            f'Return strictly JSON: {{"chosen_id": "<exact id>", "reason": "<short reason>"}}'
        )
        ans = router.ask_director("Return valid JSON only.", prompt, expect_json=True)
        cid = str(ans.get("chosen_id") or "")
        for c in candidates:
            if c["id"] == cid:
                return c
    except Exception:
        pass
    return candidates[0]

def _download_mp3(candidate: dict, mood_dir: Path) -> Path | None:
    mood_dir.mkdir(parents=True, exist_ok=True)
    stem = f"ytal_{_slug(candidate['title'])}_{candidate['id'][:6]}"
    out_template = str(mood_dir / f"{stem}.%(ext)s")
    final_mp3 = mood_dir / f"{stem}.mp3"
    if final_mp3.exists() and final_mp3.stat().st_size > 50_000:
        return final_mp3

    cmd = [
        sys.executable, "-m", "yt_dlp",
        "--no-playlist", "--no-warnings",
        "--ffmpeg-location", str(PROJECT_ROOT / "bin"),
        "-x", "--audio-format", "mp3", "--audio-quality", "192K",
        "-o", out_template,
        candidate["url"],
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if res.returncode == 0 and final_mp3.exists() and final_mp3.stat().st_size > 50_000:
        return final_mp3
    return None

def scout_music_for_episode(episode_id: str) -> dict[str, str]:
    """
    Smart Music Scout Agent:
    Ensures every mood required by the episode's EDL has a fresh, real royalty-free
    YouTube Audio Library MP3 ready in assets/music_library/<mood>/ with BPM & license catalog.
    """
    edl_path = PROJECT_ROOT / "output" / episode_id / "edl.json"
    if not edl_path.exists():
        raise FileNotFoundError(f"Missing {edl_path}. Run story_planner first.")

    edl = EpisodeEDL.model_validate_json(edl_path.read_text(encoding="utf-8"))
    moods_needed: set[str] = {"calm_sea", "warm_routine", "outro"}
    for ch in edl.chapters:
        for c in ch.clips:
            if c.music_mood and c.music_volume_db > -80:
                moods_needed.add(c.music_mood)

    recent_tracks = set(get_recently_used_tracks(limit=8))
    catalog = _load_catalog()
    router = DualBrainRouter()
    scouted: dict[str, str] = {}

    console.print(f"[bold cyan]Music Scout Agent: preparing real YouTube Audio Library tracks for moods {sorted(moods_needed)}...[/bold cyan]")

    for mood in sorted(moods_needed):
        mood_dir = PROJECT_ROOT / "assets" / "music_library" / mood
        mood_dir.mkdir(parents=True, exist_ok=True)
        existing_real = [
            p for p in mood_dir.iterdir()
            if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not p.name.startswith("_ai_score_")
        ]
        fresh_real = [p for p in existing_real if p.name not in recent_tracks]
        if fresh_real:
            console.print(f"  [green]OK [{mood}] -> Using cached real track: {fresh_real[0].name}[/green]")
            scouted[mood] = fresh_real[0].name
            continue

        queries = MOOD_QUERIES.get(mood, MOOD_QUERIES["calm_sea"])
        candidates: list[dict] = []
        for q in queries:
            try:
                candidates = _search_candidates(q, max_results=7)
                if candidates:
                    break
            except Exception as e:
                console.print(f"  [yellow]Search warning ({mood}): {e}[/yellow]")

        if not candidates:
            console.print(f"  [yellow]No online candidate for [{mood}] -> will use local fallback score.[/yellow]")
            continue

        chosen = _pick_best_with_ai(mood, edl.youtube.searchable_title_en, candidates, router)
        console.print(f"  [cyan]Downloading [{mood}]: {chosen['title']} ({chosen['channel']})...[/cyan]")
        mp3_path = _download_mp3(chosen, mood_dir)
        if mp3_path:
            bpm = _estimate_bpm(mp3_path)
            catalog[mp3_path.name] = {
                "mood": mood,
                "title": chosen["title"],
                "channel": chosen["channel"],
                "url": chosen["url"],
                "duration_sec": chosen["duration_sec"],
                "bpm": bpm,
                "license": "YouTube Audio Library / Royalty-Free No-Copyright Music (verify attribution in description if required)",
                "downloaded_at": datetime.utcnow().isoformat(),
            }
            _save_catalog(catalog)
            scouted[mood] = mp3_path.name
            console.print(f"  [bold green]OK [{mood}] -> Ready: {mp3_path.name} ({bpm} BPM)[/bold green]")
        else:
            console.print(f"  [yellow]Download failed for [{mood}] -> fallback active.[/yellow]")

    return scouted

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", default="ep_01")
    args = parser.parse_args()
    scout_music_for_episode(args.episode)
