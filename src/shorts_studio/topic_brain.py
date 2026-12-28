"""ShortsStudio Topic Bank (296+ Topics), Smart 90-Video / 90-Post Curator & Daily Evolving Next-90-Days Topic Engine."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.explainer.explainer_brain import call_explainer_llm
from src.db.postgres_store import get_pool
from src.shorts_studio.store import BRAND_CONSTITUTION, ROOT, init_shorts_studio_schema

MASTER_JSON_PATH = ROOT / "src/shorts_studio/topic_bank_master.json"


def init_topic_brain_schema() -> None:
    init_shorts_studio_schema()
    with get_pool().connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shorts_studio_topic_bank (
                id SERIAL PRIMARY KEY,
                source TEXT NOT NULL DEFAULT 'manual',
                title TEXT NOT NULL,
                hook TEXT NOT NULL DEFAULT '',
                pillar TEXT NOT NULL DEFAULT 'before_you_build',
                angle TEXT NOT NULL DEFAULT '',
                preferred_format TEXT NOT NULL DEFAULT 'both',
                base_score INTEGER NOT NULL DEFAULT 17,
                assigned_role TEXT NOT NULL DEFAULT 'unassigned',
                assigned_day INTEGER,
                notes TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shorts_studio_next90_topics (
                id SERIAL PRIMARY KEY,
                title TEXT NOT NULL,
                hook TEXT NOT NULL DEFAULT '',
                pillar TEXT NOT NULL DEFAULT 'before_you_build',
                recommended_format TEXT NOT NULL DEFAULT 'video',
                rationale TEXT NOT NULL DEFAULT '',
                inspired_by_day INTEGER,
                status TEXT NOT NULL DEFAULT 'proposed',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        # Safe schema extensions on shorts_studio_days for independent 90 written posts + per-platform viral posts
        conn.execute("ALTER TABLE shorts_studio_days ADD COLUMN IF NOT EXISTS video_topic_id INTEGER;")
        conn.execute("ALTER TABLE shorts_studio_days ADD COLUMN IF NOT EXISTS post_topic_id INTEGER;")
        conn.execute("ALTER TABLE shorts_studio_days ADD COLUMN IF NOT EXISTS post_topic_title TEXT NOT NULL DEFAULT '';")
        conn.execute("ALTER TABLE shorts_studio_days ADD COLUMN IF NOT EXISTS platform_posts_json JSONB NOT NULL DEFAULT '{}'::jsonb;")


def import_master_topic_bank(json_path: Path = MASTER_JSON_PATH, reset: bool = False) -> Dict[str, Any]:
    init_topic_brain_schema()
    if not json_path.exists():
        raise FileNotFoundError(f"ملف مكتبة المواضيع غير موجود: {json_path}")

    items = json.loads(json_path.read_text(encoding="utf-8"))
    if not isinstance(items, list) or not items:
        raise ValueError("ملف المواضيع فارغ أو بصيغة غير صالحة.")

    inserted = 0
    with get_pool().connection() as conn:
        if reset:
            conn.execute("TRUNCATE TABLE shorts_studio_topic_bank RESTART IDENTITY;")
        existing = {
            (str(r["source"]), str(r["title"]).strip(), str(r["angle"]).strip())
            for r in conn.execute("SELECT source, title, angle FROM shorts_studio_topic_bank").fetchall()
        }
        for it in items:
            src = str(it.get("source") or "manual").strip()
            ttl = str(it.get("title") or "").strip()
            ang = str(it.get("angle") or "").strip()
            if not ttl or (src, ttl, ang) in existing:
                continue
            conn.execute(
                """
                INSERT INTO shorts_studio_topic_bank (source, title, hook, pillar, angle, preferred_format, base_score, notes)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    src,
                    ttl,
                    str(it.get("hook") or ttl).strip(),
                    str(it.get("pillar") or "before_you_build").strip(),
                    str(it.get("angle") or "").strip(),
                    str(it.get("preferred_format") or "both").strip(),
                    int(it.get("base_score") or 17),
                    str(it.get("notes") or "").strip(),
                ),
            )
            existing.add((src, ttl, ang))
            inserted += 1
        total = conn.execute("SELECT COUNT(*) AS c FROM shorts_studio_topic_bank").fetchone()["c"]
    return {"ok": True, "inserted": inserted, "total_in_bank": int(total)}


def add_manual_topics(lines: List[str], pillar: str = "before_you_build", source: str = "manual_batch") -> Dict[str, Any]:
    init_topic_brain_schema()
    inserted = 0
    with get_pool().connection() as conn:
        for raw in lines:
            clean = str(raw or "").strip()
            if len(clean) < 4:
                continue
            fmt = "post" if ("(تغريدة)" in clean or "(بوست)" in clean) else ("video" if "(فيديو)" in clean else "both")
            clean = clean.replace("(تغريدة)", "").replace("(بوست)", "").replace("(فيديو)", "").strip()
            ttl, hk = ([p.strip() for p in clean.split("—", 1)] if "—" in clean else (clean, clean))
            conn.execute(
                """
                INSERT INTO shorts_studio_topic_bank (source, title, hook, pillar, angle, preferred_format, base_score)
                VALUES (%s, %s, %s, %s, 'مضاف يدوياً', %s, 18)
                """,
                (source, ttl, hk, pillar, fmt),
            )
            inserted += 1
        total = conn.execute("SELECT COUNT(*) AS c FROM shorts_studio_topic_bank").fetchone()["c"]
    return {"ok": True, "inserted": inserted, "total_in_bank": int(total)}


def curate_first_90_plan(preserve_ready_days: bool = True) -> Dict[str, Any]:
    """Uses the AI Director + pillar quotas (35/30/20/15) to assign the strongest 90 Videos + 90 Written Posts + Next-90 Queue."""
    init_topic_brain_schema()
    with get_pool().connection() as conn:
        bank = [dict(r) for r in conn.execute("SELECT * FROM shorts_studio_topic_bank ORDER BY base_score DESC, id ASC").fetchall()]
        days = [dict(r) for r in conn.execute("SELECT day_num, status, pillar, title_ar FROM shorts_studio_days ORDER BY day_num ASC").fetchall()]

    if len(bank) < 30:
        raise ValueError("مكتبة المواضيع صغيرة جداً — قم بحقن الملف الرئيسي أولاً.")

    by_id = {int(t["id"]): t for t in bank}
    locked_video_days = {
        int(d["day_num"])
        for d in days
        if preserve_ready_days and d.get("status") in ("script_ready", "ready", "published")
    }
    needed_video_days = [n for n in range(1, 91) if n not in locked_video_days]

    # Build compact catalog for AI curation (ID-based JSON keeps output compact & reliable)
    catalog_lines = [
        f"{t['id']}|{t['pillar']}|{t['preferred_format']}|s={t['base_score']}|{t['title'][:55]} — {t['hook'][:65]}"
        for t in bank
    ]
    prompt = (
        "أنت العقل الاستراتيجي لمحتوى «فتحي | استوديو الشورتس» (الجمهور: السعودية والإمارات وقطر).\n"
        f"أمامك مكتبة كاملة من {len(bank)} موضوعاً بالتنسيق (ID|المحور|الصيغة|التقييم|العنوان — الخطاف):\n"
        + "\n".join(catalog_lines)
        + "\n\nالمطلوب تحليل هذه المكتبة وإرجاع توزيع ذكي ومُحكم بدون تكرار في نفس اليوم:\n"
        f"1. `video_ids`: قائمة أرقام IDs لأقوى {len(needed_video_days)} موضوع فيديو (قابلة للتمثيل البصري والحوار بين فتحي والمُحاوِر والبوت بلهجة سعودية بيضاء، مع احترام نسب المحاور: 35% before_you_build، 30% agents_no_chaos، 20% idea_on_table، 15% behind_scenes).\n"
        "2. `post_ids`: قائمة أرقام IDs لأقوى 90 موضوع بوست كتابي فيرال (X / Facebook) مختلفة عن فيديو نفس اليوم أو بزاوية نقاش وتفاعل عميقة.\n"
        "3. `next90_ids`: قائمة أرقام IDs لأقوى 30 موضوعاً متبقياً نحتفظ بها كمرشحين أوليين لتابة «الـ 3 أشهر القادمة».\n"
        "4. `curation_rationale`: ملخص من سطرين لسبب هذا الاختيار.\n\n"
        'أرجع JSON صالح فقط: {"video_ids":[...],"post_ids":[...],"next90_ids":[...],"curation_rationale":"..."}'
    )

    ai_vid_ids: List[int] = []
    ai_post_ids: List[int] = []
    ai_next_ids: List[int] = []
    rationale = "تم الفرز الذكي وفق أعلى تقييم فيرال وتوازن المحاور الأربعة (35/30/20/15)."
    model_used = "deterministic"

    try:
        res, model_used = call_explainer_llm(
            prompt,
            agent_name="ShortsStudioTopicCurator90",
            expect_json=True,
            temperature=0.35,
            max_tokens=2600,
        )
        if isinstance(res, dict):
            ai_vid_ids = [int(x) for x in (res.get("video_ids") or []) if str(x).isdigit() and int(x) in by_id]
            ai_post_ids = [int(x) for x in (res.get("post_ids") or []) if str(x).isdigit() and int(x) in by_id]
            ai_next_ids = [int(x) for x in (res.get("next90_ids") or []) if str(x).isdigit() and int(x) in by_id]
            if res.get("curation_rationale"):
                rationale = str(res["curation_rationale"]).strip()
    except Exception as exc:
        rationale = f"تم الفرز الموزون تلقائياً (fallback: {str(exc)[:80]})."

    # Fail-closed deterministic completion so we ALWAYS guarantee exact counts with zero duplicates
    def _fill_unique(preferred: List[int], target_n: int, fmt_pref: str, exclude: set[int]) -> List[int]:
        chosen: List[int] = []
        seen = set(exclude)
        for tid in preferred:
            if tid in by_id and tid not in seen:
                chosen.append(tid)
                seen.add(tid)
                if len(chosen) >= target_n:
                    return chosen
        # Sort remaining by score & matching format
        rem = [
            t for t in bank
            if int(t["id"]) not in seen
        ]
        rem.sort(key=lambda x: (1 if x["preferred_format"] in (fmt_pref, "both") else 0, int(x["base_score"])), reverse=True)
        for t in rem:
            chosen.append(int(t["id"]))
            seen.add(int(t["id"]))
            if len(chosen) >= target_n:
                break
        return chosen

    final_vid_ids = _fill_unique(ai_vid_ids, len(needed_video_days), "video", set())
    used_for_videos = set(final_vid_ids)
    final_post_ids = _fill_unique(ai_post_ids, 90, "post", used_for_videos)
    used_all = used_for_videos | set(final_post_ids)
    final_next_ids = _fill_unique(ai_next_ids, 35, "both", used_all)

    with get_pool().connection() as conn:
        conn.execute("UPDATE shorts_studio_topic_bank SET assigned_role = 'unassigned', assigned_day = NULL;")

        # Assign Videos for unlocked days
        for day_n, tid in zip(needed_video_days, final_vid_ids):
            t = by_id[tid]
            conn.execute(
                """
                UPDATE shorts_studio_days
                SET pillar = %s, title_ar = %s, hook_text = %s, video_topic_id = %s, updated_at = NOW()
                WHERE day_num = %s
                """,
                (t["pillar"], t["title"], t["hook"] or t["title"], tid, day_n),
            )
            conn.execute(
                "UPDATE shorts_studio_topic_bank SET assigned_role = 'video_90', assigned_day = %s WHERE id = %s",
                (day_n, tid),
            )

        # Assign Written Posts for all 90 days (distinct strong topics!)
        for day_n, tid in zip(range(1, 91), final_post_ids):
            t = by_id[tid]
            conn.execute(
                """
                UPDATE shorts_studio_days
                SET post_topic_id = %s, post_topic_title = %s, updated_at = NOW()
                WHERE day_num = %s
                """,
                (tid, f"{t['title']} — {t['hook']}" if t["hook"] and t["hook"] != t["title"] else t["title"], day_n),
            )
            conn.execute(
                "UPDATE shorts_studio_topic_bank SET assigned_role = 'post_90', assigned_day = %s WHERE id = %s",
                (day_n, tid),
            )

        # Seed initial Next-90-Days candidates from remaining bank
        existing_next = {r["title"] for r in conn.execute("SELECT title FROM shorts_studio_next90_topics").fetchall()}
        next_added = 0
        for tid in final_next_ids:
            t = by_id[tid]
            conn.execute(
                "UPDATE shorts_studio_topic_bank SET assigned_role = 'next_90' WHERE id = %s",
                (tid,),
            )
            if t["title"] not in existing_next:
                conn.execute(
                    """
                    INSERT INTO shorts_studio_next90_topics (title, hook, pillar, recommended_format, rationale, status)
                    VALUES (%s, %s, %s, %s, %s, 'proposed')
                    """,
                    (
                        t["title"],
                        t["hook"],
                        t["pillar"],
                        "video" if t["preferred_format"] != "post" else "post",
                        f"مرشح قوي من مكتبة المواضيع ({t['source']} • تقييم {t['base_score']}/20) للـ 3 أشهر القادمة.",
                    ),
                )
                existing_next.add(t["title"])
                next_added += 1

    return {
        "ok": True,
        "model_used": model_used,
        "total_bank": len(bank),
        "locked_ready_video_days": sorted(locked_video_days),
        "assigned_videos": len(final_vid_ids),
        "assigned_posts": len(final_post_ids),
        "next90_seeded": next_added,
        "rationale": rationale,
    }


def daily_learn_and_propose_next90(day_num: int, day_title: str, day_pillar: str, viral_notes: str = "", social_context: str = "") -> List[Dict[str, Any]]:
    """Called after producing a day's content: studies what was produced & proposes 2 fresh topics for the Next 90 Days tab."""
    init_topic_brain_schema()
    prompt = (
        "أنت العقل الاستراتيجي المتعلم يومياً لعلامة «فتحي | استوديو الشورتس» (السعودية والإمارات وقطر).\n"
        f"اليوم #{day_num} الذي تم إنتاجه الآن:\n"
        f"- المحور: {day_pillar}\n- الموضوع: {day_title}\n- ملاحظات الفيرال: {viral_notes}\n"
        f"- تفضيلات الجمهور الأخيرة من المنصات: {social_context or 'قيد التجميع'}\n\n"
        "بناءً على هذا المحتوى وما يبحث عنه صناع القرار في الخليج، اقترح موضوعين جديدين تماماً (1 فيديو عمودي + 1 بوست كتابي) "
        "لتابة «الموضوعات المتجددة للـ 3 أشهر القادمة (اليوم 91 – 180)» بلهجة سعودية بيضاء حادة، مع الالتزام بالقواعد الـ 3 (بلا أرقام وهمية، وسم تجريبي، وبلا ذكر لـ أي عميل سري).\n"
        'أرجع JSON صالح فقط: {"proposals": [{"title":"...","hook":"...","pillar":"before_you_build|agents_no_chaos|idea_on_table|behind_scenes","recommended_format":"video|post","rationale":"..."}]}'
    )
    added: List[Dict[str, Any]] = []
    try:
        res, _ = call_explainer_llm(prompt, agent_name=f"ShortsStudioDailyLearner:D{day_num:02d}", expect_json=True, temperature=0.55, max_tokens=1000)
        props = (res.get("proposals") if isinstance(res, dict) else None) or []
        with get_pool().connection() as conn:
            for p in props[:2]:
                ttl = str(p.get("title") or "").strip()
                if not ttl:
                    continue
                row = conn.execute(
                    """
                    INSERT INTO shorts_studio_next90_topics (title, hook, pillar, recommended_format, rationale, inspired_by_day, status)
                    VALUES (%s, %s, %s, %s, %s, %s, 'proposed')
                    RETURNING *
                    """,
                    (
                        ttl,
                        str(p.get("hook") or ttl).strip(),
                        str(p.get("pillar") or day_pillar).strip(),
                        str(p.get("recommended_format") or "video").strip(),
                        str(p.get("rationale") or "").strip(),
                        day_num,
                    ),
                ).fetchone()
                if row:
                    added.append(dict(row))
    except Exception as exc:
        print(f"[ShortsStudioDailyLearner] Skipped ({str(exc)[:100]})", flush=True)
    return added


def get_topic_brain_snapshot() -> Dict[str, Any]:
    init_topic_brain_schema()
    with get_pool().connection() as conn:
        bank = [dict(r) for r in conn.execute("SELECT * FROM shorts_studio_topic_bank ORDER BY assigned_day ASC NULLS LAST, base_score DESC, id ASC").fetchall()]
        next_topics = [dict(r) for r in conn.execute("SELECT * FROM shorts_studio_next90_topics ORDER BY id DESC LIMIT 120").fetchall()]

    counts = {
        "total": len(bank),
        "video_90": sum(1 for x in bank if x["assigned_role"] == "video_90"),
        "post_90": sum(1 for x in bank if x["assigned_role"] == "post_90"),
        "next_90": len(next_topics),
        "unassigned": sum(1 for x in bank if x["assigned_role"] == "unassigned"),
    }
    return {"counts": counts, "bank": bank, "next90_topics": next_topics}
