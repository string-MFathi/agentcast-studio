"""RefChannel Live Watcher (@example_channel): yt-dlp auto-captions / audio chunking + FreeLLMAPI analysis."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import yaml
from dotenv import load_dotenv

load_dotenv()


def _ffmpeg_bin() -> str:
    local = Path("bin/ffmpeg")
    return str(local.resolve()) if local.exists() else (shutil.which("ffmpeg") or "ffmpeg")


def _clean_vtt(vtt_text: str) -> str:
    lines = []
    seen_recent: List[str] = []
    for raw in vtt_text.splitlines():
        s = raw.strip()
        if not s or s.startswith("WEBVTT") or s.startswith("Kind:") or s.startswith("Language:") or "-->" in s:
            continue
        s = re.sub(r"<[^>]+>", "", s).strip()
        if not s or s.isdigit():
            continue
        if s not in seen_recent[-3:]:
            lines.append(s)
            seen_recent.append(s)
    return " ".join(lines)


class ReferenceChannelWatcher:
    def __init__(self) -> None:
        cfg_p = Path("config/sources.yaml")
        cfg = yaml.safe_load(cfg_p.read_text(encoding="utf-8")) if cfg_p.exists() else {}
        s_cfg = cfg.get("reference_channel_source", {})
        self.channel_url = s_cfg.get("channel_url", "https://www.youtube.com/@example_channel").rstrip("/")
        self.chunk_minutes = int(s_cfg.get("chunk_minutes", 10))
        self.max_chunks = int(s_cfg.get("max_audio_chunks", 6))
        self.cache_dir = Path("data/reference_channel_cache")
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        self.base_url = os.getenv("FREELM_BASE_URL", "http://localhost:3001/v1").rstrip("/")
        self.api_key = os.getenv("FREELM_API_KEY", "free")
        self.headers = {"Authorization": f"Bearer {self.api_key}"}

    def fetch_latest_video_meta(self) -> Optional[Dict[str, Any]]:
        for tab in ("/streams", "/videos"):
            url = f"{self.channel_url}{tab}"
            cmd = [
                "yt-dlp", "--flat-playlist", "--playlist-end", "3",
                "--dump-single-json", "--no-warnings", url,
            ]
            try:
                out = subprocess.check_output(cmd, text=True, stderr=subprocess.DEVNULL, timeout=35)
                data = json.loads(out)
                for e in (data.get("entries") or []):
                    if not e or not e.get("id") or e.get("live_status") == "is_live":
                        continue
                    vid = e["id"]
                    return {
                        "video_id": vid,
                        "title": e.get("title", ""),
                        "url": f"https://www.youtube.com/watch?v={vid}",
                        "duration_sec": e.get("duration") or 0,
                        "tab": tab,
                    }
            except Exception as exc:
                print(f"  [RefChannel] تنبيه عند فحص {tab}: {str(exc)[:80]}")
        return None

    def _try_download_captions(self, video_url: str, work_dir: Path) -> Optional[str]:
        cmd = [
            "yt-dlp", "--skip-download",
            "--write-auto-sub", "--write-sub",
            "--sub-lang", "ar", "--sub-format", "vtt",
            "-o", str(work_dir / "captions.%(ext)s"),
            "--no-warnings", video_url,
        ]
        try:
            subprocess.run(cmd, timeout=40, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            for vtt in work_dir.glob("captions*.vtt"):
                txt = _clean_vtt(vtt.read_text(encoding="utf-8", errors="ignore"))
                if len(txt) > 150:
                    return txt
        except Exception:
            pass
        return None

    def _transcribe_audio_chunks(self, video_url: str, work_dir: Path) -> Optional[str]:
        audio_tpl = str(work_dir / "audio.%(ext)s")
        cmd = [
            "yt-dlp", "-f", "ba[ext=m4a]/ba", "--extract-audio", "--audio-format", "mp3",
            "--audio-quality", "7", "-o", audio_tpl, "--no-warnings", video_url,
        ]
        try:
            subprocess.run(cmd, check=True, timeout=240, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as exc:
            print(f"  [RefChannel-Audio] فشل تحميل الصوت: {str(exc)[:80]}")
            return None

        src_mp3 = work_dir / "audio.mp3"
        if not src_mp3.exists():
            return None

        chunks_dir = work_dir / "chunks"
        chunks_dir.mkdir(exist_ok=True)
        seg_sec = self.chunk_minutes * 60
        subprocess.run(
            [
                _ffmpeg_bin(), "-y", "-i", str(src_mp3),
                "-f", "segment", "-segment_time", str(seg_sec),
                "-ac", "1", "-ar", "16000", "-b:a", "48k",
                str(chunks_dir / "part_%03d.mp3"),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

        transcripts: List[str] = []
        parts = sorted(chunks_dir.glob("part_*.mp3"))[: self.max_chunks]
        with httpx.Client(timeout=120.0) as client:
            for idx, part in enumerate(parts, 1):
                print(f"  [RefChannel-STT] تفريغ الجزء {idx}/{len(parts)} عبر FreeLLMAPI...")
                try:
                    with part.open("rb") as f:
                        r = client.post(
                            f"{self.base_url}/audio/transcriptions",
                            headers=self.headers,
                            files={"file": (part.name, f, "audio/mpeg")},
                            data={"model": "auto", "language": "ar"},
                        )
                    if r.status_code == 200:
                        t = r.json().get("text", "").strip()
                        if t:
                            transcripts.append(t)
                except Exception as exc:
                    print(f"  [RefChannel-STT] تعذر الجزء {idx}: {str(exc)[:70]}")
        return " ".join(transcripts) if transcripts else None

    def get_transcript(self, meta: Dict[str, Any]) -> Dict[str, Any]:
        vid = meta["video_id"]
        work_dir = self.cache_dir / vid
        work_dir.mkdir(parents=True, exist_ok=True)
        cached_txt = work_dir / "transcript.txt"

        if cached_txt.exists() and cached_txt.stat().st_size > 150:
            return {"text": cached_txt.read_text(encoding="utf-8"), "method": "cache"}

        print(f"  [RefChannel] سحب الترجمة العربية المباشرة للفيديو: {meta['title'][:65]}...")
        txt = self._try_download_captions(meta["url"], work_dir)
        method = "youtube_captions"

        if not txt:
            print("  [RefChannel] لا توجد ترجمة تلقائية — تحميل الصوت وتفريغه عبر FreeLLMAPI...")
            txt = self._transcribe_audio_chunks(meta["url"], work_dir)
            method = "freellmapi_whisper"

        if txt:
            cached_txt.write_text(txt, encoding="utf-8")
        return {"text": txt or "", "method": method}

    def analyze_broadcast(self, meta: Dict[str, Any], transcript: str) -> Dict[str, Any]:
        if not transcript:
            return {"status": "no_transcript", "confirmed_exclusives": [], "comedy_angles": [], "debate_topics": []}

        trimmed = transcript[:28000]
        prompt = (
            f"أنت محلل أخبار قناة «استوديو الأخبار». أمامك تفريغ نصي لآخر لايف للصحفي المصدر المرجعي بعنوان: «{meta['title']}».\n"
            "المطلوب: استخرج بدقة وموضوعية أهم الكواليس والتأكيدات الحصرية عن الأخبار التقنية (مع تجاهل السلامات والمقدمات الطويلة).\n"
            "أعد النتيجة كـ JSON فقط بهذا الشكل:\n"
            "{\n"
            '  "confirmed_exclusives": ["كواليس أو تأكيد 1", "تأكيد 2", "تأكيد 3"],\n'
            '  "transfers_and_board": ["خبر صفقات أو إدارة"],\n'
            '  "team_and_injuries": ["أخبار الفريق والإصابات أو التشكيل"],\n'
            '  "comedy_angles": ["موقف أو تصريح ساخر يصلح للشورت الكوميدي رقم 2"],\n'
            '  "debate_topics": ["سؤال جدلي قوي يصلح لشورت صح ولا غلط رقم 5"]\n'
            "}\n\n"
            "النص المفرّغ:\n" + trimmed
        )
        try:
            with httpx.Client(timeout=90.0) as client:
                r = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={**self.headers, "Content-Type": "application/json"},
                    json={
                        "model": "auto",
                        "temperature": 0.25,
                        "messages": [
                            {"role": "system", "content": "Return valid JSON only in Egyptian Arabic."},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                if r.status_code == 200:
                    raw = r.json()["choices"][0]["message"]["content"]
                    m = re.search(r"\{[\s\S]*\}", raw)
                    if m:
                        parsed = json.loads(m.group(0))
                        parsed["status"] = "ok"
                        return parsed
                else:
                    print(f"  [RefChannel-LLM] كود استجابة {r.status_code} — تأكد من FREELM_API_KEY في .env")
        except Exception as exc:
            print(f"  [RefChannel-LLM] تنبيه: {str(exc)[:90]}")

        return {"status": "llm_fallback", "confirmed_exclusives": [], "raw_excerpt": trimmed[:500]}
