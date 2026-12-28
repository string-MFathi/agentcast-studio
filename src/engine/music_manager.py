import json
from datetime import datetime
from pathlib import Path
import librosa
import numpy as np
import soundfile as sf
from scipy.signal import butter, filtfilt
from rich.console import Console
from src.core.config import PROJECT_ROOT
from src.core.database import get_conn, get_recently_used_tracks

console = Console()
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".flac", ".ogg"}
CATALOG_PATH = PROJECT_ROOT / "assets" / "music_library" / "catalog.json"

def _load_catalog() -> dict:
    if CATALOG_PATH.exists():
        try:
            return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}

def _lowpass(sig: np.ndarray, cutoff_hz: float, sr: int = 48000) -> np.ndarray:
    b, a = butter(2, cutoff_hz / (0.5 * sr), btype="low")
    return filtfilt(b, a, sig).astype(np.float32)

def _synthesize_cinematic_score(out_wav: Path, mood: str, duration_sec: float = 96.0, sr: int = 48000) -> Path:
    n = int(sr * duration_sec)
    mood_profiles = {
        "calm_sea": {"bpm": 74, "chords": [(146.83, 220.00, 261.63, 329.63), (116.54, 174.61, 220.00, 293.66)], "cutoff": 1450.0, "arp_gain": 0.28},
        "warm_routine": {"bpm": 92, "chords": [(196.00, 246.94, 293.66, 392.00), (164.81, 246.94, 293.66, 329.63)], "cutoff": 1800.0, "arp_gain": 0.34},
        "adventure_storm": {"bpm": 106, "chords": [(110.00, 164.81, 220.00, 261.63), (87.31, 130.81, 174.61, 220.00)], "cutoff": 2100.0, "arp_gain": 0.38},
        "outro": {"bpm": 68, "chords": [(130.81, 196.00, 246.94, 329.63), (110.00, 164.81, 220.00, 261.63)], "cutoff": 1300.0, "arp_gain": 0.25},
    }
    prof = mood_profiles.get(mood, mood_profiles["calm_sea"])
    beat_sec = 60.0 / prof["bpm"]
    bar_sec = beat_sec * 4.0
    chords = prof["chords"]
    left = np.zeros(n, dtype=np.float32)
    right = np.zeros(n, dtype=np.float32)
    for bar in range(int(np.ceil(duration_sec / bar_sec))):
        chord = chords[bar % len(chords)]
        b_start, b_end = int(bar * bar_sec * sr), min(n, int((bar + 1) * bar_sec * sr))
        if b_end <= b_start:
            break
        seg_t = np.linspace(0, (b_end - b_start) / sr, b_end - b_start, endpoint=False, dtype=np.float32)
        pad_env = np.clip(seg_t / 0.85, 0, 1) * np.clip(((b_end - b_start) / sr - seg_t) / 0.9, 0, 1)
        for freq in chord:
            w = np.sin(2 * np.pi * freq * seg_t) * pad_env * 0.14
            left[b_start:b_end] += w
            right[b_start:b_end] += w
    left = _lowpass(left, prof["cutoff"], sr)
    right = _lowpass(right, prof["cutoff"], sr)
    stereo = np.stack([left, right], axis=1)
    stereo = (stereo / (float(np.max(np.abs(stereo))) + 1e-6)) * 0.48
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_wav), stereo, sr, subtype="PCM_16")
    return out_wav

def ensure_soft_sea_bed() -> Path:
    bed_dir = PROJECT_ROOT / "assets" / "ambient_beds"
    bed_dir.mkdir(parents=True, exist_ok=True)
    existing = [p for p in bed_dir.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTS]
    if existing:
        return existing[0]
    out_wav = bed_dir / "_auto_soft_sea_bed.wav"
    sr, dur = 48000, 30.0
    n = int(sr * dur)
    ocean = _lowpass(np.random.default_rng(42).standard_normal(n).astype(np.float32), 650.0, sr)
    t = np.linspace(0, dur, n, endpoint=False, dtype=np.float32)
    ocean = ocean * (0.62 + 0.38 * np.sin(2 * np.pi * 0.13 * t))
    ocean = (ocean / (np.max(np.abs(ocean)) + 1e-6)) * 0.14
    sf.write(str(out_wav), np.stack([ocean, np.roll(ocean, 420)], axis=1), sr, subtype="PCM_16")
    return out_wav

def pick_music_track(mood: str, episode_id: str) -> tuple[Path, dict]:
    lib_root = PROJECT_ROOT / "assets" / "music_library"
    mood_name = mood or "calm_sea"
    mood_dir = lib_root / mood_name
    mood_dir.mkdir(parents=True, exist_ok=True)
    catalog = _load_catalog()

    user_tracks = [
        p for p in mood_dir.iterdir()
        if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not p.name.startswith("_ai_score_")
    ]
    if not user_tracks:
        user_tracks = [
            p for p in lib_root.rglob("*")
            if p.is_file() and p.suffix.lower() in AUDIO_EXTS and not p.name.startswith("_ai_score_")
        ]

    if user_tracks:
        recent = set(get_recently_used_tracks(limit=8))
        fresh = [p for p in user_tracks if p.name not in recent]
        chosen = fresh[0] if fresh else user_tracks[0]
        with get_conn() as conn:
            conn.execute(
                "INSERT INTO music_usage_history (episode_id, track_name, mood, used_at) VALUES (?, ?, ?, ?)",
                (episode_id, chosen.name, mood_name, datetime.utcnow().isoformat()),
            )
        meta = catalog.get(chosen.name, {})
        return chosen, {
            "title": meta.get("title", chosen.stem),
            "channel": meta.get("channel", "User Library / YouTube Audio Library"),
            "url": meta.get("url", "Local file"),
            "bpm": meta.get("bpm", "Auto"),
            "license": meta.get("license", "YouTube Audio Library / Royalty-Free Track"),
        }

    ai_wav = mood_dir / f"_ai_score_{mood_name}_v2.wav"
    if not ai_wav.exists():
        _synthesize_cinematic_score(ai_wav, mood_name)
    return ai_wav, {
        "title": f"Procedural {mood_name} Score",
        "channel": "Local AI Composer",
        "url": "Generated locally",
        "bpm": 80,
        "license": "Original AI Procedural Score (100% Royalty-Free)",
    }

def _load_looped_stereo(path: Path, total_samples: int, sr: int = 48000) -> np.ndarray:
    y, _ = librosa.load(str(path), sr=sr, mono=False)
    if y.ndim == 1:
        y = np.stack([y, y], axis=0)
    elif y.shape[0] > 2:
        y = y[:2, :]
    audio = y.T
    # Normalize real music track loudness cleanly before applying documentary gain envelopes
    rms = float(np.sqrt(np.mean(audio ** 2))) + 1e-6
    audio = np.clip(audio * (0.14 / rms), -0.92, 0.92)
    if audio.shape[0] < total_samples:
        reps = int(np.ceil(total_samples / max(audio.shape[0], 1)))
        audio = np.tile(audio, (reps, 1))
    return audio[:total_samples].astype(np.float32)

def build_master_music_bed(timeline_segments: list[dict], total_duration_sec: float, episode_id: str, out_wav: Path) -> tuple[Path, list[dict]]:
    sr = 48000
    total_samples = int(np.ceil(total_duration_sec * sr))
    master_music = np.zeros((total_samples, 2), dtype=np.float32)
    license_log: list[dict] = []

    moods_needed = sorted({seg["music_mood"] for seg in timeline_segments if seg.get("music_mood") and seg["music_gain"] > 0.001})
    loaded_tracks: dict[str, np.ndarray] = {}
    for m in moods_needed:
        tp, meta = pick_music_track(m, episode_id)
        loaded_tracks[m] = _load_looped_stereo(tp, total_samples, sr=sr)
        spans = [f"{s['start_sec']:.1f}s-{s['end_sec']:.1f}s" for s in timeline_segments if s.get("music_mood") == m and s["music_gain"] > 0.001]
        license_log.append({
            "mood": m,
            "track": f"{meta['title']} ({tp.name})",
            "license": f"{meta['license']} | Channel: {meta['channel']} | BPM: {meta['bpm']} | URL: {meta['url']}",
            "spans": spans,
        })

    if not loaded_tracks:
        sf.write(str(out_wav), master_music, sr, subtype="PCM_16")
        return out_wav, license_log

    step = sr // 100
    for mood, track_audio in loaded_tracks.items():
        env = np.zeros(total_samples, dtype=np.float32)
        for seg in timeline_segments:
            if seg.get("music_mood") != mood or seg["music_gain"] <= 0.001:
                continue
            s_idx = max(0, int(seg["start_sec"] * sr))
            e_idx = min(total_samples, int(seg["end_sec"] * sr))
            if e_idx > s_idx:
                env[s_idx:e_idx] = seg["music_gain"]

        env_ds = env[::step]
        win_ds = max(3, int(1.6 * 100))
        k_ds = np.hanning(win_ds).astype(np.float32)
        k_ds /= np.sum(k_ds)
        env_smooth_ds = np.convolve(env_ds, k_ds, mode="same")
        env_smooth = np.interp(
            np.arange(total_samples, dtype=np.float32),
            np.arange(len(env_smooth_ds), dtype=np.float32) * step,
            env_smooth_ds,
        ).astype(np.float32)

        for seg in timeline_segments:
            if seg["audio_mode"] == "RAW_AMBIENT_ONLY":
                s_idx = min(total_samples, int((seg["start_sec"] + 0.5) * sr))
                e_idx = max(s_idx, int((seg["end_sec"] - 0.5) * sr))
                if e_idx > s_idx:
                    env_smooth[s_idx:e_idx] = 0.0

        master_music += track_audio * env_smooth[:, None]

    fade_n = min(total_samples, int(2.2 * sr))
    master_music[-fade_n:] *= np.linspace(1.0, 0.0, fade_n, dtype=np.float32)[:, None]

    out_wav.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(out_wav), np.clip(master_music, -0.95, 0.95), sr, subtype="PCM_16")
    return out_wav, license_log
