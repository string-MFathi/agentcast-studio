"""Fail-Closed Visual Curator v2 (YouTube + Facebook + Full Goals + Solo-Camera Interview + Guaranteed Photos)."""
from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote_plus

import httpx
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.longform.strict_media_hunter import (
    BROWSER_HEADERS,
    WIKI_HEADERS,
    _download_verify_photo,
    _fetch_press_og_photos,
    _fetch_strict_bing_photos,
    _fetch_wiki_official_images,
    _norm,
    _probe_video,
    matches_legend_strict,
)

load_dotenv(".env", override=True)

ROSTER_PATH = Path("config/series_roster.json")
SEEDS_PATH = Path("data/episode_seed_urls.json")
OUT_ROOT = Path("output/longform")

THIRD_PARTY_TALK_MARKERS = (
    "عزاء", "جنازة", "تشييع", "ماذا طلب", "ماذا قال", "يكشف سر", "يروي قصة",
    "يتحدث عن الراحل", "شاهد بكاء", "انهيار", "رثاء", "dream art",
)


def _bin(name: str) -> str:
    lb = Path("bin") / name
    return str(lb.resolve()) if lb.exists() else (shutil.which(name) or name)


def _ffmpeg_dir(ffmpeg_bin: str) -> str:
    return str(Path(ffmpeg_bin).resolve().parent)


def _sha1(path: Path) -> str:
    h = hashlib.sha1()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()[:16]


def _extract_json_obj(raw_txt: str) -> Optional[Dict[str, Any]]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw_txt or "").strip(), flags=re.I)
    i0, i1 = cleaned.find("{"), cleaned.rfind("}")
    if i0 == -1 or i1 <= i0:
        return None
    try:
        return json.loads(cleaned[i0 : i1 + 1], strict=False)
    except Exception:
        try:
            return json.loads(re.sub(r",\s*([}\]])", r"\1", cleaned[i0 : i1 + 1]), strict=False)
        except Exception:
            return None


def _parse_era_start_year(era_str: str) -> int:
    m = re.search(r"(19\d\d|20\d\d)", era_str or "")
    return int(m.group(1)) if m else 1990


def is_third_party_talking_about_legend(title: str, legend: Dict[str, Any]) -> bool:
    """Blocks titles like 'عادل هيكل: حمادة إمام جاب فيا جون' or 'ماذا طلب سمير زاهر لحمادة إمام'."""
    nt = _norm(title)
    if any(_norm(bad) in nt for bad in THIRD_PARTY_TALK_MARKERS):
        return True
    # Pattern: "<Another Person>: ... <Legend Name>"
    if ":" in title:
        prefix = title.split(":", 1)[0].strip()
        if 4 <= len(prefix) <= 34 and not matches_legend_strict(prefix, legend):
            # Allow known TV show/segment prefixes (e.g., "المباراة التاريخية", "لقاء نادر", "شاهد")
            safe_prefixes = ("لقاء", "حوار", "اهداف", "أهداف", "مهارات", "قصه", "قصة", "وثائقي", "المباراه", "المباراة", "تقرير", "ذكرى", "ذكري", "مروا من هنا")
            if not any(_norm(sp) in _norm(prefix) for sp in safe_prefixes):
                return True
    return False


def _build_era_rubric(legend: Dict[str, Any]) -> str:
    start_y = _parse_era_start_year(legend.get("era", ""))
    guard = legend.get("identity_guard") or {}
    forb = ", ".join((guard.get("forbidden") or [])[:8])
    if start_y < 1980:
        era_rule = (
            f"The player played in the {legend['era']} era (1950s-1970s). "
            "Match/goal footage MUST look genuinely vintage (black-and-white Maspero archive OR grainy 1960s/1970s retro film with classic plain shirts, NO modern sponsors). "
            "REJECT any modern color HD football match or modern jerseys with sponsors (Vodafone, McDonald's, Etisalat, WE). "
            "TV interviews where the ELDERLY legend himself is on screen ARE VALID (tv_interview_older), ONLY if the person shown IS genuinely him (NOT another footballer/official/host talking about him)."
        )
    elif start_y < 1995:
        era_rule = (
            f"The player played in the {legend['era']} era (1980s-1990s). "
            "Match footage must look like 1980s/1990s archive (SD/VHS, retro kits). Reject 2020s HD matches or third-party speakers."
        )
    else:
        era_rule = (
            f"The player played in the {legend['era']} era. "
            "Goals, match clips, and interviews must genuinely feature this legend himself, rejecting unrelated speakers or heavy news clutter."
        )
    return (
        f"TARGET LEGEND: {legend['name_ar']} ({legend['name_en']}), nickname «{legend.get('nickname', '')}», Newsroom era: {legend.get('era', '')}.\n"
        f"FORBIDDEN LOOKALIKES / NEVER ACCEPT: {forb}.\n"
        f"ERA RULE: {era_rule}"
    )


def discover_gemini_vision_models(gem_key: str) -> List[str]:
    if not gem_key:
        return []
    found: List[str] = []
    try:
        r = httpx.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={gem_key}", timeout=12.0)
        if r.status_code == 200:
            for m in (r.json().get("models") or []):
                name = str(m.get("name") or "").replace("models/", "")
                methods = m.get("supportedGenerationMethods") or []
                low = name.lower()
                if "generateContent" not in methods:
                    continue
                if any(bad in low for bad in ("tts", "embedding", "imagen", "veo", "aqa", "robotics", "computer-use", "flash-lite")):
                    continue
                if "gemini" in low:
                    found.append(name)
    except Exception:
        pass
    preferred = [
        "gemini-2.0-flash",
        "gemini-2.5-flash",
        "gemini-flash-latest",
        "gemini-2.0-flash-lite",
        "gemini-1.5-flash",
        "gemini-2.5-pro",
    ]
    return ([p for p in preferred if p in found] + [x for x in found if x not in preferred])[:6]


# ---------------------------------------------------------------------------
# 1) SCENE-AWARE ATOMIC CLIP SLICING (Mode-Aware: full_goals vs solo_interview vs archive)
# ---------------------------------------------------------------------------
def detect_scene_boundaries(video_path: Path, total_dur: float, mode: str = "archive") -> List[Tuple[float, float]]:
    cuts: List[float] = [0.0]
    used_psd = False
    thresh = 24.0 if mode in ("full_goals", "solo_legend_interview") else 28.0
    min_frames = 18 if mode == "full_goals" else 24

    try:
        from scenedetect import ContentDetector, SceneManager, open_video
        video = open_video(str(video_path))
        sm = SceneManager()
        sm.add_detector(ContentDetector(threshold=thresh, min_scene_len=min_frames))
        sm.detect_scenes(video, show_progress=False)
        scenes = sm.get_scene_list()
        if scenes:
            cuts = [s[0].get_seconds() for s in scenes]
            used_psd = True
    except Exception:
        pass

    if not used_psd:
        try:
            r = subprocess.run(
                [_bin("ffmpeg"), "-i", str(video_path), "-vf", "scdet=t=11", "-f", "null", "-"],
                capture_output=True, text=True, timeout=75,
            )
            times = [float(m) for m in re.findall(r"lavfi\.scd\.time:\s*([0-9.]+)", r.stderr or "")]
            if times:
                cuts = [0.0] + times
        except Exception:
            pass

    cuts = sorted({round(t, 2) for t in cuts if 0.0 <= t < total_dur - 0.8})
    if not cuts or cuts[0] > 0.5:
        cuts.insert(0, 0.0)
    cuts.append(round(total_dur, 2))

    if mode == "full_goals":
        # Keep EVERY goal/play across the full 3-minute video (4.5s..14s windows, no cap!)
        min_span, max_span, max_out = 4.5, 13.5, 28
        safe_start, safe_end = 1.0, max(1.5, total_dur - 1.0)
    elif mode == "solo_legend_interview":
        # Keep pure single-camera shots (4.5s..12s) so host cutaways separate cleanly from Legend shots!
        min_span, max_span, max_out = 4.2, 11.5, 16
        safe_start, safe_end = 0.5, max(1.0, total_dur - 0.5)
    elif mode == "facebook_archive":
        min_span, max_span, max_out = 5.0, 14.0, 14
        safe_start, safe_end = 1.0, max(1.5, total_dur - 1.0)
    else:
        min_span, max_span, max_out = 6.5, 15.0, 6
        safe_start = 2.0 if total_dur > 18.0 else 0.0
        safe_end = total_dur - 2.0 if total_dur > 18.0 else total_dur

    atomic: List[Tuple[float, float]] = []
    if mode == "solo_legend_interview":
        # Do NOT merge across camera cuts (merging would blend host + legend into one clip!)
        for a, b in zip(cuts[:-1], cuts[1:]):
            a2, b2 = max(safe_start, a), min(safe_end, b)
            span = b2 - a2
            if span < min_span:
                continue
            cur = a2
            while cur + max_span < b2:
                atomic.append((round(cur, 2), round(cur + 9.5, 2)))
                cur += 9.5
            if b2 - cur >= min_span:
                atomic.append((round(cur, 2), round(b2, 2)))
    else:
        cur_s = safe_start
        for t in cuts:
            if t <= cur_s or t > safe_end:
                continue
            if t - cur_s < min_span:
                continue
            while cur_s + max_span < t:
                atomic.append((round(cur_s, 2), round(cur_s + 11.0, 2)))
                cur_s += 11.0
            if t - cur_s >= min_span:
                atomic.append((round(cur_s, 2), round(t, 2)))
                cur_s = t
        if safe_end - cur_s >= min_span:
            while cur_s + max_span < safe_end:
                atomic.append((round(cur_s, 2), round(cur_s + 11.0, 2)))
                cur_s += 11.0
            if safe_end - cur_s >= min_span:
                atomic.append((round(cur_s, 2), round(safe_end, 2)))

    if not atomic and total_dur >= 5.0:
        cur = safe_start
        while cur + 5.0 <= safe_end and len(atomic) < max_out:
            en = min(safe_end, cur + 10.5)
            atomic.append((round(cur, 2), round(en, 2)))
            cur = en

    return atomic[:max_out]


def slice_raw_videos_to_atomic_clips(raw_videos: List[Dict[str, Any]], atomic_dir: Path) -> List[Dict[str, Any]]:
    ffmpeg = _bin("ffmpeg")
    atomic_dir.mkdir(parents=True, exist_ok=True)
    clips: List[Dict[str, Any]] = []

    for rv in raw_videos:
        src = Path(rv["path"])
        if not src.exists():
            continue
        dur = float(rv.get("actual_duration") or 0.0)
        mode = str(rv.get("mode") or "archive")
        windows = detect_scene_boundaries(src, dur, mode=mode)
        print(f"   ✂️ [{mode}] تقسيم «{rv['title'][:48]}» إلى {len(windows)} لقطة طبيعية...")
        for idx, (st, en) in enumerate(windows, 1):
            span = round(en - st, 2)
            out_clip = atomic_dir / f"clip_{rv['id']}_{idx:02d}.mp4"
            if not (out_clip.exists() and out_clip.stat().st_size > 60000):
                try:
                    subprocess.run(
                        [
                            ffmpeg, "-y", "-ss", f"{st:.2f}", "-t", f"{span:.2f}", "-i", str(src),
                            "-c:v", "libx264", "-preset", "fast", "-crf", "20",
                            "-c:a", "aac", "-b:a", "128k", "-ar", "44100", "-ac", "2",
                            "-movflags", "+faststart", str(out_clip),
                        ],
                        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=55,
                    )
                except Exception:
                    continue
            if out_clip.exists() and out_clip.stat().st_size > 50000:
                clips.append({
                    "clip_id": out_clip.stem,
                    "source_youtube_id": rv["id"],
                    "source_title": rv["title"],
                    "source_category": rv.get("category", "archive"),
                    "mode": mode,
                    "is_user_seed": bool(rv.get("is_user_seed", False)),
                    "path": str(out_clip),
                    "duration": span,
                    "start_in_source": st,
                    "end_in_source": en,
                })
    return clips


# ---------------------------------------------------------------------------
# 2) SEED URLS (YouTube Full Goals / Solo Interview / Facebook) + AUTO YT & FB SEARCH
# ---------------------------------------------------------------------------
def _ytdlp_download_resilient(
    ffmpeg: str,
    url: str,
    out_tmpl: str,
    sections: Optional[List[str]] = None,
    is_facebook: bool = False,
) -> Optional[Path]:
    base_cmd = [
        "yt-dlp", "--no-playlist", "--no-warnings", "--socket-timeout", "25",
        "--ffmpeg-location", _ffmpeg_dir(ffmpeg),
        "-f", "bv*[height>=720][height<=1080][ext=mp4]+ba[ext=m4a]/bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080]/b",
        "--merge-output-format", "mp4",
        "-o", out_tmpl,
    ]
    if sections:
        for sec in sections:
            base_cmd += ["--download-sections", sec]

    attempts = [[]]
    if is_facebook:
        attempts += [["--cookies-from-browser", "chrome"], ["--cookies-from-browser", "safari"]]

    stem = Path(out_tmpl).name.split(".%")[0]
    parent = Path(out_tmpl).parent

    for extra in attempts:
        for old in parent.glob(f"{stem}.*"):
            old.unlink(missing_ok=True)
        try:
            r = subprocess.run(base_cmd + extra + [url], capture_output=True, text=True, timeout=160)
            matches = [p for p in parent.glob(f"{stem}.*") if p.suffix.lower() in {".mp4", ".mkv", ".webm"}]
            if r.returncode == 0 and matches and matches[0].stat().st_size > 80000:
                return matches[0]
        except Exception:
            continue
    return None


def download_user_seed_videos(episode_num: int, raw_dir: Path) -> List[Dict[str, Any]]:
    if not SEEDS_PATH.exists():
        return []
    seeds_all = json.loads(SEEDS_PATH.read_text(encoding="utf-8")).get("episodes") or {}
    ep_seeds = seeds_all.get(str(episode_num)) or []
    if not ep_seeds:
        return []

    ffmpeg = _bin("ffmpeg")
    raw_dir.mkdir(parents=True, exist_ok=True)
    downloaded: List[Dict[str, Any]] = []
    print(f"⭐ [روابط المخرج المعتمدة] جاري تجهيز {len(ep_seeds)} رابط ذهبي (يوتيوب + فيسبوك) للحلقة #{episode_num}...")

    for idx, s in enumerate(ep_seeds, 1):
        url = str(s.get("url") or "").strip()
        mode = str(s.get("mode") or "full_goals").strip()
        label = str(s.get("label") or url)
        is_fb = ("facebook.com" in url.lower() or "fb.watch" in url.lower())
        short_hash = hashlib.md5(url.encode("utf-8")).hexdigest()[:9]
        yt_m = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})", url)
        sid = yt_m.group(1) if yt_m else f"fb_{short_hash}"

        if mode == "solo_legend_interview":
            # Pull 4 high-value clean windows across the full interview so we get diverse solo Hamada shots fast
            windows = [
                ("p1", "*00:00:08-00:01:35"),
                ("p2", "*00:05:05-00:06:35"),
                ("p3", "*00:08:50-00:09:40"),
                ("p4", "*00:14:30-00:16:35"),
            ]
            for tag, sec in windows:
                part_id = f"{sid}_{tag}"
                existing = [p for p in raw_dir.glob(f"seed_{part_id}.*") if p.suffix.lower() in {".mp4", ".mkv", ".webm"}]
                got = existing[0] if (existing and existing[0].stat().st_size > 100000) else _ytdlp_download_resilient(
                    ffmpeg, url, str(raw_dir / f"seed_{part_id}.%(ext)s"), sections=[sec], is_facebook=is_fb
                )
                if got:
                    info = _probe_video(got)
                    if info:
                        downloaded.append({
                            "id": part_id, "title": f"{label} ({tag})", "category": "user_seed_interview",
                            "mode": mode, "is_user_seed": True, "path": str(got),
                            "actual_duration": info["duration"], "width": info["width"], "height": info["height"],
                        })
                        print(f"   ✅ تم تجهيز مقطع لقاء [{part_id}] ({info['width']}x{info['height']} | {info['duration']:.1f}s)")
            continue

        existing = [p for p in raw_dir.glob(f"seed_{sid}.*") if p.suffix.lower() in {".mp4", ".mkv", ".webm"}]
        if existing and existing[0].stat().st_size > 100000:
            got = existing[0]
        else:
            # FULL video download for full_goals (all 3 mins!) and facebook_archive!
            got = _ytdlp_download_resilient(ffmpeg, url, str(raw_dir / f"seed_{sid}.%(ext)s"), sections=None, is_facebook=is_fb)

        if got:
            info = _probe_video(got)
            if info:
                downloaded.append({
                    "id": sid, "title": label, "category": f"user_seed_{mode}",
                    "mode": mode, "is_user_seed": True, "path": str(got),
                    "actual_duration": info["duration"], "width": info["width"], "height": info["height"],
                })
                print(f"   ✅ [{idx}/{len(ep_seeds)}] تم تحميل الرابط المعتمد بالكامل ({info['width']}x{info['height']} | {info['duration']:.1f}s): {label[:55]}")
        else:
            print(f"   ⚠️ تعذر تحميل {url} — {'فيسبوك قد يتطلب تسجيل دخول في Chrome أو تحميل يدوي داخل raw_videos/' if is_fb else 'تحقق من الرابط'}")

    return downloaded


def discover_public_facebook_videos(legend: Dict[str, Any], max_links: int = 3) -> List[Dict[str, Any]]:
    """Smart Facebook public video discovery via DuckDuckGo/Bing web search for future episodes."""
    name_ar = legend["name_ar"]
    found: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    q = f'site:facebook.com ("/videos/" OR "/watch" OR "/reel/") "{name_ar}" غرفة الأخبار أهداف OR لقاء'
    try:
        with httpx.Client(headers=BROWSER_HEADERS, timeout=14.0, follow_redirects=True) as client:
            r = client.post("https://html.duckduckgo.com/html/", data={"q": q, "kl": "eg-ar"})
            if r.status_code == 200:
                for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', r.text, re.S):
                    href = html.unescape(m.group(1))
                    title = html.unescape(re.sub(r"<[^>]+>", " ", m.group(2))).strip()
                    if "facebook.com" not in href or href in seen:
                        continue
                    if not matches_legend_strict(title, legend) or is_third_party_talking_about_legend(title, legend):
                        continue
                    seen.add(href)
                    fid = f"fb_{hashlib.md5(href.encode('utf-8')).hexdigest()[:8]}"
                    found.append({"id": fid, "title": title, "category": "facebook_auto", "mode": "facebook_archive", "url": href, "is_fb": True})
                    if len(found) >= max_links:
                        break
    except Exception:
        pass
    return found


def download_auto_candidate_videos(legend: Dict[str, Any], raw_dir: Path, max_videos: int = 5) -> List[Dict[str, Any]]:
    """Smarter YouTube + Facebook auto discovery that blocks third-party speakers talking about the legend."""
    ffmpeg = _bin("ffmpeg")
    raw_dir.mkdir(parents=True, exist_ok=True)
    name_ar = legend["name_ar"]
    nick = legend.get("nickname") or ""
    start_y = _parse_era_start_year(legend.get("era", ""))

    # Keep already-downloaded clean raw videos on disk first (reuses 3crZBlCHa2U, o70jIGPvKxA, aorZjirUD6E!)
    downloaded: List[Dict[str, Any]] = []
    seen_ids: Set[str] = set()
    for p in sorted(raw_dir.glob("raw_*.mp4")):
        vid = p.stem.replace("raw_", "")
        info = _probe_video(p)
        if info:
            seen_ids.add(vid)
            downloaded.append({
                "id": vid, "title": f"أرشيف محفوظ ({vid})", "category": "cached_archive",
                "mode": "archive", "is_user_seed": False, "path": str(p),
                "actual_duration": info["duration"], "width": info["width"], "height": info["height"],
            })

    if len(downloaded) >= max_videos:
        print(f"   🎞️ استخدام {len(downloaded)} فيديوهات أرشيفية نظيفة محفوظة على القرص.")
        return downloaded[:max_videos]

    queries = [
        ("goals_comp", f'ytsearch10:أهداف ومهارات "{name_ar}" كاملة غرفة الأخبار'),
        ("tribute_doc", f'ytsearch8:في ذكرى رحيله "{name_ar}" OR "مروا من هنا" "{name_ar}" غرفة الأخبار'),
        ("direct_intv", f'ytsearch8:لقاء نادر مع "{name_ar}" OR حوار كامل "{name_ar}"'),
        ("legend_en", f'ytsearch6:"{legend["name_en"]}" Newsroom goals'),
    ]
    if start_y < 1980:
        queries.insert(0, ("vintage_60s", f'ytsearch8:"{name_ar}" وست هام OR ماسبيرو غرفة الأخبار'))

    cands: List[Dict[str, Any]] = []
    for cat, q in queries:
        try:
            raw = subprocess.check_output(
                ["yt-dlp", "--flat-playlist", "--dump-single-json", "--no-warnings", q],
                text=True, stderr=subprocess.DEVNULL, timeout=35,
            )
            entries = json.loads(raw).get("entries") or []
        except Exception:
            continue
        for e in entries:
            vid = str(e.get("id") or "").strip()
            title = str(e.get("title") or "").strip()
            dur = float(e.get("duration") or 0.0)
            if not vid or vid in seen_ids or not title:
                continue
            if dur and (dur < 20 or dur > 2400):
                continue
            if not matches_legend_strict(title, legend):
                continue
            # BLOCK third-party speakers talking about the legend!
            if is_third_party_talking_about_legend(title, legend):
                continue
            seen_ids.add(vid)
            cands.append({
                "id": vid, "title": title, "category": cat, "mode": "archive",
                "duration_est": dur, "url": f"https://www.youtube.com/watch?v={vid}", "is_fb": False,
            })

    # Add public Facebook video discovery for future episodes
    cands.extend(discover_public_facebook_videos(legend, max_links=2))

    for c in cands:
        if len(downloaded) >= max_videos:
            break
        dur_est = float(c.get("duration_est") or 120.0)
        secs = None
        if not c.get("is_fb") and dur_est > 110:
            st = int(max(6, min(dur_est * 0.12, 25)))
            en = int(min(dur_est - 2, st + 75))
            secs = [f"*{st}-{en}"]
        got = _ytdlp_download_resilient(ffmpeg, c["url"], str(raw_dir / f"raw_{c['id']}.%(ext)s"), sections=secs, is_facebook=bool(c.get("is_fb")))
        if got:
            info = _probe_video(got)
            if info and info["duration"] >= 10.0:
                c.update({"path": str(got), "actual_duration": info["duration"], "width": info["width"], "height": info["height"], "is_user_seed": False})
                downloaded.append(c)
                print(f"   📥 [أرشيف تلقائي {len(downloaded)}/{max_videos}] ({info['width']}x{info['height']}): {c['title'][:54]}")

    return downloaded


# ---------------------------------------------------------------------------
# 3) GUARANTEED MULTI-SOURCE PHOTO + REFERENCE FACE BUILDER (Fixes 0-photos bug!)
# ---------------------------------------------------------------------------
def _fetch_wikimedia_commons_photos(legend: Dict[str, Any]) -> List[Tuple[str, str]]:
    urls: List[Tuple[str, str]] = []
    with httpx.Client(headers=WIKI_HEADERS, timeout=14.0, follow_redirects=True) as client:
        for q in (legend["name_en"], legend["name_ar"]):
            try:
                r = client.get(
                    "https://commons.wikimedia.org/w/api.php",
                    params={
                        "action": "query", "generator": "search", "gsrsearch": q, "gsrnamespace": 6,
                        "gsrlimit": 6, "prop": "imageinfo", "iiprop": "url|mime", "format": "json",
                    },
                )
                if r.status_code != 200:
                    continue
                for pg in ((r.json().get("query") or {}).get("pages") or {}).values():
                    title = str(pg.get("title") or "")
                    ii = (pg.get("imageinfo") or [{}])[0]
                    u = str(ii.get("url") or "")
                    mime = str(ii.get("mime") or "")
                    if u and "image/" in mime and "svg" not in mime and matches_legend_strict(title + " " + u, legend):
                        urls.append((u, f"Wikimedia Commons: {title[:36]}"))
            except Exception:
                pass
    return urls


def extract_clean_stills_from_seed_videos(raw_videos: List[Dict[str, Any]], photo_dir: Path) -> Tuple[List[Dict[str, Any]], List[Path]]:
    """Extracts crisp high-res reference & card stills directly from verified seed videos (playing era + solo interview)."""
    ffmpeg = _bin("ffmpeg")
    photo_dir.mkdir(parents=True, exist_ok=True)
    extracted: List[Dict[str, Any]] = []
    refs: List[Path] = []

    for rv in raw_videos:
        if not rv.get("is_user_seed") and rv.get("id") not in ("3crZBlCHa2U", "o70jIGPvKxA", "aorZjirUD6E"):
            continue
        vp = Path(rv["path"])
        dur = float(rv.get("actual_duration") or 0.0)
        if not vp.exists() or dur < 8.0:
            continue
        # Sample 3 well-spaced clean frames per seed video
        fracs = (0.18, 0.48, 0.78) if rv.get("mode") == "full_goals" else (0.30, 0.65)
        for j, fr in enumerate(fracs, 1):
            ts = round(max(1.5, min(dur - 1.5, dur * fr)), 2)
            dst = photo_dir / f"still_{rv['id']}_{j:02d}.jpg"
            try:
                subprocess.run(
                    [ffmpeg, "-y", "-ss", f"{ts:.2f}", "-i", str(vp), "-frames:v", "1", "-q:v", "2", str(dst)],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
                )
                if dst.exists() and dst.stat().st_size > 12000:
                    extracted.append({
                        "photo_id": dst.stem, "path": str(dst),
                        "source_title": f"لقطة أصلية من: {rv['title'][:45]}",
                        "is_official_ref": (rv.get("mode") == "solo_legend_interview"),
                    })
                    if rv.get("mode") == "solo_legend_interview" and len(refs) < 2:
                        refs.append(dst)
            except Exception:
                continue
    return extracted, refs


def collect_candidate_photos(legend: Dict[str, Any], photo_dir: Path, raw_videos: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Path]]:
    photo_dir.mkdir(parents=True, exist_ok=True)
    candidates: List[Dict[str, Any]] = []
    refs: List[Path] = []
    used_urls: Set[str] = set()

    print(f"🖼️ جاري تجميع صور أصلية ومرجعية لـ «{legend['name_ar']}» (ويكيميديا + الصحف + فريمات الروابط المعتمدة)...")
    with httpx.Client(headers=BROWSER_HEADERS, timeout=14.0, follow_redirects=True) as client:
        web_srcs = (
            [(u, l, True) for u, l in _fetch_wiki_official_images(legend)]
            + [(u, l, True) for u, l in _fetch_wikimedia_commons_photos(legend)]
            + [(u, l, False) for u, l in _fetch_strict_bing_photos(client, legend)[:6]]
            + [(u, l, False) for u, l in _fetch_press_og_photos(client, legend)[:4]]
        )
        for idx, (u, lbl, is_ref) in enumerate(web_srcs, 1):
            if len(candidates) >= 8:
                break
            if u in used_urls:
                continue
            used_urls.add(u)
            dst = photo_dir / f"web_photo_{idx:02d}.jpg"
            got = _download_verify_photo(client, u, dst)
            if got:
                if is_ref:
                    refs.append(got)
                candidates.append({"photo_id": dst.stem, "path": str(got), "source_title": lbl, "is_official_ref": is_ref})

    # Always supplement with crisp frames from verified seed videos so refs & card photos are NEVER 0!
    stills, still_refs = extract_clean_stills_from_seed_videos(raw_videos, photo_dir)
    candidates.extend(stills[:10])
    if len(refs) < 2:
        refs.extend(still_refs[: 2 - len(refs)])

    print(f"   ✅ جاهزية الصور المرشّحة: {len(candidates)} صورة (منها {len(refs)} صورة مرجعية للوجه)")
    return candidates, refs


# ---------------------------------------------------------------------------
# 4) GEMINI VISION GATE v2 (Solo-Camera Focus + Wrong-Person Detection + Fast Model Pinning)
# ---------------------------------------------------------------------------
def _img_to_b64_resized(img_path: Path, tmp_dir: Path, tag: str) -> Optional[str]:
    out_j = tmp_dir / f"thumb_{tag}.jpg"
    try:
        subprocess.run(
            [_bin("ffmpeg"), "-y", "-i", str(img_path), "-vf", "scale='min(640,iw)':-2", "-frames:v", "1", "-q:v", "4", str(out_j)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
        )
        if out_j.exists() and out_j.stat().st_size > 2000:
            return base64.b64encode(out_j.read_bytes()).decode("ascii")
    except Exception:
        pass
    return None


def _extract_3_clip_frames_b64(clip_path: Path, dur: float, tmp_dir: Path, cid: str) -> List[str]:
    ffmpeg = _bin("ffmpeg")
    frames_b64: List[str] = []
    for i, frac in enumerate((0.18, 0.50, 0.82), 1):
        ts = round(max(0.35, min(dur - 0.35, dur * frac)), 2)
        out_j = tmp_dir / f"f_{cid}_{i}.jpg"
        try:
            subprocess.run(
                [ffmpeg, "-y", "-ss", f"{ts:.2f}", "-i", str(clip_path), "-vf", "scale='min(640,iw)':-2", "-frames:v", "1", "-q:v", "4", str(out_j)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
            )
            if out_j.exists() and out_j.stat().st_size > 2000:
                frames_b64.append(base64.b64encode(out_j.read_bytes()).decode("ascii"))
        except Exception:
            pass
    return frames_b64


def call_gemini_vision_verify(
    gem_key: str,
    vision_models: List[str],
    ref_b64_list: List[str],
    cand_b64_list: List[str],
    media_type: str,
    source_title: str,
    era_rubric: str,
    mode: str = "archive",
) -> Dict[str, Any]:
    if not gem_key or not vision_models or not cand_b64_list:
        return {
            "is_valid_for_legend": False, "era_consistent": False, "wrong_person_detected": False,
            "camera_focused_on_legend": False, "has_heavy_junk_overlay": True, "confidence": 0.0,
            "semantic_tag": "rejected", "arabic_description": "تعذر الفحص البصري", "rejection_reason": "No vision/frames",
        }

    extra_mode_rule = ""
    if mode == "solo_legend_interview":
        extra_mode_rule = (
            "\nSPECIAL SOLO-INTERVIEW CAMERA RULE (STRICT):\n"
            "- This clip is from the TV interview 'Who Wants to Be a Millionaire' with George Kurdahi and Hamada Emam.\n"
            "- ACCEPT (camera_focused_on_legend=true, is_valid_for_legend=true, semantic_tag='tv_interview_older') ONLY if the camera is framed PRIMARILY on Hamada Emam (close-up or medium shot of Hamada Emam himself sitting/speaking/smiling).\n"
            "- IMMEDIATELY REJECT (camera_focused_on_legend=false, is_valid_for_legend=false) if the shot shows ONLY the TV host (George Kurdahi), ONLY the audience, ONLY a quiz question board/logo, or a wide shot where Hamada Emam is tiny!"
        )
    elif mode == "full_goals":
        extra_mode_rule = (
            "\nSPECIAL CURATED GOALS VIDEO RULE:\n"
            "- This video is an official Newsroom TV tribute specifically featuring Hamada Emam's archival goals, plays, and vintage photos.\n"
            "- ACCEPT every genuine archival goal (tag='complete_goal'), vintage match highlight (tag='vintage_match_action'), or clean archival portrait (tag='playing_era_portrait') of Hamada Emam.\n"
            "- Note: a small Newsroom TV corner logo is acceptable here (do NOT mark has_heavy_junk_overlay=true for a small corner bug). REJECT ONLY modern non-Hamada players (like Hazem Emam playing in 2000s color HD) or blank intro/outro slates."
        )

    parts: List[Dict[str, Any]] = [
        {
            "text": (
                "You are a STRICT Fail-Closed Documentary Fact-Checker & Archival Media Curator.\n"
                f"{era_rubric}\n"
                f"{extra_mode_rule}\n\n"
                f"MEDIA TYPE: {media_type} | MODE: {mode}\n"
                f"SOURCE TITLE: {source_title}\n\n"
                "CRITICAL RULES:\n"
                "1. Compare carefully against the OFFICIAL REFERENCE PORTRAIT(S) below.\n"
                "2. If a DIFFERENT person is speaking about the legend (e.g. another former player/guest/host like Adel Heikal, Samir Zaher, George Kurdahi, or Hazem Emam) -> set wrong_person_detected=true AND is_valid_for_legend=false!\n"
                "3. Reject modern color HD football matches for pre-1980 legends.\n"
                "4. Assign ONE semantic_tag: complete_goal | vintage_match_action | tv_interview_older | playing_era_portrait | team_photo | archive_documentary_broll | rejected.\n\n"
                "Return ONLY valid JSON:\n"
                '{"is_valid_for_legend": true/false, "era_consistent": true/false, "wrong_person_detected": true/false, '
                '"camera_focused_on_legend": true/false, "has_heavy_junk_overlay": true/false, "confidence": 0.0-1.0, '
                '"semantic_tag": "...", "arabic_description": "وصف عربي دقيق", "rejection_reason": ""}'
            )
        }
    ]
    for idx, rb in enumerate(ref_b64_list[:2], 1):
        parts.append({"text": f"[REFERENCE PORTRAIT #{idx} OF TARGET LEGEND]"})
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": rb}})
    for idx, cb in enumerate(cand_b64_list, 1):
        parts.append({"text": f"[CANDIDATE FRAME #{idx}]"})
        parts.append({"inlineData": {"mimeType": "image/jpeg", "data": cb}})

    last_err = "unknown"
    dead_models: List[str] = []
    for model in list(vision_models):
        for attempt in range(3):
            try:
                r = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gem_key}",
                    json={"contents": [{"parts": parts}], "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}},
                    timeout=55.0,
                )
                if r.status_code == 200:
                    txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    parsed = _extract_json_obj(txt)
                    if parsed and "is_valid_for_legend" in parsed:
                        for dm in dead_models:
                            if dm in vision_models:
                                vision_models.remove(dm)
                        return parsed
                    last_err = f"{model}: non-JSON"
                elif r.status_code == 429:
                    last_err = f"{model}: 429"
                    time.sleep(3.5 * (attempt + 1))
                    continue
                else:
                    last_err = f"{model}: HTTP {r.status_code}"
                    if r.status_code in (400, 403, 404):
                        dead_models.append(model)
                    break
            except Exception as exc:
                last_err = f"{model}: {str(exc)[:60]}"
                time.sleep(2.0)

    return {
        "is_valid_for_legend": False, "era_consistent": False, "wrong_person_detected": False,
        "camera_focused_on_legend": False, "has_heavy_junk_overlay": False, "confidence": 0.0,
        "semantic_tag": "rejected", "arabic_description": "فشل فحص Vision", "rejection_reason": last_err,
    }


def generate_review_board_html(
    ep_dir: Path,
    legend: Dict[str, Any],
    verified_clips: List[Dict[str, Any]],
    verified_photos: List[Dict[str, Any]],
    rejected_items: List[Dict[str, Any]],
) -> Path:
    def _rel(p: str) -> str:
        try:
            return Path(p).resolve().relative_to(ep_dir.resolve()).as_posix()
        except Exception:
            return Path(p).resolve().as_uri()

    vid_cards = []
    for c in verified_clips:
        rel = _rel(c["path"])
        cid = html.escape(c["clip_id"])
        tag = html.escape(c.get("semantic_tag", ""))
        conf = int(round(float(c.get("confidence", 0.0)) * 100))
        desc = html.escape(c.get("arabic_description", ""))
        src_t = html.escape(c.get("source_title", ""))
        star = "⭐ " if c.get("is_user_seed") else ""
        vid_cards.append(f"""
        <div class="card">
          <video controls preload="metadata" src="{rel}"></video>
          <div class="meta">
            <div class="row-top">
              <span class="tag">{star}{tag}</span>
              <span class="conf">ثقة {conf}% • {c.get('duration', 0):.1f}s</span>
            </div>
            <div class="desc">{desc}</div>
            <div class="src">المصدر: {src_t}</div>
            <label class="chk-wrap">
              <input type="checkbox" class="approve-vid" value="{cid}" checked />
              <span>معتمد للمونتاج الإنتاجي</span>
            </label>
          </div>
        </div>""")

    photo_cards = []
    for p in verified_photos:
        rel = _rel(p["path"])
        pid = html.escape(p["photo_id"])
        tag = html.escape(p.get("semantic_tag", ""))
        conf = int(round(float(p.get("confidence", 0.0)) * 100))
        desc = html.escape(p.get("arabic_description", ""))
        photo_cards.append(f"""
        <div class="card">
          <img src="{rel}" />
          <div class="meta">
            <div class="row-top">
              <span class="tag">{tag}</span>
              <span class="conf">ثقة {conf}%</span>
            </div>
            <div class="desc">{desc}</div>
            <label class="chk-wrap">
              <input type="checkbox" class="approve-img" value="{pid}" checked />
              <span>صورة معتمدة للكروت</span>
            </label>
          </div>
        </div>""")

    rej_rows = [
        f"<li><strong>[{html.escape(r.get('media_type', ''))}] {html.escape(r.get('id', ''))}</strong>: "
        f"{html.escape(r.get('rejection_reason') or r.get('arabic_description') or 'مرفوض')} "
        f"<em>(ثقة: {int(round(float(r.get('confidence', 0))*100))}%)</em></li>"
        for r in rejected_items
    ]

    board_html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<title>لوحة مراجعة المخرج v2 — {html.escape(legend['name_ar'])} | استوديو الأخبار</title>
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@600;700;800;900&display=swap" rel="stylesheet">
<style>
  body {{ margin: 0; padding: 28px 36px; font-family: 'Cairo', sans-serif; background: #051A13; color: #ECFDF5; }}
  .header {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 20px; padding: 22px 28px; border-radius: 20px; background: linear-gradient(135deg, #064E3B 0%, #06281E 100%); border: 2px solid #10B981; margin-bottom: 28px; }}
  .title h1 {{ margin: 0 0 6px; font-size: 30px; }}
  .title p {{ margin: 0; color: #A7F3D0; font-size: 16px; }}
  .stats {{ display: flex; gap: 14px; flex-wrap: wrap; }}
  .stat-pill {{ padding: 10px 18px; border-radius: 14px; background: rgba(4, 20, 15, 0.72); border: 1.5px solid #34D399; font-weight: 800; font-size: 15px; }}
  .save-btn {{ padding: 13px 26px; border-radius: 14px; border: none; cursor: pointer; background: linear-gradient(90deg, #10B981, #059669); color: #041610; font-family: inherit; font-size: 17px; font-weight: 900; }}
  h2 {{ color: #6EE7B7; border-right: 6px solid #10B981; padding-right: 14px; margin: 28px 0 16px; }}
  .grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 20px; }}
  .card {{ background: #08271D; border: 1.5px solid rgba(52,211,153,0.35); border-radius: 18px; overflow: hidden; display: flex; flex-direction: column; }}
  .card video, .card img {{ width: 100%; height: 215px; object-fit: cover; background: #000; }}
  .meta {{ padding: 14px 16px; display: flex; flex-direction: column; gap: 8px; flex: 1; }}
  .row-top {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
  .tag {{ padding: 3px 12px; border-radius: 999px; background: #059669; color: #FFF; font-size: 13px; font-weight: 800; }}
  .conf {{ color: #FFD166; font-size: 13px; font-weight: 800; }}
  .desc {{ font-size: 15px; font-weight: 700; line-height: 1.45; }}
  .src {{ font-size: 12px; color: #9CA3AF; }}
  .chk-wrap {{ margin-top: auto; padding-top: 8px; border-top: 1px solid rgba(255,255,255,0.1); display: flex; align-items: center; gap: 8px; cursor: pointer; font-weight: 800; color: #A7F3D0; }}
  details {{ margin-top: 32px; background: rgba(127, 29, 29, 0.22); border: 1.5px solid rgba(248, 113, 113, 0.45); border-radius: 16px; padding: 16px 22px; }}
  summary {{ cursor: pointer; font-weight: 900; color: #FCA5A5; font-size: 17px; }}
  ul {{ margin-top: 12px; line-height: 1.8; font-size: 14px; color: #FECACA; }}
</style>
</head>
<body>
  <div class="header">
    <div class="title">
      <h1>🎬 لوحة مراجعة المخرج v2 — {html.escape(legend['name_ar'])} ({html.escape(legend.get('nickname',''))})</h1>
      <p>أهداف كاملة + كادرات اللاعب فقط + صور مرجعية متحقّقة + حظر المتحدثين الخارجيين</p>
    </div>
    <div class="stats">
      <div class="stat-pill">🎞️ فيديوهات مقبولة: {len(verified_clips)}</div>
      <div class="stat-pill">🖼️ صور مقبولة: {len(verified_photos)}</div>
      <div class="stat-pill">🚫 مرفوضة تلقائياً: {len(rejected_items)}</div>
      <button class="save-btn" onclick="exportApproved()">💾 حفظ الاختيارات (approved_media.json)</button>
    </div>
  </div>
  <h2>🎞️ اللقطات الفيديوية المتحقّقة ({len(verified_clips)})</h2>
  <div class="grid">{''.join(vid_cards) or '<p>لا توجد لقطات مقبولة.</p>'}</div>
  <h2>🖼️ الصور الأرشيفية المتحقّقة للكروت ({len(verified_photos)})</h2>
  <div class="grid">{''.join(photo_cards) or '<p>لا توجد صور مقبولة.</p>'}</div>
  <details>
    <summary>🚫 سجل المرفوضات التلقائية ({len(rejected_items)})</summary>
    <ul>{''.join(rej_rows) or '<li>لا توجد مرفوضات.</li>'}</ul>
  </details>
  <script>
    function exportApproved() {{
      const vids = Array.from(document.querySelectorAll('.approve-vid:checked')).map(el => el.value);
      const imgs = Array.from(document.querySelectorAll('.approve-img:checked')).map(el => el.value);
      const blob = new Blob([JSON.stringify({{approved_at: new Date().toISOString(), approved_clip_ids: vids, approved_photo_ids: imgs}}, null, 2)], {{type: 'application/json'}});
      const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = 'approved_media.json'; a.click();
    }}
  </script>
</body></html>"""
    out_html = ep_dir / "review_board.html"
    out_html.write_text(board_html, encoding="utf-8")
    return out_html


def run_visual_curator(episode_num: int, max_auto_videos: int = 4, min_confidence: float = 0.78) -> Path:
    roster = json.loads(ROSTER_PATH.read_text(encoding="utf-8"))
    legend = next((x for x in roster["legends"] if int(x["ep"]) == episode_num), None)
    if not legend:
        raise ValueError(f"لا توجد حلقة برقم {episode_num}.")

    ep_dir = OUT_ROOT / legend["slug"]
    cur_dir = ep_dir / "_curated_media"
    raw_dir = cur_dir / "raw_videos"
    atomic_dir = cur_dir / "atomic_clips"
    photo_dir = cur_dir / "photos"
    tmp_dir = cur_dir / "_vision_tmp"
    rej_dir = cur_dir / "_rejected"
    for d in (raw_dir, atomic_dir, photo_dir, tmp_dir, rej_dir):
        d.mkdir(parents=True, exist_ok=True)

    cache_path = cur_dir / "_vision_cache_v2.json"
    vcache: Dict[str, Any] = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    gem_key = os.getenv("GEMINI_API_KEY", "").strip()
    vision_models = discover_gemini_vision_models(gem_key)
    era_rubric = _build_era_rubric(legend)
    print(f"🛡️ [بوابة التحقيق البصري v2] الحلقة #{legend['ep']}: {legend['name_ar']} ({legend['era']})")

    # 1) Curated Gold Seed URLs (Full Goals + Facebook + Solo Interview) + Clean Auto Archive
    seed_videos = download_user_seed_videos(episode_num, raw_dir)
    auto_videos = download_auto_candidate_videos(legend, raw_dir, max_videos=max_auto_videos)
    all_raw_videos = seed_videos + auto_videos

    # 2) Guaranteed Reference Portraits + Archival Card Photos (NEVER 0!)
    cand_photos, ref_paths = collect_candidate_photos(legend, photo_dir, all_raw_videos)
    ref_b64 = []
    for idx, rp in enumerate(ref_paths[:2], 1):
        b = _img_to_b64_resized(rp, tmp_dir, f"ref_{idx}")
        if b:
            ref_b64.append(b)

    # 3) Mode-Aware Scene Slicing
    print("✂️ جاري تقسيم الفيديوهات إلى لقطات طبيعية كاملة (كل أهداف الـ 3 دقائق + كادرات اللقاء المنفصلة)...")
    atomic_clips = slice_raw_videos_to_atomic_clips(all_raw_videos, atomic_dir)
    print(f"   ✅ إجمالي اللقطات الذرية الجاهزة للفحص: {len(atomic_clips)} لقطة")

    # 4) Vision Gate with Video-Level Poison Rule & Solo-Camera Focus Filter
    verified_clips: List[Dict[str, Any]] = []
    verified_photos: List[Dict[str, Any]] = []
    rejected_items: List[Dict[str, Any]] = []
    poisoned_source_ids: Set[str] = set()

    for idx, clip in enumerate(atomic_clips, 1):
        src_id = clip["source_youtube_id"]
        mode = clip.get("mode", "archive")
        if src_id in poisoned_source_ids and not clip.get("is_user_seed"):
            rejected_items.append({
                "media_type": "video", "id": clip["clip_id"], "confidence": 1.0,
                "rejection_reason": f"تم تسميم المصدر تلقائياً ({src_id}) لأن لقطة سابقة منه كانت لشخص آخر",
            })
            continue

        cp = Path(clip["path"])
        key = f"v2_clip:{mode}:{_sha1(cp)}"
        if key in vcache:
            verdict = vcache[key]
        else:
            frames = _extract_3_clip_frames_b64(cp, clip["duration"], tmp_dir, clip["clip_id"])
            verdict = call_gemini_vision_verify(
                gem_key, vision_models, ref_b64, frames,
                media_type="archival_video_clip", source_title=clip["source_title"],
                era_rubric=era_rubric, mode=mode,
            )
            vcache[key] = verdict
            cache_path.write_text(json.dumps(vcache, ensure_ascii=False, indent=2), encoding="utf-8")
            time.sleep(1.8)

        # Video-level poison rule for non-seed auto videos when wrong person is detected
        if bool(verdict.get("wrong_person_detected")) and not clip.get("is_user_seed") and mode == "archive":
            poisoned_source_ids.add(src_id)

        solo_ok = True if mode != "solo_legend_interview" else bool(verdict.get("camera_focused_on_legend"))
        ok = (
            bool(verdict.get("is_valid_for_legend"))
            and bool(verdict.get("era_consistent"))
            and not bool(verdict.get("wrong_person_detected"))
            and not bool(verdict.get("has_heavy_junk_overlay"))
            and solo_ok
            and float(verdict.get("confidence") or 0.0) >= min_confidence
            and str(verdict.get("semantic_tag") or "") != "rejected"
        )
        merged = {**clip, **verdict}
        if ok:
            verified_clips.append(merged)
            print(f"   ✅ [{idx}/{len(atomic_clips)}] قُبلت ({verdict.get('semantic_tag')} | {clip['duration']}s): {str(verdict.get('arabic_description'))[:52]}")
        else:
            rejected_items.append({"media_type": "video", "id": clip["clip_id"], **verdict})
            print(f"   🚫 [{idx}/{len(atomic_clips)}] رُفضت: {str(verdict.get('rejection_reason') or verdict.get('arabic_description'))[:62]}")

    for idx, ph in enumerate(cand_photos, 1):
        pp = Path(ph["path"])
        key = f"v2_photo:{_sha1(pp)}"
        if key in vcache:
            verdict = vcache[key]
        else:
            b64 = _img_to_b64_resized(pp, tmp_dir, f"ph_{idx}")
            verdict = call_gemini_vision_verify(
                gem_key, vision_models, ref_b64, [b64] if b64 else [],
                media_type="archival_photograph", source_title=ph["source_title"],
                era_rubric=era_rubric, mode="archive",
            )
            vcache[key] = verdict
            cache_path.write_text(json.dumps(vcache, ensure_ascii=False, indent=2), encoding="utf-8")
            time.sleep(1.5)

        ok = (
            bool(verdict.get("is_valid_for_legend"))
            and not bool(verdict.get("wrong_person_detected"))
            and not bool(verdict.get("has_heavy_junk_overlay"))
            and float(verdict.get("confidence") or 0.0) >= min_confidence
            and str(verdict.get("semantic_tag") or "") != "rejected"
        )
        merged = {**ph, **verdict}
        if ok:
            verified_photos.append(merged)
            print(f"   ✅ [صورة {idx}/{len(cand_photos)}] قُبلت ({verdict.get('semantic_tag')} | ثقة {verdict.get('confidence'):.2f})")
        else:
            rejected_items.append({"media_type": "photo", "id": ph["photo_id"], **verdict})

    # Prioritize user seeds & goals first
    verified_clips.sort(key=lambda x: (0 if x.get("is_user_seed") else 1, -float(x.get("confidence") or 0.0)))
    verified_photos.sort(key=lambda x: -float(x.get("confidence") or 0.0))

    catalog = {
        "episode": legend,
        "curated_at": datetime.now().isoformat(timespec="seconds"),
        "min_confidence": min_confidence,
        "verified_clips": verified_clips,
        "verified_photos": verified_photos,
        "rejected_count": len(rejected_items),
    }
    (ep_dir / "verified_media_catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    (rej_dir / "rejected_report.json").write_text(json.dumps(rejected_items, ensure_ascii=False, indent=2), encoding="utf-8")

    board = generate_review_board_html(ep_dir, legend, verified_clips, verified_photos, rejected_items)
    shutil.rmtree(tmp_dir, ignore_errors=True)

    print(f"\n✅ اكتملت الفلترة البصرية v2 للحلقة #{legend['ep']} ({legend['name_ar']})!")
    print(f"   🎞️ فيديوهات مقبولة: {len(verified_clips)} | 🖼️ صور مقبولة: {len(verified_photos)} | 🚫 مرفوضة: {len(rejected_items)}")
    print(f"   📋 لوحة المراجعة المحدّثة: {board}")
    return board


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", type=int, default=1)
    parser.add_argument("--max-videos", type=int, default=4)
    parser.add_argument("--min-conf", type=float, default=0.78)
    args = parser.parse_args()
    b = run_visual_curator(args.episode, max_auto_videos=args.max_videos, min_confidence=args.min_conf)
    subprocess.run(["open", str(b)])
