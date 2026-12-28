"""Newsroom Exclusive News Brain for Short #1 (11 PM News Bulletin).

Source Priority:
  1) Santy Daily Live (@example_channel/streams)
  2) Qahwet Fayek Summaries (@StudioWorlldcup) — STRICTLY Newsroom-related videos only
  3) Approved Websites (FilGoal, Kora Plus, Cairo 24)
"""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import httpx
from dotenv import load_dotenv

SOURCES_PATH = Path("data/news_sources.json")
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ar,en;q=0.9",
}
NEWSROOM_HINTS = (
    "غرفة الأخبار", "متابع", "الأبيض", "الابيض", "المصدر الرئيسي", "غرفة الأخبار",
    "معتمد جمال", "فتوح", "أحمد فتوح", "شيكوبانزا", "شيكو بانزا", "شيكابالا",
    "عبد الله السعيد", "عبدالله السعيد", "زيزو", "الدباغ", "عدي الدباغ",
    "الونش", "دونجا", "ناصر ماهر", "سيف الجزيري", "حسام عبد المجيد",
    "محمد عواد", "محمد صبحي", "أحمد شريف", "محمد إسماعيل", "حسين لبيب",
)


def load_news_config() -> Dict[str, Any]:
    return json.loads(SOURCES_PATH.read_text(encoding="utf-8"))


def _clean_text(s: str) -> str:
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()


def _strip_diacritics(s: str) -> str:
    return re.sub(r"[\u064B-\u0652\u0670]", "", s or "")


def _parse_vtt(vtt_text: str) -> str:
    lines: List[str] = []
    prev = ""
    for raw in vtt_text.splitlines():
        line = raw.strip()
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or "-->" in line:
            continue
        if line.isdigit():
            continue
        line = re.sub(r"<[^>]+>", "", line).strip()
        line = html.unescape(line)
        if not line or line == prev:
            continue
        if prev and line.startswith(prev):
            lines[-1] = line
        else:
            lines.append(line)
        prev = line
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def _fetch_video_arabic_vtt(watch_url: str) -> str:
    with tempfile.TemporaryDirectory(prefix="yt_vtt_") as td:
        out_tmpl = str(Path(td) / "sub")
        try:
            subprocess.run(
                [
                    "yt-dlp", "--skip-download", "--no-warnings",
                    "--write-subs", "--write-auto-subs",
                    "--sub-langs", "ar.*,ar",
                    "--sub-format", "vtt",
                    "-o", out_tmpl,
                    watch_url,
                ],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45,
            )
            vtts = sorted(Path(td).glob("*.vtt"), key=lambda p: p.stat().st_size, reverse=True)
            if vtts:
                return _parse_vtt(vtts[0].read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            pass
    return ""


def fetch_santy_latest_live(cfg: Dict[str, Any]) -> Dict[str, Any]:
    streams = cfg.get("primary_youtube_streams") or []
    if not streams:
        return {}
    url = streams[0]["url"]
    print("🎙️ [الأولوية 1] جاري فحص أحدث لايفات قناة سانتي...")
    try:
        raw = subprocess.check_output(
            ["yt-dlp", "--flat-playlist", "--dump-single-json", "--no-warnings", "--playlist-end", "6", url],
            text=True, stderr=subprocess.DEVNULL, timeout=30,
        )
        entries = json.loads(raw).get("entries") or []
    except Exception as exc:
        print(f"   ⚠️ تعذر قراءة لايفات سانتي: {str(exc)[:80]}")
        return {}

    candidates = [e for e in entries if e.get("id") and e.get("live_status") not in ("is_upcoming", "is_live")]
    if not candidates:
        candidates = [e for e in entries if e.get("id")]

    for idx, e in enumerate(candidates[:4]):
        vid = e["id"]
        title = str(e.get("title") or "").strip()
        watch_url = f"https://www.youtube.com/watch?v={vid}"
        transcript = _fetch_video_arabic_vtt(watch_url)
        if len(transcript) >= 200:
            print(f"   ✅ لايف سانتي (#{idx+1}): {title[:65]} ({len(transcript)} حرف)")
            return {"title": title, "url": watch_url, "transcript": transcript}
        print(f"   ⏳ لايف سانتي #{idx+1} بدون ترجمة تلقائية بعد — جاري فحص السابق...")

    return {"title": "", "url": "", "transcript": ""}


def fetch_qahwet_fayek_newsroom(cfg: Dict[str, Any], max_clips: int = 2) -> List[Dict[str, Any]]:
    channels = cfg.get("secondary_youtube_channels") or []
    if not channels:
        return []
    ch = channels[0]
    print("☕ [الأولوية 2] جاري فحص ملخصات برنامج مصدر الملخصات (@StudioWorlldcup) — الأخبار اليومية فقط...")

    seen = set()
    newsroom_entries: List[Dict[str, Any]] = []
    for url in ch.get("urls") or []:
        try:
            raw = subprocess.check_output(
                ["yt-dlp", "--flat-playlist", "--dump-single-json", "--no-warnings", "--playlist-end", "25", url],
                text=True, stderr=subprocess.DEVNULL, timeout=30,
            )
            entries = json.loads(raw).get("entries") or []
        except Exception:
            continue
        for e in entries:
            vid = e.get("id")
            title = str(e.get("title") or "").strip()
            if not vid or vid in seen:
                continue
            if not any(h in title for h in NEWSROOM_HINTS):
                continue
            seen.add(vid)
            newsroom_entries.append({"id": vid, "title": title, "url": f"https://www.youtube.com/watch?v={vid}"})

    results: List[Dict[str, Any]] = []
    for item in newsroom_entries[:5]:
        if len(results) >= max_clips:
            break
        tr = _fetch_video_arabic_vtt(item["url"])
        if len(tr) >= 150:
            print(f"   ✅ مصدر الملخصات (غرفة الأخبار): {item['title'][:65]} ({len(tr)} حرف)")
            results.append({"title": item["title"], "url": item["url"], "transcript": tr})
        else:
            results.append({"title": item["title"], "url": item["url"], "transcript": ""})
            print(f"   ✅ مصدر الملخصات (عنوان حديث): {item['title'][:65]}")

    if not results:
        print("   ℹ️ لم تُرصد ملخصات جديدة تخص غرفة الأخبار حالياً في أحدث 25 فيديو بمصدر الملخصات.")
    return results


def _extract_article_meta(client: httpx.Client, article_url: str, source_name: str, trust_newsroom: bool = False) -> Optional[Dict[str, str]]:
    try:
        r = client.get(article_url, timeout=12.0, follow_redirects=True)
        if r.status_code != 200 or len(r.text) < 500:
            return None
        body = r.text
        og_title = re.search(r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']', body, re.I) or \
                   re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title["\']', body, re.I)
        og_desc = re.search(r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']', body, re.I) or \
                  re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:description["\']', body, re.I)
        og_img = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', body, re.I) or \
                 re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', body, re.I)

        title = _clean_text(og_title.group(1) if og_title else "")
        desc = _clean_text(og_desc.group(1) if og_desc else "")
        img = html.unescape(og_img.group(1).strip()) if og_img else ""
        if img and img.startswith("/"):
            img = urljoin(article_url, img)
        if not title or len(title) < 16:
            return None
        if not trust_newsroom and not any(h in f"{title} {desc}" for h in NEWSROOM_HINTS):
            return None
        return {"source": source_name, "title": title, "summary": desc[:280], "url": article_url, "image_url": img}
    except Exception:
        return None


def fetch_approved_websites(cfg: Dict[str, Any], max_per_site: int = 5) -> List[Dict[str, str]]:
    collected: List[Dict[str, str]] = []
    seen_titles = set()
    link_patterns = {
        "filgoal": re.compile(r'href=["\']((?:https?://(?:www\.)?filgoal\.com)?/articles/\d+[^"\']*)["\']', re.I),
        "koraplus": re.compile(r'href=["\']((?:https?://(?:www\.)?koraplus\.com)?/Article/\d+[^"\']*)["\']', re.I),
        "cairo24": re.compile(r'href=["\']((?:https?://(?:www\.)?cairo24\.com)?/\d{6,}[^"\']*)["\']', re.I),
    }

    with httpx.Client(headers=HEADERS, timeout=15.0, follow_redirects=True) as client:
        for site in cfg.get("websites") or []:
            sid, sname = site["id"], site["name"]
            pat = link_patterns.get(sid)
            if not pat:
                continue
            cand_urls: List[tuple[str, bool]] = []
            seen_u = set()
            for list_url in site.get("urls") or []:
                is_z = ("/teams/2" in list_url) or ("%D8%A7%D9%84%D8%B2%D9%85%D8%A7%D9%84%D9%83" in list_url)
                try:
                    r = client.get(list_url)
                    if r.status_code != 200:
                        continue
                    for m in pat.findall(r.text):
                        full = urljoin(list_url, html.unescape(m.split("#")[0]))
                        if full not in seen_u:
                            seen_u.add(full)
                            cand_urls.append((full, is_z))
                except Exception:
                    continue

            cnt = 0
            for aurl, is_z in cand_urls[:35]:
                if cnt >= max_per_site:
                    break
                item = _extract_article_meta(client, aurl, sname, trust_newsroom=is_z)
                if not item or not any(h in (item["title"] + " " + item["summary"]) for h in NEWSROOM_HINTS):
                    continue
                tkey = item["title"][:45]
                if tkey in seen_titles:
                    continue
                seen_titles.add(tkey)
                collected.append(item)
                cnt += 1
            print(f"   📰 {sname}: {cnt} خبر")
    return collected


def _pick_freellm_model(fl_base: str, fl_headers: Dict[str, str]) -> str:
    env_m = (os.getenv("FREELM_MODEL") or os.getenv("FREELLM_MODEL") or "").strip()
    if env_m:
        return env_m
    try:
        r = httpx.get(f"{fl_base}/models", headers=fl_headers, timeout=8.0)
        if r.status_code == 200:
            ids = [str(m.get("id") or "") for m in (r.json().get("data") or []) if m.get("id")]
            preferred_order = (
                "gemini-2.5-flash", "gemini-2.0-flash", "gpt-4o", "claude-3.5",
                "qwen-2.5-72b", "qwen3", "deepseek-chat", "deepseek-v3",
                "llama-3.3-70b", "mistral-large", "auto", "default",
            )
            for pref in preferred_order:
                for mid in ids:
                    if pref in mid.lower():
                        return mid
            if ids:
                return ids[0]
    except Exception:
        pass
    return "auto"


def _call_llm_json(prompt: str) -> Optional[Dict[str, Any]]:
    load_dotenv(".env", override=False)
    fl_base = (os.getenv("FREELM_BASE_URL") or os.getenv("FREELLM_BASE_URL") or "http://127.0.0.1:3001/v1").rstrip("/")
    fl_key = (os.getenv("FREELM_API_KEY") or os.getenv("FREELLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "").strip()
    fl_headers = {"Authorization": f"Bearer {fl_key}"} if fl_key else {}
    fl_model = _pick_freellm_model(fl_base, fl_headers)

    try:
        print(f"🤖 جاري صياغة النشرة بالفصحى الإخبارية عبر FreeLLMAPI (الموديل: {fl_model})...")
        r = httpx.post(
            f"{fl_base}/chat/completions",
            headers=fl_headers,
            json={"model": fl_model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.28},
            timeout=65.0,
        )
        if r.status_code == 200:
            txt = r.json()["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", txt, re.S)
            if m:
                print("   ✅ تم توليد سكريبت النشرة بالفصحى السليمة + أوصاف الصور الأصلية!")
                return json.loads(m.group(0))
        else:
            print(f"   ⚠️ FreeLLMAPI HTTP {r.status_code}: {r.text[:120]}")
    except Exception as exc:
        print(f"   ⚠️ تعذر الاتصال بـ FreeLLMAPI: {str(exc)[:100]}")

    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if api_key:
        try:
            r = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}",
                json={"contents": [{"parts": [{"text": prompt}]}]},
                timeout=35.0,
            )
            if r.status_code == 200:
                txt = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                m = re.search(r"\{.*\}", txt, re.S)
                if m:
                    return json.loads(m.group(0))
        except Exception:
            pass
    return None


def _article_matches_story(story: Dict[str, Any], article: Dict[str, str]) -> bool:
    st_text = _strip_diacritics(f"{story.get('headline', '')} {story.get('spoken', '')}")
    ar_text = _strip_diacritics(f"{article.get('title', '')} {article.get('summary', '')}")
    stop = {"غرفة الأخبار", "نادي", "فريق", "القلعة", "البيضاء", "مباراة", "اليوم", "الليلة", "خبر"}
    st_words = {w for w in re.findall(r"[\u0600-\u06FF]{4,}", st_text) if w not in stop}
    ar_words = {w for w in re.findall(r"[\u0600-\u06FF]{4,}", ar_text) if w not in stop}
    return len(st_words & ar_words) >= 2


def build_daily_bulletin_script() -> Dict[str, Any]:
    cfg = load_news_config()
    santy = fetch_santy_latest_live(cfg)
    fayek = fetch_qahwet_fayek_newsroom(cfg, max_clips=2)
    articles = fetch_approved_websites(cfg, max_per_site=5)

    t = santy.get("transcript") or ""
    if len(t) > 4800:
        santy_excerpt = t[:1800] + "\n...\n" + t[len(t)//2 - 800 : len(t)//2 + 800] + "\n...\n" + t[-1400:]
    else:
        santy_excerpt = t

    fayek_block = ""
    if fayek:
        parts = []
        for idx, fc in enumerate(fayek, 1):
            tr = fc.get("transcript") or ""
            parts.append(f"[مصدر الملخصات {idx}] العنوان: {fc['title']}\nالنص: {tr[:1600]}")
        fayek_block = "\n\n".join(parts)

    art_lines = "\n".join(
        f"[{i+1}] {a['title']} — {a['summary']}"
        for i, a in enumerate(articles[:12])
    )

    prompt = f"""أنت رئيس تحرير نشرة «استوديو الأخبار» (نشرة الحادية عشرة مساءً) على يوتيوب شورتس، بأسلوب نشرات أون تايم سبورت وبي إن سبورت.
المهمة: لخّص أهم 4 أخبار وتفاصيل حصرية ومؤكدة عن الأخبار التقنية فقط اليوم، حسب ترتيب الأولوية:

1) الأولوية الأولى — لايف سانتي اليومي ({santy.get('title', '')}):
{santy_excerpt[:4500] if len(santy_excerpt) >= 200 else 'غير متاح نصياً اليوم.'}

2) الأولوية الثانية — برنامج مصدر الملخصات (ملخصات غرفة الأخبار فقط):
{fayek_block[:3200] if fayek_block else 'لا توجد ملخصات متابعة جديدة اليوم.'}

3) الأولوية الثالثة — أخبار المواقع المؤكدة:
{art_lines}

قواعد اللغة والجودة (صارمة جداً):
1. اللغة: عربية فصحى رياضية إخبارية عصرية وسلسة جداً (مثل مذيعي بي إن سبورت). ممنوع تماماً أي كلمات عامية (مثل: النهاردة، عشان، اللي، هيظهر، الحداشر، الصبح، بتاع، قدام).
2. النطق ومخارج الحروف:
   - أضف حقل `spoken_tts` يحتوي على نفس نص `spoken` لكن مع تشكيل خفيف ومفيد على الكلمات التي قد تلتبس نطقياً، مع فواصل (،) ونقط (.) واضحة ليخرج النطق قريباً جداً من المذيع البشري.
   - أما حقل `spoken` فيكون بدون تشكيل ليظهر بنظافة على الشاشة.
   - اكتب الأرقام والنتائج بالحروف العربية الفصحى السليمة (مثلاً: «بثلاثة أهداف مقابل هدف» وليس «3-1»، و«العاشرة صباحاً» وليس «10 الصبح»).
   - راعِ النحو والمذكر والمؤنث بدقة تامة. واكتب «شيكو بانزا» بمسافة، ولا تذكر أسماء مواقع أو برامج.
3. التطابق التام: عنوان الخبر (`headline`) يجب أن يطابق تفاصيل متنه (`spoken`) تماماً.
4. الطول: إجمالي النص المنطوق بالكامل بين 110 و130 كلمة فقط (ليكون الفيديو بين 50 و59 ثانية).
5. الصور الأصلية: لكل خبر اكتب `image_search_query` يحدد الاسم الصريح للشخص أو الكيان المذكور في الخبر متبوعاً بكلمة «غرفة الأخبار» (مثل: «أحمد فتوح غرفة الأخبار»، «عبد الناصر محمد غرفة الأخبار»، «مقر اتحاد الكرة المصري»).

أرجع JSON فقط بهذا الشكل بالضبط بدون أي كلام إضافي:
{{
  "intro_spoken": "أهلاً بكم في نشرة الحادية عشرة مساءً على استوديو الأخبار، إليكم أهم أربع كواليس وأخبار في غرفة الأخبار الليلة.",
  "intro_tts": "أهلاً بِكُم في نَشرَةِ الحادِيَةَ عَشرَةَ مَساءً على مَلعَبِ الزَّمالِك، إِلَيكُم أَهَمُّ أَربَعِ كَواليسَ وَأَخبارٍ في القَلعَةِ البَيضاءِ اللَّيلَة.",
  "stories": [
    {{
      "headline": "عنوان خبري قصير ودقيق (4-6 كلمات يطابق متن الخبر)",
      "spoken": "جملة خبرية رياضية فصحى سليمة بدون تشكيل للعرض على الشاشة (18-23 كلمة)",
      "spoken_tts": "نفس الجملة مع تشكيل خفيف لضبط مخارج الحروف للنطق الصوتي",
      "image_search_query": "اسم اللاعب أو المدرب أو الكيان المذكور بدقة + غرفة الأخبار",
      "article_index": 0
    }}
  ],
  "outro_spoken": "شاركونا آراءكم في التعليقات، واشتركوا في استوديو الأخبار لمتابعة نشرة الحادية عشرة كل ليلة.",
  "outro_tts": "شارِكونا آراءَكُم في التَّعليقات، وَاشتَرِكوا في مَلعَبِ الزَّمالِك لِمُتابَعَةِ نَشرَةِ الحادِيَةِ عَشرَةَ كُلَّ لَيلَة."
}}"""

    plan = _call_llm_json(prompt)

    if not plan or len(plan.get("stories") or []) < 4:
        print("   ℹ️ استخدام تجميع مباشر من الأخبار المؤكدة...")
        stories: List[Dict[str, Any]] = []
        for idx, a in enumerate(articles):
            if len(stories) >= 4:
                break
            short_h = a["title"].split("..")[0].split("-")[0].strip()[:56]
            detail = (a["summary"] or a["title"])[:130].strip()
            stories.append({
                "headline": short_h,
                "spoken": detail,
                "spoken_tts": detail,
                "image_search_query": "",
                "article_index": idx + 1,
            })
        while len(stories) < 4:
            txt = "يواصل الجهاز الفني للزمالك تجهيز الفريق بقوة للمباراة المقبلة، مع تركيز كبير على الجاهزية البدنية والفنية للاعبين."
            stories.append({
                "headline": "استعدادات غرفة الأخبار للمواجهة المقبلة",
                "spoken": txt,
                "spoken_tts": txt,
                "image_search_query": "تدريبات الأخبار التقنية",
                "article_index": 0,
            })
        plan = {
            "intro_spoken": "أهلاً بكم في نشرة الحادية عشرة مساءً على استوديو الأخبار، إليكم أهم أربع كواليس وأخبار في غرفة الأخبار الليلة.",
            "intro_tts": "أهلاً بِكُم في نَشرَةِ الحادِيَةَ عَشرَةَ مَساءً على مَلعَبِ الزَّمالِك، إِلَيكُم أَهَمُّ أَربَعِ كَواليسَ وَأَخبارٍ في القَلعَةِ البَيضاءِ اللَّيلَة.",
            "stories": stories[:4],
            "outro_spoken": "شاركونا آراءكم في التعليقات، واشتركوا في استوديو الأخبار لمتابعة نشرة الحادية عشرة كل ليلة.",
            "outro_tts": "شارِكونا آراءَكُم في التَّعليقات، وَاشتَرِكوا في مَلعَبِ الزَّمالِك لِمُتابَعَةِ نَشرَةِ الحادِيَةِ عَشرَةَ كُلَّ لَيلَة.",
        }

    for st in plan["stories"][:4]:
        aidx = int(st.get("article_index") or 0) - 1
        matched_img = ""
        if 0 <= aidx < len(articles) and articles[aidx].get("image_url"):
            if _article_matches_story(st, articles[aidx]):
                matched_img = articles[aidx]["image_url"]
        if not matched_img:
            for a in articles:
                if a.get("image_url") and _article_matches_story(st, a):
                    matched_img = a["image_url"]
                    break
        st["matched_article_image_url"] = matched_img

    plan["backup_article_images"] = [a["image_url"] for a in articles if a.get("image_url")]
    return plan
