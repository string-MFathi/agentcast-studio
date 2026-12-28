"""Manual Portfolio Showcase Studio for Shorts Studio (/shorts_studio):
Upload screenshots + 3-5s demo clips -> B2B Saudi Marketing Script & 3-Platform Posts -> 9:16 Hand-Drawn ShortsStudio Showcase Video.
"""
from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

from src.explainer.explainer_brain import call_explainer_llm
from src.explainer.whiteboard_explainer_engine import (
    ACCENT_RED,
    ACCENT_TEAL,
    GRID_DOT,
    INK_DARK,
    INK_SOFT,
    _draw_highlighter,
    _ease_in_out,
    _ease_out,
    _make_paper_bg,
    _sketch_box,
    _synthesize_pencil_sfx_track,
)
from src.explainer.voice_engine import find_ffmpeg, generate_playlist_bgm, measure_media_duration
from src.db.postgres_store import get_pool
from src.shorts_studio.shorts_video_engine import (
    SHORTS_STUDIO_SHIRT,
    FPS,
    _ar,
    _build_ar_subtitles,
    _draw_ar_block,
    _draw_shorts_studio_hero,
    _load_ar_font,
    _measure_ar_block,
    _wrap_arabic,
    synthesize_shorts_studio_line,
)
from src.shorts_studio.store import BRAND_CONSTITUTION, SHORTS_STUDIO_OUT_DIR, ROOT, init_shorts_studio_schema

PORTFOLIO_DIR = SHORTS_STUDIO_OUT_DIR / "portfolio"
BRAND_ORANGE = (228, 99, 43)   # #E4632B
BRAND_CREAM = (253, 247, 238)  # #FDF7EE


def init_portfolio_schema() -> None:
    init_shorts_studio_schema()
    PORTFOLIO_DIR.mkdir(parents=True, exist_ok=True)
    with get_pool().connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shorts_studio_portfolio_projects (
                id SERIAL PRIMARY KEY,
                project_name TEXT NOT NULL,
                project_type TEXT NOT NULL DEFAULT 'AI Agent / أداة ذكية',
                target_audience TEXT NOT NULL DEFAULT 'أصحاب الأعمال ومديرو العمليات في السعودية والخليج',
                problem_solved TEXT NOT NULL DEFAULT '',
                key_features TEXT NOT NULL DEFAULT '',
                proof_notes TEXT NOT NULL DEFAULT '',
                cta_offer TEXT NOT NULL DEFAULT 'لو تبغى نبني أداة أو وكيل مشابه لشركتك راسلنا على الإيميل',
                is_experimental BOOLEAN NOT NULL DEFAULT TRUE,
                media_items_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                script_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                platform_posts_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                status TEXT NOT NULL DEFAULT 'draft',
                video_path TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )


def list_portfolio_projects() -> List[Dict[str, Any]]:
    init_portfolio_schema()
    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT *, created_at::text AS created_at_str, updated_at::text AS updated_at_str FROM shorts_studio_portfolio_projects ORDER BY id DESC"
        ).fetchall()
    return [dict(r) for r in rows]


def get_portfolio_project(project_id: int) -> Optional[Dict[str, Any]]:
    init_portfolio_schema()
    with get_pool().connection() as conn:
        row = conn.execute(
            "SELECT *, created_at::text AS created_at_str, updated_at::text AS updated_at_str FROM shorts_studio_portfolio_projects WHERE id = %s",
            (project_id,),
        ).fetchone()
    return dict(row) if row else None


def create_portfolio_project(data: Dict[str, Any]) -> Dict[str, Any]:
    init_portfolio_schema()
    name = str(data.get("project_name") or "").strip()
    if not name:
        raise ValueError("اسم المشروع أو الأداة مطلوب.")
    with get_pool().connection() as conn:
        row = conn.execute(
            """
            INSERT INTO shorts_studio_portfolio_projects
                (project_name, project_type, target_audience, problem_solved, key_features, proof_notes, cta_offer, is_experimental)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING *
            """,
            (
                name,
                str(data.get("project_type") or "AI Agent / أداة ذكية").strip(),
                str(data.get("target_audience") or "أصحاب الأعمال ومديرو العمليات في السعودية والخليج").strip(),
                str(data.get("problem_solved") or "").strip(),
                str(data.get("key_features") or "").strip(),
                str(data.get("proof_notes") or "").strip(),
                str(data.get("cta_offer") or "لو تبغى نبني أداة أو وكيل مشابه لشركتك راسلنا على الإيميل").strip(),
                bool(data.get("is_experimental", True)),
            ),
        ).fetchone()
    return dict(row)


def update_portfolio_project(project_id: int, **fields: Any) -> Dict[str, Any]:
    init_portfolio_schema()
    allowed = {
        "project_name", "project_type", "target_audience", "problem_solved",
        "key_features", "proof_notes", "cta_offer", "is_experimental",
        "media_items_json", "script_json", "platform_posts_json", "status", "video_path",
    }
    sets, vals = [], []
    for k, v in fields.items():
        if k not in allowed:
            continue
        if k.endswith("_json"):
            sets.append(f"{k} = %s::jsonb")
            vals.append(json.dumps(v, ensure_ascii=False))
        else:
            sets.append(f"{k} = %s")
            vals.append(v)
    if not sets:
        return get_portfolio_project(project_id) or {}
    sets.append("updated_at = NOW()")
    vals.append(project_id)
    with get_pool().connection() as conn:
        row = conn.execute(
            f"UPDATE shorts_studio_portfolio_projects SET {', '.join(sets)} WHERE id = %s RETURNING *",
            tuple(vals),
        ).fetchone()
    return dict(row) if row else {}


def add_portfolio_media_file(project_id: int, orig_filename: str, raw_bytes: bytes, caption: str = "") -> Dict[str, Any]:
    proj = get_portfolio_project(project_id)
    if not proj:
        raise ValueError(f"المشروع رقم {project_id} غير موجود.")

    ext = Path(orig_filename or "file.png").suffix.lower()
    if ext in (".png", ".jpg", ".jpeg", ".webp"):
        kind = "image"
    elif ext in (".mp4", ".mov", ".m4v", ".webm"):
        kind = "video"
    else:
        raise ValueError(f"صيغة الملف غير مدعومة ({ext}). ارفع صور PNG/JPG/WebP أو مقاطع قصيرة MP4/MOV.")

    up_dir = PORTFOLIO_DIR / f"proj_{project_id:03d}" / "uploads"
    up_dir.mkdir(parents=True, exist_ok=True)
    items: List[Dict[str, Any]] = list(proj.get("media_items_json") or [])
    next_idx = len(items) + 1
    safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(orig_filename).stem)[:32] or f"media_{next_idx}"
    out_p = up_dir / f"{next_idx:02d}_{safe_stem}{ext}"
    out_p.write_bytes(raw_bytes)

    dur_sec = 0.0
    if kind == "video":
        try:
            dur_sec = round(measure_media_duration(out_p), 2)
        except Exception:
            dur_sec = 4.0

    item = {
        "id": f"m_{next_idx:02d}_{safe_stem}",
        "kind": kind,
        "file_name": out_p.name,
        "path": str(out_p.relative_to(ROOT)),
        "caption": (caption or Path(orig_filename).stem).strip()[:120],
        "duration_sec": dur_sec,
    }
    items.append(item)
    update_portfolio_project(project_id, media_items_json=items)
    return {"ok": True, "item": item, "total_media": len(items)}


def remove_portfolio_media_file(project_id: int, media_id: str) -> Dict[str, Any]:
    proj = get_portfolio_project(project_id)
    if not proj:
        raise ValueError("المشروع غير موجود.")
    items = list(proj.get("media_items_json") or [])
    kept = []
    for it in items:
        if it.get("id") == media_id:
            try:
                p = ROOT / str(it.get("path") or "")
                if p.exists():
                    p.unlink(missing_ok=True)
            except Exception:
                pass
        else:
            kept.append(it)
    update_portfolio_project(project_id, media_items_json=kept)
    return {"ok": True, "total_media": len(kept)}


# ---------------------------------------------------------------------------
# B2B SAUDI MARKETING SCRIPT & 3-PLATFORM POST GENERATOR
# ---------------------------------------------------------------------------
def generate_portfolio_script_and_posts(project_id: int, custom_direction: str = "") -> Dict[str, Any]:
    proj = get_portfolio_project(project_id)
    if not proj:
        raise ValueError(f"المشروع رقم {project_id} غير موجود.")

    media_items: List[Dict[str, Any]] = list(proj.get("media_items_json") or [])
    media_desc = "\n".join(
        f"- [{idx}] media_id='{m['id']}' | النوع={'فيديو قصير (' + str(m.get('duration_sec', 4)) + 'ث)' if m['kind']=='video' else 'صورة لقطة شاشة'} | الوصف: {m.get('caption', m['file_name'])}"
        for idx, m in enumerate(media_items, 1)
    ) or "لا توجد صور أو مقاطع مرفوعة بعد — أنشئ لقطات شرح مرئية بدون media_id."

    exp_rule = (
        "المشروع موسوم كـ «نسخة تجريبية»: يجب ذكر كلمة «تجريبي» بوضوح وبمصداقية عالية بدون ادعاء تشغيل تجاري غير مثبت."
        if proj.get("is_experimental")
        else "اذكر فقط الحقائق والنتائج المذكورة من فتحي أدناه بدون أي اختراع لأرقام أو عملاء."
    )

    prompt = (
        "أنت مدير تسويق B2B وكاتب سكريبتات فيرال لعلامة «فتحي تك | استوديو الشورتس» (الجمهور: أصحاب المشاريع والشركات في السعودية والإمارات وقطر).\n"
        "المهمة: كتابة سكريبت فيديو عمودي مخصص لـ **معرض الأعمال (Portfolio Showcase)** مدته ~50 إلى 65 ثانية (95 إلى 140 كلمة منطوقة) "
        "+ بوستات تسويقية جاهزة للنسخ واللصق لـ X وFacebook وTikTok.\n\n"
        f"بيانات المشروع/الأداة التي نفّذها فتحي تك:\n"
        f"- اسم المشروع/الأداة: {proj['project_name']}\n"
        f"- التصنيف: {proj['project_type']}\n"
        f"- الجمهور المستهدف: {proj['target_audience']}\n"
        f"- المشكلة التي يحلها: {proj['problem_solved']}\n"
        f"- أبرز الميزات والطريقة: {proj['key_features']}\n"
        f"- الدليل/النتيجة: {proj['proof_notes'] or 'يُعرض كدليل عملي من التنفيذ المباشر'}\n"
        f"- الدعوة التسويقية المطلوبة: {proj['cta_offer']}\n"
        f"- توجيه إضافي من فتحي: {custom_direction or 'نبرة تسويق ذكية ومقنعة وهادئة باللهجة السعودية البيضاء تُظهر الاحترافية والقدرة على التنفيذ بدون صراخ أو مبالغة.'}\n\n"
        f"الصور والمقاطع القصيرة (3–5ث) المرفوعة لإدراجها داخل الفيديو:\n{media_desc}\n\n"
        "القواعد الصارمة:\n"
        f"- {exp_rule}\n"
        "- ممنوع نهائياً ذكر أي عميل سري أو رقم لم يكتبه فتحي أعلاه.\n"
        "- اللهجة: سعودية/خليجية بيضاء احترافية وواثقة («وش»، «أبغى»، «سوّينا»، «الحين»، «مو») مع إبقاء المصطلحات التقنية بالإنجليزية (AI Agent, MVP, SaaS, Dashboard, Workflow).\n"
        "- هيكل `beats` المطلوب (5 إلى 8 لقطات):\n"
        "  1) اللقطة 1 (`type`: 'hook'): خطاف تسويقي قوي (0–3ث) يضرب الوجع التجاري مباشرة.\n"
        "  2) لكل ملف في القائمة المرفوعة أعلاه، أنشئ لقطة `type`: 'showcase' واربطها بالـ `media_id` الدقيق الخاص بها! واجعل كلام فتحي (`spoken`) يشرح ما يظهر في الصورة/المقطع القصير في 4 إلى 6 ثواني (12 إلى 22 كلمة تقريباً) بأسلوب عرض أعمال مقنع، مع `on_screen` قصير (3–6 كلمات).\n"
        "  3) لقطة `type`: 'steps' تلخّص في 3 نقاط (`steps`) القيمة التجارية للعميل (لماذا هذا الحل يوفر وقتاً/مالاً ويعمل بأمان).\n"
        "  4) اللقطة الأخيرة (`type`: 'cta'): خاتمة تسويقية مباشرة تدعو لمتابعة «فتحي تك | استوديو الشورتس» + التواصل لطلب تنفيذ مشروع أو أداة مشابهة على الإيميل `contact@example.com`.\n"
        "- لكل beat: `type` ('hook'|'showcase'|'steps'|'cta'), `speaker` ('shorts_studio'), `expression` ('excited'|'skeptical'|'thinking'|'happy'), `spoken`, `on_screen`, و`media_id` (فقط للقطات showcase), و`steps` (للقطة steps).\n\n"
        "البوستات التسويقية المرافقة (`platform_posts`) جاهزة للنسخ الفوري:\n"
        "- `facebook_post`: بوست عرض أعمال متكامل (خطاف المشكلة -> ماذا بنينا -> 3 فوائد ملموسة -> دعوة واضحة للتواصل لطلب مشروع مماثل + توقيع «فتحي تك | استوديو الشورتس» وإيميل contact@example.com).\n"
        "- `x_post`: بوست X تسويقي حاد وقصير مرفق بالفيديو.\n"
        "- `x_thread`: 3 إلى 4 تغريدات تشرح المشروع كدراسة حالة سريعة وتختم بدعوة للتواصل.\n"
        "- `tiktok_caption`: كابشن قصير مشدود مع هاشتاجات خليجية وتقنية.\n\n"
        'أرجع JSON صالح فقط: {"headline":"...","beats":[...],"platform_posts":{"facebook_post":"...","x_post":"...","x_thread":["..."],"tiktok_caption":"..."},"marketing_angle":"..."}'
    )

    res, mod = call_explainer_llm(
        prompt,
        agent_name=f"ShortsStudioPortfolioMarketer:P{project_id}",
        expect_json=True,
        temperature=0.5,
        max_tokens=3000,
    )
    if not isinstance(res, dict) or not res.get("beats"):
        raise RuntimeError("لم يرجع الذكاء الاصطناعي سكريبتاً صالحاً لمعرض الأعمال.")

    beats = list(res.get("beats") or [])
    # Ensure every uploaded media item is linked at least once if LLM missed any
    used_mids = {str(b.get("media_id") or "") for b in beats}
    missing_media = [m for m in media_items if m["id"] not in used_mids]
    if missing_media:
        insert_pos = max(1, len(beats) - 1)
        for m in missing_media:
            beats.insert(
                insert_pos,
                {
                    "type": "showcase",
                    "speaker": "shorts_studio",
                    "expression": "excited",
                    "media_id": m["id"],
                    "on_screen": m.get("caption") or proj["project_name"],
                    "spoken": f"وشوف هنا جزء فعلي من {proj['project_name']}: {m.get('caption') or 'تنفيذ عملي مرتب يشتغل بسلاسة.'}",
                },
            )
            insert_pos += 1

    # Ensure final CTA mentions follow + services email
    if beats and str(beats[-1].get("type") or "").lower() == "cta":
        sp_last = str(beats[-1].get("spoken") or "")
        if "إيميل" not in sp_last and "ايميل" not in sp_last:
            beats[-1]["spoken"] = sp_last.rstrip(".") + "، وتابع الصفحة، ولو تبغى نبني أداة أو مشروع مشابه لشركتك راسلنا على الإيميل."

    script_payload = {
        "headline": str(res.get("headline") or proj["project_name"]).strip(),
        "marketing_angle": str(res.get("marketing_angle") or "").strip(),
        "beats": beats,
        "model_used": mod,
    }
    p_posts = res.get("platform_posts") if isinstance(res.get("platform_posts"), dict) else {}
    platform_payload = {
        "facebook_post": str(p_posts.get("facebook_post") or "").strip(),
        "x_post": str(p_posts.get("x_post") or "").strip(),
        "x_thread": [str(x).strip() for x in (p_posts.get("x_thread") or []) if str(x).strip()][:5],
        "tiktok_caption": str(p_posts.get("tiktok_caption") or "").strip(),
    }

    return update_portfolio_project(
        project_id,
        script_json=script_payload,
        platform_posts_json=platform_payload,
        status="script_ready",
    )


# ---------------------------------------------------------------------------
# MEDIA FRAME SAMPLER (Handles Images with Ken Burns + 3-5s Clips via OpenCV)
# ---------------------------------------------------------------------------
class _ShowcaseMediaCache:
    def __init__(self, media_items: List[Dict[str, Any]]) -> None:
        self.meta: Dict[str, Dict[str, Any]] = {str(m["id"]): m for m in media_items}
        self.images: Dict[str, Image.Image] = {}
        self.caps: Dict[str, Tuple[cv2.VideoCapture, float, int]] = {}

    def get_rgb_frame(self, media_id: str, t_local: float, box_w: int, box_h: int) -> Optional[np.ndarray]:
        m = self.meta.get(media_id)
        if not m:
            return None
        full_p = ROOT / str(m.get("path") or "")
        if not full_p.exists():
            return None

        if m["kind"] == "image":
            if media_id not in self.images:
                im = Image.open(full_p)
                im = ImageOps.exif_transpose(im).convert("RGB")
                self.images[media_id] = im
            src_im = self.images[media_id]
            # Subtle 6% smooth zoom-in over the beat
            zoom = 1.0 + min(0.06, t_local * 0.012)
            return self._fit_into_card(np.array(src_im, dtype=np.uint8), box_w, box_h, zoom=zoom)

        # Video clip (3-5s): read matching frame cleanly (loops seamlessly if narration > clip length)
        if media_id not in self.caps:
            cap = cv2.VideoCapture(str(full_p))
            vfps = float(cap.get(cv2.CAP_PROP_FPS) or 24.0)
            if vfps <= 1.0 or vfps > 120.0:
                vfps = 24.0
            nframes = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
            self.caps[media_id] = (cap, vfps, max(1, nframes))

        cap, vfps, nframes = self.caps[media_id]
        target_f = int(t_local * vfps) % nframes
        cap.set(cv2.CAP_PROP_POS_FRAMES, target_f)
        ok, bgr = cap.read()
        if not ok or bgr is None:
            cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ok, bgr = cap.read()
            if not ok or bgr is None:
                return None
        rgb = bgr[:, :, ::-1]
        return self._fit_into_card(rgb, box_w, box_h, zoom=1.0)

    @staticmethod
    def _fit_into_card(rgb: np.ndarray, box_w: int, box_h: int, zoom: float = 1.0) -> np.ndarray:
        """Aspect-preserving crisp fit inside a dark-petrol showcase monitor so screenshots & 16:9/9:16 clips never distort."""
        sh, sw = rgb.shape[:2]
        if sh <= 0 or sw <= 0:
            return np.full((box_h, box_w, 3), SHORTS_STUDIO_SHIRT, dtype=np.uint8)
        # Fit entire screenshot/clip cleanly inside box with zoom
        scale = min(box_w / float(sw), box_h / float(sh)) * zoom
        nw, nh = max(2, int(round(sw * scale))), max(2, int(round(sh * scale)))
        resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1.0 else cv2.INTER_LINEAR)

        out = np.full((box_h, box_w, 3), (11, 34, 38), dtype=np.uint8)
        # Center crop/paste
        x_src0 = max(0, (nw - box_w) // 2)
        y_src0 = max(0, (nh - box_h) // 2)
        x_dst0 = max(0, (box_w - nw) // 2)
        y_dst0 = max(0, (box_h - nh) // 2)
        cw = min(box_w - x_dst0, nw - x_src0)
        ch = min(box_h - y_dst0, nh - y_src0)
        out[y_dst0 : y_dst0 + ch, x_dst0 : x_dst0 + cw] = resized[y_src0 : y_src0 + ch, x_src0 : x_src0 + cw]
        return out

    def close(self) -> None:
        for cap, _, _ in self.caps.values():
            try:
                cap.release()
            except Exception:
                pass
        self.caps.clear()


def _render_portfolio_frame(
    canvas: np.ndarray,
    beat: Dict[str, Any],
    p: float,
    t_local: float,
    t_global: float,
    total_dur: float,
    boil: int,
    w: int,
    h: int,
    proj: Dict[str, Any],
    media_cache: _ShowcaseMediaCache,
    sub_txt: str,
) -> Image.Image:
    sc = w / 1080.0
    th = max(2, int(round(4.5 * sc)))
    btype = str(beat.get("type") or "showcase").lower()
    expr = str(beat.get("expression") or "happy").lower()

    f_brand = _load_ar_font(int(29 * sc), bold=True)
    f_hook = _load_ar_font(int(62 * sc), bold=True)
    f_title = _load_ar_font(int(44 * sc), bold=True)
    f_step = _load_ar_font(int(38 * sc), bold=True)
    f_sub = _load_ar_font(int(45 * sc), bold=True)
    f_badge = _load_ar_font(int(25 * sc), bold=True)
    f_email = _load_ar_font(int(31 * sc), bold=True)

    # Progress bar & header
    prog_w = int(w * min(1.0, t_global / max(0.1, total_dur)))
    cv2.rectangle(canvas, (0, 0), (prog_w, max(6, int(10 * sc))), BRAND_ORANGE, -1)
    cv2.line(canvas, (int(60 * sc), int(110 * sc)), (int(w - 60 * sc), int(110 * sc)), GRID_DOT, max(2, int(2.5 * sc)))

    text_ops: List[Tuple[str, float, float, Any, Tuple[int, int, int], int, str]] = [
        ("فتحي تك  |  معرض الأعمال", w * 0.5, 60 * sc, f_brand, SHORTS_STUDIO_SHIRT, int(w - 140 * sc), "center")
    ]

    # Top project / experimental badge
    badge_txt = f"🧪 نسخة تجريبية • {proj['project_name']}" if proj.get("is_experimental") else f"💼 من أعمال فتحي تك • {proj['project_name']}"
    badge_col = ACCENT_RED if proj.get("is_experimental") else SHORTS_STUDIO_SHIRT
    badge_bg = (255, 236, 236) if proj.get("is_experimental") else (235, 244, 245)
    bw, bh, _ = _measure_ar_block(badge_txt[:46], f_badge, int(w - 160 * sc))
    bx0, by0 = w * 0.5 - bw * 0.5 - 24 * sc, 130 * sc
    bx1, by1 = w * 0.5 + bw * 0.5 + 24 * sc, 130 * sc + bh + 20 * sc
    _sketch_box(canvas, bx0, by0, bx1, by1, 1.0, badge_col, max(2, th - 1), 91, boil, fill_color=badge_bg, fill_alpha=0.95)
    text_ops.append((badge_txt[:46], w * 0.5, (by0 + by1) * 0.5, f_badge, badge_col, int(w - 170 * sc), "center"))

    on_screen = str(beat.get("on_screen") or beat.get("title") or "").strip()

    if btype == "hook":
        hp = _ease_out(min(1.0, p / 0.45))
        if on_screen:
            hw, hh, _ = _measure_ar_block(on_screen, f_hook, int(w - 140 * sc))
            hy = 415 * sc
            _draw_highlighter(canvas, w * 0.5 - hw * 0.5 - 26 * sc, hy - hh * 0.18, w * 0.5 + hw * 0.5 + 26 * sc, hy + hh * 0.54, hp, BRAND_ORANGE, 0.28)
            _sketch_box(canvas, 68 * sc, hy - hh * 0.65 - 32 * sc, w - 68 * sc, hy + hh * 0.65 + 32 * sc, hp, SHORTS_STUDIO_SHIRT, th, 11, boil, fill_color=BRAND_CREAM, fill_alpha=0.92)
            text_ops.append((on_screen, w * 0.5, hy, f_hook, SHORTS_STUDIO_SHIRT, int(w - 170 * sc), "center"))
        _draw_shorts_studio_hero(canvas, w * 0.5, 1020 * sc, 1.92 * sc, expr, t_global, boil, talking=True)

    elif btype == "showcase":
        # Live Media Showcase Monitor (Image with Ken Burns OR 3-5s Clip Playing Live!)
        mx0, my0 = int(68 * sc), int(235 * sc)
        mx1, my1 = int(w - 68 * sc), int(960 * sc)
        box_w, box_h = mx1 - mx0, my1 - my0

        mid = str(beat.get("media_id") or "")
        media_rgb = media_cache.get_rgb_frame(mid, t_local, box_w, box_h) if mid else None
        if media_rgb is not None:
            canvas[my0:my1, mx0:mx1] = media_rgb
            # Crisp monitor frame in brand petrol + orange accent bar at top
            cv2.rectangle(canvas, (mx0, my0), (mx1, my1), SHORTS_STUDIO_SHIRT, max(4, int(7 * sc)))
            cv2.rectangle(canvas, (mx0, my0), (mx1, my0 + max(8, int(12 * sc))), BRAND_ORANGE, -1)
        else:
            _sketch_box(canvas, mx0, my0, mx1, my1, _ease_out(min(1.0, p / 0.35)), SHORTS_STUDIO_SHIRT, th, 33, boil, fill_color=BRAND_CREAM, fill_alpha=0.95)
            text_ops.append((on_screen or proj["project_name"], w * 0.5, (my0 + my1) * 0.5, f_title, SHORTS_STUDIO_SHIRT, int(box_w - 80 * sc), "center"))

        # Caption banner right below the showcase screen
        if on_screen:
            _sketch_box(canvas, 78 * sc, 990 * sc, w - 78 * sc, 1102 * sc, _ease_out(min(1.0, p / 0.3)), BRAND_ORANGE, th, 37, boil, fill_color=BRAND_CREAM, fill_alpha=0.96)
            text_ops.append((on_screen, w * 0.5, 1046 * sc, f_step, SHORTS_STUDIO_SHIRT, int(w - 190 * sc), "center"))

        # ShortsStudio Hero explaining right below the showcase frame
        _draw_shorts_studio_hero(canvas, w * 0.5, 1290 * sc, 1.18 * sc, expr, t_global, boil, talking=True)

    elif btype == "steps":
        title_s = str(beat.get("title") or on_screen or "ليه هذا الحل يفرق مع شركتك؟").strip()
        items = list(beat.get("steps") or beat.get("points") or [])[:3]
        tp = _ease_out(min(1.0, p / 0.25))
        tw_m, th_m, _ = _measure_ar_block(title_s, f_title, int(w - 140 * sc))
        _draw_highlighter(canvas, w * 0.5 - tw_m * 0.5 - 20 * sc, 265 * sc - th_m * 0.15, w * 0.5 + tw_m * 0.5 + 20 * sc, 265 * sc + th_m * 0.56, tp, BRAND_ORANGE, 0.25)
        text_ops.append((title_s, w * 0.5, 265 * sc, f_title, SHORTS_STUDIO_SHIRT, int(w - 140 * sc), "center"))

        for idx_i, item_txt in enumerate(items):
            ip = _ease_out(max(0.0, min(1.0, (p - (0.14 + idx_i * 0.24)) / 0.28)))
            y0 = (370 + idx_i * 190) * sc
            y1 = y0 + 148 * sc
            _sketch_box(canvas, 78 * sc, y0, w - 78 * sc, y1, ip, BRAND_ORANGE if idx_i == len(items) - 1 else SHORTS_STUDIO_SHIRT, th, 40 + idx_i * 11, boil, fill_color=BRAND_CREAM, fill_alpha=0.95)
            if ip > 0.2:
                text_ops.append((f"✓ {item_txt}", w - 115 * sc, (y0 + y1) * 0.5, f_step, SHORTS_STUDIO_SHIRT, int(w - 230 * sc), "right"))

        _draw_shorts_studio_hero(canvas, w * 0.5, 1185 * sc, 1.25 * sc, expr, t_global, boil, talking=True)

    else:
        # B2B Marketing CTA Outro Card
        cp = _ease_out(min(1.0, p / 0.45))
        _draw_shorts_studio_hero(canvas, w * 0.5, 510 * sc, 1.65 * sc, "happy", t_global, boil, talking=True)
        cta_txt = on_screen or "تبغى نبني أداة مماثلة لشركتك؟"
        _sketch_box(canvas, 74 * sc, 880 * sc, w - 74 * sc, 1105 * sc, cp, BRAND_ORANGE, th + 1, 81, boil, fill_color=BRAND_CREAM, fill_alpha=0.96)
        text_ops.append((cta_txt, w * 0.5, 962 * sc, f_title, SHORTS_STUDIO_SHIRT, int(w - 180 * sc), "center"))
        text_ops.append(("تابع «فتحي تك | استوديو الشورتس» — قرارات قبل ما تصرف", w * 0.5, 1052 * sc, f_badge, BRAND_ORANGE, int(w - 180 * sc), "center"))
        _sketch_box(canvas, 92 * sc, 1145 * sc, w - 92 * sc, 1345 * sc, cp, SHORTS_STUDIO_SHIRT, th, 85, boil, fill_color=(247, 237, 224), fill_alpha=0.96)
        text_ops.append(("لتنفيذ تطبيقات • مواقع • وكلاء AI — راسلنا الآن:", w * 0.5, 1208 * sc, f_badge, SHORTS_STUDIO_SHIRT, int(w - 220 * sc), "center"))
        text_ops.append((BRAND_CONSTITUTION["email"], w * 0.5, 1285 * sc, f_email, INK_DARK, int(w - 200 * sc), "center"))

    pil = Image.fromarray(canvas, mode="RGB")
    draw = ImageDraw.Draw(pil)
    for txt, x, cy, fnt, fill, mw, al in text_ops:
        _draw_ar_block(draw, txt, x, cy, fnt, fill, max_w=mw, align=al)

    # Large connected Arabic subtitles at bottom safe area
    if sub_txt:
        lines = _wrap_arabic(sub_txt, f_sub, int(w - 150 * sc), max_words_per_line=6)[:2]
        shaped = [_ar(ln) for ln in lines]
        bbs = [draw.textbbox((0, 0), s, font=f_sub) for s in shaped]
        mw_s = max((b[2] - b[0]) for b in bbs)
        tot_h = sum((b[3] - b[1]) for b in bbs) + int(10 * sc) * max(0, len(shaped) - 1)
        pad_x, pad_y = int(34 * sc), int(18 * sc)
        cy_sub = h - 285 * sc
        rx0 = int(w * 0.5 - mw_s * 0.5 - pad_x)
        ry0 = int(cy_sub - tot_h * 0.5 - pad_y)
        rx1 = int(w * 0.5 + mw_s * 0.5 + pad_x)
        ry1 = int(cy_sub + tot_h * 0.5 + pad_y)
        draw.rounded_rectangle((rx0, ry0, rx1, ry1), radius=int(20 * sc), fill=SHORTS_STUDIO_SHIRT)
        y_cur = cy_sub - tot_h * 0.5
        for s, b in zip(shaped, bbs):
            lw, lh = b[2] - b[0], b[3] - b[1]
            draw.text((int(w * 0.5 - lw * 0.5), int(y_cur - b[1])), s, font=f_sub, fill=(255, 250, 240))
            y_cur += lh + int(10 * sc)

    return pil


def render_portfolio_video(
    project_id: int,
    resolution: str = "1080p",
    log_cb: Optional[Callable[[str], None]] = None,
) -> Dict[str, Any]:
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        print(f"[ShortsStudioPortfolio:P{project_id}] {msg}", flush=True)

    proj = get_portfolio_project(project_id)
    if not proj:
        raise ValueError(f"المشروع رقم {project_id} غير موجود.")
    script = proj.get("script_json") if isinstance(proj.get("script_json"), dict) else {}
    beats = script.get("beats") or []
    if not beats:
        raise ValueError("اكتب سكريبت معرض الأعمال أولاً قبل الرندر.")

    w, h = (1080, 1920) if resolution == "1080p" else (720, 1280)
    proj_dir = PORTFOLIO_DIR / f"proj_{project_id:03d}"
    work_dir = proj_dir / f"work_{resolution}"
    work_dir.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = find_ffmpeg()

    update_portfolio_project(project_id, status="rendering")
    _log(f"🎙️ توليد التعليق الصوتي التسويقي السعودي لـ {len(beats)} لقطات...")

    beat_audios: List[Path] = []
    beat_timings: List[Dict[str, Any]] = []
    cursor = 0.0
    for idx, b in enumerate(beats, 1):
        mp3_p = work_dir / f"pbeat_{idx:02d}.mp3"
        _, dur, tms = synthesize_shorts_studio_line(str(b.get("spoken") or b.get("on_screen") or ""), "shorts_studio", mp3_p)
        beat_audios.append(mp3_p)
        subs = _build_ar_subtitles(str(b.get("spoken") or ""), dur, tms)
        beat_timings.append({"idx": idx, "beat": b, "start": cursor, "end": cursor + dur, "dur": dur, "subs": subs})
        cursor += dur

    total_dur = max(3.0, cursor)

    aud_list = work_dir / "audio_concat.txt"
    aud_list.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in beat_audios) + "\n", encoding="utf-8")
    voice_m4a = work_dir / "voice_full.m4a"
    r_va = subprocess.run(
        [ffmpeg_bin, "-y", "-f", "concat", "-safe", "0", "-i", str(aud_list), "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", str(voice_m4a)],
        text=True, encoding="utf-8", errors="replace", capture_output=True,
    )
    if r_va.returncode != 0 or not voice_m4a.exists():
        raise RuntimeError(f"Voice concat failed: {(r_va.stderr or '')[-220:]}")

    sfx_wav = work_dir / "pencil_sfx.wav"
    _synthesize_pencil_sfx_track(total_dur, [bt["start"] for bt in beat_timings], sfx_wav)
    bgm_m4a = work_dir / "bgm.m4a"
    generate_playlist_bgm(total_dur, "drawn_simply", bgm_m4a)

    _log(f"🎬 دمج صورك ومقاطعك القصيرة داخل فيديو فتحي تك ({w}x{h} • {total_dur:.1f}ث)...")
    tmp_vid = work_dir / "silent.mp4"
    cmd_pipe = [
        ffmpeg_bin, "-y",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS),
        "-i", "pipe:0",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
        str(tmp_vid),
    ]
    proc = subprocess.Popen(cmd_pipe, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)

    paper_base = _make_paper_bg(w, h)
    total_frames = max(FPS, int(math.ceil(total_dur * FPS)))
    media_cache = _ShowcaseMediaCache(list(proj.get("media_items_json") or []))

    last_bi = -1
    prev_stage: Optional[np.ndarray] = None
    last_stage: Optional[np.ndarray] = None

    assert proc.stdin is not None
    try:
        for f_idx in range(total_frames):
            t_g = f_idx / float(FPS)
            boil = f_idx // 5

            active_i = len(beat_timings) - 1
            for i_b, bt in enumerate(beat_timings):
                if bt["start"] <= t_g <= bt["end"] + 0.05:
                    active_i = i_b
                    break
            bt = beat_timings[active_i]
            if active_i != last_bi:
                if last_stage is not None:
                    prev_stage = last_stage.copy()
                last_bi = active_i

            t_loc = max(0.0, t_g - bt["start"])
            draw_p = max(0.0, min(1.0, t_loc / max(0.7, bt["dur"] * 0.72)))
            sub_txt = ""
            for sc_sub in bt["subs"]:
                if sc_sub["start"] <= t_loc <= sc_sub["end"] + 0.05:
                    sub_txt = sc_sub["text"]
                    break

            pil_f = _render_portfolio_frame(
                canvas=paper_base.copy(),
                beat=bt["beat"],
                p=draw_p,
                t_local=t_loc,
                t_global=t_g,
                total_dur=total_dur,
                boil=boil,
                w=w,
                h=h,
                proj=proj,
                media_cache=media_cache,
                sub_txt=sub_txt,
            )
            cur_np = np.array(pil_f, dtype=np.uint8)
            last_stage = cur_np

            if prev_stage is not None and t_loc < 0.18:
                a = _ease_in_out(t_loc / 0.18)
                out_np = cv2.addWeighted(cur_np, a, prev_stage, 1.0 - a, 0)
            else:
                out_np = cur_np
            proc.stdin.write(out_np.tobytes())
    finally:
        media_cache.close()
        try:
            proc.stdin.close()
        except Exception:
            pass
        err_s = (proc.stderr.read() if proc.stderr else b"").decode("utf-8", errors="replace")
        if proc.wait() != 0 or not tmp_vid.exists():
            update_portfolio_project(project_id, status="failed")
            raise RuntimeError(f"FFmpeg video pipe failed: {err_s[-240:]}")

    out_mp4 = proj_dir / f"shorts_studio_portfolio_{project_id:03d}_9x16_{resolution}.mp4"
    cmd_mux = [
        ffmpeg_bin, "-y",
        "-i", str(tmp_vid),
        "-i", str(voice_m4a),
        "-i", str(sfx_wav),
        "-i", str(bgm_m4a),
        "-filter_complex", "[1:a]volume=1.05[v];[2:a]volume=0.75[s];[3:a]volume=0.10[b];[v][s][b]amix=inputs=3:duration=first:dropout_transition=1[aout]",
        "-map", "0:v:0", "-map", "[aout]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart",
        str(out_mp4),
    ]
    rm = subprocess.run(cmd_mux, text=True, encoding="utf-8", errors="replace", capture_output=True)
    if rm.returncode != 0 or not out_mp4.exists():
        update_portfolio_project(project_id, status="failed")
        raise RuntimeError(f"Mux failed: {(rm.stderr or '')[-240:]}")
    try:
        tmp_vid.unlink(missing_ok=True)
    except Exception:
        pass

    rel_path = str(out_mp4.relative_to(ROOT))
    dur_fin = round(measure_media_duration(out_mp4), 1)
    size_mb = round(out_mp4.stat().st_size / (1024 * 1024), 2)
    update_portfolio_project(project_id, status="ready", video_path=rel_path)
    _log(f"🎉 اكتمل فيديو معرض الأعمال #{project_id} ({dur_fin}ث • {size_mb} MB)")
    return {"ok": True, "project_id": project_id, "video_path": rel_path, "duration_sec": dur_fin, "size_mb": size_mb}
