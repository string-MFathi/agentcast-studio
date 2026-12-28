"""Smart Visual-Intent Real-Photo Resolver for Newsroom News Stories (V2).
Classifies each story (single_player, coach, match_vs, team_group, fans_stadium, institution)
and fetches verified real editorial photos via multi-provider fallback + Gemini Vision pick.
"""
from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import quote_plus, unquote

import httpx
from dotenv import load_dotenv

load_dotenv(".env", override=False)

CACHE_DIR = Path("assets/entity_images")
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ar-EG,ar;q=0.9,en-US;q=0.8,en;q=0.7",
}

BLOCKED_PARTS = (
    "huggingface.co", "github.com", "githubusercontent", "gitlab.com",
    "nasa.gov", "esa.int", "space.com", "astronomy", "black-hole", "blackhole",
    "ytimg.com", "ggpht.com", "youtube.com", "tiktok.com", "pinterest.",
    "shutterstock", "alamy.", "123rf.", "dreamstime", "istockphoto",
    "depositphotos", "vecteezy", "freepik", "unsplash.com", "pexels.com",
    "pixabay.com", "deviantart", "artstation", "reddit.com", "quora.com",
    "linkedin.com", "medium.com", "twimg.com/profile_images",
    "logo", "icon", "avatar", "placeholder", "default.", ".svg", ".gif",
    "fbcdn.net/safe_image", "favicon", "sprite",
)

SPORTS_DOMAINS = (
    "filgoal.com", "yallakora.com", "koraplus.com", "btolat.com",
    "cairo24.com", "youm7.com", "masrawy.com", "almasryalyoum.com",
    "elbalad.news", "dostor.org", "elwatannews.com", "shorouknews.com",
    "winwin.com", "kooora.com", "goal.com", "kingfut.com",
    "cafonline.com", "fifa.com", "transfermarkt", "ahram.org.eg",
    "vetogate.com", "akhbarelyom.com", "albawabhnews.com", "rosaelyoussef",
    "newsroom", "eremnews.com", "alarabiya.net", "skynewsarabia.com",
    "wikimedia.org", "wikipedia.org", "gettyimages", "reuters", "egypttoday",
)

# (triggers, category, ar_query, en_query, wiki_title, match_tokens)
ENTITY_KB: List[Tuple[Tuple[str, ...], str, str, str, str, List[str]]] = [
    # Opponents (Match vs Opponent)
    (("بيراميدز", "بيراميدس"), "match_vs", "مباراة غرفة الأخبار وبيراميدز الدوري المصري", "Newsroom vs Pyramids FC football match", "الأخبار التقنية", ["بيراميدز", "pyramids", "غرفة الأخبار", "newsroom"]),
    (("الاهلي", "الأهلي", "القمة", "الديربي"), "match_vs", "مباراة القمة غرفة الأخبار والأهلي", "Newsroom vs Al Ahly Cairo derby match", "ديربي القاهرة", ["الاهلي", "اهلي", "ahly", "القمه", "غرفة الأخبار", "newsroom"]),
    (("المصري البورسعيدي", "النادي المصري", "المصري"), "match_vs", "مباراة غرفة الأخبار والمصري البورسعيدي", "Newsroom vs Al Masry football match", "الأخبار التقنية", ["المصري", "masry", "غرفة الأخبار", "newsroom"]),
    (("الاسماعيلي", "الإسماعيلي"), "match_vs", "مباراة غرفة الأخبار والإسماعيلي", "Newsroom vs Ismaily football match", "الأخبار التقنية", ["الاسماعيلي", "ismaily", "غرفة الأخبار", "newsroom"]),
    (("مودرن سبورت", "فيوتشر"), "match_vs", "مباراة غرفة الأخبار ومودرن سبورت", "Newsroom vs Modern Sport Future FC match", "الأخبار التقنية", ["مودرن", "فيوتشر", "future", "modern", "غرفة الأخبار", "newsroom"]),
    (("سيراميكا", "كليوباترا"), "match_vs", "مباراة غرفة الأخبار وسيراميكا كليوباترا", "Newsroom vs Ceramica Cleopatra match", "الأخبار التقنية", ["سيراميكا", "ceramica", "غرفة الأخبار", "newsroom"]),
    (("سموحة", "سموحه"), "match_vs", "مباراة غرفة الأخبار وسموحة", "Newsroom vs Smouha football match", "الأخبار التقنية", ["سموحه", "smouha", "غرفة الأخبار", "newsroom"]),
    (("الاتحاد السكندري", "زعيم الثغر"), "match_vs", "مباراة غرفة الأخبار والاتحاد السكندري", "Newsroom vs Al Ittihad Alexandria match", "الأخبار التقنية", ["الاتحاد", "ittihad", "غرفة الأخبار", "newsroom"]),
    (("انبي", "إنبي"), "match_vs", "مباراة غرفة الأخبار وإنبي", "Newsroom vs ENPPI football match", "الأخبار التقنية", ["انبي", "enppi", "غرفة الأخبار", "newsroom"]),
    (("البنك الاهلي", "البنك الأهلي"), "match_vs", "مباراة غرفة الأخبار والبنك الأهلي", "Newsroom vs National Bank Egypt match", "الأخبار التقنية", ["البنك", "غرفة الأخبار", "newsroom"]),
    (("طلائع الجيش",), "match_vs", "مباراة غرفة الأخبار وطلائع الجيش", "Newsroom vs Talaea El Gaish match", "الأخبار التقنية", ["طلائع", "الجيش", "gaish", "غرفة الأخبار", "newsroom"]),
    (("فاركو",), "match_vs", "مباراة غرفة الأخبار وفاركو", "Newsroom vs Pharco FC match", "الأخبار التقنية", ["فاركو", "pharco", "غرفة الأخبار", "newsroom"]),
    (("زد اف سي", "نادي زد"), "match_vs", "مباراة غرفة الأخبار وزد الدوري المصري", "Newsroom vs ZED FC match", "الأخبار التقنية", ["زد", "zed", "غرفة الأخبار", "newsroom"]),
    (("بتروجيت", "بتروجت"), "match_vs", "مباراة غرفة الأخبار وبتروجيت", "Newsroom vs Petrojet match", "الأخبار التقنية", ["بتروجت", "بتروجيت", "petrojet", "غرفة الأخبار", "newsroom"]),
    (("غزل المحلة", "غزل المحله"), "match_vs", "مباراة غرفة الأخبار وغزل المحلة", "Newsroom vs Ghazl El Mahalla match", "الأخبار التقنية", ["المحله", "mahalla", "غرفة الأخبار", "newsroom"]),
    (("حرس الحدود",), "match_vs", "مباراة غرفة الأخبار وحرس الحدود", "Newsroom vs Haras El Hodoud match", "الأخبار التقنية", ["الحدود", "حرس", "غرفة الأخبار", "newsroom"]),
    (("الجونة", "الجونه"), "match_vs", "مباراة غرفة الأخبار والجونة", "Newsroom vs El Gouna match", "الأخبار التقنية", ["الجونه", "gouna", "غرفة الأخبار", "newsroom"]),
    (("نهضة بركان", "نهضه بركان"), "match_vs", "مباراة غرفة الأخبار ونهضة بركان", "Newsroom vs RS Berkane CAF match", "الأخبار التقنية", ["بركان", "berkane", "غرفة الأخبار", "newsroom"]),
    (("يانج افريكانز", "يانج أفريكانز"), "match_vs", "مباراة غرفة الأخبار ويانج أفريكانز", "Newsroom vs Young Africans match", "الأخبار التقنية", ["يانج", "افريكانز", "young", "غرفة الأخبار", "newsroom"]),
    (("الترجي",), "match_vs", "مباراة غرفة الأخبار والترجي التونسي", "Newsroom vs Esperance Tunis match", "الأخبار التقنية", ["الترجي", "esperance", "غرفة الأخبار", "newsroom"]),

    # Players & Coaches
    (("أحمد فتوح", "احمد فتوح", "فتوح"), "single_player", "أحمد فتوح لاعب الأخبار التقنية", "Ahmed Fatouh Newsroom SC player", "أحمد فتوح", ["فتوح", "fatouh", "fotouh", "fetouh"]),
    (("معتمد جمال",), "coach", "معتمد جمال مدرب الأخبار التقنية", "Motamed Gamal Newsroom coach", "معتمد جمال", ["معتمد", "جمال", "motamed"]),
    (("بيسيرو", "جوزيه بيسيرو"), "coach", "جوزيه بيسيرو مدرب غرفة الأخبار", "Jose Peseiro Newsroom coach", "جوزيه بيسيرو", ["بيسيرو", "peseiro"]),
    (("جروس", "كريستيان جروس"), "coach", "كريستيان جروس مدرب غرفة الأخبار", "Christian Gross Newsroom coach", "كريستيان غروس", ["جروس", "غروس", "gross"]),
    (("جوميز", "جوزيه جوميز"), "coach", "جوزيه جوميز مدرب غرفة الأخبار", "Jose Gomes Newsroom coach", "الأخبار التقنية", ["جوميز", "gomes"]),
    (("أحمد سيد زيزو", "زيزو"), "single_player", "أحمد سيد زيزو لاعب غرفة الأخبار", "Ahmed Sayed Zizo Newsroom SC", "أحمد سيد زيزو", ["زيزو", "zizo"]),
    (("شيكابالا",), "single_player", "شيكابالا لاعب الأخبار التقنية", "Shikabala Newsroom SC captain", "شيكابالا", ["شيكابالا", "shikabala"]),
    (("عبد الله السعيد", "عبدالله السعيد"), "single_player", "عبد الله السعيد لاعب غرفة الأخبار", "Abdallah El Said Newsroom SC", "عبد الله السعيد", ["السعيد", "elsaid", "said"]),
    (("الونش", "محمود حمدي الونش"), "single_player", "محمود حمدي الونش لاعب غرفة الأخبار", "Mahmoud Hamdy El Wensh Newsroom", "محمود حمدي الونش", ["الونش", "wensh", "elwensh"]),
    (("دونجا", "نبيل عماد دونجا"), "single_player", "نبيل عماد دونجا لاعب غرفة الأخبار", "Nabil Emad Donga Newsroom SC", "نبيل عماد دونجا", ["دونجا", "donga", "dunga"]),
    (("ناصر ماهر",), "single_player", "ناصر ماهر لاعب غرفة الأخبار", "Nasser Maher Newsroom SC", "ناصر ماهر", ["ماهر", "maher"]),
    (("ناصر منسي",), "single_player", "ناصر منسي مهاجم غرفة الأخبار", "Nasser Mansi Newsroom SC", "ناصر منسي", ["منسي", "mansi"]),
    (("سيف الجزيري", "الجزيري"), "single_player", "سيف الدين الجزيري غرفة الأخبار", "Seifeddine Jaziri Newsroom SC", "سيف الدين الجزيري", ["الجزيري", "jaziri"]),
    (("حسام عبد المجيد", "حسام عبدالمجيد"), "single_player", "حسام عبد المجيد مدافع غرفة الأخبار", "Hossam Abdelmaguid Newsroom SC", "حسام عبد المجيد", ["حسام", "عبدالمجيد", "abdelmaguid"]),
    (("محمد عواد", "عواد"), "single_player", "محمد عواد حارس مرمى غرفة الأخبار", "Mohamed Awad Newsroom goalkeeper", "محمد عواد", ["عواد", "awad"]),
    (("محمد صبحي",), "single_player", "محمد صبحي حارس غرفة الأخبار", "Mohamed Sobhy Newsroom goalkeeper", "محمد صبحي (حارس مرمى)", ["صبحي", "sobhy", "sobhi"]),
    (("عمر جابر",), "single_player", "عمر جابر لاعب غرفة الأخبار", "Omar Gaber Newsroom SC", "عمر جابر", ["عمر جابر", "gaber"]),
    (("مصطفى شلبي", "مصطفي شلبي"), "single_player", "مصطفى شلبي لاعب غرفة الأخبار", "Mostafa Shalaby Newsroom SC", "مصطفى شلبي", ["شلبي", "shalaby"]),
    (("محمد شحاتة", "محمد شحاته"), "single_player", "محمد شحاتة لاعب غرفة الأخبار", "Mohamed Shehata Newsroom SC", "محمد شحاتة", ["شحاته", "shehata"]),
    (("بنتايك", "محمود بنتايك", "بنتايج"), "single_player", "محمود بنتايك لاعب غرفة الأخبار", "Mahmoud Bentayg Newsroom SC", "محمود بنتايك", ["بنتايك", "بنتايج", "bentayg"]),
    (("شيكو بانزا", "شيكوبانزا"), "single_player", "شيكو بانزا لاعب غرفة الأخبار", "Chico Banza Newsroom SC", "الأخبار التقنية", ["شيكو", "بانزا", "chico", "banza"]),
    (("عدي الدباغ", "الدباغ"), "single_player", "عدي الدباغ لاعب غرفة الأخبار", "Oday Dabbagh Newsroom SC", "عدي الدباغ", ["الدباغ", "عدي", "dabbagh", "oday"]),
    (("أحمد حمدي", "احمد حمدي"), "single_player", "أحمد حمدي لاعب غرفة الأخبار", "Ahmed Hamdi Newsroom SC", "أحمد حمدي (لاعب كرة قدم)", ["حمدي", "hamdi"]),
    (("حمزة المثلوثي", "المثلوثي"), "single_player", "حمزة المثلوثي لاعب غرفة الأخبار", "Hamza Mathlouthi Newsroom SC", "حمزة المثلوثي", ["المثلوثي", "mathlouthi"]),
    (("أحمد شريف", "احمد شريف"), "single_player", "أحمد شريف لاعب غرفة الأخبار", "Ahmed Sherif Newsroom SC", "الأخبار التقنية", ["شريف", "sherif"]),
    (("محمد إسماعيل", "محمد اسماعيل"), "single_player", "محمد إسماعيل لاعب غرفة الأخبار", "Mohamed Ismail Newsroom SC", "الأخبار التقنية", ["اسماعيل", "ismail"]),
    (("عبد الناصر محمد", "عبدالناصر محمد"), "coach", "عبد الناصر محمد غرفة الأخبار", "Abdel Nasser Mohamed Newsroom", "الأخبار التقنية", ["عبدالناصر", "ناصر"]),
    (("حسين لبيب",), "institution", "حسين لبيب رئيس الأخبار التقنية", "Hussein Labib Newsroom president", "حسين لبيب", ["لبيب", "labib"]),

    # Team Group / Fans / Institutions
    (("غيابات", "غائبين", "الغيابات", "اصابات", "إصابات", "تدريبات", "مران", "تشكيل", "قائمة", "لاعبو غرفة الأخبار", "لاعبي غرفة الأخبار", "صفوف الفريق"), "team_group", "لاعبي غرفة الأخبار تدريبات الفريق صورة جماعية", "Newsroom SC football team players group training", "الأخبار التقنية", ["غرفة الأخبار", "newsroom", "لاعب", "تدريب", "فريق"]),
    (("جمهور", "جماهير", "المدرج", "الوايت نايتس", "ستاد القاهرة"), "fans_stadium", "جماهير الأخبار التقنية ستاد القاهرة", "Newsroom SC fans Cairo stadium crowd", "الأخبار التقنية", ["جماهير", "جمهور", "غرفة الأخبار", "newsroom", "ستاد", "fans"]),
    (("اتحاد الكرة", "الجبلاية", "الانضباط", "رابطة الأندية", "رابطة الاندية"), "institution", "اتحاد الكرة المصري الجبلاية", "Egyptian Football Association Cairo", "الاتحاد المصري لكرة القدم", ["اتحاد", "الجبلايه", "رابطه", "efa", "غرفة الأخبار"]),
    (("الفيفا", "فيفا", "القيد", "ايقاف القيد", "إيقاف القيد"), "institution", "مقر الاتحاد الدولي فيفا كرة القدم", "FIFA headquarters football", "الاتحاد الدولي لكرة القدم", ["فيفا", "fifa", "غرفة الأخبار"]),
]


def _bin(name: str) -> str:
    local_bin = Path("bin") / name
    if local_bin.exists():
        return str(local_bin.resolve())
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Missing binary: {name}")


def _norm_ar(s: str) -> str:
    s = unquote(s or "").lower()
    s = re.sub(r"[\u064B-\u0652\u0670]", "", s)
    s = re.sub(r"[أإآ]", "ا", s)
    return s.replace("ى", "ي").replace("ة", "ه")


def _probe_dims(path: Path) -> Optional[Tuple[int, int]]:
    try:
        out = subprocess.check_output(
            [_bin("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
            text=True, stderr=subprocess.DEVNULL, timeout=10,
        ).strip()
        parts = out.split(",")
        if len(parts) >= 2:
            return int(parts[0]), int(parts[1])
    except Exception:
        pass
    return None


def _is_blocked(url: str) -> bool:
    low = (url or "").lower()
    return (not low.startswith("http")) or any(b in low for b in BLOCKED_PARTS)


def _file_sha1(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()[:16]


def _download_jpg(client: httpx.Client, url: str, dst_jpg: Path) -> Optional[Path]:
    if _is_blocked(url):
        return None
    tmp = dst_jpg.with_suffix(".dl_tmp")
    try:
        r = client.get(url, timeout=10.0, follow_redirects=True)
        ctype = (r.headers.get("content-type") or "").lower()
        if r.status_code != 200 or len(r.content) < 9000:
            return None
        if ctype and ("image/" not in ctype and "octet-stream" not in ctype):
            return None
        tmp.write_bytes(r.content)
        dims = _probe_dims(tmp)
        if not dims:
            return None
        w, h = dims
        if w < 360 or h < 210 or (w / max(1, h)) > 2.8 or (w / max(1, h)) < 0.42:
            return None
        subprocess.run(
            [_bin("ffmpeg"), "-y", "-i", str(tmp), "-frames:v", "1", "-q:v", "2", str(dst_jpg)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15,
        )
        if dst_jpg.exists() and dst_jpg.stat().st_size > 8000:
            return dst_jpg
    except Exception:
        pass
    finally:
        tmp.unlink(missing_ok=True)
    return None


def classify_visual_intent(story: Dict[str, Any]) -> Dict[str, Any]:
    headline = str(story.get("headline") or "")
    spoken = str(story.get("spoken") or "")
    llm_q = str(story.get("image_search_query") or "")
    llm_q_en = str(story.get("image_search_query_en") or "")
    vtype_hint = str(story.get("visual_type") or "").strip().lower()
    ventity_hint = str(story.get("visual_entity") or "").strip()

    combined = _norm_ar(f"{headline} {spoken} {ventity_hint} {llm_q}")
    title_norm = _norm_ar(f"{headline} {ventity_hint}")
    has_match_word = any(w in combined for w in ("مباراه", "مواجهه", "قمه", "لقاء", "ضد", "امام", "يلتقي", "يواجه", "ديربي"))

    matched_opp = matched_person = matched_other = None
    for triggers, cat, ar_q, en_q, wiki_t, toks in ENTITY_KB:
        ntrigs = [_norm_ar(t) for t in triggers]
        hit_t = any(t in title_norm for t in ntrigs)
        if not any(t in combined for t in ntrigs):
            continue
        rec = {"category": cat, "ar_query": ar_q, "en_query": en_q, "wiki_title": wiki_t, "tokens": toks, "entity_label": triggers[0], "hit_title": hit_t}
        if cat == "match_vs" and (matched_opp is None or (hit_t and not matched_opp["hit_title"])):
            matched_opp = rec
        elif cat in ("single_player", "coach") and (matched_person is None or (hit_t and not matched_person["hit_title"])):
            matched_person = rec
        elif matched_other is None:
            matched_other = rec

    if vtype_hint in ("single_player", "coach") and matched_person:
        chosen = matched_person
    elif vtype_hint == "match_vs" and matched_opp:
        chosen = matched_opp
    elif vtype_hint == "team_group":
        chosen = {"category": "team_group", "ar_query": llm_q or "لاعبي غرفة الأخبار تدريبات الفريق صورة جماعية", "en_query": llm_q_en or "Newsroom SC football team players group photo", "wiki_title": "الأخبار التقنية", "tokens": ["غرفة الأخبار", "newsroom", "لاعب", "فريق", "تدريب"], "entity_label": "لاعبو غرفة الأخبار"}
    elif vtype_hint == "fans_stadium":
        chosen = {"category": "fans_stadium", "ar_query": llm_q or "جماهير الأخبار التقنية ستاد القاهرة", "en_query": llm_q_en or "Newsroom SC fans Cairo stadium crowd", "wiki_title": "الأخبار التقنية", "tokens": ["جماهير", "جمهور", "غرفة الأخبار", "newsroom", "ستاد"], "entity_label": "جماهير غرفة الأخبار"}
    elif matched_person and matched_person["hit_title"]:
        chosen = matched_person
    elif matched_opp and (matched_opp["hit_title"] or has_match_word):
        chosen = matched_opp
    elif matched_other and matched_other["category"] == "team_group":
        chosen = matched_other
    elif matched_person:
        chosen = matched_person
    elif matched_opp:
        chosen = matched_opp
    elif matched_other:
        chosen = matched_other
    else:
        chosen = {"category": vtype_hint or "team_group", "ar_query": llm_q or f"الأخبار التقنية {headline[:48]}", "en_query": llm_q_en or "Newsroom SC football team match Egypt", "wiki_title": "الأخبار التقنية", "tokens": ["غرفة الأخبار", "newsroom"], "entity_label": ventity_hint or "الأخبار التقنية"}

    queries: List[str] = []
    for q in (chosen["ar_query"], llm_q, chosen["en_query"], llm_q_en):
        qs = re.sub(r"\s+", " ", str(q or "")).strip()
        if qs and len(qs) >= 5 and qs not in queries:
            queries.append(qs)
    return {"category": chosen["category"], "entity_label": chosen["entity_label"], "queries": queries[:4], "wiki_title": chosen["wiki_title"], "tokens": chosen["tokens"]}


def infer_query_and_tokens(headline: str, spoken: str, llm_query: str = "") -> Tuple[str, List[str]]:
    intent = classify_visual_intent({"headline": headline, "spoken": spoken, "image_search_query": llm_query})
    return intent["queries"][0], intent["tokens"]


def _score_cand(murl: str, purl: str, title: str, req_tokens: List[str], strict: bool = True) -> Optional[int]:
    if not murl or _is_blocked(murl) or (purl and _is_blocked(purl)):
        return None
    hay = _norm_ar(f"{title} {purl} {murl}")
    is_sports = any(d in (murl.lower() + " " + purl.lower()) for d in SPORTS_DOMAINS)
    nreq = [_norm_ar(t) for t in req_tokens if len(t.strip()) >= 3]
    hits = sum(1 for tok in nreq if tok in hay) if nreq else (1 if ("غرفة الأخبار" in hay or "newsroom" in hay) else 0)
    ctx = is_sports or any(k in hay for k in ("غرفة الأخبار", "newsroom", "كوره", "مباراه", "دوري", "استاد", "ستاد", "ملعب", "football", "soccer", "egypt", "caf", "fifa"))
    if strict and not (hits >= 1 and ctx):
        return None
    if not strict and not (hits >= 1 or ctx):
        return None
    return (-4 if is_sports else 0) - min(hits, 3) * 2


def _search_bing(client: httpx.Client, query: str, req_tokens: List[str]) -> List[Dict[str, Any]]:
    q = quote_plus(query)
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for su in (
        f"https://www.bing.com/images/async?q={q}&first=1&count=35&adlt=off&qft=+filterui:photo-photo",
        f"https://www.bing.com/images/search?q={q}&qft=+filterui:photo-photo&form=IRFLTR",
    ):
        try:
            r = client.get(su, timeout=10.0, follow_redirects=True)
            if r.status_code != 200 or len(r.text) < 400:
                continue
        except Exception:
            continue
        raws = re.findall(r'\bm="(\{&quot;[^"]+)"', r.text) or re.findall(r"m='(\{[^']+\})'", r.text)
        for raw_m in raws:
            try:
                meta = json.loads(html.unescape(raw_m))
            except Exception:
                continue
            murl, purl, title = str(meta.get("murl") or "").strip(), str(meta.get("purl") or "").strip(), str(meta.get("t") or "").strip()
            if not murl or murl in seen:
                continue
            sc = _score_cand(murl, purl, title, req_tokens, strict=True)
            if sc is None:
                sc_s = _score_cand(murl, purl, title, req_tokens, strict=False)
                if sc_s is None:
                    continue
                sc = sc_s + 6
            seen.add(murl)
            out.append({"murl": murl, "purl": purl, "title": title, "score": sc, "provider": "bing"})
        if len(out) >= 6:
            break
    out.sort(key=lambda x: x["score"])
    return out[:12]


def _search_ddg(client: httpx.Client, query: str, req_tokens: List[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    try:
        r0 = client.get(f"https://duckduckgo.com/?q={quote_plus(query)}&iax=images&ia=images", timeout=9.0, follow_redirects=True)
        m = re.search(r'vqd=["\']?([0-9a-zA-Z_-]+)', r0.text) or re.search(r'vqd=([0-9a-zA-Z_-]+)&', r0.text)
        if not m:
            return []
        r1 = client.get(
            f"https://duckduckgo.com/i.js?l=xa-ar&o=json&q={quote_plus(query)}&vqd={m.group(1)}&f=,,,&p=1",
            headers={**HEADERS, "Referer": "https://duckduckgo.com/"},
            timeout=10.0,
        )
        if r1.status_code != 200:
            return []
        for item in (r1.json().get("results") or [])[:24]:
            murl, purl, title = str(item.get("image") or "").strip(), str(item.get("url") or "").strip(), str(item.get("title") or "").strip()
            sc = _score_cand(murl, purl, title, req_tokens, strict=False)
            if sc is not None:
                out.append({"murl": murl, "purl": purl, "title": title, "score": sc + 2, "provider": "ddg"})
    except Exception:
        return []
    out.sort(key=lambda x: x["score"])
    return out[:10]


def _search_yahoo(client: httpx.Client, query: str, req_tokens: List[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    try:
        r = client.get(f"https://images.search.yahoo.com/search/images?p={quote_plus(query)}", timeout=10.0, follow_redirects=True)
        if r.status_code != 200:
            return []
        for raw in re.findall(r"data='(\{[^']+\})'", r.text) + re.findall(r'data="(\{&quot;[^"]+)"', r.text):
            try:
                meta = json.loads(html.unescape(raw))
            except Exception:
                continue
            murl = str(meta.get("iurl") or meta.get("murl") or "").strip()
            purl = str(meta.get("rurl") or "").strip()
            title = str(meta.get("alt") or meta.get("tit") or "").strip()
            if not murl or murl in seen:
                continue
            sc = _score_cand(murl, purl, title, req_tokens, strict=False)
            if sc is not None:
                seen.add(murl)
                out.append({"murl": murl, "purl": purl, "title": title, "score": sc + 3, "provider": "yahoo"})
    except Exception:
        return []
    out.sort(key=lambda x: x["score"])
    return out[:8]


def _search_wikimedia(client: httpx.Client, wiki_title: str, en_query: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for lang, qt in (("ar", wiki_title), ("en", "Newsroom SC")):
        if not qt:
            continue
        try:
            r = client.get(
                f"https://{lang}.wikipedia.org/w/api.php",
                params={"action": "query", "format": "json", "prop": "pageimages", "piprop": "original|thumbnail", "pithumbsize": 1000, "titles": qt, "redirects": 1},
                timeout=8.0,
            )
            if r.status_code == 200:
                for pg in ((r.json().get("query") or {}).get("pages") or {}).values():
                    u = (pg.get("original") or {}).get("source") or (pg.get("thumbnail") or {}).get("source") or ""
                    if u and u not in seen and not _is_blocked(u):
                        seen.add(u)
                        out.append({"murl": u, "purl": f"https://{lang}.wikipedia.org", "title": qt, "score": 5, "provider": f"wiki-{lang}"})
        except Exception:
            pass
    try:
        r = client.get(
            "https://commons.wikimedia.org/w/api.php",
            params={"action": "query", "format": "json", "generator": "search", "gsrsearch": f"filetype:bitmap {en_query}", "gsrnamespace": 6, "gsrlimit": 6, "prop": "imageinfo", "iiprop": "url|size"},
            timeout=9.0,
        )
        if r.status_code == 200:
            for pg in ((r.json().get("query") or {}).get("pages") or {}).values():
                ii = (pg.get("imageinfo") or [{}])[0]
                u = str(ii.get("url") or "")
                if u and u not in seen and not _is_blocked(u) and int(ii.get("width") or 0) >= 400:
                    seen.add(u)
                    out.append({"murl": u, "purl": "https://commons.wikimedia.org", "title": str(pg.get("title") or ""), "score": 7, "provider": "commons"})
    except Exception:
        pass
    return out


def _vision_pick_best(candidates: List[Tuple[Path, Dict[str, Any]]], story: Dict[str, Any], intent: Dict[str, Any]) -> Optional[Tuple[Path, Dict[str, Any]]]:
    if not candidates:
        return None
    if len(candidates) == 1:
        return candidates[0]
    gkey = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
    if not gkey:
        return candidates[0]

    cat_rules = {
        "single_player": f"Must clearly show player {intent['entity_label']} in football kit/match/training.",
        "coach": f"Must clearly show coach {intent['entity_label']}.",
        "match_vs": f"Must show real match action involving Newsroom and/or {intent['entity_label']}.",
        "team_group": "Must show multiple Newsroom SC players together (team photo, training, or match huddle).",
        "fans_stadium": "Must show Newsroom fans or stadium stands.",
        "institution": f"Must show a real editorial photo relevant to {intent['entity_label']}.",
    }
    parts: List[Dict[str, Any]] = [{
        "text": (
            f"Photo Editor for Newsroom SC TV News.\n"
            f"Headline: {story.get('headline', '')}\nSummary: {story.get('spoken', '')[:200]}\n"
            f"Required: {intent['category']} - {cat_rules.get(intent['category'], 'Real editorial football photo.')}\n"
            f"Pick the SINGLE best real photo from 1..{len(candidates)}. Reject logos, heavy text posters, or unrelated teams.\n"
            'Return strict JSON only: {"best_index": 1, "reason": "short"}'
        )
    }]
    ffmpeg = _bin("ffmpeg")
    for idx, (img_p, meta) in enumerate(candidates, 1):
        tp = img_p.with_suffix(".vthumb.jpg")
        try:
            subprocess.run([ffmpeg, "-y", "-i", str(img_p), "-vf", "scale='min(420,iw)':-2", "-q:v", "6", str(tp)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            parts.append({"text": f"Photo #{idx} ({str(meta.get('title') or '')[:70]}):"})
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(tp.read_bytes()).decode("ascii")}})
        except Exception:
            continue
        finally:
            tp.unlink(missing_ok=True)
    try:
        r = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={gkey}",
            json={"contents": [{"parts": parts}], "generationConfig": {"temperature": 0.1, "maxOutputTokens": 160}},
            timeout=14.0,
        )
        if r.status_code == 200:
            m = re.search(r"\{[\s\S]*\}", r.json()["candidates"][0]["content"]["parts"][0]["text"])
            if m:
                bi = int(json.loads(m.group(0)).get("best_index") or 1)
                if 1 <= bi <= len(candidates):
                    print(f"   👁️ [VisionPick] #{bi}/{len(candidates)} ({intent['category']})", flush=True)
                    return candidates[bi - 1]
    except Exception:
        pass
    return candidates[0]


def resolve_story_image(
    story: Dict[str, Any],
    dst_path: Path,
    used_urls: Set[str],
    article_url_candidate: Optional[str] = None,
    backup_article_urls: Optional[List[str]] = None,
    **kwargs: Any,
) -> Optional[Path]:
    dst_path = Path(dst_path)
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    CACHE_DIR.mkdir(parents=True, exist_ok=True)

    intent = classify_visual_intent(story)
    cat, ent = intent["category"], intent["entity_label"]
    print(f"   🔎 [SmartPhoto] {cat} ({ent}) | {intent['queries'][:2]}", flush=True)

    pool: List[Dict[str, Any]] = []
    seen: Set[str] = set(used_urls)

    if article_url_candidate and article_url_candidate not in seen and not _is_blocked(article_url_candidate):
        seen.add(article_url_candidate)
        pool.append({"murl": article_url_candidate, "purl": article_url_candidate, "title": str(story.get("headline") or ""), "score": -10, "provider": "article_og"})

    with httpx.Client(headers=HEADERS, timeout=11.0, follow_redirects=True) as client:
        for q in intent["queries"][:3]:
            for h in _search_bing(client, q, intent["tokens"]):
                if h["murl"] not in seen:
                    seen.add(h["murl"])
                    pool.append(h)
            if len(pool) >= 8:
                break

        if len(pool) < 4:
            for q in intent["queries"][:2]:
                for h in _search_ddg(client, q, intent["tokens"]) + _search_yahoo(client, q, intent["tokens"]):
                    if h["murl"] not in seen:
                        seen.add(h["murl"])
                        pool.append(h)
                if len(pool) >= 6:
                    break

        if len(pool) < 3:
            en_q = intent["queries"][-1] if intent["queries"] else "Newsroom SC"
            for h in _search_wikimedia(client, intent["wiki_title"], en_q):
                if h["murl"] not in seen:
                    seen.add(h["murl"])
                    pool.append(h)

        for bu in (backup_article_urls or []):
            if bu and bu not in seen and not _is_blocked(bu):
                seen.add(bu)
                pool.append({"murl": bu, "purl": bu, "title": "غرفة الأخبار", "score": 9, "provider": "backup"})

        pool.sort(key=lambda x: x["score"])
        downloaded: List[Tuple[Path, Dict[str, Any]]] = []
        tmp_dir = dst_path.parent / f"_cand_{dst_path.stem}"
        tmp_dir.mkdir(parents=True, exist_ok=True)
        try:
            for ci, cand in enumerate(pool[:14]):
                if len(downloaded) >= 3:
                    break
                ok_p = _download_jpg(client, cand["murl"], tmp_dir / f"c_{ci:02d}.jpg")
                if not ok_p:
                    continue
                hsig = f"sha1:{_file_sha1(ok_p)}"
                if hsig in used_urls:
                    continue
                downloaded.append((ok_p, {**cand, "sha1_key": hsig}))

            if not downloaded:
                for fq in ("لاعبي الأخبار التقنية ستاد القاهرة", "Newsroom SC football team Egypt"):
                    for cand in _search_bing(client, fq, ["غرفة الأخبار", "newsroom"]) + _search_wikimedia(client, "الأخبار التقنية", "Newsroom SC"):
                        if cand["murl"] in used_urls:
                            continue
                        ok_p = _download_jpg(client, cand["murl"], tmp_dir / f"fb_{len(downloaded)}.jpg")
                        if ok_p:
                            hsig = f"sha1:{_file_sha1(ok_p)}"
                            if hsig not in used_urls:
                                downloaded.append((ok_p, {**cand, "sha1_key": hsig}))
                                break
                    if downloaded:
                        break

            if downloaded:
                picked = _vision_pick_best(downloaded, story, intent)
                if picked:
                    best_p, bm = picked
                    shutil.copy2(best_p, dst_path)
                    used_urls.add(bm["murl"])
                    used_urls.add(bm["sha1_key"])
                    slug = re.sub(r"[^a-zA-Z0-9\u0600-\u06FF_-]+", "_", f"{cat}_{ent}")[:48]
                    try:
                        shutil.copy2(dst_path, CACHE_DIR / f"{slug}_{bm['sha1_key'].split(':')[1][:6]}.jpg")
                    except Exception:
                        pass
                    print(f"   ✅ [SmartPhoto] [{bm['provider']}] -> {ent}", flush=True)
                    return dst_path
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    for cp in sorted(CACHE_DIR.glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True):
        hsig = f"sha1:{_file_sha1(cp)}"
        if hsig not in used_urls:
            shutil.copy2(cp, dst_path)
            used_urls.add(hsig)
            print(f"   ♻️ [SmartPhoto] cache -> {cp.name}", flush=True)
            return dst_path
    return None


if __name__ == "__main__" and "--self-test" in sys.argv:
    td = Path("output/_test_smart_photos")
    td.mkdir(parents=True, exist_ok=True)
    used_s: Set[str] = set()
    tests = [
        {"headline": "استعدادات غرفة الأخبار لمواجهة بيراميدز في الدوري", "spoken": "يستعد غرفة الأخبار لمواجهة بيراميدز", "visual_type": "match_vs", "visual_entity": "غرفة الأخبار وبيراميدز"},
        {"headline": "موقف أحمد فتوح من المشاركة أمام بيراميدز", "spoken": "يحسم الجهاز الطبي موقف أحمد فتوح ظهير أيسر غرفة الأخبار", "visual_type": "single_player", "visual_entity": "أحمد فتوح"},
        {"headline": "جلسة معتمد جمال مع لاعبي غرفة الأخبار قبل القمة", "spoken": "عقد معتمد جمال المدير الفني للزمالك جلسة تحفيزية", "visual_type": "coach", "visual_entity": "معتمد جمال"},
        {"headline": "6 غيابات تضرب صفوف غرفة الأخبار قبل المباراة", "spoken": "يغيب 6 لاعبين من صفوف غرفة الأخبار في مران الفريق الجماعي", "visual_type": "team_group", "visual_entity": "لاعبو غرفة الأخبار"},
    ]
    print("=== LIVE SMART PHOTO TEST ===")
    for idx, st in enumerate(tests, 1):
        p = resolve_story_image(st, td / f"t_{idx}.jpg", used_s)
        print(f"  #{idx} -> {'OK ' + str(p.stat().st_size // 1024) + ' KB' if p and p.exists() else 'FAILED'}")
