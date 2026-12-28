"""Deep Multi-Source Research, 2-Source Verification & Documentary Script Agent (Full + 60s Pilot)."""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus

import httpx
from dotenv import load_dotenv

load_dotenv(".env", override=True)

ROSTER_PATH = Path("config/series_roster.json")
OUT_ROOT = Path("output/longform")

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8,en;q=0.7",
}
# Wikimedia requires a descriptive custom User-Agent (otherwise returns 403 / empty body)
WIKI_HEADERS = {
    "User-Agent": "NewsroomElNewsroomResearchBot/1.0 (https://youtube.com; documentary-research)",
    "Accept": "application/json",
}


def _clean_html_text(raw: str) -> str:
    txt = re.sub(r"<(script|style|noscript|nav|footer|header)[^>]*>.*?</\1>", " ", raw or "", flags=re.S | re.I)
    txt = html.unescape(re.sub(r"<[^>]+>", " ", txt))
    return re.sub(r"\s+", " ", txt).strip()


def _extract_json_obj(raw_txt: str) -> Optional[Dict[str, Any]]:
    if not raw_txt:
        return None
    cleaned = raw_txt.strip()
    # Strip markdown code fences if present
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    # Grab outermost JSON object
    i0 = cleaned.find("{")
    i1 = cleaned.rfind("}")
    if i0 == -1:
        return None
    cand = cleaned[i0 : (i1 + 1 if i1 > i0 else len(cleaned))]

    for attempt in range(3):
        try:
            return json.loads(cand, strict=False)
        except Exception:
            if attempt == 0:
                # Remove trailing commas before } or ]
                cand = re.sub(r",\s*([}\]])", r"\1", cand)
            elif attempt == 1:
                # Escape raw newlines inside quoted values
                cand = re.sub(r"(?<=[:,\[\{])\s*\n\s*", " ", cand)
                # Attempt closing truncated JSON cleanly if needed
                open_braces = cand.count("{") - cand.count("}")
                open_brackets = cand.count("[") - cand.count("]")
                if open_braces > 0 or open_brackets > 0:
                    # Trim dangling incomplete key/value after last complete comma or brace
                    last_good = max(cand.rfind("}"), cand.rfind("]"))
                    if last_good > len(cand) // 2:
                        cand = cand[: last_good + 1]
                        ob = cand.count("{") - cand.count("}")
                        oq = cand.count("[") - cand.count("]")
                        cand = cand + ("]" * max(0, oq)) + ("}" * max(0, ob))
    return None


# ---------------------------------------------------------------------------
# 1) WIKIPEDIA AR & EN (Compliant Headers + Direct Title -> Search Fallback)
# ---------------------------------------------------------------------------
def fetch_wikipedia_full(name_exact: str, search_query: str, lang: str = "ar") -> Dict[str, Any]:
    api = f"https://{lang}.wikipedia.org/w/api.php"
    with httpx.Client(headers=WIKI_HEADERS, timeout=18.0, follow_redirects=True) as client:
        titles_to_try = [name_exact]
        try:
            sr = client.get(
                api,
                params={"action": "query", "list": "search", "srsearch": search_query, "srlimit": 3, "format": "json"},
            )
            if sr.status_code == 200:
                for h in ((sr.json().get("query") or {}).get("search") or []):
                    t = str(h.get("title") or "").strip()
                    if t and t not in titles_to_try:
                        titles_to_try.append(t)
        except Exception as exc:
            print(f"   ⚠️ Wikipedia ({lang}) search note: {str(exc)[:80]}")

        for title in titles_to_try:
            try:
                pr = client.get(
                    api,
                    params={
                        "action": "query",
                        "prop": "extracts|info",
                        "inprop": "url",
                        "redirects": 1,
                        "explaintext": 1,
                        "titles": title,
                        "format": "json",
                    },
                )
                if pr.status_code != 200:
                    continue
                pages = ((pr.json().get("query") or {}).get("pages") or {})
                page = next(iter(pages.values()), {})
                extract = (page.get("extract") or "").strip()
                if len(extract) >= 180 and "missing" not in page:
                    return {
                        "source_name": f"ويكيبيديا ({'عربي' if lang == 'ar' else 'إنجليزي'})",
                        "title": page.get("title") or title,
                        "url": page.get("fullurl") or f"https://{lang}.wikipedia.org/wiki/{quote_plus(title)}",
                        "text": extract[:15000],
                    }
            except Exception as exc:
                print(f"   ⚠️ Wikipedia ({lang}) page note: {str(exc)[:80]}")
    return {}


# ---------------------------------------------------------------------------
# 2) PRESS & STATS ARCHIVES (Google News RSS + Optional Tavily/Brave + DuckDuckGo)
# ---------------------------------------------------------------------------
def _fetch_google_news_rss(client: httpx.Client, query: str, limit: int = 5) -> List[Dict[str, str]]:
    rss_url = f"https://news.google.com/rss/search?q={quote_plus(query)}&hl=ar&gl=EG&ceid=EG:ar"
    out: List[Dict[str, str]] = []
    try:
        r = client.get(rss_url, timeout=15.0)
        if r.status_code != 200 or "<rss" not in r.text[:400]:
            return []
        root = ET.fromstring(r.text)
        for item in root.findall(".//item")[:limit]:
            title = _clean_html_text(item.findtext("title") or "")
            link = (item.findtext("link") or "").strip()
            pub = (item.findtext("pubDate") or "").strip()
            src_el = item.find("source")
            src_name = (src_el.text or "").strip() if src_el is not None else "صحافة رياضية"
            desc = _clean_html_text(item.findtext("description") or "")
            if title:
                out.append({
                    "source_group": src_name,
                    "title": title,
                    "url": link,
                    "text": f"[{src_name} | {pub}] {title}\n{desc}",
                })
    except Exception:
        pass
    return out


def _fetch_tavily_search(client: httpx.Client, query: str, limit: int = 4) -> List[Dict[str, str]]:
    key = os.getenv("TAVILY_API_KEY", "").strip()
    if not key:
        return []
    try:
        r = client.post(
            "https://api.tavily.com/search",
            json={"api_key": key, "query": query, "search_depth": "advanced", "max_results": limit},
            timeout=20.0,
        )
        if r.status_code != 200:
            return []
        return [
            {
                "source_group": "Tavily Archive",
                "title": str(x.get("title") or ""),
                "url": str(x.get("url") or ""),
                "text": str(x.get("content") or "")[:3500],
            }
            for x in (r.json().get("results") or [])
            if x.get("content")
        ]
    except Exception:
        return []


def _fetch_ddg_html(client: httpx.Client, query: str, limit: int = 4) -> List[Dict[str, str]]:
    try:
        r = client.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query, "kl": "eg-ar"},
            timeout=15.0,
        )
        if r.status_code != 200:
            return []
        results: List[Dict[str, str]] = []
        for m in re.finditer(r'class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</', r.text, re.S):
            href = html.unescape(m.group(1))
            title = _clean_html_text(m.group(2))
            snip = _clean_html_text(m.group(3))
            if title and snip:
                results.append({"source_group": "أرشيف الويب", "title": title, "url": href, "text": f"{title}\n{snip}"})
            if len(results) >= limit:
                break
        return results
    except Exception:
        return []


def fetch_press_and_stats_archives(name_ar: str, name_en: str) -> List[Dict[str, Any]]:
    docs: List[Dict[str, Any]] = []
    seen_titles = set()
    with httpx.Client(headers=BROWSER_HEADERS, timeout=16.0, follow_redirects=True) as client:
        # 1) Optional Tavily deep search if key exists in .env
        for q in (
            f"{name_ar} غرفة الأخبار مسيرة بطولات أرقام",
            f"{name_en} Newsroom career stats goals honours",
        ):
            for d in _fetch_tavily_search(client, q, limit=3):
                tkey = d["title"][:45]
                if tkey and tkey not in seen_titles:
                    seen_titles.add(tkey)
                    docs.append(d)

        # 2) Reliable Google News RSS across Egyptian sports press
        rss_queries = [
            f"{name_ar} غرفة الأخبار مسيرة بطولات",
            f"{name_ar} غرفة الأخبار (الأهرام OR اليوم السابع OR المصري اليوم OR في الجول)",
            f"{name_ar} تصريحات حوار تاريخ غرفة الأخبار",
        ]
        for q in rss_queries:
            for d in _fetch_google_news_rss(client, q, limit=4):
                tkey = d["title"][:45]
                if tkey not in seen_titles:
                    seen_titles.add(tkey)
                    docs.append(d)
            time.sleep(0.25)

        # 3) DuckDuckGo HTML for Transfermarkt / RSSSF / international stats
        for d in _fetch_ddg_html(client, f"{name_en} Newsroom stats goals", limit=3):
            tkey = d["title"][:45]
            if tkey not in seen_titles:
                seen_titles.add(tkey)
                docs.append(d)

    return docs[:14]


# ---------------------------------------------------------------------------
# 3) YOUTUBE ARCHIVAL GOALS, INTERVIEWS & TRANSCRIPTS
# ---------------------------------------------------------------------------
def fetch_youtube_archival_sources(name_ar: str, name_en: str) -> Dict[str, Any]:
    search_buckets = {
        "goals_and_skills": f"ytsearch10:أهداف ومهارات {name_ar} مع غرفة الأخبار",
        "interviews_and_quotes": f"ytsearch8:حوار نادر {name_ar} يتحدث عن غرفة الأخبار",
        "documentaries_and_stories": f"ytsearch6:قصة حياة ومسيرة {name_ar} أسطورة غرفة الأخبار",
    }
    catalog: Dict[str, List[Dict[str, Any]]] = {}
    seen_ids = set()

    for bucket, query in search_buckets.items():
        items: List[Dict[str, Any]] = []
        try:
            raw = subprocess.check_output(
                ["yt-dlp", "--flat-playlist", "--dump-single-json", "--no-warnings", query],
                text=True, stderr=subprocess.DEVNULL, timeout=35,
            )
            for e in (json.loads(raw).get("entries") or []):
                vid = e.get("id")
                title = str(e.get("title") or "").strip()
                dur = float(e.get("duration") or 0.0)
                if not vid or vid in seen_ids or not title:
                    continue
                seen_ids.add(vid)
                items.append({
                    "id": vid,
                    "title": title,
                    "channel": str(e.get("channel") or e.get("uploader") or ""),
                    "duration_sec": dur,
                    "views": int(e.get("view_count") or 0),
                    "url": f"https://www.youtube.com/watch?v={vid}",
                })
        except Exception as exc:
            print(f"   ⚠️ YouTube ({bucket}) note: {str(exc)[:80]}")
        catalog[bucket] = items

    transcripts: List[Dict[str, str]] = []
    quote_candidates = (catalog.get("interviews_and_quotes") or [])[:3] + (catalog.get("documentaries_and_stories") or [])[:2]
    for vc in quote_candidates:
        if len(transcripts) >= 2:
            break
        with tempfile.TemporaryDirectory(prefix="leg_vtt_") as td:
            try:
                subprocess.run(
                    [
                        "yt-dlp", "--skip-download", "--no-warnings",
                        "--write-subs", "--write-auto-subs", "--sub-langs", "ar.*,ar",
                        "--sub-format", "vtt", "-o", str(Path(td) / "sub"), vc["url"],
                    ],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=35,
                )
                vtts = sorted(Path(td).glob("*.vtt"), key=lambda p: p.stat().st_size, reverse=True)
                if vtts:
                    raw_vtt = vtts[0].read_text(encoding="utf-8", errors="ignore")
                    lines = [
                        html.unescape(re.sub(r"<[^>]+>", "", l).strip())
                        for l in raw_vtt.splitlines()
                        if l.strip() and "-->" not in l and not l.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) and not l.strip().isdigit()
                    ]
                    dedup = []
                    for l in lines:
                        if not dedup or l != dedup[-1]:
                            dedup.append(l)
                    txt = re.sub(r"\s+", " ", " ".join(dedup)).strip()
                    if len(txt) >= 200:
                        transcripts.append({"title": vc["title"], "url": vc["url"], "transcript": txt[:4500]})
            except Exception:
                pass

    return {"clips_by_category": catalog, "interview_transcripts": transcripts}


# ---------------------------------------------------------------------------
# 4) FAIL-SAFE MULTI-PROVIDER LLM ROUTER (FreeLLMAPI 'auto' -> Gemini Discovery -> Mistral/Groq)
# ---------------------------------------------------------------------------
def _discover_gemini_models(gem_key: str) -> Dict[str, List[str]]:
    res = {"text": [], "tts": []}
    if not gem_key:
        return res
    try:
        r = httpx.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={gem_key}", timeout=12.0)
        if r.status_code != 200:
            return res
        for m in (r.json().get("models") or []):
            name = str(m.get("name") or "").replace("models/", "")
            methods = m.get("supportedGenerationMethods") or []
            if "generateContent" not in methods:
                continue
            low = name.lower()
            if "tts" in low:
                res["tts"].append(name)
            elif "gemini" in low and "embedding" not in low and "image" not in low:
                res["text"].append(name)
    except Exception:
        pass
    return res


def _discover_live_gemini_text_models(gem_key: str) -> list[str]:
    found: list[str] = []
    try:
        r = httpx.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={gem_key}", timeout=15.0)
        if r.status_code == 200:
            for m in (r.json().get("models") or []):
                name = str(m.get("name") or "").replace("models/", "")
                low = name.lower()
                if "generateContent" not in (m.get("supportedGenerationMethods") or []):
                    continue
                if any(b in low for b in ("tts", "embedding", "imagen", "veo", "aqa", "robotics", "computer-use", "vision-only")):
                    continue
                if "gemini" in low:
                    found.append(name)
    except Exception:
        pass
    preferred = [
        "gemini-2.5-flash",
        "gemini-2.5-pro",
        "gemini-flash-latest",
        "gemini-pro-latest",
        "gemini-2.0-flash",
        "gemini-2.5-flash-lite",
        "gemini-flash-lite-latest",
    ]
    ordered = [p for p in preferred if p in found] + [x for x in found if x not in preferred]
    return ordered[:8] if ordered else ["gemini-flash-latest", "gemini-2.0-flash", "gemini-flash-lite-latest"]


def _parse_llm_json_payload(raw_txt: str):
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw_txt or "").strip(), flags=re.I)
    for op, cl in (("{", "}"), ("[", "]")):
        i0, i1 = cleaned.find(op), cleaned.rfind(cl)
        if i0 != -1 and i1 > i0:
            chunk = cleaned[i0 : i1 + 1]
            try:
                return json.loads(chunk, strict=False)
            except Exception:
                try:
                    return json.loads(re.sub(r",\s*([}\]])", r"\1", chunk), strict=False)
                except Exception:
                    continue
    return None


def call_deep_llm_json(prompt: str, task_label: str = "LLM JSON", *args, **kwargs):
    """Resilient JSON LLM caller: FreeLLM -> Live-Discovered Gemini (with 503/429 backoff) -> Mistral/Groq/OpenRouter."""
    import os as _os
    import time as _time

    temperature = float(kwargs.get("temperature", 0.35))
    max_tokens = int(kwargs.get("max_tokens", 8192))
    errors: list[str] = []

    # 1) Local FreeLLMAPI (fast skip if port 3001 is closed)
    fl_base = (_os.getenv("FREELM_BASE_URL") or _os.getenv("FREELLM_BASE_URL") or "http://127.0.0.1:3001/v1").rstrip("/")
    fl_key = (_os.getenv("FREELM_API_KEY") or _os.getenv("FREELLM_API_KEY") or _os.getenv("OPENAI_API_KEY") or "").strip()
    try:
        headers = {"Authorization": f"Bearer {fl_key}"} if fl_key else {}
        r = httpx.post(
            f"{fl_base}/chat/completions",
            headers=headers,
            json={
                "model": "auto",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": temperature,
                "max_tokens": max_tokens,
                "response_format": {"type": "json_object"},
            },
            timeout=90.0,
        )
        if r.status_code == 200:
            parsed = _parse_llm_json_payload(r.json()["choices"][0]["message"]["content"] or "")
            if parsed is not None:
                return parsed
            errors.append("FreeLLM(auto): invalid JSON")
        else:
            errors.append(f"FreeLLM(auto): HTTP {r.status_code}")
    except Exception as exc:
        errors.append(f"FreeLLM(auto): {str(exc)[:60]}")

    # 2) Live-discovered Gemini models with 503/429 exponential backoff
    gem_key = (_os.getenv("GEMINI_API_KEY") or "").strip()
    if gem_key:
        live_models = _discover_live_gemini_text_models(gem_key)
        for model in live_models:
            for attempt in range(3):
                try:
                    r = httpx.post(
                        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gem_key}",
                        json={
                            "contents": [{"parts": [{"text": prompt}]}],
                            "generationConfig": {
                                "temperature": temperature,
                                "maxOutputTokens": max_tokens,
                                "responseMimeType": "application/json",
                            },
                        },
                        timeout=120.0,
                    )
                    if r.status_code == 200:
                        cands = r.json().get("candidates") or []
                        txt = "".join(p.get("text", "") for p in ((cands[0].get("content") or {}).get("parts") or [])) if cands else ""
                        parsed = _parse_llm_json_payload(txt)
                        if parsed is not None:
                            return parsed
                        errors.append(f"Gemini({model}): invalid JSON")
                        break
                    elif r.status_code in (429, 500, 502, 503, 504):
                        wait_s = 4 * (2 ** attempt)
                        errors.append(f"Gemini({model}): HTTP {r.status_code} (retry {attempt+1})")
                        _time.sleep(wait_s)
                        continue
                    else:
                        errors.append(f"Gemini({model}): HTTP {r.status_code}")
                        break
                except Exception as exc:
                    errors.append(f"Gemini({model}): {str(exc)[:60]}")
                    _time.sleep(3)

    # 3) Optional OpenAI-compatible cloud fallbacks if configured in .env
    extra_providers = [
        ("Mistral", "https://api.mistral.ai/v1/chat/completions", (_os.getenv("MISTRAL_API_KEY") or "").strip(), "mistral-large-latest"),
        ("Groq", "https://api.groq.com/openai/v1/chat/completions", (_os.getenv("GROQ_API_KEY") or "").strip(), "llama-3.3-70b-versatile"),
        ("OpenRouter", "https://openrouter.ai/api/v1/chat/completions", (_os.getenv("OPENROUTER_API_KEY") or "").strip(), "google/gemini-2.0-flash-001"),
    ]
    for pname, url, key, model in extra_providers:
        if not key:
            continue
        try:
            r = httpx.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": prompt}],
                    "temperature": temperature,
                    "max_tokens": min(max_tokens, 8000),
                    "response_format": {"type": "json_object"},
                },
                timeout=120.0,
            )
            if r.status_code == 200:
                parsed = _parse_llm_json_payload(r.json()["choices"][0]["message"]["content"] or "")
                if parsed is not None:
                    return parsed
                errors.append(f"{pname}({model}): invalid JSON")
            else:
                errors.append(f"{pname}({model}): HTTP {r.status_code}")
        except Exception as exc:
            errors.append(f"{pname}({model}): {str(exc)[:60]}")

    raise RuntimeError(f"تعذر إيجاد مزوّد LLM نشط حالياً ({task_label}).\nتفاصيل المحاولات: " + " | ".join(errors[-10:]))


# ---------------------------------------------------------------------------
# MARKDOWN EXPORTERS
# ---------------------------------------------------------------------------
def write_research_markdown(legend: Dict[str, Any], sheet: Dict[str, Any], dst: Path) -> None:
    p = sheet.get("personal_data") or {}
    z = sheet.get("newsroom_career") or {}
    ext = sheet.get("external_and_national_career") or {}
    lines = [
        f"# ملف البحث والتحقق المزدوج (Research Sheet) — {legend['name_ar']} ({legend['nickname']})",
        f"> **السلسلة:** أسماء أثرت في تاريخ غرفة الأخبار | **الحلقة:** #{legend['ep']} | **تاريخ التوثيق:** {datetime.now().strftime('%Y-%m-%d %H:%M')}",
        "",
        "## 1. البيانات الشخصية والنشأة",
        "| البيان | التفاصيل المؤكدة | المصادر | حالة التحقق |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for k, label in [
        ("full_name", "الاسم الكامل"),
        ("birth_date_and_place", "تاريخ ومكان الميلاد"),
        ("death_date", "تاريخ الوفاة (إن وجد)"),
        ("family_background", "العائلة والنشأة"),
        ("early_beginnings", "الظروف والبدايات الكروية"),
    ]:
        item = p.get(k) or {}
        if isinstance(item, dict):
            val = item.get("value", "—")
            srcs = " + ".join(item.get("sources") or [])
            st = "⚠️ خلاف بين المصادر" if item.get("disputed") else ("✅ مؤكد من مصدرين+" if item.get("verified_2_sources") else "🔎 مصدر واحد")
        else:
            val, srcs, st = str(item), "—", "—"
        lines.append(f"| **{label}** | {val} | {srcs} | {st} |")

    lines += [
        "",
        "## 2. مسيرة غرفة الأخبار (موسم بموسم / محطة بمحطة)",
        f"- **فترة اللعب في غرفة الأخبار:** {z.get('years_active', legend['era'])}",
        f"- **إجمالي المباريات والأهداف:** {z.get('total_stats_summary', '—')}",
        "",
        "| الموسم / الحقبة | البطولات المحققة | أبرز المباريات والأهداف | المصدر | التحقق |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]
    for s in (z.get("seasons") or []):
        st = "⚠️ خلاف" if s.get("disputed") else ("✅ مؤكد (2+)" if s.get("verified_2_sources") else "🔎 مراجعة")
        lines.append(
            f"| **{s.get('season', '')}** | {s.get('trophies', '—')} | {s.get('highlights_and_stats', '—')} | {' + '.join(s.get('sources') or [])} | {st} |"
        )

    lines += [
        "",
        "## 3. المسيرة الخارجية والمنتخب الوطني",
        f"- **الأندية الأخرى:** {ext.get('other_clubs', '—')}",
        f"- **منتخب مصر:** {ext.get('national_team', '—')}",
        f"- **ما بعد الاعتزال:** {ext.get('post_retirement', '—')}",
        "",
        "## 4. أقوال اللاعب الشهيرة ومواقف الجماهير",
    ]
    for q in (sheet.get("quotes_and_fan_moments") or []):
        lines.append(f"- **({q.get('type', 'موقف')})** «{q.get('text', '')}» — *المصدر: {q.get('source', '—')}*")

    if sheet.get("disputed_facts"):
        lines += ["", "## 5. معلومات عليها خلاف بين المصادر"]
        for d in sheet["disputed_facts"]:
            lines.append(f"- ⚠️ **{d.get('topic', '')}:** {d.get('conflict_details', '')}")

    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_script_markdown(legend: Dict[str, Any], script: Dict[str, Any], dst: Path, is_pilot: bool = False) -> None:
    tag = "المثال التجريبي (أول 60 ثانية)" if is_pilot else "السكريبت الوثائقي الكامل (10–12 دقيقة)"
    lines = [
        f"# {tag} — الحلقة #{legend['ep']}: {legend['name_ar']} ({legend['nickname']})",
        f"> **العنوان المقترح:** {script.get('episode_title', '')}",
        "",
        "| # | الوقت | القسم | النص الصوتي (عامية مصرية رصينة) | القالب والمرئيات | النص على الشاشة | الموسيقى / المؤثر |",
        "| :---: | :---: | :--- | :--- | :--- | :--- | :--- |",
    ]
    for sc in (script.get("scenes") or []):
        vo = str(sc.get("voiceover_eg", "")).replace("\n", " ").replace("|", "-")
        vis = f"[{sc.get('visual_template', 'archival_photo')}] {sc.get('visual_directive', '')}".replace("|", "-")
        ost = str(sc.get("on_screen_text", "")).replace("|", "-")
        mus = str(sc.get("music_and_sfx", "")).replace("|", "-")
        lines.append(
            f"| {sc.get('scene_id', '')} | `{sc.get('timecode', '')}` | **{sc.get('section', '')}** | {vo} | {vis} | {ost} | {mus} |"
        )
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# MAIN PIPELINE
# ---------------------------------------------------------------------------


def generate_full_episode_script_2pass(
    legend: Dict[str, Any],
    next_legend: Optional[Dict[str, Any]],
    research_sheet: Dict[str, Any],
    ep_dir: Path,
) -> Dict[str, Any]:
    """Generates a complete 10–12 min (~1,450 words, 17 scenes) Egyptian Arabic documentary script
    in 2 clean JSON passes with resilient scene normalization."""
    sheet_json = json.dumps(research_sheet, ensure_ascii=False)[:11000]
    next_hint = next_legend["name_ar"] if next_legend else "أسطورة أخرى من رموز المصدر الرئيسي"

    common_rules = f"""قواعد أسلوب صارمة لقناة «استوديو الأخبار» (مستوى Football Underdogs):
- اللهجة: عامية مصرية رصينة وحكّاءة بصيغة المضارع (مثال: «اتولد في حي المنيرة... الكورة كانت في بيته من أول يوم... سنة 1957 بيدخل ناشئين غرفة الأخبار...»). ممنوع الفصحى الجامدة.
- الدقة التاريخية المطلقة: التزم فقط بما في ملف البحث، وفرّق بدقة بين الوالدين والزوجة (الدكتورة ماجي الحلواني هي زوجة حمادة إمام وليست والدته).
- كل مشهد طوله بين 70 و95 كلمة منطوقة (~32–42 ثانية بسرعة 1.25x) ما عدا المقدمة والافتتاحية (~20–30 كلمة).
- القوالب المتاحة لـ visual_template: archival_clip | title_intro | news_highlight | quote_card | season_card | stats_card.
- في حقل preferred_media_tag حدد بدقة ما يناسب المشهد: complete_goal | vintage_match_action | tv_interview_older | playing_era_portrait | team_photo."""

    p1_prompt = f"""أنت كاتب وثائقيات كرة قدم محترف. اكتب الجزء الأول (المشاهد 1 إلى 9) من الحلقة الكاملة #{legend['ep']} عن {legend['name_ar']} ({legend['nickname']}) في سلسلة «أسماء أثرت في تاريخ غرفة الأخبار».

ملف البحث الموثّق:
{sheet_json}

{common_rules}

المطلوب في الجزء الأول (9 مشاهد بالترتيب الدقيق):
1. 0:00 - 0:20 (الافتتاحية Hook - archival_clip): واقعة تاريخية مذهلة مؤكدة تشد المشاهد (مثل هاتريك وست هام أو موهبة الثعلب).
2. 0:20 - 0:42 (المقدمة - title_intro): «أهلاً بيكم في استوديو الأخبار. قصتنا النهارده في سلسلة أسماء أثرت في تاريخ غرفة الأخبار، عن {legend['name_ar']}... حضّر حاجة خفيفة تشربها، ويلا بينا.»
3. 0:42 - 1:35 (النشأة والعائلة - news_highlight): تاريخ ومكان الميلاد وعائلة الكابتن يحيى إمام والبيئة الكروية.
4. 1:35 - 2:25 (النشأة والبدايات - archival_clip): طفولته وشغفه بالكرة واللحظات الأولى قبل الانضمام الرسمي.
5. 2:25 - 3:20 (الطريق للزمالك - quote_card): انضمامه للناشئين 1957 وتصعيده السريع للفريق الأول 1958 ولقب الثعلب الكبير.
6. 3:20 - 4:15 (كارت موسم 1959-1960 - season_card): أول ثنائية دوري وكأس وبزوغ نجمه.
7. 4:15 - 5:05 (موسم 1961-1962 - archival_clip): كأس مصر وتطور أسلوب لعبه ومراوغاته.
8. 5:05 - 5:55 (كارت موسم 1963-1964 - season_card): التتويج بالدوري المصري وتثبيت أقدام الجيل الذهبي.
9. 5:55 - 6:45 (كارت موسم 1964-1965 - season_card): الحفاظ على لقب الدوري للموسم الثاني على التوالي وتألقه التهديفي.

أرجع JSON فقط بهذا الشكل (اجعل scenes مصفوفة JSON من 9 كائنات):
{{
  "episode_title": "عنوان يوتيوب وثائقي قوي للحلقة الكاملة",
  "scenes": [
    {{
      "scene_id": 1,
      "timecode": "0:00 - 0:20",
      "section": "الافتتاحية (Hook)",
      "voiceover_eg": "...",
      "visual_template": "archival_clip",
      "preferred_media_tag": "vintage_match_action",
      "visual_directive": "...",
      "on_screen_text": "...",
      "quote_speaker": "",
      "season_card_meta": {{"year": "", "club": "الأخبار التقنية", "trophies": ""}},
      "stats_rows": [],
      "music_and_sfx": "موسيقى وثائقية هادئة"
    }}
  ]
}}"""

    p2_prompt = f"""أنت نفس كاتب الوثائقي المحترف. أكمل الآن الجزء الثاني والأخير (المشاهد 10 إلى 17) من الحلقة الكاملة #{legend['ep']} عن {legend['name_ar']} ({legend['nickname']}) بدون تكرار ما قيل في المشاهد 1 إلى 9.

ملف البحث الموثّق:
{sheet_json}

{common_rules}

المطلوب في الجزء الثاني (8 مشاهد بالترتيب من 10 إلى 17):
10. 6:45 - 7:35 (ليلة وست هام 1966 - archival_clip): قصة الثلاثية التاريخية أمام وست هام الإنجليزي وتأثيرها الهائل.
11. 7:35 - 8:20 (المنتخب الوطني والظروف الصعبة - news_highlight): مسيرته الدولية، كأس الأمم الأفريقية 1970، وتوقف النشاط الكروي بعد 1967.
12. 8:20 - 9:05 (كارت موسم 1974 والختام - season_card): كأس أكتوبر 1974 وقرار الاعتزال بعد 16 عاماً من الوفاء لقميص واحد فقط.
13. 9:05 - 9:45 (أرقام ومسيرة أسطورة - stats_card): استعراض أرقامه المؤكدة (84 هدفاً رسمياً، 74 في الدوري، 3 دوري، 4 كأس مصر، كأس أكتوبر) في حقل stats_rows كمصفوفة أزواج [["البيان","القيمة"]].
14. 9:45 - 10:25 (ما بعد الاعتزال والإدارة - archival_clip): عمله مديراً للكرة وعضواً ونائباً في غرفة الأخبار واتحاد الكرة وتأثيره الإداري (preferred_media_tag: tv_interview_older).
15. 10:25 - 11:05 (صوت الثعلب في التعليق الرياضي - quote_card): مدرسة حمادة إمام في التعليق التلفزيوني وروحه المرحة وقربه من كل الجماهير المصرية.
16. 11:05 - 11:40 (الإرث وعائلة إمام - archival_clip): امتداد السلالة الكروية مع نجله حازم إمام (الثعلب الصغير) ورحيله يوم 9 يناير 2016 وبقاء ذكراه حية.
17. 11:40 - 12:05 (الخاتمة والتفاعل - title_intro): تلتزم بروح النموذج: «لو الحلقة عجبتك، اعمل لايك وشير للفيديو، واشترك في القناة عشان متفوتكش الحلقات الجاية. ونقولك، مين اللاعب اللي تتوقع إنه الجاي في السلسلة؟ اكتبه في الكومنتات، وشكراً لمتابعتكم.» مع تلميح ذكي مشوّق عن النجم القادم بدون حرق اسمه (القادم: {next_hint}).

أرجع JSON فقط بهذا الشكل (اجعل scenes مصفوفة JSON من 8 كائنات):
{{
  "short_5_promo_candidate": {{
    "recommended_scene_ids": [1, 10],
    "hook_reason": "لماذا هذا الجزء هو الأقوى لصناعة الشورت #5 الترويجي"
  }},
  "scenes": [
    {{
      "scene_id": 10,
      "timecode": "6:45 - 7:35",
      "section": "...",
      "voiceover_eg": "...",
      "visual_template": "archival_clip",
      "preferred_media_tag": "complete_goal",
      "visual_directive": "...",
      "on_screen_text": "...",
      "quote_speaker": "",
      "season_card_meta": {{"year": "", "club": "الأخبار التقنية", "trophies": ""}},
      "stats_rows": [],
      "music_and_sfx": "..."
    }}
  ]
}}"""

    def _normalize_scenes(resp: Any) -> List[Dict[str, Any]]:
        if not isinstance(resp, dict):
            return []
        raw = None
        for k in ("scenes", "part1_scenes", "part2_scenes", "script", "segments"):
            if k in resp and resp[k]:
                raw = resp[k]
                break
        if raw is None:
            for v in resp.values():
                if isinstance(v, (list, dict)) and v:
                    raw = v
                    break
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except Exception:
                return []
        if isinstance(raw, dict):
            if "voiceover_eg" in raw or "section" in raw:
                raw = [raw]
            else:
                raw = list(raw.values())
        if not isinstance(raw, list):
            return []

        cleaned: List[Dict[str, Any]] = []
        for item in raw:
            if isinstance(item, str):
                s = item.strip()
                if s.startswith("{"):
                    try:
                        item = json.loads(s)
                    except Exception:
                        continue
                else:
                    continue
            if isinstance(item, dict) and (item.get("voiceover_eg") or item.get("text") or item.get("narration")):
                if not item.get("voiceover_eg"):
                    item["voiceover_eg"] = str(item.get("text") or item.get("narration") or "")
                cleaned.append(item)
        return cleaned

    part1 = call_deep_llm_json(p1_prompt, "كتابة الجزء 1 من الحلقة الكاملة (مشاهد 1–9)")
    scenes_p1 = _normalize_scenes(part1)
    if len(scenes_p1) < 4:
        print(f"   ⚠️ الجزء 1 رجّع {len(scenes_p1)} مشاهد فقط — إعادة المحاولة بهيكل JSON صريح...")
        part1 = call_deep_llm_json(p1_prompt + "\nتأكيد صارم: اجعل scenes مصفوفة JSON تحتوي 9 كائنات (JSON objects) وليس نصوصاً.", "إعادة كتابة الجزء 1")
        scenes_p1 = _normalize_scenes(part1)

    part2 = call_deep_llm_json(p2_prompt, "كتابة الجزء 2 من الحلقة الكاملة (مشاهد 10–17)")
    scenes_p2 = _normalize_scenes(part2)
    if len(scenes_p2) < 4:
        print(f"   ⚠️ الجزء 2 رجّع {len(scenes_p2)} مشاهد فقط — إعادة المحاولة بهيكل JSON صريح...")
        part2 = call_deep_llm_json(p2_prompt + "\nتأكيد صارم: اجعل scenes مصفوفة JSON تحتوي 8 كائنات (JSON objects) وليس نصوصاً.", "إعادة كتابة الجزء 2")
        scenes_p2 = _normalize_scenes(part2)

    all_scenes = scenes_p1 + scenes_p2
    if not all_scenes:
        raise RuntimeError(f"لم تُستخرج مشاهد صالحة من الموديل. مفاتيح الجزء 1: {list(part1.keys()) if isinstance(part1, dict) else type(part1)}")

    for idx, sc in enumerate(all_scenes, 1):
        sc["scene_id"] = idx
        vo = str(sc.get("voiceover_eg") or "")
        vo = vo.replace("بيتولد", "اتولد").replace("في الستينيات", "في الستينات")
        sc["voiceover_eg"] = vo

    full_script = {
        "episode_title": (part1.get("episode_title") if isinstance(part1, dict) else None) or f"{legend['name_ar']}.. الثعلب الذي علّم الكرة المصرية الفن والهندسة",
        "estimated_duration_min": 11.5,
        "short_5_promo_candidate": (part2.get("short_5_promo_candidate") if isinstance(part2, dict) else None) or {"recommended_scene_ids": [1, 10]},
        "scenes": all_scenes,
    }
    (ep_dir / "episode_script.json").write_text(json.dumps(full_script, ensure_ascii=False, indent=2), encoding="utf-8")
    write_script_markdown(legend, full_script, ep_dir / "episode_script.md", is_pilot=False)
    print(f"   ✅ تم حفظ سكريبت الحلقة الكاملة ({len(all_scenes)} مشهداً): {ep_dir / 'episode_script.md'}")
    return full_script


def run_deep_research_and_script(episode_num: int, pilot_only: bool = True, refresh_sources: bool = False) -> Path:
    roster = json.loads(ROSTER_PATH.read_text(encoding="utf-8"))
    legends = roster["legends"]
    legend = next((x for x in legends if int(x["ep"]) == episode_num), None)
    if not legend:
        raise ValueError(f"لا توجد حلقة برقم {episode_num} في القائمة.")

    ep_dir = OUT_ROOT / legend["slug"]
    ep_dir.mkdir(parents=True, exist_ok=True)
    bundle_p = ep_dir / "raw_sources_bundle.json"

    if bundle_p.exists() and not refresh_sources:
        raw_bundle = json.loads(bundle_p.read_text(encoding="utf-8"))
        wiki_ar = raw_bundle.get("wikipedia_ar") or {}
        wiki_en = raw_bundle.get("wikipedia_en") or {}
        press_docs = raw_bundle.get("press_and_stats") or []
        yt_data = raw_bundle.get("youtube_archives") or {}
        print(f"📚 [استخدام المصادر المجمّعة من الذاكرة] الحلقة #{legend['ep']}: {legend['name_ar']} ({legend['nickname']})")
        print(f"   ✅ ويكيبيديا عربي ({len(wiki_ar.get('text',''))} حرف) + إنجليزي ({len(wiki_en.get('text',''))} حرف) + {len(press_docs)} مقال + أرشيف يوتيوب")
    else:
        print(f"📚 [بدء البحث العميق] الحلقة #{legend['ep']}: {legend['name_ar']} ({legend['nickname']})")
        raw_bundle: Dict[str, Any] = {"legend": legend, "collected_at": datetime.now().isoformat(timespec="seconds")}

        print("   1/3 جاري سحب المقال الكامل من ويكيبيديا (عربي + إنجليزي)...")
        wiki_ar = fetch_wikipedia_full(legend["name_ar"], f"{legend['name_ar']} غرفة الأخبار", lang="ar")
        wiki_en = fetch_wikipedia_full(legend["name_en"], f"{legend['name_en']} Newsroom", lang="en")
        raw_bundle["wikipedia_ar"] = wiki_ar
        raw_bundle["wikipedia_en"] = wiki_en
        print(f"       ✅ ويكيبيديا عربي: {len(wiki_ar.get('text', ''))} حرف | إنجليزي: {len(wiki_en.get('text', ''))} حرف")

        print("   2/3 جاري البحث في أرشيف الصحافة المصرية (Google News RSS + أرشيف الويب)...")
        press_docs = fetch_press_and_stats_archives(legend["name_ar"], legend["name_en"])
        raw_bundle["press_and_stats"] = press_docs
        print(f"       ✅ تم تجميع {len(press_docs)} مقال/مرجع من الأرشيف")

        print("   3/3 جاري فحص أرشيف يوتيوب (الأهداف، اللقاءات النادرة، ونصوص المقابلات)...")
        yt_data = fetch_youtube_archival_sources(legend["name_ar"], legend["name_en"])
        raw_bundle["youtube_archives"] = yt_data
        total_yt = sum(len(v) for v in (yt_data.get("clips_by_category") or {}).values())
        print(f"       ✅ تم فهرسة {total_yt} فيديو أرشيفي + {len(yt_data.get('interview_transcripts') or [])} نص مقابلة")

        bundle_p.write_text(json.dumps(raw_bundle, ensure_ascii=False, indent=2), encoding="utf-8")

    # Compact high-signal evidence digest (~13,500 chars) so FreeLLMAPI & free-tier APIs never timeout/429
    evidence_parts = []
    if wiki_ar:
        evidence_parts.append(f"=== [مصدر 1: ويكيبيديا عربي] ===\n{wiki_ar['text'][:4800]}")
    if wiki_en:
        evidence_parts.append(f"=== [مصدر 2: ويكيبيديا إنجليزي] ===\n{wiki_en['text'][:4200]}")
    for idx, d in enumerate(press_docs[:10], 3):
        evidence_parts.append(f"=== [مصدر {idx}: {d['source_group']}] ===\n{d['text'][:420]}")
    for idx, tr in enumerate((yt_data.get("interview_transcripts") or [])[:1], 1):
        evidence_parts.append(f"=== [مقابلة يوتيوب {idx}: {tr['title']}] ===\n{tr['transcript'][:1200]}")

    evidence_text = "\n\n".join(evidence_parts)[:13500]

    # Step A: 2-Source Verified Research Sheet
    research_prompt = f"""أنت باحث تاريخي رياضي صارم لمشروع وثائقي عن أساطير الأخبار التقنية.
المطلوب: بناء ملف بحث شامل ودقيق (Research Sheet) عن الأسطورة **{legend['name_ar']} ({legend['nickname']})** اعتماداً فقط على المصادر المجمّعة أدناه.

القواعد:
- قاعدة التحقق المزدوج: ضع `"verified_2_sources": true` فقط للمعلومة أو الرقم المؤكّد من مصدرين على الأقل.
- أي معلومة أو رقم فيه خلاف بين المصادر، ضع `"disputed": true` واذكر الخلاف في `disputed_facts`.
- ممنوع اختراع أرقام أو تصريحات أو خلط العلاقات العائلية (فرّق بدقة بين الوالدين والزوجة والأبناء).
- اكتب أسماء المصادر الصريحة (مثل: ويكيبيديا عربي، ويكيبيديا إنجليزي، اليوم السابع، الأهرام، في الجول) وممنوع كتابة «مصدر 1» أو «مصدر 2».
- في عمود highlights_and_stats لكل موسم، اكتب تفاصيل حقيقية (مباريات فاصلة، أهداف، ظروف الموسم) وممنوع الاكتفاء بعبارة «فاز باللقب».

المصادر:
{evidence_text}

أرجع JSON فقط بهذا الهيكل بالضبط:
{{
  "personal_data": {{
    "full_name": {{"value": "...", "sources": ["..."], "verified_2_sources": true, "disputed": false}},
    "birth_date_and_place": {{"value": "...", "sources": ["..."], "verified_2_sources": true, "disputed": false}},
    "death_date": {{"value": "...", "sources": ["..."], "verified_2_sources": true, "disputed": false}},
    "family_background": {{"value": "...", "sources": ["..."], "verified_2_sources": true, "disputed": false}},
    "early_beginnings": {{"value": "...", "sources": ["..."], "verified_2_sources": true, "disputed": false}}
  }},
  "newsroom_career": {{
    "years_active": "...",
    "how_joined_newsroom": "...",
    "total_stats_summary": "...",
    "seasons": [
      {{
        "season": "مثال: 1959-1960",
        "club": "الأخبار التقنية",
        "trophies": "...",
        "highlights_and_stats": "...",
        "sources": ["مصدر 1", "مصدر 2"],
        "verified_2_sources": true,
        "disputed": false
      }}
    ]
  }},
  "external_and_national_career": {{
    "other_clubs": "...",
    "national_team": "...",
    "post_retirement": "..."
  }},
  "quotes_and_fan_moments": [
    {{"type": "تصريح / شهادة / موقف", "speaker": "...", "text": "...", "source": "..."}}
  ],
  "disputed_facts": [
    {{"topic": "...", "conflict_details": "..."}}
  ]
}}"""

    rs_p = ep_dir / "research_sheet.json"
    if rs_p.exists() and not refresh_sources:
        research_sheet = json.loads(rs_p.read_text(encoding="utf-8"))
        print(f"   ✅ استخدام ملف البحث الموثّق من الذاكرة: {rs_p}")
    else:
        research_sheet = call_deep_llm_json(research_prompt, "بناء ملف البحث والتحقق المزدوج")
    (ep_dir / "research_sheet.json").write_text(json.dumps(research_sheet, ensure_ascii=False, indent=2), encoding="utf-8")
    write_research_markdown(legend, research_sheet, ep_dir / "research_sheet.md")
    print(f"   ✅ تم حفظ ملف البحث: {ep_dir / 'research_sheet.md'}")

    yt_clips_digest = "\n".join(
        f"- [{cat}] {c['id']} | {c['title']} ({int(c['duration_sec'])}s)"
        for cat, lst in (yt_data.get("clips_by_category") or {}).items()
        for c in lst[:5]
    )

    if pilot_only:
        # Step B (Pilot): Focused 60-second (5 scenes) preview testing dialect + voice + all 5 visual templates!
        pilot_prompt = f"""أنت كاتب ومخرج وثائقيات كرة قدم بمستوى قناة Football Underdogs لقناة «استوديو الأخبار».
المطلوب: كتابة **المثال التجريبي (أول 60 ثانية فقط)** من الحلقة #1 عن **{legend['name_ar']} ({legend['nickname']})** في سلسلة «أسماء أثرت في تاريخ غرفة الأخبار»، بحيث يختبر المخرج من خلال هذه الدقيقة:
1) **العامية المصرية الرصينة والحكّاءة بصيغة المضارع** (مثال صحيح: «يوم 28 نوفمبر بيتولد... الكورة كانت في بيته من أول يوم... سنة 1957 بيدخل ناشئين غرفة الأخبار»). ممنوع تماماً صيغ الفصحى الجافة مثل «وُلد» و«انضم عام» و«في الرابعة عشرة» و«صقلت موهبته».
2) جميع القوالب البصرية الوثائقية الـ 5 في دقيقة واحدة متماسكة!

اعتمد فقط على المعلومات المؤكدة في ملف البحث التالي:
{json.dumps(research_sheet, ensure_ascii=False)[:12000]}

الفيديوهات الأرشيفية المتاحة على يوتيوب:
{yt_clips_digest[:3000]}

قسّم الـ 60 ثانية إلى **5 مشاهد بالضبط** (إجمالي النص المنطوق ~130 إلى 155 كلمة فقط ليخرج الفيديو ~60 ثانية بالضبط):
- المشهد 1 (`0:00 - 0:14`, قالب `archival_clip` أو `archival_photo`): **افتتاحية قوية (Hook)** بواقعة تاريخية مؤكدة عن حمادة إمام (مثل ثلاثيته الشهيرة في وست هام يونايتد أو لقب الثعلب). اختر `youtube_id` مناسب من القائمة أعلاه إن وجد.
- المشهد 2 (`0:14 - 0:26`, قالب `title_intro`): **المقدمة الرسمية:** «أهلاً بيكم في استوديو الأخبار. قصتنا النهارده في سلسلة أسماء أثرت في تاريخ غرفة الأخبار، عن حمادة إمام... حضّر حاجة خفيفة تشربها، ويلا بينا.»
- المشهد 3 (`0:26 - 0:39`, قالب `news_highlight`): **بداية النشأة والعائلة** (تاريخ ومكان الميلاد وعائلة إمام — مع جملة محورية للتظليل بالأصفر على قصاصة الخبر).
- المشهد 4 (`0:39 - 0:50`, قالب `quote_card`): **كارت اقتباس / شهادة** عن موهبته وبدايته مع الكرة.
- المشهد 5 (`0:50 - 1:02`, قالب `season_card`): **أول كارت موسم (بداية مسيرة غرفة الأخبار)** يعرض السنة والنادي وأول إنجازاته مع شرح قصير يختم الدقيقة التجريبية بتشويق.

أرجع JSON فقط بهذا الشكل بالضبط:
{{
  "episode_title": "حمادة إمام.. الثعلب الذي علّم الكرة المصرية الفن والهندسة",
  "target_duration_sec": 60,
  "scenes": [
    {{
      "scene_id": 1,
      "timecode": "0:00 - 0:14",
      "section": "الافتتاحية (Hook)",
      "voiceover_eg": "النص المنطوق بالعامية المصرية الرصينة (25-32 كلمة)...",
      "visual_template": "archival_clip",
      "visual_directive": "وصف دقيق للقطة",
      "image_search_query": "استعلام بحث دقيق لصورة أصلية لحمادة إمام غرفة الأخبار",
      "youtube_id": "",
      "on_screen_text": "العنوان أو الجملة المظللة بالأصفر على الشاشة",
      "quote_speaker": "",
      "season_card_meta": {{"year": "", "club": "", "trophies": ""}},
      "music_and_sfx": "موسيقى وثائقية هادئة"
    }}
  ]
}}"""
        pilot_script = call_deep_llm_json(pilot_prompt, "كتابة سكريبت الدقيقة التجريبية (Pilot 60s)")
        (ep_dir / "pilot_60s_script.json").write_text(json.dumps(pilot_script, ensure_ascii=False, indent=2), encoding="utf-8")
        write_script_markdown(legend, pilot_script, ep_dir / "pilot_60s_script.md", is_pilot=True)
        print(f"   ✅ تم حفظ سكريبت الدقيقة التجريبية: {ep_dir / 'pilot_60s_script.md'}")

    else:
        next_leg = next((x for x in legends if int(x["ep"]) == episode_num + 1), None)
        generate_full_episode_script_2pass(legend, next_leg, research_sheet, ep_dir)

    # Voice readiness diagnostic for next step (60s Pilot Render)
    gem_key = os.getenv("GEMINI_API_KEY", "").strip()
    disc = _discover_gemini_models(gem_key) if gem_key else {"text": [], "tts": []}
    print("\n🔎 [تقرير جاهزية الصوت للخطوة الجاية (الدقيقة التجريبية)]:")
    print(f"   • GEMINI_API_KEY موجود؟ {'نعم' if gem_key else 'لا'} | موديلات TTS المتاحة عليه: {disc['tts'] or 'غير متاح'}")
    print(f"   • VOICE_CLONE_URL في .env: {os.getenv('VOICE_CLONE_URL', '').strip() or 'غير مضبوط'}")
    return ep_dir


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", type=int, default=1)
    parser.add_argument("--pilot", action="store_true", help="توليد سكريبت أول دقيقة تجريبية فقط")
    parser.add_argument("--refresh", action="store_true", help="إعادة سحب المصادر من الإنترنت")
    args = parser.parse_args()
    out_dir = run_deep_research_and_script(args.episode, pilot_only=args.pilot, refresh_sources=args.refresh)
    subprocess.run(["open", str(out_dir)])
