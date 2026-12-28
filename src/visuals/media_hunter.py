"""AgentCast Newsroom Autonomous Media Hunter (YouTube Clips + Web/Social Photos + LLM Visual Director).

For every narration beat:
  1. Uses FreeLLMAPI to decide the ideal visual type (photo vs. youtube_clip) and exact Arabic/English search queries.
  2. Searches YouTube via yt-dlp (`ytsearch5:`) and downloads ONLY a fast 10-second slice (`--download-sections`) for goals/highlights/fans.
  3. Searches Web & Social images via DuckDuckGo + Bing Images fallback for portraits, news, and archival photos.
  4. Caches all assets in data/media_cache/ and avoids repeating the same asset across consecutive beats.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import httpx
from dotenv import load_dotenv
from PIL import Image

from src.voice.newsroom_voice import get_ffmpeg_bin

load_dotenv(dotenv_path=Path(".env"))

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}



def _norm_ar(s: str) -> str:
    return (s or "").lower().replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ة", "ه").replace("ى", "ي")

def _slug_hash(text: str) -> str:
    return hashlib.md5(text.encode("utf-8", errors="ignore")).hexdigest()[:10]


class NewsroomMediaHunter:
    def __init__(self) -> None:
        self.ffmpeg = get_ffmpeg_bin()
        self.base_url = os.getenv("FREELM_BASE_URL", "http://localhost:3001/v1").rstrip("/")
        self.api_key = os.getenv("FREELM_API_KEY", "free")
        self.cache_dir = Path("data/media_cache")
        self.img_cache = self.cache_dir / "images"
        self.vid_cache = self.cache_dir / "videos"
        self.img_cache.mkdir(parents=True, exist_ok=True)
        self.vid_cache.mkdir(parents=True, exist_ok=True)
        self.used_urls: Set[str] = set()

    # ------------------------------------------------------------------
    # A) LLM Visual Director: turns any Arabic script line into smart search queries
    # ------------------------------------------------------------------
    def plan_visual_for_beat(self, narration_ar: str, topic_context: str = "الأخبار التقنية") -> Dict[str, Any]:
        fallback = {
            "media_type": "video" if any(k in narration_ar for k in ("هدف", "أهداف", "مباراة", "جمهور", "مدرج", "ملعب", "لقطة", "حكاية")) else "photo",
            "youtube_query": f"{topic_context} {narration_ar[:35]}",
            "image_query": f"{topic_context} {narration_ar[:30]}",
        }
        prompt = (
            f"أنت مخرج بصري ومونتير لقناة «استوديو الأخبار».\n"
            f"السياق العام: {topic_context}\n"
            f"الجملة المنطوقة الآن في الفيديو: «{narration_ar}»\n"
            "المطلوب: حدد أنسب نوع ميديا يظهر على الشاشة أثناء نطق هذه الجملة بالضبط:\n"
            "- اختر `photo` لو الجملة بتعرّف بشخصية/لاعب/مسؤول أو خبر محدد محتاج صورة واضحة.\n"
            "- اختر `video` لو الجملة بتتكلم عن أهداف، مهارات، لقطات مؤثرة، تدريبات، أو جمهور في المدرجات.\n"
            "واكتب جملة بحث دقيقة جداً لليوتيوب وجملة بحث دقيقة جداً للصور (بالعربي عشان الكرة المصرية).\n"
            'أعد JSON فقط: {"media_type": "photo|video", "youtube_query": "...", "image_query": "..."}'
        )
        try:
            with httpx.Client(timeout=25.0) as client:
                r = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json={
                        "model": "auto",
                        "temperature": 0.2,
                        "messages": [
                            {"role": "system", "content": "Return strict JSON only."},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                if r.status_code == 200:
                    m = re.search(r"\{[\s\S]*\}", r.json()["choices"][0]["message"]["content"])
                    if m:
                        parsed = json.loads(m.group(0))
                        if parsed.get("image_query") or parsed.get("youtube_query"):
                            return parsed
        except Exception:
            pass
        return fallback

    # ------------------------------------------------------------------
    # B) Web & Social Image Search (DuckDuckGo + Bing Images Fallback)
    # ------------------------------------------------------------------
    def _search_ddg_images(self, query: str, limit: int = 8) -> List[str]:
        urls: List[str] = []
        try:
            try:
                from ddgs import DDGS
            except ImportError:
                from duckduckgo_search import DDGS
            with DDGS() as ddgs:
                for row in ddgs.images(query, max_results=limit):
                    u = row.get("image") or row.get("thumbnail")
                    if u and u not in self.used_urls:
                        urls.append(u)
        except Exception as exc:
            print(f"  [DDG-Img] تنبيه: {str(exc)[:65]}")
        return urls

    def _search_bing_images(self, query: str, limit: int = 10) -> List[str]:
        """Direct zero-key Bing Images HTML parser — very strong for Arabic/Egyptian football photos."""
        urls: List[str] = []
        try:
            q = urllib.parse.quote(query)
            url = f"https://www.bing.com/images/search?q={q}&form=HDRSC2&first=1"
            with httpx.Client(timeout=15.0, follow_redirects=True, headers=HEADERS) as client:
                r = client.get(url)
                if r.status_code == 200:
                    # Bing embeds original image URLs in murl&quot;:&quot;https://...
                    matches = re.findall(r'murl&quot;:&quot;(https?://[^&]+?)&quot;', r.text)
                    for u in matches:
                        u_clean = u.replace("\\/", "/")
                        if u_clean not in self.used_urls and not u_clean.lower().endswith((".svg", ".gif")):
                            urls.append(u_clean)
                            if len(urls) >= limit:
                                break
        except Exception as exc:
            print(f"  [Bing-Img] تنبيه: {str(exc)[:65]}")
        return urls



    def _verify_image_relevance(self, img_path: Path, expected_subject: str) -> bool:
        """Strictly rejects off-topic/random images (non-sports portraits, fashion, ads, or rival teams)."""
        try:
            import base64
            with Image.open(img_path) as im:
                thumb = im.convert("RGB").resize((512, 512), Image.Resampling.LANCZOS)
                tmp_p = img_path.with_suffix(".vcheck.jpg")
                thumb.save(tmp_p, quality=82)
            b64 = base64.b64encode(tmp_p.read_bytes()).decode("ascii")
            tmp_p.unlink(missing_ok=True)

            prompt = (
                "أنت مراجع جودة بصرية صارم لقناة «استوديو الأخبار».\n"
                f"الموضوع المطلوب الآن: «{expected_subject}».\n"
                "أجب بـ YES فقط إذا كانت الصورة تُظهر بوضوح لاعباً أو فريق كرة قدم أو ملعباً أو شعاراً/حدثاً رياضياً متوافقاً مع غرفة الأخبار والموضوع المطلوب.\n"
                "أجب بـ NO فوراً إذا كانت الصورة: بورتريه شخص عشوائي أو موديل أو أزياء أو مكياج، أو إعلان عشوائي، أو قميص/شعار فريق منافس غير غرفة الأخبار، أو لقطة غير واضحة/عشوائية."
            )
            with httpx.Client(timeout=20.0) as client:
                r = client.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json={
                        "model": "auto",
                        "temperature": 0.0,
                        "messages": [
                            {
                                "role": "user",
                                "content": [
                                    {"type": "text", "text": prompt},
                                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                                ],
                            }
                        ],
                    },
                )
                if r.status_code == 200:
                    ans = (r.json().get("choices", [{}])[0].get("message", {}).get("content") or "").strip().upper()
                    return ans.startswith("YES")
        except Exception:
            pass
        return False

    def fetch_web_photo(self, query: str) -> Optional[Path]:
        """Downloads a verified, high-resolution, non-corrupt real photo matching the query."""
        out_jpg = self.img_cache / f"img_{_slug_hash(query)}_{len(self.used_urls)}.jpg"
        candidate_urls = self._search_bing_images(query, limit=8) + self._search_ddg_images(query, limit=6)

        with httpx.Client(timeout=14.0, follow_redirects=True, headers=HEADERS) as client:
            for u in candidate_urls:
                if u in self.used_urls:
                    continue
                try:
                    r = client.get(u)
                    if r.status_code != 200 or len(r.content) < 12000:
                        continue
                    tmp = out_jpg.with_suffix(".tmp")
                    tmp.write_bytes(r.content)
                    with Image.open(tmp) as im:
                        w, h = im.size
                        if w < 300 or h < 220:
                            tmp.unlink(missing_ok=True)
                            continue
                        im.convert("RGB").save(out_jpg, quality=92)
                    tmp.unlink(missing_ok=True)
                    if not self._verify_image_relevance(out_jpg, query):
                        out_jpg.unlink(missing_ok=True)
                        continue
                    self.used_urls.add(u)
                    print(f"  📸 [صورة مؤكدة] ({w}x{h}) لـ «{query[:40]}»")
                    return out_jpg
                except Exception:
                    continue
        return None

    # ------------------------------------------------------------------
    # C) YouTube Archival & Goal Clip Hunter (Fast 10s Slice via yt-dlp)
    # ------------------------------------------------------------------
    def fetch_youtube_clip(self, query: str, clip_seconds: int = 10, required_keywords: Optional[List[str]] = None) -> Optional[Path]:
        """Searches YouTube via yt-dlp and downloads ONLY a fast 10-second slice from the best matching video."""
        out_mp4 = self.vid_cache / f"yt_{_slug_hash(query)}.mp4"
        if out_mp4.exists() and out_mp4.stat().st_size > 80000:
            return out_mp4

        try:
            # Step 1: Fast metadata search (top 4 results)
            meta_out = subprocess.check_output(
                [
                    "yt-dlp", "--flat-playlist", "--dump-single-json",
                    "--no-warnings", f"ytsearch4:{query}",
                ],
                text=True, stderr=subprocess.DEVNULL, timeout=25,
            )
            entries = json.loads(meta_out).get("entries") or []
            chosen = None
            for e in entries:
                vid = e.get("id")
                dur = e.get("duration") or 0
                title_l = str(e.get("title") or "").lower()
                if not vid or f"yt:{vid}" in self.used_urls:
                    continue
                if any(bad in title_l for bad in ("intro", "مقدمة", "تجميع", "compilation")):
                    continue
                if required_keywords and not any(_norm_ar(k) in _norm_ar(title_l) for k in required_keywords if k):
                    continue
                if 12 <= dur <= 900 or dur == 0:
                    chosen = e
                    break
            if not chosen and entries:
                chosen = entries[0]
            if not chosen or not chosen.get("id"):
                return None

            vid = chosen["id"]
            vid_url = f"https://www.youtube.com/watch?v={vid}"
            dur = int(chosen.get("duration") or 60)
            # Pick an action-rich middle slice (skip first 12s intro when video > 40s)
            start_s = 15 if dur > 45 else (5 if dur > 20 else 0)
            end_s = min(dur, start_s + clip_seconds) if dur > 0 else (start_s + clip_seconds)

            print(f"  🎬 [يوتيوب] سحب {end_s - start_s} ثواني من: «{str(chosen.get('title',''))[:55]}»...")
            cmd = [
                "yt-dlp",
                "-f", "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/best[height<=720][ext=mp4]/best",
                "--download-sections", f"*{start_s}-{end_s}",
                "--force-keyframes-at-cuts",
                "--merge-output-format", "mp4",
                "--ffmpeg-location", str(Path(self.ffmpeg).parent),
                "--no-warnings",
                "-o", str(out_mp4),
                vid_url,
            ]
            subprocess.run(cmd, timeout=65, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if out_mp4.exists() and out_mp4.stat().st_size > 50000:
                self.used_urls.add(f"yt:{vid}")
                return out_mp4
        except Exception as exc:
            print(f"  [YouTube-Hunter] تنبيه: {str(exc)[:75]}")
        return None

    # ------------------------------------------------------------------
    # D) Unified Context-Aware Fetcher (Called by Shorts & Documentary Factories)
    # ------------------------------------------------------------------
    def hunt_for_beat(
        self,
        narration_ar: str,
        topic_context: str = "الأخبار التقنية",
        prefer_video: Optional[bool] = None,
        required_keywords: Optional[List[str]] = None,
    ) -> Optional[Path]:
        plan = self.plan_visual_for_beat(narration_ar, topic_context=topic_context)
        want_video = prefer_video if prefer_video is not None else (plan.get("media_type") == "video")
        yt_q = plan.get("youtube_query") or f"{topic_context} {narration_ar[:30]}"
        img_q = plan.get("image_query") or f"{topic_context} {narration_ar[:30]}"

        if want_video:
            clip = self.fetch_youtube_clip(yt_q, clip_seconds=10, required_keywords=required_keywords)
            if clip:
                return clip
            # Fallback to real web photo if YouTube slice failed
            return self.fetch_web_photo(img_q)
        else:
            photo = self.fetch_web_photo(img_q)
            if photo:
                return photo
            return self.fetch_youtube_clip(yt_q, clip_seconds=10, required_keywords=required_keywords)