"""Explainer V4 Audio Studio: Locked English Neural Voice + Smart Chunking + Word Timings + BGM."""
from __future__ import annotations

import asyncio
import inspect
import json
import re
import shutil
import subprocess
import time
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent.parent

PLAYLIST_VOICES = {
    "what_if": ("en-US-AndrewMultilingualNeural", "+2%", "+0Hz"),
    "drawn_simply": ("en-US-AndrewMultilingualNeural", "+4%", "+0Hz"),
    "strange_but_true": ("en-US-AndrewMultilingualNeural", "-2%", "+0Hz"),
}

VOICE_FALLBACK_CHAIN = {
    "drawn_simply": [
        "en-US-AndrewMultilingualNeural",
        "en-US-AndrewNeural",
        "en-US-ChristopherNeural",
        "en-US-GuyNeural",
    ],
    "strange_but_true": [
        "en-US-AndrewMultilingualNeural",
        "en-US-ChristopherNeural",
        "en-US-AndrewNeural",
        "en-US-GuyNeural",
    ],
    "what_if": [
        "en-US-AndrewMultilingualNeural",
        "en-US-AndrewNeural",
        "en-US-BrianMultilingualNeural",
        "en-US-ChristopherNeural",
    ],
}


def find_ffmpeg() -> str:
    for cand in (
        shutil.which("ffmpeg"),
        str(ROOT / "bin/ffmpeg"),
        "/opt/homebrew/bin/ffmpeg",
        "/usr/local/bin/ffmpeg",
    ):
        if cand and Path(cand).exists():
            return str(cand)
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and Path(exe).exists():
            return str(exe)
    except Exception:
        pass
    raise RuntimeError("تعذر العثور على ffmpeg. نفّذ: pip install imageio-ffmpeg")


def measure_media_duration(media_path: Path) -> float:
    ffmpeg_bin = find_ffmpeg()
    res = subprocess.run([ffmpeg_bin, "-i", str(media_path)], text=True, encoding="utf-8", errors="replace", capture_output=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
    if not m:
        return 12.0
    hh, mm, ss = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return max(2.5, hh * 3600 + mm * 60 + ss)


def _sanitize_tts_text(text: str) -> str:
    s = str(text or "")
    repls = {
        "∞": " infinity ",
        "π": " pi ",
        "≈": " approximately ",
        "≠": " not equal to ",
        "≤": " less than or equal to ",
        "≥": " greater than or equal to ",
        "±": " plus or minus ",
        "×": " times ",
        "÷": " divided by ",
        "−": " minus ",
        "√": " square root of ",
        "²": " squared ",
        "³": " cubed ",
        "°": " degrees ",
        "—": ", ",
        "–": ", ",
        "…": "...",
        "“": '"',
        "”": '"',
        "‘": "'",
        "’": "'",
        "&": " and ",
        "<": " less than ",
        ">": " greater than ",
        "*": "",
        "_": " ",
        "`": "",
        "#": " number ",
        "%": " percent ",
    }
    for k, v in repls.items():
        s = s.replace(k, v)
    # Strip any remaining non-ASCII symbols that can crash Edge-TTS SSML
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = re.sub(r"[\x00-\x1f\x7f]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s or "Stay curious."


def _fallback_word_timings(text: str, duration_sec: float) -> List[Dict[str, Any]]:
    words = [w for w in text.split() if w.strip()]
    if not words:
        return []
    weights = [max(2, len(re.sub(r"[^A-Za-z0-9]", "", w))) for w in words]
    total_w = float(sum(weights)) or 1.0
    t = 0.0
    out: List[Dict[str, Any]] = []
    for w, wt in zip(words, weights):
        dur = duration_sec * (wt / total_w)
        out.append({"type": "WordBoundary", "start": round(t, 3), "end": round(t + dur, 3), "text": w})
        t += dur
    return out


def _resolve_episode_lock_file(out_mp3: Path) -> Path:
    cur = out_mp3.parent
    for _ in range(4):
        if (cur / "episode_script.json").exists():
            return cur / ".explainer_voice_lock"
        if cur.parent == cur:
            break
        cur = cur.parent
    return out_mp3.parent / ".explainer_voice_lock"


async def _edge_tts_stream_with_timings(
    text: str,
    out_mp3: Path,
    voice: str,
    rate: str = "+0%",
    pitch: str = "+0Hz",
    boundary: Optional[str] = "WordBoundary",
) -> List[Dict[str, Any]]:
    import edge_tts

    kwargs: Dict[str, Any] = {"text": text, "voice": voice}
    if rate and rate != "+0%":
        kwargs["rate"] = rate
    if pitch and pitch != "+0Hz":
        kwargs["pitch"] = pitch
    if boundary:
        try:
            sig = inspect.signature(edge_tts.Communicate.__init__)
            if "boundary" in sig.parameters:
                kwargs["boundary"] = boundary
        except Exception:
            pass

    comm = edge_tts.Communicate(**kwargs)
    timings: List[Dict[str, Any]] = []
    tmp_mp3 = out_mp3.with_suffix(".tmp.mp3")
    try:
        with open(tmp_mp3, "wb") as f:
            async for chunk in comm.stream():
                ctype = chunk.get("type")
                if ctype == "audio":
                    f.write(chunk["data"])
                elif ctype in ("WordBoundary", "SentenceBoundary"):
                    st = float(chunk.get("offset", 0)) / 10_000_000.0
                    du = float(chunk.get("duration", 0)) / 10_000_000.0
                    txt = str(chunk.get("text") or "").strip()
                    if txt:
                        timings.append(
                            {"type": ctype, "start": round(st, 3), "end": round(st + du, 3), "text": txt}
                        )
        if tmp_mp3.exists() and tmp_mp3.stat().st_size > 1024:
            tmp_mp3.replace(out_mp3)
            return timings
    finally:
        tmp_mp3.unlink(missing_ok=True)
    raise RuntimeError("Empty audio received from edge-tts")


def _split_text_chunks(text: str, max_chars: int = 300) -> List[str]:
    if len(text) <= max_chars:
        return [text]
    sents = re.split(r"(?<=[.!?])\s+", text)
    chunks: List[str] = []
    cur = ""
    for s in sents:
        s = s.strip()
        if not s:
            continue
        if len(s) > max_chars:
            # Break very long sentence on commas/spaces
            words = s.split()
            sub = ""
            for w in words:
                if sub and len(sub) + len(w) + 1 > max_chars:
                    chunks.append(sub.strip())
                    sub = w
                else:
                    sub = f"{sub} {w}".strip()
            if sub:
                if cur:
                    chunks.append(cur.strip())
                    cur = ""
                chunks.append(sub.strip())
            continue
        if cur and len(cur) + len(s) + 1 > max_chars:
            chunks.append(cur.strip())
            cur = s
        else:
            cur = f"{cur} {s}".strip()
    if cur:
        chunks.append(cur.strip())
    return chunks or [text]


_TWIN_VOICE_FALLBACK: Dict[str, str] = {
    "en-US-AndrewMultilingualNeural": "en-US-AndrewNeural",
    "en-US-BrianMultilingualNeural": "en-US-BrianNeural",
    "en-US-EmmaMultilingualNeural": "en-US-EmmaNeural",
}


def _synthesize_single_chunk(
    text: str, out_mp3: Path, voice_candidates: List[str], rate: str, pitch: str, lock_file: Path
) -> Tuple[float, List[Dict[str, Any]], str]:
    locked = lock_file.read_text(encoding="utf-8").strip() if lock_file.exists() else ""
    ordered_voices: List[str] = []
    if locked:
        ordered_voices.append(locked)
        twin = _TWIN_VOICE_FALLBACK.get(locked)
        if twin and twin not in ordered_voices:
            ordered_voices.append(twin)
    for vc in voice_candidates:
        if vc not in ordered_voices:
            ordered_voices.append(vc)
        twin = _TWIN_VOICE_FALLBACK.get(vc)
        if twin and twin not in ordered_voices:
            ordered_voices.append(twin)

    plain_text = " ".join(
        ch if (ch.isalnum() or ch in " .,?!'-") else " " for ch in text
    )
    plain_text = " ".join(plain_text.split()) or text

    last_err = ""
    for v_idx, v_name in enumerate(ordered_voices):
        if v_idx == 0:
            strategies = [
                (text, rate, pitch, "WordBoundary", 2.0),
                (text, rate, "+0Hz", "SentenceBoundary", 4.0),
                (text, "+0%", "+0Hz", None, 7.0),
                (plain_text, rate, "+0Hz", None, 10.0),
                (plain_text, "+0%", "+0Hz", None, 3.0),
            ]
        else:
            print(f"  [VoiceRecovery] Switching chunk fallback -> {v_name} after primary error: {last_err[:100]}", flush=True)
            strategies = [
                (text, rate, pitch, "WordBoundary", 2.0),
                (plain_text, rate, "+0Hz", "SentenceBoundary", 4.0),
                (plain_text, "+0%", "+0Hz", None, 2.0),
            ]
        for st_txt, st_rate, st_pitch, st_bnd, wait_s in strategies:
            try:
                timings = asyncio.run(_edge_tts_stream_with_timings(st_txt, out_mp3, v_name, st_rate, st_pitch, st_bnd))
                if out_mp3.exists() and out_mp3.stat().st_size > 1024:
                    dur = measure_media_duration(out_mp3)
                    if not timings:
                        timings = _fallback_word_timings(st_txt, dur)
                    if not locked:
                        try:
                            lock_file.write_text(v_name, encoding="utf-8")
                        except Exception:
                            pass
                    try:
                        from src.core.quota_guard import quota_guard
                        quota_guard.consume("edge_tts", units=1)
                    except Exception:
                        pass
                    return dur, timings, v_name
            except Exception as exc:
                last_err = f"[{v_name}] {str(exc)[:160]}"
                time.sleep(wait_s)

    # Emergency offline local TTS fallback (Piper / macOS say) if Microsoft Edge-TTS is completely unreachable
    if os.getenv("AGENTCAST_ALLOW_LOCAL_TTS_FALLBACK", "1") == "1":
        try:
            from src.core.provider_gateway import _synthesize_local_offline_tts
            from src.core.quota_guard import quota_guard
            _, local_prov = _synthesize_local_offline_tts(plain_text, out_mp3, lang="en")
            if out_mp3.exists() and out_mp3.stat().st_size > 1024:
                dur = measure_media_duration(out_mp3)
                quota_guard.consume("local_tts", units=1)
                print(f"  [VoiceRecovery] All Edge-TTS voices failed -> recovered via {local_prov}", flush=True)
                return dur, _fallback_word_timings(plain_text, dur), local_prov
        except Exception as local_exc:
            last_err = f"{last_err} | local_tts={str(local_exc)[:90]}"

    raise RuntimeError(f"فشل توليد الصوت الموحّد ({ordered_voices[0]}) بعد عدة محاولات: {last_err}")


def synthesize_english_scene_audio_with_timings(
    text: str, out_mp3: Path, playlist_key: str = "what_if"
) -> Tuple[Path, float, List[Dict[str, Any]]]:
    """Generates locked narrator voice + exact word-boundary timestamps cached alongside the MP3."""
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    timings_p = out_mp3.with_suffix(".timings.json")
    clean_text = _sanitize_tts_text(text)

    if out_mp3.exists() and out_mp3.stat().st_size > 2048 and timings_p.exists():
        try:
            cached_t = json.loads(timings_p.read_text(encoding="utf-8"))
            if isinstance(cached_t, list):
                return out_mp3, measure_media_duration(out_mp3), cached_t
        except Exception:
            pass

    base_voice, rate, pitch = PLAYLIST_VOICES.get(playlist_key, PLAYLIST_VOICES["what_if"])
    chain = list(VOICE_FALLBACK_CHAIN.get(playlist_key, [base_voice, "en-US-AndrewNeural", "en-US-ChristopherNeural"]))
    if base_voice not in chain:
        chain.insert(0, base_voice)

    lock_file = _resolve_episode_lock_file(out_mp3)
    chunks = _split_text_chunks(clean_text, max_chars=300)

    if len(chunks) == 1:
        dur, timings, _used_v = _synthesize_single_chunk(chunks[0], out_mp3, chain, rate, pitch, lock_file)
        timings_p.write_text(json.dumps(timings, ensure_ascii=False), encoding="utf-8")
        return out_mp3, dur, timings

    ffmpeg_bin = find_ffmpeg()
    part_files: List[Path] = []
    all_timings: List[Dict[str, Any]] = []
    offset_sec = 0.0
    try:
        for idx, ch in enumerate(chunks, 1):
            part_mp3 = out_mp3.with_name(f"{out_mp3.stem}_p{idx:02d}.mp3")
            cdur, ctimings, _used_v = _synthesize_single_chunk(ch, part_mp3, chain, rate, pitch, lock_file)
            for t in ctimings:
                all_timings.append({
                    **t,
                    "start": round(float(t["start"]) + offset_sec, 3),
                    "end": round(float(t["end"]) + offset_sec, 3),
                })
            offset_sec += cdur
            part_files.append(part_mp3)

        list_txt = out_mp3.with_name(f"{out_mp3.stem}_parts.txt")
        list_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in part_files) + "\n", encoding="utf-8")
        res = subprocess.run(
            [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(list_txt), "-c:a", "libmp3lame", "-b:a", "192k", str(out_mp3)],
            text=True, encoding="utf-8", errors="replace", capture_output=True,
        )
        list_txt.unlink(missing_ok=True)
        if res.returncode != 0 or not out_mp3.exists():
            raise RuntimeError(f"Audio chunk concat failed: {(res.stderr or '')[-220:]}")
    finally:
        for p in part_files:
            p.unlink(missing_ok=True)

    final_dur = measure_media_duration(out_mp3)
    timings_p.write_text(json.dumps(all_timings, ensure_ascii=False), encoding="utf-8")
    return out_mp3, final_dur, all_timings


def synthesize_english_scene_audio(text: str, out_mp3: Path, playlist_key: str = "what_if") -> Tuple[Path, float]:
    mp3_p, dur, _ = synthesize_english_scene_audio_with_timings(text, out_mp3, playlist_key=playlist_key)
    return mp3_p, dur


def generate_playlist_bgm(duration_sec: float, playlist_key: str, out_m4a: Path) -> Path:
    """Synthesizes a soft, copyright-free ambient synth pad tailored to each Explainer playlist."""
    ffmpeg_bin = find_ffmpeg()
    dur = max(5.0, float(duration_sec) + 1.2)
    fade_out_st = max(0.5, dur - 3.5)

    if playlist_key == "drawn_simply":
        expr = (
            "0.16*sin(2*PI*130.81*t)*(0.72+0.28*sin(2*PI*0.16*t))"
            "+0.13*sin(2*PI*196.00*t)*(0.70+0.30*sin(2*PI*0.11*t))"
            "+0.10*sin(2*PI*246.94*t)*(0.68+0.32*sin(2*PI*0.09*t))"
            "+0.07*sin(2*PI*329.63*t)*(0.60+0.40*sin(2*PI*0.07*t))"
        )
        lp = 520
    elif playlist_key == "strange_but_true":
        expr = (
            "0.22*sin(2*PI*73.42*t)*(0.75+0.25*sin(2*PI*0.08*t))"
            "+0.15*sin(2*PI*110.00*t)*(0.70+0.30*sin(2*PI*0.11*t))"
            "+0.11*sin(2*PI*174.61*t)*(0.65+0.35*sin(2*PI*0.06*t))"
            "+0.06*sin(2*PI*220.40*t)*(0.60+0.40*sin(2*PI*0.05*t))"
        )
        lp = 360
    else:
        expr = (
            "0.19*sin(2*PI*110.00*t)*(0.72+0.28*sin(2*PI*0.13*t))"
            "+0.14*sin(2*PI*164.81*t)*(0.70+0.30*sin(2*PI*0.09*t))"
            "+0.11*sin(2*PI*246.94*t)*(0.68+0.32*sin(2*PI*0.07*t))"
            "+0.09*sin(2*PI*261.63*t)*(0.62+0.38*sin(2*PI*0.05*t))"
        )
        lp = 440

    cmd = [
        ffmpeg_bin, "-y",
        "-f", "lavfi",
        "-i", f"aevalsrc={expr}:s=44100:d={dur:.2f}",
        "-af", f"aformat=channel_layouts=stereo,lowpass=f={lp},aecho=0.8:0.88:55:0.32,afade=t=in:st=0:d=2.2,afade=t=out:st={fade_out_st:.2f}:d=3.2",
        "-c:a", "aac", "-b:a", "128k",
        str(out_m4a),
    ]
    res = subprocess.run(cmd, text=True, encoding="utf-8", errors="replace", capture_output=True)
    if res.returncode != 0 or not out_m4a.exists():
        raise RuntimeError(f"BGM synthesis failed: {(res.stderr or '')[-240:]}")
    return out_m4a
