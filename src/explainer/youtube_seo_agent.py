"""Unified YouTube SEO Package Generator (Arabic for AgentCast Newsroom & English for Explainer) with Disk Caching."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", override=True)

from src.explainer.explainer_brain import EPISODES_OUT_DIR, call_explainer_llm
from src.db.postgres_store import get_pool


def _normalize_seo_payload(
    raw: Dict[str, Any],
    channel: str,
    item_type: str,
    title_hint: str,
    language: str,
) -> Dict[str, Any]:
    titles_in = raw.get("titles") if isinstance(raw, dict) else None
    titles: List[Dict[str, Any]] = []
    if isinstance(titles_in, list):
        for idx, t in enumerate(titles_in[:3], 1):
            if isinstance(t, dict) and str(t.get("title") or "").strip():
                titles.append({
                    "title": str(t.get("title")).strip(),
                    "angle": str(t.get("angle") or f"Option {idx}").strip(),
                    "ctr_reason": str(t.get("ctr_reason") or "").strip(),
                    "score": int(t.get("score") or (95 - idx * 2)),
                })
            elif isinstance(t, str) and t.strip():
                titles.append({"title": t.strip(), "angle": f"Option {idx}", "ctr_reason": "", "score": 92 - idx})
    if not titles:
        titles = [{"title": title_hint or "Untitled Video", "angle": "Primary", "ctr_reason": "Direct core topic hook.", "score": 90}]

    tags_raw = raw.get("tags") if isinstance(raw, dict) else []
    if isinstance(tags_raw, str):
        tags = [x.strip() for x in tags_raw.split(",") if x.strip()]
    elif isinstance(tags_raw, list):
        tags = [str(x).strip() for x in tags_raw if str(x).strip()]
    else:
        tags = []

    hashtags_raw = raw.get("hashtags") if isinstance(raw, dict) else []
    hashtags = [str(x).strip() for x in hashtags_raw if str(x).strip()] if isinstance(hashtags_raw, list) else []
    hashtags = [h if h.startswith("#") else f"#{h.replace(' ', '')}" for h in hashtags][:6]

    return {
        "channel": channel,
        "item_type": item_type,
        "language": language,
        "titles": titles[:3],
        "description": str((raw.get("description") if isinstance(raw, dict) else "") or "").strip(),
        "tags": tags[:22],
        "tags_csv": ", ".join(tags[:22]),
        "hashtags": hashtags,
        "pinned_comment": str((raw.get("pinned_comment") if isinstance(raw, dict) else "") or "").strip(),
        "thumbnail_text_tip": str((raw.get("thumbnail_text_tip") if isinstance(raw, dict) else "") or "").strip(),
        "best_publish_note": str((raw.get("best_publish_note") if isinstance(raw, dict) else "") or "").strip(),
    }


def generate_youtube_seo_package(
    channel: str,
    item_type: str,
    title_hint: str,
    context_text: str,
    duration_sec: float,
    cache_path: Path,
    force: bool = False,
) -> Dict[str, Any]:
    if not force and cache_path.exists():
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and cached.get("titles") and cached.get("description"):
                cached["cached"] = True
                return cached
        except Exception:
            pass

    is_ar = (channel == "newsroom")
    lang = "ar" if is_ar else "en"
    dur_min = f"{int(duration_sec // 60)}:{int(duration_sec % 60):02d}" if duration_sec > 0 else "N/A"
    trimmed_ctx = re.sub(r"\s+", " ", (context_text or "").strip())[:4200]

    if is_ar:
        kind_ar = "فيديو كامل (حلقة وثائقية طويلة)" if item_type == "longform" else "يوتيوب شورت (YouTube Short عمودي)"
        prompt = (
            "أنت خبير نمو يوتيوب وSEO متخصص في قنوات كرة القدم المصرية وبالتحديد قناة «استوديو الأخبار».\n"
            f"نوع المحتوى: {kind_ar} | المدة التقريبية: {dur_min}\n"
            f"العنوان/الملف المبدئي: {title_hint}\n"
            f"سياق ومحتوى الفيديو:\n{trimmed_ctx}\n\n"
            "المطلوب توليد باقة نشر يوتيوب كاملة وجاهزة للنسخ الفوري بالعربية الجذابة لجمهور غرفة الأخبار:\n"
            "1. `titles`: أفضل 3 عناوين مختلفة (واحد فضولي قوي، واحد عاطفي/تاريخي، واحد قوي في بحث يوتيوب)، لكل عنوان: `title` (أقل من 75 حرف)، `angle`، `ctr_reason` (تحليل مختصر لسبب قوة النقر)، `score` (من 85 إلى 99).\n"
            "2. `description`: وصف احترافي كامل جاهز للصق (أول سطرين خطافين + ملخص مشوق + فصول زمنية مقترحة لو فيديو طويل + دعوة للاشتراك + 4 هاشتاجات منها #غرفة الأخبار #ملعب_غرفة الأخبار).\n"
            "3. `tags`: من 16 إلى 20 كلمة مفتاحية (Tags) عربية وإنجليزية يبحث بها جمهور غرفة الأخبار والكرة المصرية.\n"
            "4. `hashtags`: 4 إلى 5 هاشتاجات.\n"
            "5. `pinned_comment`: تعليق مثبّت ذكي بسؤال يشعل التفاعل.\n"
            "6. `thumbnail_text_tip`: نص قصير جداً (2-4 كلمات) للصورة المصغرة مختلف عن العنوان.\n"
            "7. `best_publish_note`: نصيحة سريعة لنشر هذا الفيديو (مع تذكير بربط الفيديو الكامل لو شورت).\n\n"
            'أرجع JSON صالح فقط: {"titles":[...],"description":"...","tags":[...],"hashtags":[...],"pinned_comment":"...","thumbnail_text_tip":"...","best_publish_note":"..."}'
        )
    else:
        kind_en = "Full-Length Science/Curiosity Video (16:9)" if item_type == "longform" else "Viral YouTube Short (9:16)"
        prompt = (
            "You are an elite YouTube Growth & Packaging Strategist for the English science & curiosity channel 'Explainer' "
            "(inspired by Cinematic, 100SekundenPhysik, and Kurzgesagt).\n"
            f"Asset Type: {kind_en} | Duration: {dur_min}\n"
            f"Working Title: {title_hint}\n"
            f"Episode / Clip Context:\n{trimmed_ctx}\n\n"
            "Produce a complete, copy-paste-ready YouTube Publishing & SEO Package in sharp native English:\n"
            "1. `titles`: Top 3 title options (1: High-CTR Curiosity Gap, 2: Bold/Shocking Framing, 3: High-Intent Search SEO). "
            "Each: `title` (<= 68 chars), `angle`, `ctr_reason` (short rationale), `score` (85-99).\n"
            "2. `description`: Complete YouTube description (strong first 2 lines above the fold, concise summary, clean chapter timestamps if longform, subscribe CTA, and 4 hashtags including #Explainer).\n"
            "3. `tags`: 16 to 20 high-intent English YouTube tags.\n"
            "4. `hashtags`: 4 to 5 hashtags (include #Shorts if Short).\n"
            "5. `pinned_comment`: Curiosity-sparking question to pin for comments.\n"
            "6. `thumbnail_text_tip`: 2-4 word thumbnail hook complementing (not repeating) the title.\n"
            "7. `best_publish_note`: 1 concise publishing tip (for Shorts, remind to link Related Video to the full episode).\n\n"
            'Return ONLY valid JSON: {"titles":[...],"description":"...","tags":[...],"hashtags":[...],"pinned_comment":"...","thumbnail_text_tip":"...","best_publish_note":"..."}'
        )

    try:
        res, model_used = call_explainer_llm(
            prompt,
            agent_name=f"YouTubeSEO:{channel}:{item_type}",
            expect_json=True,
            temperature=0.45,
            max_tokens=2200,
        )
        payload = _normalize_seo_payload(res if isinstance(res, dict) else {}, channel, item_type, title_hint, lang)
        payload["model_used"] = model_used
    except Exception as exc:
        fallback_desc = (
            f"{title_hint}\n\nاشترك في قناة استوديو الأخبار وتابع كل أخبار وحكايات الفارس الأبيض يومياً.\n#غرفة الأخبار #ملعب_غرفة الأخبار #الدوري_المصري"
            if is_ar else
            f"{title_hint}\n\nSubscribe to Explainer for mind-bending science, mysteries, and visual explanations.\n#Explainer #Science #Curiosity"
        )
        payload = _normalize_seo_payload(
            {
                "titles": [{"title": title_hint, "angle": "Primary", "ctr_reason": f"Fallback ({str(exc)[:60]})", "score": 88}],
                "description": fallback_desc,
                "tags": ["غرفة الأخبار", "الأخبار التقنية", "استوديو الأخبار", "الأخبار اليومية"] if is_ar else ["explainer", "science", "explained", "curiosity"],
                "hashtags": ["#غرفة الأخبار", "#ملعب_غرفة الأخبار"] if is_ar else ["#Explainer", "#Science"],
                "pinned_comment": "شاركونا رأيكم في التعليقات يا متابعة." if is_ar else "What surprised you most? Let us know below!",
                "thumbnail_text_tip": title_hint[:28],
                "best_publish_note": "اضغط إعادة التحليل بعد لحظة لتحديث التوصيات." if is_ar else "Click Regenerate to refresh AI SEO analysis.",
            },
            channel, item_type, title_hint, lang,
        )
        payload["model_used"] = "fallback"

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    payload["cached"] = False
    return payload


def get_newsroom_output_seo(output_id: int, force: bool = False) -> Dict[str, Any]:
    with get_pool().connection() as conn:
        row = conn.execute(
            """
            SELECT po.*, dr.legend_name, dr.episode_num, dr.run_date::text AS run_date, dr.release_dir
            FROM published_outputs po
            JOIN daily_runs dr ON dr.run_id = po.run_id
            WHERE po.id = %s
            """,
            (output_id,),
        ).fetchone()
    if not row:
        raise ValueError(f"المخرج رقم {output_id} غير موجود في قاعدة البيانات.")
    r = dict(row)
    rel_path = str(r.get("file_path") or "")
    fpath = ROOT / rel_path
    slot_key = str(r.get("slot_key") or "").lower()
    item_type = "longform" if ("long" in slot_key or "episode" in slot_key or "production_final" in rel_path.lower()) else "short"
    legend = str(r.get("legend_name") or "أسطورة غرفة الأخبار")
    ep_num = int(r.get("episode_num") or 0)
    run_date = str(r.get("run_date") or "")
    title_hint = str(r.get("title") or fpath.stem or legend)

    ctx_parts = [
        f"الأسطورة/الحلقة: {legend} (الحلقة #{ep_num} | تاريخ {run_date})",
        f"نوع المخرج: {slot_key} | العنوان الداخلي: {title_hint} | الملف: {fpath.name}",
    ]
    rel_dir = ROOT / str(r.get("release_dir") or fpath.parent)
    news_p = rel_dir / "approved_news_brief.json"
    if news_p.exists() and ("news" in rel_path.lower() or "01_" in fpath.name.lower()):
        try:
            ctx_parts.append("ملخص الأخبار المعتمدة:\n" + news_p.read_text(encoding="utf-8")[:2200])
        except Exception:
            pass

    lf_dir = ROOT / "output/longform"
    if lf_dir.exists() and ep_num > 0:
        for cand in sorted(lf_dir.glob(f"{ep_num:02d}_*")):
            sc_md = cand / "episode_script.md"
            if sc_md.exists():
                ctx_parts.append("ملخص سكريبت الحلقة:\n" + sc_md.read_text(encoding="utf-8")[:2600])
                break

    cache_p = (fpath.parent if fpath.parent.exists() else rel_dir) / f"_seo_{fpath.stem}.json"
    dur = float(r.get("duration_sec") or 0.0)
    seo = generate_youtube_seo_package(
        channel="newsroom",
        item_type=item_type,
        title_hint=title_hint,
        context_text="\n\n".join(ctx_parts),
        duration_sec=dur,
        cache_path=cache_p,
        force=force,
    )
    seo["output_id"] = output_id
    seo["file_name"] = fpath.name
    seo["legend_name"] = legend
    return seo


def get_explainer_asset_seo(episode_code: str, asset_key: str = "longform", force: bool = False) -> Dict[str, Any]:
    ep_dir = EPISODES_OUT_DIR / episode_code
    script_p = ep_dir / "episode_script.json"
    if not script_p.exists():
        raise FileNotFoundError(f"Episode script not found for {episode_code}.")

    script = json.loads(script_p.read_text(encoding="utf-8"))
    ep_title = str(script.get("final_title_en") or episode_code)
    pkey = str(script.get("playlist_key") or "strange_but_true")
    scenes = script.get("scenes") or []

    is_short = asset_key.startswith("short_")
    item_type = "short" if is_short else "longform"
    title_hint = ep_title
    dur = float(script.get("estimated_duration_sec") or 0.0)
    ctx_parts = [f"Playlist: {pkey}", f"Main Episode Title: {ep_title}", f"Hook: {script.get('hook_en', '')}"]

    if is_short:
        man_p = ep_dir / "shorts" / "shorts_manifest.json"
        if man_p.exists():
            try:
                man = json.loads(man_p.read_text(encoding="utf-8"))
                for sh in (man.get("shorts") or []):
                    if str(sh.get("short_id")) == asset_key:
                        title_hint = str(sh.get("short_title") or f"{ep_title} (Short)")
                        dur = float(sh.get("duration_sec") or 45.0)
                        ctx_parts.append(f"Short Hook Banner: {sh.get('top_hook_banner', '')}")
                        ctx_parts.append(f"Why Viral: {sh.get('why_viral', '')}")
                        ctx_parts.append(f"Stitched Transcript: {sh.get('transcript_preview', '')}")
                        break
            except Exception:
                pass
    else:
        ch_lines = []
        cum = 0.0
        for sc in scenes:
            mm, ss = int(cum // 60), int(cum % 60)
            ch_lines.append(f"[{mm:02d}:{ss:02d}] Scene {sc.get('scene_id')}: {sc.get('chapter_label', '')} — {str(sc.get('narration_en') or '')[:150]}")
            cum += float(sc.get("duration_est_sec") or 22.0)
        if dur <= 0:
            dur = cum
        ctx_parts.append("Episode Chapters & Script Outline:\n" + "\n".join(ch_lines[:28]))

    cache_p = ep_dir / f"seo_{asset_key}.json"
    seo = generate_youtube_seo_package(
        channel="explainer",
        item_type=item_type,
        title_hint=title_hint,
        context_text="\n\n".join(ctx_parts),
        duration_sec=dur,
        cache_path=cache_p,
        force=force,
    )
    seo["episode_code"] = episode_code
    seo["asset_key"] = asset_key
    return seo
