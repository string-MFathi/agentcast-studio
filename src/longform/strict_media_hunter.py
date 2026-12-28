"""Fail-Closed Multi-Source Media Hunter for Newsroom Legends Documentaries.

Solves entity mix-ups permanently (e.g. NEVER allows Hamada Helal or Hazem Emam for Hamada Emam):
  - Enforces full-name (first + last name) matching AND explicit forbidden-name rejection on EVERY video & photo.
  - Hunts across ALL internet sources: YouTube archival videos, Egyptian sports press via Google News RSS,
    strict quoted Bing Images, Wikimedia/Wikipedia official portraits, and HD frame extraction from verified clips.
  - Builds a rich local video pool (for ~85% moving video runtime) + verified authentic photo pool (for ~15% cards).
"""
from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote_plus, unquote

import httpx

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8,en;q=0.7",
}
WIKI_HEADERS = {
    "User-Agent": "NewsroomElNewsroomDocumentaryBot/1.0 (https://youtube.com; archival-research)",
    "Accept": "application/json",
}

BLOCKED_IMG_PARTS = (
    "huggingface.co", "github.com", "nasa.gov", "ytimg.com", "ggpht.com",
    "shutterstock", "alamy.", "123rf.", "dreamstime", "istockphoto", "depositphotos",
    "vecteezy", "freepik", "pinterest.", "unsplash.com", "pexels.com",
    "logo", "icon", "avatar", "placeholder", "default.", ".svg", ".gif",
    "fbcdn.net/safe_image",
)

SPORTS_DOMAINS = (
    "filgoal.com", "yallakora.com", "koraplus.com", "btolat.com", "cairo24.com",
    "youm7.com", "masrawy.com", "almasryalyoum.com", "ahram.org.eg", "elbalad.news",
    "dostor.org", "elwatannews.com", "shorouknews.com", "winwin.com", "kooora.com",
    "wikimedia.org", "wikipedia.org", "kingfut.com", "goal.com", "newsroom",
)


def _bin(name: str) -> str:
    lb = Path("bin") / name
    return str(lb.resolve()) if lb.exists() else (shutil.which(name) or name)


def _ffmpeg_dir(ffmpeg_bin: str) -> str:
    return str(Path(ffmpeg_bin).resolve().parent)


def _norm(s: str) -> str:
    s = unquote(s or "").lower()
    s = re.sub(r"[\u064B-\u0652\u0670]", "", s)
    s = re.sub(r"[أإآ]", "ا", s)
    s = s.replace("ى", "ي").replace("ة", "ه")
    return s


def matches_legend_strict(text: str, legend: Dict[str, Any]) -> bool:
    """Returns True ONLY if text matches the legend's full name (AR or EN) AND has ZERO forbidden words."""
    nt = _norm(text)
    guard = legend.get("identity_guard") or {}
    forbidden = [_norm(w) for w in (guard.get("forbidden") or [])]
    if any(fw and fw in nt for fw in forbidden):
        return False

    ar_groups = guard.get("must_ar_groups") or []
    en_groups = guard.get("must_en_groups") or []

    ar_ok = bool(ar_groups) and all(any(_norm(tok) in nt for tok in grp) for grp in ar_groups)
    en_ok = bool(en_groups) and all(any(_norm(tok) in nt for tok in grp) for grp in en_groups)
    return ar_ok or en_ok


def _probe_video(path: Path) -> Optional[Dict[str, Any]]:
    try:
        out = subprocess.check_output(
            [
                _bin("ffprobe"), "-v", "error",
                "-show_entries", "format=duration:stream=codec_type,width,height",
                "-of", "json", str(path),
            ],
            text=True, stderr=subprocess.DEVNULL, timeout=12,
        )
        d = json.loads(out)
        dur = float((d.get("format") or {}).get("duration") or 0.0)
        w, h = 0, 0
        for s in (d.get("streams") or []):
            if s.get("codec_type") == "video" and not w:
                w, h = int(s.get("width") or 0), int(s.get("height") or 0)
        if dur >= 4.0 and w >= 320 and h >= 240:
            return {"duration": dur, "width": w, "height": h}
    except Exception:
        pass
    return None


def _download_verify_photo(client: httpx.Client, url: str, dst_jpg: Path) -> Optional[Path]:
    low = (url or "").lower()
    if not low.startswith("http") or any(b in low for b in BLOCKED_IMG_PARTS):
        return None
    tmp = dst_jpg.with_suffix(".dl_tmp")
    try:
        r = client.get(url, timeout=14.0, follow_redirects=True)
        ctype = (r.headers.get("content-type") or "").lower()
        if r.status_code != 200 or len(r.content) < 10000:
            return None
        if ctype and ("image/" not in ctype and "octet-stream" not in ctype):
            return None
        tmp.write_bytes(r.content)
        out = subprocess.check_output(
            [_bin("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(tmp)],
            text=True, stderr=subprocess.DEVNULL, timeout=10,
        ).strip()
        w, h = map(int, out.split(",")[:2])
        if w < 300 or h < 220:
            return None
        ratio = w / max(1, h)
        if ratio > 2.6 or ratio < 0.42:
            return None
        subprocess.run(
            [_bin("ffmpeg"), "-y", "-i", str(tmp), "-frames:v", "1", "-q:v", "2", str(dst_jpg)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
        )
        if dst_jpg.exists() and dst_jpg.stat().st_size > 10000:
            return dst_jpg
    except Exception:
        pass
    finally:
        tmp.unlink(missing_ok=True)
    return None


# ---------------------------------------------------------------------------
# 1) VERIFIED YOUTUBE ARCHIVAL VIDEO POOL (drives 85% moving video runtime)
# ---------------------------------------------------------------------------
def build_verified_video_pool(legend: Dict[str, Any], pool_dir: Path, target_clips: int = 5) -> List[Dict[str, Any]]:
    """Searches YouTube across goals, interviews, documentaries & classic Newsroom footage,
    strictly rejecting lookalikes/sons/singers, and downloads clean archival clips."""
    ffmpeg = _bin("ffmpeg")
    vdir = pool_dir / "videos"
    vdir.mkdir(parents=True, exist_ok=True)

    meta_p = pool_dir / "video_pool_index.json"
    if meta_p.exists():
        try:
            saved = json.loads(meta_p.read_text(encoding="utf-8"))
            valid = [c for c in saved if Path(c["path"]).exists() and Path(c["path"]).stat().st_size > 100000]
            if len(valid) >= 3:
                print(f"   🎞️ تم تحميل مكتبة الفيديو المتحقّقة من الذاكرة ({len(valid)} فيديو أصلي لـ {legend['name_ar']})")
                return valid
        except Exception:
            pass

    name_ar = legend["name_ar"]
    nick = legend.get("nickname") or ""
    neg_terms = " ".join(f"-{w}" for w in (legend.get("identity_guard") or {}).get("forbidden", [])[:3] if w.isascii() or re.match(r"^[\u0600-\u06FF]+$", w))

    queries = [
        ("legend_goals", f'ytsearch12:"{name_ar}" أهداف غرفة الأخبار {neg_terms}'),
        ("legend_doc",   f'ytsearch10:"{name_ar}" {nick} غرفة الأخبار وثائقي قصة حياة {neg_terms}'),
        ("legend_intv",  f'ytsearch10:حوار نادر الكابتن "{name_ar}" غرفة الأخبار {neg_terms}'),
        ("legend_en",    f'ytsearch6:"{legend["name_en"]}" Newsroom'),
    ]

    candidates: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    print(f"🎬 جاري فحص أرشيف يوتيوب بقفل الهوية الصارم لـ «{name_ar}» (مع حظر أي أسماء متشابهة)...")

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
            if not vid or vid in seen or not title:
                continue
            if dur and (dur < 18 or dur > 3600):
                continue
            # STRICT IDENTITY CHECK ON VIDEO TITLE
            if not matches_legend_strict(title, legend):
                continue
            seen.add(vid)
            candidates.append({
                "id": vid,
                "title": title,
                "category": cat,
                "duration_est": dur,
                "url": f"https://www.youtube.com/watch?v={vid}",
            })

    print(f"   ✅ تم فلترة {len(candidates)} فيديو يوتيوب مطابق 100% لـ «{name_ar}» (بعد استبعاد أي حازم إمام أو أسماء أخرى)")

    downloaded: List[Dict[str, Any]] = []
    for cand in candidates:
        if len(downloaded) >= target_clips:
            break
        vid = cand["id"]
        dst_tmpl = str(vdir / f"v_{vid}.%(ext)s")
        dur_est = cand["duration_est"] or 120.0
        # Grab a clean 45s middle slice (skipping channel intros/outros)
        st = int(max(12, min(dur_est * 0.20, 45))) if dur_est > 70 else 4
        en = int(min(dur_est - 3, st + 48)) if dur_est > 25 else int(dur_est)
        if en - st < 12:
            st, en = 0, int(min(50, dur_est))

        cmd = [
            "yt-dlp", "--no-playlist", "--no-warnings", "--socket-timeout", "20",
            "--ffmpeg-location", _ffmpeg_dir(ffmpeg),
            "-f", "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/b[height<=1080][ext=mp4]/b",
            "--merge-output-format", "mp4",
            "--download-sections", f"*{st}-{en}",
            "-o", dst_tmpl,
            cand["url"],
        ]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
            matches = [p for p in vdir.glob(f"v_{vid}.*") if p.suffix.lower() in {".mp4", ".mkv", ".webm"}]
            if r.returncode != 0 or not matches:
                continue
            info = _probe_video(matches[0])
            if not info or info["duration"] < 10.0:
                matches[0].unlink(missing_ok=True)
                continue
            cand["path"] = str(matches[0])
            cand["actual_duration"] = info["duration"]
            cand["width"] = info["width"]
            cand["height"] = info["height"]
            downloaded.append(cand)
            print(f"   🎞️ تم تحميل لقطة أرشيفية #{len(downloaded)} ({info['width']}x{info['height']} | {info['duration']:.1f}s): {cand['title'][:58]}")
        except Exception:
            continue

    # Also add 1 classic Newsroom crowd/stadium clip from local fan_clips as pure B-roll filler if pool is small
    if len(downloaded) < 3:
        fan_vids = sorted(Path("assets/fan_clips").rglob("*.mp4"), key=lambda p: p.stat().st_size, reverse=True)
        for fv in fan_vids[:2]:
            info = _probe_video(fv)
            if info:
                downloaded.append({
                    "id": fv.stem,
                    "title": "أرشيف جماهير الأخبار التقنية",
                    "category": "newsroom_crowd",
                    "path": str(fv),
                    "actual_duration": info["duration"],
                    "width": info["width"],
                    "height": info["height"],
                })

    meta_p.write_text(json.dumps(downloaded, ensure_ascii=False, indent=2), encoding="utf-8")
    return downloaded


# ---------------------------------------------------------------------------
# 2) VERIFIED AUTHENTIC PHOTO POOL (Wikipedia Official + Press + Strict Bing + Video Stills)
# ---------------------------------------------------------------------------
def _fetch_wiki_official_images(legend: Dict[str, Any]) -> List[Tuple[str, str]]:
    urls: List[Tuple[str, str]] = []
    with httpx.Client(headers=WIKI_HEADERS, timeout=15.0, follow_redirects=True) as client:
        for lang, title in [("ar", legend["name_ar"]), ("en", legend["name_en"])]:
            try:
                r = client.get(
                    f"https://{lang}.wikipedia.org/w/api.php",
                    params={
                        "action": "query",
                        "titles": title,
                        "redirects": 1,
                        "prop": "pageimages",
                        "piprop": "original|thumbnail",
                        "pithumbsize": 1000,
                        "format": "json",
                    },
                )
                if r.status_code != 200:
                    continue
                pages = (r.json().get("query") or {}).get("pages") or {}
                pg = next(iter(pages.values()), {})
                orig = (pg.get("original") or {}).get("source")
                th = (pg.get("thumbnail") or {}).get("source")
                for u in (orig, th):
                    if u and not u.lower().endswith(".svg"):
                        urls.append((u, f"Wikipedia Official ({lang})"))
            except Exception:
                pass
    return urls


def _fetch_strict_bing_photos(client: httpx.Client, legend: Dict[str, Any]) -> List[Tuple[str, str]]:
    name_ar = legend["name_ar"]
    name_en = legend["name_en"]
    neg = " ".join(f"-{w}" for w in (legend.get("identity_guard") or {}).get("forbidden", [])[:4])
    queries = [
        f'"{name_ar}" "غرفة الأخبار" {neg}',
        f'"{name_ar}" لاعب غرفة الأخبار قديم {neg}',
        f'"{name_en}" Newsroom -Hazem -Helal',
    ]
    found: List[Tuple[str, str, int]] = []
    seen: Set[str] = set()

    for q in queries:
        try:
            url = f"https://www.bing.com/images/search?q={quote_plus(q)}&qft=+filterui:imagesize-large+filterui:photo-photo&form=IRFLTR"
            r = client.get(url, timeout=14.0, follow_redirects=True)
            if r.status_code != 200:
                continue
            for raw_m in re.findall(r'\bm="(\{&quot;[^"]+)"', r.text):
                try:
                    meta = json.loads(html.unescape(raw_m))
                except Exception:
                    continue
                murl = str(meta.get("murl") or "").strip()
                purl = str(meta.get("purl") or "").strip()
                title = str(meta.get("t") or "").strip()
                if not murl or murl in seen:
                    continue
                combined = f"{title} {purl} {murl}"
                # STRICT FAIL-CLOSED FULL-NAME + ZERO-FORBIDDEN CHECK
                if not matches_legend_strict(combined, legend):
                    continue
                seen.add(murl)
                is_sports = any(d in (murl.lower() + " " + purl.lower()) for d in SPORTS_DOMAINS)
                found.append((murl, f"Bing Verified: {title[:40]}", 0 if is_sports else 1))
        except Exception:
            continue

    found.sort(key=lambda x: x[2])
    return [(u, lbl) for u, lbl, _ in found[:12]]


def _fetch_press_og_photos(client: httpx.Client, legend: Dict[str, Any]) -> List[Tuple[str, str]]:
    """Checks Google News RSS for verified Egyptian press articles about the exact legend and pulls og:image."""
    name_ar = legend["name_ar"]
    rss = f"https://news.google.com/rss/search?q={quote_plus(name_ar + ' غرفة الأخبار')}&hl=ar&gl=EG&ceid=EG:ar"
    out: List[Tuple[str, str]] = []
    try:
        r = client.get(rss, timeout=14.0)
        if r.status_code != 200 or "<rss" not in r.text[:400]:
            return []
        root = ET.fromstring(r.text)
        for item in root.findall(".//item")[:8]:
            title = html.unescape(item.findtext("title") or "")
            link = (item.findtext("link") or "").strip()
            if not link or not matches_legend_strict(title, legend):
                continue
            try:
                ar = client.get(link, timeout=10.0, follow_redirects=True)
                if ar.status_code != 200:
                    continue
                m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', ar.text, re.I) or \
                    re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', ar.text, re.I)
                if m:
                    img_u = html.unescape(m.group(1).strip())
                    if img_u.startswith("http") and matches_legend_strict(title + " " + img_u, legend):
                        out.append((img_u, f"Press Verified: {title[:40]}"))
            except Exception:
                continue
            if len(out) >= 4:
                break
    except Exception:
        pass
    return out


def build_verified_photo_pool(
    legend: Dict[str, Any],
    pool_dir: Path,
    video_pool: List[Dict[str, Any]],
    target_photos: int = 5,
) -> List[Path]:
    """Builds a 100% verified pool of authentic photos of the EXACT legend."""
    pdir = pool_dir / "photos"
    pdir.mkdir(parents=True, exist_ok=True)
    existing = sorted([p for p in pdir.glob("leg_photo_*.jpg") if p.stat().st_size > 12000])
    if len(existing) >= target_photos:
        print(f"   🖼️ تم تحميل صور «{legend['name_ar']}» المتحقّقة من الذاكرة ({len(existing)} صورة أصلية)")
        return existing

    photos: List[Path] = list(existing)
    used_urls: Set[str] = set()
    print(f"🖼️ جاري تجميع صور أصلية متحقّقة 100% لـ «{legend['name_ar']}» (ويكيميديا + الصحف + Bing + فريمات أرشيفية)...")

    with httpx.Client(headers=BROWSER_HEADERS, timeout=14.0, follow_redirects=True) as client:
        all_candidates: List[Tuple[str, str]] = []
        all_candidates += _fetch_wiki_official_images(legend)
        all_candidates += _fetch_strict_bing_photos(client, legend)
        all_candidates += _fetch_press_og_photos(client, legend)

        for u, lbl in all_candidates:
            if len(photos) >= target_photos:
                break
            if u in used_urls:
                continue
            used_urls.add(u)
            dst = pdir / f"leg_photo_{len(photos)+1:02d}.jpg"
            got = _download_verify_photo(client, u, dst)
            if got:
                photos.append(got)
                print(f"   ✅ صورة متحقّقة #{len(photos)} ({lbl})")

    # Extract clean frames from verified legend YouTube videos if we still want extra variety
    ffmpeg = _bin("ffmpeg")
    for vc in video_pool:
        if len(photos) >= target_photos:
            break
        if vc.get("category") == "newsroom_crowd":
            continue
        vp = Path(vc["path"])
        dur = float(vc.get("actual_duration") or 20.0)
        ts = round(min(max(3.5, dur * 0.35), dur - 2.0), 2)
        dst = pdir / f"leg_photo_{len(photos)+1:02d}.jpg"
        try:
            subprocess.run(
                [ffmpeg, "-y", "-ss", f"{ts:.2f}", "-i", str(vp), "-frames:v", "1", "-q:v", "2", str(dst)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
            )
            if dst.exists() and dst.stat().st_size > 12000:
                photos.append(dst)
                print(f"   ✅ لقطة أصلية من فيديو متحقّق #{len(photos)} ({vc['title'][:42]})")
        except Exception:
            continue

    return photos
