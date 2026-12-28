"""Isolated Playwright V2 1080p scene recorder: frame-accurate sync (t=0.00s), system Chrome + FFmpeg transitions."""
from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict


def _launch_kwargs() -> Dict[str, Any]:
    kwargs: Dict[str, Any] = {
        "headless": True,
        "args": ["--disable-dev-shm-usage", "--disable-gpu-sandbox"],
    }
    for cand in (
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    ):
        if Path(cand).exists():
            kwargs["executable_path"] = cand
            break
    return kwargs


def _record_via_frame_capture(html_path: Path, audio_mp3: Path, duration_sec: float, out_mp4: Path, ffmpeg_bin: str) -> None:
    from playwright.sync_api import sync_playwright

    target_fps = 14.0
    target_dur = duration_sec + 0.35

    with tempfile.TemporaryDirectory(prefix="explainer_frm2_") as td:
        fdir = Path(td)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(**_launch_kwargs())
            page = browser.new_page(viewport={"width": 1920, "height": 1080})
            try:
                page.goto(html_path.resolve().as_uri(), wait_until="networkidle", timeout=6500)
            except Exception:
                page.goto(html_path.resolve().as_uri(), wait_until="domcontentloaded", timeout=10000)

            # Wait briefly for webfonts, then start CSS choreography & caption clock at exact t=0.00s
            try:
                page.evaluate("Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, 1800))])")
            except Exception:
                pass
            page.evaluate("window.__START_SCENE__ && window.__START_SCENE__()")

            t0 = time.monotonic()
            idx = 0
            while True:
                elapsed = time.monotonic() - t0
                if idx > 0 and elapsed >= target_dur:
                    break
                page.screenshot(path=str(fdir / f"f_{idx:05d}.jpg"), type="jpeg", quality=89)
                idx += 1
                next_t = idx / target_fps
                rem = next_t - (time.monotonic() - t0)
                if rem > 0.004:
                    time.sleep(rem)

            total_elapsed = max(0.5, time.monotonic() - t0)
            browser.close()

        actual_fps = max(1.0, idx / total_elapsed)
        fade_out_st = max(0.25, duration_sec - 0.28)
        cmd = [
            ffmpeg_bin, "-y",
            "-framerate", f"{actual_fps:.4f}",
            "-i", str(fdir / "f_%05d.jpg"),
            "-i", str(audio_mp3),
            "-t", f"{duration_sec + 0.20:.2f}",
            "-map", "0:v:0", "-map", "1:a:0",
            "-vf", f"scale=1920:1080:flags=lanczos,fps=30,fade=t=in:st=0:d=0.28,fade=t=out:st={fade_out_st:.2f}:d=0.26",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-shortest",
            str(out_mp4),
        ]
        res = subprocess.run(cmd, text=True, capture_output=True)
        if res.returncode != 0 or not out_mp4.exists():
            raise RuntimeError(f"FFmpeg mux failed: {(res.stderr or '')[-300:]}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", required=True)
    ap.add_argument("--audio", required=True)
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ffmpeg", required=True)
    args = ap.parse_args()
    _record_via_frame_capture(Path(args.html), Path(args.audio), args.duration, Path(args.out), args.ffmpeg)


if __name__ == "__main__":
    main()
