"""Tests for Batched TTS Silence-Splitting (80% Quota Saving) & Disk Audio Cache."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

import src.shorts_studio.shorts_video_engine as fve


def test_detect_silence_midpoints_parses_ffmpeg_stderr(monkeypatch, tmp_path):
    fake_stderr = (
        "[silencedetect @ 0x1] silence_start: 1.200\n"
        "[silencedetect @ 0x1] silence_end: 1.800 | silence_duration: 0.600\n"
        "[silencedetect @ 0x1] silence_start: 3.500\n"
        "[silencedetect @ 0x1] silence_end: 4.100 | silence_duration: 0.600\n"
    )
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(returncode=0, stderr=fake_stderr, stdout=""),
    )
    mids = fve._detect_silence_midpoints(tmp_path / "dummy.mp3", "ffmpeg")
    assert len(mids) == 2
    assert mids[0] == pytest.approx(1.5, abs=0.01)
    assert mids[1] == pytest.approx(3.8, abs=0.01)


def test_batched_tts_splits_real_audio_on_silence_and_uses_cache(monkeypatch, tmp_path):
    ffmpeg_bin = fve.find_ffmpeg()
    if not (Path(ffmpeg_bin).exists() or shutil.which(ffmpeg_bin)):
        pytest.skip("ffmpeg binary not available in test environment")

    audio_dir = tmp_path / "batched_audio"
    synth_calls = {"n": 0}

    def fake_gemini_batched(text: str, speaker: str, out_mp3: Path, extra_style: str = "") -> bool:
        synth_calls["n"] += 1
        # Synthesize 3 spoken-like tone bursts separated by two 0.7s silent pauses (total ~4.4s)
        cmd = [
            ffmpeg_bin, "-y",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1.0",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=0.7",
            "-f", "lavfi", "-i", "sine=frequency=520:duration=1.0",
            "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=0.7",
            "-f", "lavfi", "-i", "sine=frequency=600:duration=1.0",
            "-filter_complex", "[0:a][1:a][2:a][3:a][4:a]concat=n=5:v=0:a=1[out]",
            "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "128k", str(out_mp3),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        return True

    monkeypatch.setattr(fve, "_collect_gemini_tts_keys", lambda: ["fake-test-key"])
    monkeypatch.setattr(fve, "_synthesize_gemini_saudi_mp3", fake_gemini_batched)

    lines = [
        "السطر الأول: خطاف سريع عن الوكلاء الذكية.",
        "السطر الثاني: كيف تقسم الصوت المجمّع على وقفات الصمت.",
        "السطر الثالث: توفير ثمانين بالمئة من حصة الصوت اليومية.",
    ]

    # Run #1: 1 single batched TTS call -> split into 3 valid MP3 beat files
    beats1, engine1 = fve.synthesize_batched_beats(lines, "shorts_studio", audio_dir, allow_edge_fallback=False)
    assert synth_calls["n"] == 1
    assert engine1 == "gemini_batched"
    assert len(beats1) == 3
    for p, dur, _ in beats1:
        assert p.exists() and p.stat().st_size > 2000
        assert 0.5 <= dur <= 2.5

    # Run #2: Full disk cache hit -> 0 extra TTS calls!
    beats2, engine2 = fve.synthesize_batched_beats(lines, "shorts_studio", audio_dir, allow_edge_fallback=False)
    assert synth_calls["n"] == 1
    assert len(beats2) == 3
    assert engine2 == "gemini_batched"


def test_batched_tts_raises_clear_error_when_keys_missing_and_fallback_disabled(monkeypatch, tmp_path):
    monkeypatch.setattr(fve, "_collect_gemini_tts_keys", lambda: [])
    monkeypatch.setenv("SHORTS_ALLOW_EDGE_FALLBACK", "0")
    with pytest.raises(RuntimeError):
        fve.synthesize_batched_beats(["سطر تجريبي"], "shorts_studio", tmp_path / "no_keys", allow_edge_fallback=False)
