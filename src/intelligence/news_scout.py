"""Newsroom Daily News Scout: FreeLLMAPI Web Search + Google News Egypt RSS + LLM Cross-Check."""
from __future__ import annotations

import json
import os
import re
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List

import httpx
import yaml
from dotenv import load_dotenv

load_dotenv()


def _load_sources() -> dict:
    p = Path("config/sources.yaml")
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}


def _clean_html(text: str) -> str:
    return re.sub(r"<[^>]+>", " ", text or "").strip()


class NewsroomNewsScout:
    def __init__(self) -> None:
        self.cfg = _load_sources()
        self.base_url = os.getenv("FREELM_BASE_URL", "http://localhost:3001/v1").rstrip("/")
        self.api_key = os.getenv("FREELM_API_KEY", "free")
        self.headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _search_google_news_rss(self, query: str, limit: int = 8) -> List[Dict[str, str]]:
        encoded = urllib.parse.quote(f"{query} when:2d")
        lang = self.cfg.get("news_sources", {}).get("google_news_params", "hl=en-US&gl=US&ceid=US:en")
        url = f"https://news.google.com/rss/search?q={encoded}&{lang}"
        items: List[Dict[str, str]] = []
        try:
            with httpx.Client(timeout=20.0, follow_redirects=True) as client:
                r = client.get(url, headers={"User-Agent": "Mozilla/5.0"})
                if r.status_code != 200:
                    return []
                root = ET.fromstring(r.text)
                for item in root.findall(".//item")[:limit]:
                    title = (item.findtext("title") or "").strip()
                    link = (item.findtext("link") or "").strip()
                    pub = (item.findtext("pubDate") or "").strip()
                    src_el = item.find("source")
                    source = (src_el.text or "").strip() if src_el is not None else "مصدر رياضي"
                    if title:
                        items.append({
                            "title": title,
                            "source": source,
                            "url": link,
                            "published": pub,
                            "snippet": _clean_html(item.findtext("description") or "")[:240],
                        })
        except Exception as exc:
            print(f"  [RSS] تنبيه ({query}): {str(exc)[:80]}")
        return items

    def _search_freellmapi(self, query: str, limit: int = 6) -> List[Dict[str, str]]:
        items: List[Dict[str, str]] = []
        try:
            with httpx.Client(timeout=25.0) as client:
                r = client.post(
                    f"{self.base_url}/search",
                    headers=self.headers,
                    json={"query": query, "max_results": limit},
                )
                if r.status_code == 200:
                    data = r.json()
                    results = data.get("results") or data.get("data") or []
                    for row in results[:limit]:
                        title = str(row.get("title") or "").strip()
                        if title:
                            items.append({
                                "title": title,
                                "source": str(row.get("source") or row.get("domain") or "FreeLLMAPI Search"),
                                "url": str(row.get("url") or ""),
                                "published": str(row.get("published_date") or ""),
                                "snippet": str(row.get("content") or row.get("snippet") or "")[:280],
                            })
        except Exception as exc:
            print(f"  [FreeLLMAPI-Search] تنبيه: {str(exc)[:80]}")
        return items

    def fetch_raw_news(self) -> List[Dict[str, str]]:
        queries = self.cfg.get("news_sources", {}).get("queries", ["أخبار الأخبار التقنية اليوم"])
        seen = set()
        merged: List[Dict[str, str]] = []
        for q in queries:
            for row in self._search_freellmapi(q, limit=5) + self._search_google_news_rss(q, limit=7):
                key = re.sub(r"\s+", " ", row["title"]).strip()[:70]
                if key and key not in seen:
                    seen.add(key)
                    merged.append(row)
        return merged[:25]

    def verify_and_summarize(self, raw_items: List[Dict[str, str]]) -> Dict[str, Any]:
        if not raw_items:
            return {"top_confirmed_news": [], "raw_count": 0}

        digest_lines = [
            f"- [{i+1}] ({x['source']}) {x['title']} | {x['snippet']}"
            for i, x in enumerate(raw_items)
        ]
        prompt = (
            "You are the Chief Editor of an automated newsroom channel. Summarize and cross-check the latest verified stories below.\n"
            "المطلوب: استخرج أهم 5 أخبار مؤكدة فقط (تجاهل المكرر والشائعات الضعيفة)، واكتب كل خبر بلهجة رياضية مصرية واضحة ومختصرة تصلح لنشرة 60 ثانية.\n"
            "أعد النتيجة كـ JSON فقط بهذا الشكل بدون أي نص خارجه:\n"
            "{\n"
            '  "headline_ticker": "عنوان عاجل قصير لشريط النشرة",\n'
            '  "top_confirmed_news": [\n'
            '    {"title": "عنوان قصير", "summary_eg": "ملخص في جملتين بالمصري", "sources": ["اسم المصدر"], "confidence": "مؤكد|متداول"}\n'
            "  ],\n"
            '  "comedy_angle_hint": "فكرة كوميدية ذكية ساخرة من أحداث اليوم تصلح لشورت كاريكاتير 2D",\n'
            '  "debate_question": "سؤال جدلي ودي (صح ولا غلط؟) يشعل الكومنتات بناء على أخبار اليوم"\n'
            "}\n\n"
            "الأخبار الخام:\n" + "\n".join(digest_lines)
        )
        try:
            with httpx.Client(timeout=60.0) as client:
                r = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self.headers,
                    json={
                        "model": "auto",
                        "temperature": 0.3,
                        "messages": [
                            {"role": "system", "content": "Return valid JSON only in Arabic."},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                if r.status_code == 200:
                    txt = r.json()["choices"][0]["message"]["content"]
                    m = re.search(r"\{[\s\S]*\}", txt)
                    if m:
                        parsed = json.loads(m.group(0))
                        parsed["raw_count"] = len(raw_items)
                        return parsed
                else:
                    print(f"  [News-LLM] كود استجابة {r.status_code} — تأكد من مفتاح FREELM_API_KEY في .env")
        except Exception as exc:
            print(f"  [News-LLM] تنبيه: {str(exc)[:90]}")

        return {
            "headline_ticker": raw_items[0]["title"][:90],
            "top_confirmed_news": [
                {"title": x["title"], "summary_eg": x["snippet"] or x["title"], "sources": [x["source"]], "confidence": "متداول"}
                for x in raw_items[:5]
            ],
            "comedy_angle_hint": "",
            "debate_question": "",
            "raw_count": len(raw_items),
        }
