"""ShortsStudio Brand Director Agent: Visual Saudi Video Scripts + Complementary (Non-Repetitive) 3-Platform Posts + Soft CTAs."""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List

from src.explainer.explainer_brain import call_explainer_llm
from src.db.postgres_store import get_pool
from src.shorts_studio.social_radar import get_latest_social_context_summary
from src.shorts_studio.store import (
    BRAND_CONSTITUTION,
    get_shorts_studio_day,
    get_shorts_studio_overview,
    update_shorts_studio_day,
)
from src.shorts_studio.topic_brain import daily_learn_and_propose_next90, init_topic_brain_schema


def _check_guardrails(text: str) -> List[str]:
    warnings: List[str] = []
    blocked_raw = os.getenv("BLOCKED_BRANDS", "").strip()
    blocked_terms = [t.strip() for t in blocked_raw.split(",") if t.strip()]
    for term in blocked_terms:
        if re.search(re.escape(term), text or "", flags=re.I):
            warnings.append(f"تنبيه قاعدة الأمان #3: ظهر ذكر لاسم محظور ({term}) — يجب إزالته أو أخذ إذن صريح قبل النشر.")
            break
    return warnings


def _build_director_system_context(overview: Dict[str, Any]) -> str:
    kpi = overview["kpi"]
    weeks_txt = "\n".join(
        f"أسبوع {w['week_num']}: رسائل={w['private_dms']}، مكالمات={w['diagnostic_calls']}، إكمال 3ث={w['hold_3s_pct']}%، حفظ/مشاركة={w['shares_saves']}، ملاحظات={w['learnings']}"
        for w in (overview.get("weeks") or [])
    ) or "لا توجد قياسات أسبوعية مسجلة بعد."

    social_ctx = get_latest_social_context_summary()
    episodic_ctx = ""
    bp_ctx = ""
    try:
        from src.core.episodic_memory import format_memory_prompt_context
        from src.core.blueprints import load_blueprint
        episodic_ctx = format_memory_prompt_context("shorts_studio", limit=5) or ""
        bp = load_blueprint("shorts_studio")
        bp_ctx = f"Blueprint ({bp.get('blueprint_id')}): " + " | ".join(bp.get("guardrails") or [])
    except Exception:
        pass
    next90 = json.dumps(overview.get("next90_strategy") or {}, ensure_ascii=False)[:1100]
    return (
        "أنت «المشرف الاستراتيجي ومبدع المحتوى» لعلامة «فتحي تك | استوديو الشورتس» (قرارات قبل ما تصرف — للجمهور السعودي والخليجي).\n"
        f"التموضع: {BRAND_CONSTITUTION['positioning']}\n"
        "الشخصيات المرسومة في الفيديو:\n"
        "- فتحي (البطل — بدون نظارة، عيون خضراء، قميص بترولي ثابت): صاحب صاحب الفكرة، حكيم وخفيف دم، يسأل السؤال الذكي قبل الصرف.\n"
        "- المُحاوِر: مؤسس متحمس يبغى تطبيق «زي أوبر بس».\n"
        "- البوت: وكيل AI متسرع وواثق زيادة عن اللزوم يحتاج مراجعة.\n"
        "قواعد الأسلوب واللهجة:\n"
        "- لهجة سعودية بيضاء طبيعية ومحبوبة («وش»، «أبغى»، «تبي»، «مو»، «الحين»، «أبشر»، «سوّ»، «سوا») بدون فصحى ثقيلة ولا تصنّع، مع إبقاء المصطلحات التقنية بالإنجليزية مثل MVP وAgent وRAG وSaaS.\n"
        "- لا تكتب الإيميل في كل فيديو أو بوست — يكفي دعوة طبيعية وأنيقة مثل «تواصل معنا»، «راسلنا على الخاص»، «تابع الصفحة».\n"
        "- ممنوع نهائياً نطق أي إيميل أو رابط داخل الكلام المنطوق (`spoken`) في الفيديو.\n"
        "- القواعد الـ 3 غير القابلة للكسر:\n"
        "  1. لا رقم ولا عميل ولا نتيجة لا تستطيع إثباتها.\n"
        "  2. أي مشروع تجريبي يُوسَم بكلمة «تجريبي» بوضوح.\n"
        "  3. ممنوع نهائياً ذكر أي عميل سري أو علامة محظورة بدون إذن.\n"
        f"الأدلة المثبتة المسموح الاستشهاد بها فقط: {' | '.join(BRAND_CONSTITUTION['proven_demos'])}\n"
        f"تقدم خطة الـ 90 يوم: {kpi['ready_videos']}/90 فيديو | {kpi['private_dms']}/60 محادثة خاصة | {kpi['diagnostic_calls']}/10 مكالمات.\n"
        f"قياسات الأسابيع:\n{weeks_txt}\n"
        f"{social_ctx}\n"
        f"ملخص استراتيجية الـ 90 التالية:\n{next90}\n"
        f"{bp_ctx}\n"
        f"{episodic_ctx}\n"
    )


def generate_daily_posts_only(day_num: int, custom_direction: str = "") -> Dict[str, Any]:
    """Generates ONLY complementary platform posts (Facebook, X, X Thread, TikTok) without touching script_json, video_path, or status."""
    init_topic_brain_schema()
    day = get_shorts_studio_day(day_num)
    if not day:
        raise ValueError(f"اليوم {day_num} غير موجود.")

    ov = get_shorts_studio_overview()
    sys_ctx = _build_director_system_context(ov)
    pillar_info = BRAND_CONSTITUTION["pillars"].get(day["pillar"], {"label": day["pillar"]})
    post_topic = str(day.get("post_topic_title") or day["title_ar"]).strip()

    sc = day.get("script_json") if isinstance(day.get("script_json"), dict) else {}
    beats_summary = " | ".join(
        str(b.get("spoken") or "").strip()
        for b in (sc.get("beats") or [])
        if str(b.get("spoken") or "").strip()
    )[:700]

    prompt = (
        f"{sys_ctx}\n\n"
        f"المطلوب الآن توليد **البوستات الكتابية المكمّلة فقط** لليوم #{day_num} ({day['day_of_week']} — {day['format_type']}) بدون تغيير سكريبت الفيديو:\n"
        f"- موضوع البوست الكتابي الأساسي المخصّص لهذا اليوم: {post_topic}\n"
        f"- عنوان الفيديو المرافق اليوم: {day['title_ar']}\n"
        f"- ملخص ما قيل في الفيديو (لتجنّب التكرار وبناء زاوية مكمّلة أعمق): {beats_summary or 'غير متاح'}\n"
        f"- المحور: {pillar_info['label']}\n"
        f"- توجيه إضافي من فتحي: {custom_direction or 'لا يوجد — اكتب بأسلوب فتحي العملي الصريح باللهجة السعودية البيضاء.'}\n\n"
        "قواعد إلزامية للبوستات (`platform_posts`):\n"
        "- البوست الأساسي (Facebook + X + الثريد) يدور بالكامل حول زاوية البوست المخصصة لهذا اليوم: "
        f"«{post_topic}» بقيمة عملية ومثال واقعي مختلف عن الفيديو.\n"
        "- ممنوع كتابة أي بريد إلكتروني داخل البوستات — استخدم دعوة طبيعية مثل «تواصل معنا على الخاص» أو «شاركنا رأيك في التعليقات» + توقيع خفيف «فتحي تك | استوديو الشورتس».\n"
        "- `facebook_post`: بوست فيسبوك عميق ومرتب (خطاف قوي -> شرح الفكرة من زاوية قرارية -> 3 نقاط عملية قابلة للتطبيق فوراً -> سؤال تفاعلي + دعوة «تواصل معنا»).\n"
        "- `x_post`: بوست X فيرال حاد ومكثّف عن نفس موضوع البوست (أقل من 260 حرفاً).\n"
        "- `x_thread`: مصفوفة من 3 تغريدات متسلسلة لمنصة X تقدّم إطاراً عملياً عن موضوع البوست وتختم بـ «تواصل معنا».\n"
        "- `tiktok_caption`: كابشن قصير ومشدود يناسب الفيديو المرافق اليوم + سؤال للتعليقات + 4 هاشتاجات خليجية وتقنية.\n\n"
        'أرجع JSON صالح فقط بهذا الشكل: {"platform_posts":{"facebook_post":"...","x_post":"...","x_thread":["...","...","..."],"tiktok_caption":"..."}}'
    )

    res, mod = call_explainer_llm(
        prompt,
        agent_name=f"ShortsStudioPostsOnly:Day{day_num:02d}",
        expect_json=True,
        temperature=0.55,
        max_tokens=2200,
    )
    if not isinstance(res, dict):
        raise RuntimeError("لم يرجع الذكاء الاصطناعي بوستات صالحة — حاول مجدداً.")

    p_posts = res.get("platform_posts") if isinstance(res.get("platform_posts"), dict) else res
    fb_post = str(p_posts.get("facebook_post") or res.get("post_text") or "").strip()
    x_post = str(p_posts.get("x_post") or "").strip()
    x_thread = [str(x).strip() for x in (p_posts.get("x_thread") or res.get("x_thread") or []) if str(x).strip()][:5]
    tt_cap = str(p_posts.get("tiktok_caption") or "").strip()

    if not fb_post and not x_post:
        raise RuntimeError("البوستات العائدة فارغة — حاول مجدداً.")

    platform_payload = {
        "x_post": x_post,
        "x_thread": x_thread,
        "facebook_post": fb_post,
        "tiktok_caption": tt_cap,
        "post_topic": post_topic,
        "model_used": mod,
    }

    with get_pool().connection() as conn:
        cur = conn.execute(
            """
            UPDATE shorts_studio_days
            SET post_text = %s,
                x_thread_json = %s::jsonb,
                platform_posts_json = %s::jsonb,
                updated_at = NOW()
            WHERE day_num = %s
            RETURNING *
            """,
            (
                fb_post,
                json.dumps(x_thread, ensure_ascii=False),
                json.dumps(platform_payload, ensure_ascii=False),
                day_num,
            ),
        )
        updated = cur.fetchone()
        conn.commit()
    return dict(updated) if updated else {"day_num": day_num, "platform_posts_json": platform_payload}


def generate_daily_script_and_post(day_num: int, custom_direction: str = "") -> Dict[str, Any]:
    init_topic_brain_schema()
    day = get_shorts_studio_day(day_num)
    if not day:
        raise ValueError(f"اليوم {day_num} غير موجود.")

    ov = get_shorts_studio_overview()
    sys_ctx = _build_director_system_context(ov)
    pillar_info = BRAND_CONSTITUTION["pillars"].get(day["pillar"], {"label": day["pillar"]})
    post_topic = str(day.get("post_topic_title") or day["title_ar"]).strip()

    prompt = (
        f"{sys_ctx}\n\n"
        f"المهمة اليومية المزدوجة لليوم #{day_num} ({day['day_of_week']} — {day['format_type']}):\n"
        f"1) موضوع الفيديو العمودي (45–55 ثانية): {day['title_ar']} | الخطاف المبدئي: {day.get('hook_text') or day['title_ar']}\n"
        f"2) زاوية البوست الكتابي المكمّل لليوم: {post_topic}\n"
        f"المحور: {pillar_info['label']}\n"
        f"توجيه إضافي من فتحي: {custom_direction or 'لا يوجد — أبدع بأقوى زاوية فيرال للجمهور السعودي والخليجي.'}\n\n"
        "أولاً — شروط سكريبت الفيديو (مُصمم خصيصاً ليكون ممتعاً وبصرياً كفيديو قصير 85 إلى 115 كلمة باللهجة السعودية البيضاء):\n"
        "- `beats`: مصفوفة من 5 إلى 6 لقطات متتالية ومتناسقة:\n"
        "  * اللقطة 1 (`type`: 'hook'): خطاف سريع وقوي (جملة واحدة تلسع) مع `on_screen` قصير (3 إلى 6 كلمات).\n"
        "  * لقطة أو لقطتان (`type`: 'dialogue'): حوار حيّ وخفيف دم بين `abualfikra` أو `bot` وبين `shorts_studio`.\n"
        "  * لقطة (`type`: 'steps'): الحل العملي — **إلزامي** تعبئة حقل `title` وحقل `steps` كمصفوفة من **3 خطوات قصيرة واضحة** (كل خطوة 3 إلى 7 كلمات).\n"
        "  * لقطة اختيارية (`type`: 'example' أو 'takeaway'): إذا كانت `example`، **إلزامي** تعبئة `title` وحقل `points` كمصفوفة من **3 نقاط قصيرة** (ووسم تجريبي عند اللزوم). وإذا كانت `takeaway` اكتب جملة خلاصة قوية في `on_screen`.\n"
        "  * اللقطة الأخيرة (`type`: 'cta'): دعوة خفيفة لمتابعة «فتحي تك» + «لو عندك فكرة أو مشروع تبي ندرسه ونبنيه صح، تواصل معنا» (**ممنوع تماماً** كتابة أو نطق أي بريد إلكتروني).\n"
        "- لكل beat: `type`, `speaker` ('shorts_studio'|'abualfikra'|'bot'), `expression` ('excited'|'skeptical'|'shocked'|'thinking'|'happy'), `spoken` (كلام سعودي طبيعي سلس خالٍ من أي إيميل), `on_screen`.\n\n"
        "ثانياً — البوستات الكتابية المكمّلة (`platform_posts`) — **قاعدة جوهرية**:\n"
        "- البوست الكتابي يجب أن يكون **مكمّلاً للفيديو برؤية وتفاصيل وأمثلة مختلفة تماماً عمّا قيل في الفيديو** (يعمّق نفس الفكرة من زاوية عملية/قرارية أو يربطها بزاوية البوست المخصصة لهذا اليوم، حتى يستفيد المتابع من الفيديو والبوست معاً بدون تكرار ممل!).\n"
        "- **لا تكتب الإيميل في البوستات** — اكتفِ بدعوة طبيعية مثل «تواصل معنا»، «راسلنا على الخاص»، «شاركنا رأيك في التعليقات» + توقيع خفيف «فتحي تك | استوديو الشورتس».\n"
        "- `facebook_post`: بوست فيسبوك عميق ومرتب (خطاف مختلف عن الفيديو -> زاوية تحليلية أعمق -> 3 نقاط عملية إضافية لم تُذكر في الفيديو -> سؤال تفاعلي + دعوة «تواصل معنا»).\n"
        "- `x_post`: بوست X فيرال حاد وقصير بزاوية مكملة ومختلفة (أقل من 260 حرفاً).\n"
        "- `x_thread`: 3 تغريدات متسلسلة لمنصة X تقدم إطاراً عملياً مكملاً للفيديو وتختم بـ «تواصل معنا».\n"
        "- `tiktok_caption`: سطرين مشدودين مع الفيديو + سؤال للتعليقات + 4 هاشتاجات خليجية وتقنية.\n"
        "- `viral_notes`: لماذا هذا المزيج (الفيديو + البوست المكمل) قوي للانتشار والمشاركة الخاصة في السعودية.\n\n"
        'أرجع JSON صالح فقط: {"title_ar":"...","hook_text":"...","is_experimental":false,"example_badge":"","beats":[...],"platform_posts":{"x_post":"...","x_thread":["..."],"facebook_post":"...","tiktok_caption":"..."},"viral_notes":"..."}'
    )

    res, mod = call_explainer_llm(
        prompt,
        agent_name=f"ShortsStudioScriptCreator:Day{day_num:02d}",
        expect_json=True,
        temperature=0.55,
        max_tokens=3000,
    )
    if not isinstance(res, dict) or not res.get("beats"):
        raise RuntimeError("لم يرجع الذكاء الاصطناعي سكريبتاً صالحاً — حاول مجدداً.")

    title_ar = str(res.get("title_ar") or day["title_ar"]).strip()
    hook_text = str(res.get("hook_text") or title_ar).strip()
    is_exp = bool(res.get("is_experimental", False))
    p_posts = res.get("platform_posts") if isinstance(res.get("platform_posts"), dict) else {}
    fb_post = str(p_posts.get("facebook_post") or res.get("post_text") or "").strip()
    x_post = str(p_posts.get("x_post") or "").strip()
    x_thread = [str(x).strip() for x in (p_posts.get("x_thread") or res.get("x_thread") or []) if str(x).strip()][:5]
    tt_cap = str(p_posts.get("tiktok_caption") or "").strip()
    viral_notes = str(res.get("viral_notes") or "").strip()

    # Sanitize beats: never speak email aloud & guarantee steps/points arrays are populated
    beats = list(res.get("beats") or [])
    for b in beats:
        sp = str(b.get("spoken") or "")
        sp = re.sub(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "الخاص", sp)
        b["spoken"] = sp.strip()
        bt = str(b.get("type") or "").lower()
        if bt == "steps" and not b.get("steps"):
            parts = [s.strip() for s in re.split(r"[،,\n•\-|]+", str(b.get("on_screen") or sp)) if len(s.strip()) > 3]
            b["steps"] = parts[:3] or [str(b.get("on_screen") or "حدد الفكرة بوضوح")]
        if bt == "example" and not b.get("points"):
            parts = [s.strip() for s in re.split(r"[،,\n•\-|]+", str(b.get("on_screen") or sp)) if len(s.strip()) > 3]
            b["points"] = parts[:3] or [str(b.get("on_screen") or "مثال عملي تجريبي")]

    combined = f"{title_ar} {hook_text} {fb_post} {x_post} " + " ".join(str(b.get("spoken", "")) for b in beats)
    g_warns = _check_guardrails(combined)
    if g_warns:
        viral_notes = " | ".join(g_warns) + (" — " + viral_notes if viral_notes else "")

    script_payload = {
        "hook_text": hook_text,
        "is_experimental": is_exp,
        "example_badge": str(res.get("example_badge") or ("نسخة تجريبية" if is_exp else "")).strip(),
        "beats": beats,
        "model_used": mod,
    }
    platform_payload = {
        "x_post": x_post,
        "x_thread": x_thread,
        "facebook_post": fb_post,
        "tiktok_caption": tt_cap,
    }

    with get_pool().connection() as conn:
        row = conn.execute(
            """
            UPDATE shorts_studio_days
            SET title_ar = %s, hook_text = %s, is_experimental = %s, script_json = %s::jsonb,
                post_text = %s, x_thread_json = %s::jsonb, platform_posts_json = %s::jsonb,
                viral_notes = %s, status = 'script_ready', updated_at = NOW()
            WHERE day_num = %s
            RETURNING *
            """,
            (
                title_ar, hook_text, is_exp,
                json.dumps(script_payload, ensure_ascii=False),
                fb_post,
                json.dumps(x_thread, ensure_ascii=False),
                json.dumps(platform_payload, ensure_ascii=False),
                viral_notes,
                day_num,
            ),
        ).fetchone()
    updated = dict(row) if row else {}
    updated["guardrail_warnings"] = g_warns

    proposals = daily_learn_and_propose_next90(
        day_num=day_num,
        day_title=title_ar,
        day_pillar=day["pillar"],
        viral_notes=viral_notes,
        social_context=get_latest_social_context_summary(),
    )
    updated["new_next90_proposals"] = len(proposals)
    return updated


def chat_with_shorts_studio_director(user_message: str, active_day: int | None = None) -> Dict[str, Any]:
    init_topic_brain_schema()
    msg_clean = (user_message or "").strip()
    if not msg_clean:
        raise ValueError("الرسالة فارغة.")

    ov = get_shorts_studio_overview()
    sys_ctx = _build_director_system_context(ov)
    history = ov.get("chat") or []
    hist_lines = "\n".join(
        f"{'فتحي' if m['role'] == 'user' else 'المشرف'}: {m['content'][:500]}"
        for m in history[-10:]
    )

    day_ctx = ""
    if active_day:
        d = get_shorts_studio_day(active_day)
        if d:
            day_ctx = f"\nاليوم المفتوح حالياً: اليوم #{d['day_num']} | فيديو: {d['title_ar']} | بوست مكمل: {d.get('post_topic_title') or d['title_ar']}\n"

    prompt = (
        f"{sys_ctx}{day_ctx}\n"
        f"سجل الحوار الأخير:\n{hist_lines}\n\n"
        f"رسالة فتحي الآن:\n{msg_clean}\n\n"
        "أجب بصفتك المشرف الذكي لبيرسونال براند فتحي بعقلية حادة وعملية وبلهجة سعودية بيضاء طبيعية عند كتابة الأمثلة والسكريبتات والبوستات.\n"
        "- التزم دائماً بالقواعد الـ 3 الذهبية (لا أرقام بلا دليل، وسم «تجريبي»، ولا ذكر لأي عميل سري بلا إذن).\n"
        "- لا تكرر الإيميل في كل بوست، يكفي «تواصل معنا».\n"
        "- إذا استنتجت درساً استراتيجياً للـ 90 التالية أضفه في `strategy_insight`.\n\n"
        'أرجع JSON صالح فقط: {"reply": "...", "strategy_insight": ""}'
    )

    res, mod = call_explainer_llm(prompt, agent_name="ShortsStudioDirectorChat", expect_json=True, temperature=0.55, max_tokens=2200)
    reply = str((res.get("reply") if isinstance(res, dict) else res) or "").strip()
    insight = str((res.get("strategy_insight") if isinstance(res, dict) else "") or "").strip()

    with get_pool().connection() as conn:
        conn.execute("INSERT INTO shorts_studio_chat_messages (role, content) VALUES ('user', %s)", (msg_clean,))
        conn.execute(
            "INSERT INTO shorts_studio_chat_messages (role, content, meta_json) VALUES ('assistant', %s, %s::jsonb)",
            (reply, json.dumps({"model": mod, "insight": insight}, ensure_ascii=False)),
        )
        if insight and len(insight) > 12:
            row = conn.execute("SELECT strategy_json FROM shorts_studio_next90_strategy WHERE id = 1").fetchone()
            cur_s = dict(row["strategy_json"]) if row and isinstance(row["strategy_json"], dict) else {}
            vp = list(cur_s.get("viral_patterns_detected") or [])
            if insight not in vp:
                vp.append(insight)
                cur_s["viral_patterns_detected"] = vp[-8:]
                conn.execute(
                    "UPDATE shorts_studio_next90_strategy SET strategy_json = %s::jsonb, updated_at = NOW() WHERE id = 1",
                    (json.dumps(cur_s, ensure_ascii=False),),
                )

    return {"ok": True, "reply": reply, "strategy_insight": insight, "model": mod}


def evolve_next90_strategy(extra_focus: str = "") -> Dict[str, Any]:
    init_topic_brain_schema()
    ov = get_shorts_studio_overview()
    sys_ctx = _build_director_system_context(ov)
    recent_chats = "\n".join(f"- {m['role']}: {m['content'][:260]}" for m in (ov.get("chat") or [])[-14:])
    viral_days = "\n".join(
        f"- يوم {d['day_num']} [{d['pillar']}]: {d['title_ar']} ({d['status']}) | {d.get('viral_notes', '')[:120]}"
        for d in (ov.get("days") or [])
        if d.get("status") in ("script_ready", "ready", "published")
    )[:2400]

    prompt = (
        f"{sys_ctx}\n\n"
        f"أبرز الحلقات المنجزة/الجاهزة:\n{viral_days}\n\n"
        f"خلاصة نقاشاتك الأخيرة مع فتحي:\n{recent_chats}\n\n"
        f"توجيه إضافي للتحديث: {extra_focus or 'حدّث الاستراتيجية المقترحة للـ 90 يوماً التالية بناءً على تحليل المنصات والأنماط الفيرال.'}\n\n"
        'أرجع JSON صالح فقط بهذه المفاتيح:\n'
        '{"summary":"...","winning_pillars_to_double_down":["..."],"viral_patterns_detected":["..."],"offer_and_funnel_upgrades":["..."],"platform_expansion_rules":["..."],"next_experiments":["..."],"top_5_viral_ideas_next90":["..."]}'
    )

    res, mod = call_explainer_llm(prompt, agent_name="ShortsStudioNext90Strategist", expect_json=True, temperature=0.45, max_tokens=2200)
    if not isinstance(res, dict) or not res.get("summary"):
        raise RuntimeError("تعذر تحديث استراتيجية الـ 90 يوماً التالية.")

    cur_ver = int((ov.get("next90_strategy") or {}).get("version") or 1)
    res["version"] = cur_ver + 1
    res["model_used"] = mod

    with get_pool().connection() as conn:
        conn.execute(
            "UPDATE shorts_studio_next90_strategy SET strategy_json = %s::jsonb, updated_at = NOW() WHERE id = 1",
            (json.dumps(res, ensure_ascii=False),),
        )
    return {"ok": True, "strategy": res}
