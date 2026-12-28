"""Cleans, denoises, normalizes, and trims the user's raw voice sample for Chatterbox / XTTS-v2."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.voice.newsroom_voice import get_ffmpeg_bin, probe_duration


def main() -> None:
    ffmpeg = get_ffmpeg_bin()
    voice_dir = Path("assets/my_voice")
    voice_dir.mkdir(parents=True, exist_ok=True)

    candidates = [
        p for p in sorted(voice_dir.glob("*"))
        if p.suffix.lower() in {".wav", ".mp3", ".m4a", ".aac", ".ogg", ".flac"}
        and p.name not in {"reference_voice.wav", "reference_voice_25s.wav"}
    ]
    if not candidates:
        print("⚠️ ضع ملف تسجيلك الصوتي الأول داخل المجلد: assets/my_voice/")
        print("   مثلاً: assets/my_voice/reference_raw.wav أو .mp3 أو .m4a")
        return

    src = candidates[0]
    out_full = voice_dir / "reference_voice.wav"
    out_25s = voice_dir / "reference_voice_25s.wav"

    # Broadcast voice-cloning mastering chain (removes rumble, hiss, long silences, balances loudness)
    af = (
        "highpass=f=85,"
        "lowpass=f=11000,"
        "afftdn=nf=-24,"
        "silenceremove=start_periods=1:start_silence=0.15:start_threshold=-40dB:"
        "stop_periods=-1:stop_duration=0.45:stop_threshold=-38dB,"
        "acompressor=threshold=-20dB:ratio=2.5:attack=15:release=120,"
        "loudnorm=I=-16:TP=-1.5:LRA=9"
    )

    print(f"🎙️ جاري تنظيف ومعايرة الصوت من: {src.name} ...")
    subprocess.run(
        [
            ffmpeg, "-y", "-i", str(src),
            "-af", af,
            "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
            str(out_full),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    # Extract the cleanest 24-second slice (ideal duration for Chatterbox Multilingual)
    dur = probe_duration(out_full)
    slice_dur = min(24.0, dur)
    subprocess.run(
        [
            ffmpeg, "-y", "-i", str(out_full),
            "-t", f"{slice_dur:.2f}",
            "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le",
            str(out_25s),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )

    print(f"✅ تم تنظيف صوتك بنجاح:")
    print(f"   1) النسخة الكاملة المنظفة ({dur:.1f}s): {out_full}")
    print(f"   2) العينة الذهبية للاستنساخ ({slice_dur:.1f}s): {out_25s}")
    print(f"\nللاستماع ومراجعة النقاء قبل الرفع على Colab:")
    print(f"   afplay {out_25s}")


if __name__ == "__main__":
    main()
