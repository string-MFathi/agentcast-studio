"""Explainer Brain (V2 Longform Chapter Engine): Deconstructor + Chaptered English Scriptwriter + Targeted Critique Loop."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", override=True)

from src.explainer.playlist_config import get_playlist_blueprint
from src.db.postgres_store import get_pool, init_schema, log_llm_telemetry

BLUEPRINT_PATH = ROOT / "config/presets/explainer.json"
VENDOR_DIR = ROOT / "vendor/explainer"
EPISODES_OUT_DIR = ROOT / "output/explainer/episodes"

SKILL_EXCERPT_LIMIT = 1400

WPM_BY_PLAYLIST = {
    "strange_but_true": 145.0,
    "what_if": 152.0,
    "drawn_simply": 155.0,
}

AI_CLICHES = (
    "delve",
    "tapestry",
    "buckle up",
    "in today's video",
    "let's dive in",
    "imagine a world where",
    "testament to",
    "ever-changing",
    "symphony of",
    "without further ado",
)

MOTIF_PATTERNS: Dict[str, str] = {
    "hand/palm macro": r"\b(hand|hands|palm|palms|fingertip|fingertips|fingers|wrist)\b",
    "gears/clockwork": r"\b(gear|gears|cog|cogs|clockwork|mechanical clock|pendulum clock|watch mechanism)\b",
    "padlock": r"\b(padlock|lock|locked|lockout)\b",
    "hourglass": r"\b(hourglass|sandglass)\b",
    "spider": r"\b(spider|arachnid)\b",
    "puppet/strings": r"\b(puppet|marionette|strings)\b",
    "chess": r"\b(chess|chessboard|pawn|knight)\b",
    "pendulum/metronome": r"\b(pendulum|metronome)\b",
    "waveform": r"\b(waveform|sinusoidal|oscilloscope|flatline)\b",
    "power switch": r"\b(power toggle|toggle switch|cancel switch|cancel button)\b",
    "eye macro": r"\b(iris|pupil|eyeball|retina|macro eye)\b",
    "golden key": r"\b(golden key|brass key|keyhole)\b",
    "glowing brain": r"\b(glowing brain|human brain|cerebellum)\b",
}


def set_episode_format_mode(episode_code: str, format_mode: str) -> Path:
    ep_out = EPISODES_OUT_DIR / episode_code
    ep_out.mkdir(parents=True, exist_ok=True)
    req_p = ep_out / "episode_request.json"
    payload = {}
    if req_p.exists():
        try:
            payload = json.loads(req_p.read_text(encoding="utf-8"))
        except Exception:
            payload = {}
    payload["format_mode"] = str(format_mode or "").strip()
    payload["updated_at"] = datetime.now().isoformat(timespec="seconds")
    req_p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return req_p


def _detect_motifs(text: str) -> List[str]:
    low = (text or "").lower()
    return [name for name, pat in MOTIF_PATTERNS.items() if re.search(pat, low)]


def _word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text or ""))


def _estimate_scene_sec(narration: str, playlist_key: str) -> int:
    wpm = WPM_BY_PLAYLIST.get(playlist_key, 148.0)
    wc = _word_count(narration)
    return max(10, int(round(wc / (wpm / 60.0))))


def _audit_visual_variety(scenes: List[Dict[str, Any]]) -> Dict[str, Any]:
    motif_counts: Dict[str, int] = {}
    motif_scenes: Dict[str, List[int]] = {}
    motif_chapters: Dict[str, List[int]] = {}
    cliche_hits: List[str] = []
    cliche_chapters: List[int] = []

    for sc in scenes:
        sid = int(sc.get("scene_id") or 0)
        cid = int(sc.get("chapter_id") or 1)
        vtxt = f"{sc.get('visual_direction', '')} {sc.get('on_screen_text', '')}"
        for m in _detect_motifs(vtxt):
            motif_counts[m] = motif_counts.get(m, 0) + 1
            motif_scenes.setdefault(m, []).append(sid)
            motif_chapters.setdefault(m, []).append(cid)
        ntxt = str(sc.get("narration_en") or "").lower()
        for cl in AI_CLICHES:
            if cl in ntxt:
                if cl not in cliche_hits:
                    cliche_hits.append(cl)
                if cid not in cliche_chapters:
                    cliche_chapters.append(cid)

    warnings: List[str] = []
    warning_chapter_ids: List[int] = []

    def _add_warn_chs(chs: List[int]) -> None:
        for c in chs:
            if c not in warning_chapter_ids:
                warning_chapter_ids.append(c)

    if motif_counts.get("hand/palm macro", 0) > 2:
        warnings.append(f"hand/palm macro repeated {motif_counts['hand/palm macro']} times (scenes {motif_scenes['hand/palm macro']})")
        _add_warn_chs(motif_chapters["hand/palm macro"][2:])
    if motif_counts.get("gears/clockwork", 0) > 1:
        warnings.append(f"gears/clockwork repeated {motif_counts['gears/clockwork']} times (scenes {motif_scenes['gears/clockwork']})")
        _add_warn_chs(motif_chapters["gears/clockwork"][1:])
    if motif_counts.get("glowing brain", 0) > 3:
        warnings.append(f"glowing brain repeated {motif_counts['glowing brain']} times (scenes {motif_scenes['glowing brain']})")
        _add_warn_chs(motif_chapters["glowing brain"][3:])
    if cliche_hits:
        warnings.append("AI cliches found: " + ", ".join(cliche_hits))
        _add_warn_chs(cliche_chapters)

    return {
        "motif_counts": motif_counts,
        "cliche_hits": cliche_hits,
        "warnings": warnings,
        "warning_chapter_ids": warning_chapter_ids,
    }


def _read_vendor_skill_excerpt(repo_key: str, max_chars: int = SKILL_EXCERPT_LIMIT) -> str:
    rdir = VENDOR_DIR / repo_key
    if not rdir.exists():
        return ""
    skills = sorted(rdir.rglob("SKILL.md"), key=lambda p: len(str(p)))
    if not skills:
        return ""
    try:
        txt = skills[0].read_text(encoding="utf-8", errors="ignore").strip()
        txt = re.sub(r"\n{3,}", "\n\n", txt)
        return txt[:max_chars]
    except Exception:
        return ""


def _ytdlp_cmd() -> List[str]:
    for cand in (ROOT / "bin/yt-dlp", ROOT / ".venv/bin/yt-dlp"):
        if cand.exists():
            return [str(cand.resolve())]
    which = shutil.which("yt-dlp")
    return [which] if which else [sys.executable, "-m", "yt_dlp"]


def _fetch_competitor_transcript(video_url: str) -> str:
    """Best-effort subtitle/description extraction via yt-dlp without downloading video."""
    if not video_url:
        return ""
    with tempfile.TemporaryDirectory(prefix="explainer_sub_") as td:
        tdir = Path(td)
        cmd = _ytdlp_cmd() + [
            "--skip-download",
            "--no-warnings",
            "--write-sub",
            "--write-auto-sub",
            "--sub-lang", "en,de",
            "--sub-format", "vtt",
            "--write-description",
            "-o", str(tdir / "vid.%(ext)s"),
            video_url,
        ]
        try:
            subprocess.run(cmd, text=True, capture_output=True, timeout=55)
        except Exception as exc:
            print(f"[WARN][ExplainerBrain] yt-dlp transcript skip: {str(exc)[:100]}", flush=True)

        parts: List[str] = []
        desc_files = list(tdir.glob("*.description"))
        if desc_files:
            desc = desc_files[0].read_text(encoding="utf-8", errors="ignore").strip()
            if desc:
                parts.append("VIDEO DESCRIPTION:\n" + desc[:1600])

        vtt_files = sorted(tdir.glob("*.vtt"), key=lambda p: (0 if ".en." in p.name else 1, p.name))
        if vtt_files:
            raw_vtt = vtt_files[0].read_text(encoding="utf-8", errors="ignore")
            cleaned_lines: List[str] = []
            seen = set()
            for ln in raw_vtt.splitlines():
                s = ln.strip()
                if not s or s.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")) or "-->" in s or re.fullmatch(r"\d+", s):
                    continue
                s = re.sub(r"<[^>]+>", "", s).strip()
                if s and s not in seen:
                    seen.add(s)
                    cleaned_lines.append(s)
            transcript = " ".join(cleaned_lines)
            if transcript:
                parts.append("TRANSCRIPT EXCERPT:\n" + transcript[:9000])

        return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# RESILIENT MULTI-PROVIDER LLM CALLER WITH POSTGRES TELEMETRY
# ---------------------------------------------------------------------------
def _discover_live_gemini_models(gem_key: str) -> List[str]:
    seed = ["gemini-flash-lite-latest", "gemini-3-flash-preview", "gemini-flash-latest"]
    excluded = (
        "tts", "embedding", "imagen", "veo", "aqa", "robotics",
        "computer-use", "image", "audio", "omni", "customtools",
        "nano-banana", "learnlm",
    )
    deprecated = ("gemini-2.0", "gemini-2.5-flash", "gemini-1.5")
    found: List[str] = []
    try:
        r = httpx.get(f"https://generativelanguage.googleapis.com/v1beta/models?key={gem_key}", timeout=15.0)
        if r.status_code == 200:
            for m in (r.json().get("models") or []):
                name = str(m.get("name") or "").replace("models/", "").strip()
                low = name.lower()
                if "generateContent" not in (m.get("supportedGenerationMethods") or []):
                    continue
                if not low.startswith("gemini-"):
                    continue
                if any(b in low for b in excluded) or any(d in low for d in deprecated):
                    continue
                found.append(name)
    except Exception:
        pass

    ordered = [p for p in seed if (not found or p in found)]
    extras_flash = sorted([x for x in found if "flash" in x.lower() and x not in ordered], reverse=True)[:3]
    extras_other = [x for x in found if x not in ordered and x not in extras_flash and "pro-latest" not in x.lower()][:1]
    result = ordered + extras_flash + extras_other
    return result[:6] if result else ["gemini-flash-lite-latest", "gemini-3-flash-preview"]


def evaluate_critic_verdict(
    critique_obj: Dict[str, Any],
    audit_warnings: Optional[List[str]] = None,
    min_pass_score: float = 84.0,
) -> Dict[str, Any]:
    """Deterministic Critic Agent decision gate: computes normalized score, pass/revise verdict & target weak chapters."""
    warnings = list(audit_warnings or [])
    breakdown = critique_obj.get("breakdown") if isinstance(critique_obj.get("breakdown"), dict) else {}
    raw_score = critique_obj.get("overall_score")
    if raw_score is None and breakdown:
        score = float(sum(float(v) for v in breakdown.values() if isinstance(v, (int, float))))
    else:
        score = float(raw_score or 0.0)
    score = max(0.0, min(100.0, round(score, 1)))

    weak_ids: List[int] = []
    for x in (critique_obj.get("weak_chapter_ids") or []):
        try:
            xi = int(x)
            if xi not in weak_ids:
                weak_ids.append(xi)
        except Exception:
            continue

    needs_revision = (score < float(min_pass_score)) or bool(warnings)
    return {
        "overall_score": score,
        "min_pass_score": float(min_pass_score),
        "verdict": "revise" if needs_revision else "pass",
        "needs_revision": needs_revision,
        "weak_chapter_ids": weak_ids[:2],
        "issues": list(critique_obj.get("issues_to_fix") or []) + warnings,
    }


def _parse_json_loose(raw_txt: str) -> Optional[Dict[str, Any]]:
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw_txt or "").strip(), flags=re.I).strip()
    no_trailing = re.sub(r",\s*([}\]])", r"\1", cleaned)
    for candidate in (cleaned, no_trailing):
        try:
            obj = json.loads(candidate, strict=False)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
    dec = json.JSONDecoder(strict=False)
    for m in re.finditer(r"\{", no_trailing):
        try:
            obj, _ = dec.raw_decode(no_trailing[m.start():])
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return None


def call_explainer_llm(
    prompt: str,
    agent_name: str,
    expect_json: bool = True,
    temperature: float = 0.4,
    max_tokens: int = 8192,
    use_cache: bool = False,
    blueprint_id: Optional[str] = None,
    channel_key: Optional[str] = None,
    provider_chain: Optional[List[str]] = None,
) -> Tuple[Any, str]:
    """Unified resilient LLM gateway (LiteLLM): FreeLLMAPI -> Gemini -> Mistral -> Groq -> OpenRouter -> Ollama + QuotaGuard + Cache."""
    from src.core.provider_gateway import call_llm_resilient

    return call_llm_resilient(
        prompt=prompt,
        agent_name=agent_name,
        expect_json=expect_json,
        temperature=temperature,
        max_tokens=max_tokens,
        blueprint_id=blueprint_id,
        channel_key=channel_key,
        provider_chain=provider_chain,
        use_cache=use_cache,
    )


# ---------------------------------------------------------------------------
# HELPERS: FORMAT READABLE SCRIPT MARKDOWN & DB UPDATES
# ---------------------------------------------------------------------------
def _update_episode_db(episode_code: str, **fields: Any) -> None:
    if not fields:
        return
    cols = []
    vals = []
    for k, v in fields.items():
        cols.append(f"{k} = %s")
        vals.append(v)
    vals.append(episode_code)
    sql = f"UPDATE explainer_episodes SET {', '.join(cols)}, updated_at = NOW() WHERE episode_code = %s"
    with get_pool().connection() as conn:
        conn.execute(sql, tuple(vals))


def _render_script_markdown(script: Dict[str, Any], critique: Dict[str, Any]) -> str:
    est_sec = int(script.get("estimated_total_sec") or 0)
    est_min = round(est_sec / 60.0, 1)
    lines = [
        f"# {script.get('final_title_en', 'Explainer Episode')}",
        f"- **Episode Code:** `{script.get('episode_code', '')}` | **Playlist:** `{script.get('playlist_name', '')}` | **Format:** `{script.get('format_mode', 'standard')}`",
        f"- **Words:** {script.get('actual_word_count', 0)} | **Estimated Duration:** ~{est_min} min ({est_sec}s) | **Self-Critique:** **{critique.get('overall_score', 0)}/100**",
        f"- **Opening Hook:** {script.get('hook_en', '')}",
        "",
        "## Alternative A/B Titles",
    ]
    for t in (script.get("alt_titles_en") or []):
        lines.append(f"- {t}")
    lines.append("\n## Thumbnail Concepts")
    for i, th in enumerate(script.get("thumbnail_concepts") or [], 1):
        if isinstance(th, dict):
            lines.append(f"{i}. **Overlay Text:** `{th.get('overlay_text', '')}` — {th.get('visual_brief', '')}")
        else:
            lines.append(f"{i}. {th}")
    lines.append("\n## Chapters Overview")
    for ch in (script.get("chapters") or []):
        lines.append(f"- **Chapter {ch.get('chapter_id')}:** {ch.get('chapter_title')} (~{ch.get('target_words')} words)")
    lines.append("\n## Scene-by-Scene Production Script")
    for sc in (script.get("scenes") or []):
        lines.append(
            f"\n### Scene {sc.get('scene_id')} (Ch {sc.get('chapter_id', 1)}): {sc.get('chapter_label', '')} (~{sc.get('duration_est_sec', 20)}s)\n"
            f"- **Engine:** `{sc.get('engine_hint', '')}` | **Mascot:** `{sc.get('mascot_expression', '')}` | **On-Screen:** `{sc.get('on_screen_text', '')}`\n"
            f"- **Visual Direction:** {sc.get('visual_direction', '')}\n"
            f"- **SFX Cue:** {sc.get('sfx_cue', '')}\n"
            f"- **Narration (EN):**\n> {sc.get('narration_en', '')}"
        )
    return "\n".join(lines) + "\n"


def _resolve_format_mode(ep_out: Path, playlist_key: str, explicit_mode: Optional[str]) -> str:
    if explicit_mode and explicit_mode.strip():
        return explicit_mode.strip()
    req_p = ep_out / "episode_request.json"
    if req_p.exists():
        try:
            req = json.loads(req_p.read_text(encoding="utf-8"))
            fm = str(req.get("format_mode") or "").strip()
            if fm:
                return fm
        except Exception:
            pass
    return str(get_playlist_blueprint(playlist_key)["format_mode"])


def _normalize_chapter_scenes(
    raw_scenes: List[Dict[str, Any]],
    chapter_id: int,
    chapter_title: str,
    playlist_key: str,
    default_engine: str,
) -> List[Dict[str, Any]]:
    cleaned: List[Dict[str, Any]] = []
    for sc in raw_scenes:
        if not isinstance(sc, dict):
            continue
        narration = re.sub(r"\s+", " ", str(sc.get("narration_en") or "")).strip()
        if not narration:
            continue
        cleaned.append({
            "chapter_id": chapter_id,
            "chapter_label": str(sc.get("chapter_label") or chapter_title).strip()[:60],
            "duration_est_sec": _estimate_scene_sec(narration, playlist_key),
            "narration_en": narration,
            "visual_direction": str(sc.get("visual_direction") or "").strip(),
            "mascot_expression": str(sc.get("mascot_expression") or "curious_thinking").strip(),
            "engine_hint": str(sc.get("engine_hint") or default_engine).strip(),
            "on_screen_text": str(sc.get("on_screen_text") or "").strip()[:48],
            "sfx_cue": str(sc.get("sfx_cue") or "").strip()[:80],
        })
    return cleaned


def _flatten_and_reindex(chapters_scenes: Dict[int, List[Dict[str, Any]]], ordered_cids: List[int]) -> List[Dict[str, Any]]:
    flat: List[Dict[str, Any]] = []
    sid = 1
    for cid in ordered_cids:
        for sc in chapters_scenes.get(cid) or []:
            copy_sc = dict(sc)
            copy_sc["scene_id"] = sid
            flat.append(copy_sc)
            sid += 1
    return flat


# ---------------------------------------------------------------------------
# MAIN PIPELINE: DECONSTRUCT -> OUTLINE -> CHAPTER WRITER -> TARGETED CRITIQUE
# ---------------------------------------------------------------------------
def run_explainer_brain(
    episode_code: str,
    log_cb: Optional[Callable[[str], None]] = None,
    format_mode: Optional[str] = None,
) -> Dict[str, Any]:
    """Executes the full longform Explainer Brain pipeline using approved playlist_config.py budgets."""
    init_schema()

    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        print(f"[ExplainerBrain:{episode_code}] {msg}", flush=True)

    with get_pool().connection() as conn:
        ep = conn.execute(
            """
            SELECT ce.*, cv.video_url, cv.competitor_name, cv.view_count, cv.outlier_score, cv.duration_sec AS comp_duration
            FROM explainer_episodes ce
            LEFT JOIN competitor_videos cv ON cv.video_id = ce.source_video_id
            WHERE ce.episode_code = %s
            """,
            (episode_code,),
        ).fetchone()

    if not ep:
        raise ValueError(f"الحلقة غير موجودة: {episode_code}")

    bp = json.loads(BLUEPRINT_PATH.read_text(encoding="utf-8"))
    pkey = ep["playlist_key"]
    pl = (bp.get("playlists") or {}).get(pkey) or {}
    char_bible = bp.get("character_bible") or {}

    ep_out = EPISODES_OUT_DIR / episode_code
    ep_out.mkdir(parents=True, exist_ok=True)
    cache_dir = ep_out / "chapters_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)

    chosen_format = _resolve_format_mode(ep_out, pkey, format_mode)
    target_cfg = get_playlist_blueprint(pkey, format_mode=chosen_format)
    actual_format = target_cfg["format_mode"]

    min_words, max_words = int(target_cfg["word_count_range"][0]), int(target_cfg["word_count_range"][1])
    target_words_total = int(round((min_words + max_words) / 2.0))
    ch_min, ch_max = int(target_cfg["chapters_range"][0]), int(target_cfg["chapters_range"][1])
    min_min, max_min = int(target_cfg["min_minutes"]), int(target_cfg["max_minutes"])
    video_pct_target = int(round(float(target_cfg["video_mix_target"]) * 100))
    ai_pct_target = int(round(float(target_cfg["ai_image_mix_target"]) * 100))

    bg_hex = str(pl.get("background_hex") or target_cfg["palette"]["bg"])
    ac_hex = str(pl.get("accent_hex") or target_cfg["palette"]["accent"])
    display_name = str(pl.get("display_name") or target_cfg["display_name"])
    inspired_by = str(pl.get("inspired_by") or target_cfg["competitor_style"])
    visual_style = str(pl.get("visual_style") or "")
    narrative_style = str(pl.get("narrative_style") or "")
    thumbnail_style = str(pl.get("thumbnail_style") or "")

    engine_choices = {
        "what_if": "hyperframes_svg | remocn_motion | diagram_svg",
        "drawn_simply": "stickman_draw | diagram_svg",
        "strange_but_true": "vimax_cinematic | pixabay_motion | blender_3d_hero",
    }.get(pkey, "hyperframes_svg | diagram_svg")
    default_engine = engine_choices.split("|")[0].strip()

    rea_skill = _read_vendor_skill_excerpt("rea-video", 1200)
    hallmark_skill = _read_vendor_skill_excerpt("hallmark", 900)
    impeccable_skill = _read_vendor_skill_excerpt("impeccable", 900)
    diagram_skill = _read_vendor_skill_excerpt("diagram-design", 700)

    try:
        # -------------------------------------------------------------------
        # STEP 1: DECONSTRUCTOR (VIDEO.md Blueprint scaled to target minutes)
        # -------------------------------------------------------------------
        _update_episode_db(episode_code, status="deconstructing")
        _log(f"1/4 تفكيك الفكرة وبناء VIDEO.md لـ {episode_code} ({display_name} • {actual_format} • {min_min}-{max_min} د / {min_words}-{max_words} كلمة)...")

        format_marker = f"<!-- explainer_format: {actual_format} -->"
        video_md_path = ep_out / "VIDEO.md"
        existing_md = video_md_path.read_text(encoding="utf-8") if video_md_path.exists() else ""

        if existing_md and len(existing_md.strip()) > 400 and format_marker in existing_md:
            video_md = existing_md
            _log("♻️ تم استخدام VIDEO.md المطابق لنفس الطول من الكاش.")
        else:
            comp_context = ""
            if ep.get("video_url"):
                _log(f"🔎 سحب وصف وترجمة الفيديو المنافس ({ep.get('competitor_name')}) عبر yt-dlp...")
                comp_context = _fetch_competitor_transcript(str(ep["video_url"]))

            comp_fallback = (
                f"Original concept — design the ideal viral {min_min}-{max_min} minute structure used by {inspired_by} for this topic."
            )
            structure_hint = (
                "COMPILATION / DOSSIER MODE: Group 4 to 5 interconnected shocking mysteries/discoveries around one unifying theme so every 2.5-3.5 minutes feels fresh with ZERO filler!"
                if actual_format == "compilation"
                else f"DEEP-DIVE MODE: One cohesive narrative escalating across {ch_min} to {ch_max} rich chapters (real studies, historical clues, surprising counter-evidence, twist, payoff)."
            )
            deconstruct_prompt = (
                "You are the Lead Video Deconstructor for the English YouTube channel 'Explainer' (Tagline: 'Stay curious.').\n"
                f"Playlist: {display_name} (Inspired by {inspired_by}).\n"
                f"Target Format: {actual_format} | Duration: {min_min}-{max_min} minutes ({min_words}-{max_words} spoken words across {ch_min}-{ch_max} chapters).\n"
                f"Visual Tokens: BG={bg_hex}, Accent={ac_hex}, Style={visual_style}.\n"
                f"Narrative Rhythm: {narrative_style}.\n"
                f"Draft Title: {ep['title_en']}\n"
                f"Original Competitor Title: {ep.get('source_title_orig') or 'Original Pilot Concept'}\n"
                f"Outlier Signal: {ep.get('outlier_score') or 'Pilot'}x ({ep.get('view_count') or 0} views)\n\n"
                f"STRUCTURAL RULE:\n{structure_hint}\n\n"
                f"REFERENCE SKILL (rea-video VIDEO.md methodology):\n{rea_skill}\n\n"
                f"SOURCE CONTEXT:\n{comp_context or comp_fallback}\n\n"
                "Write a crisp, dense `VIDEO.md` blueprint in English containing:\n"
                "1. Core Curiosity Gap & Why Viewers Click\n"
                f"2. Exact {min_min}-{max_min} Min Pacing Map (0:00-0:20 Hook + {ch_min}-{ch_max} chapters with open loops & retention resets + payoff ending)\n"
                f"3. Visual Grammar ({video_pct_target}% real motion B-roll / {ai_pct_target}% bespoke visuals if hybrid, zero repeated clichés)\n"
                "4. Originality Upgrade Plan: 100% original English framing, fresh real-world examples, never a literal translation.\n"
                "Return clean Markdown only."
            )
            video_md_raw, deconstruct_model = call_explainer_llm(
                deconstruct_prompt,
                agent_name=f"ExplainerDeconstructor:{episode_code}",
                expect_json=False,
                temperature=0.35,
                max_tokens=3600,
            )
            video_md = f"{format_marker}\n\n" + str(video_md_raw).replace("[Your Name]", "Explainer Lead Deconstructor").strip()
            video_md_path.write_text(video_md, encoding="utf-8")
            _log(f"✅ اكتمل VIDEO.md عبر {deconstruct_model}.")
            time.sleep(1.5)

        # -------------------------------------------------------------------
        # STEP 2A: PACKAGING + CHAPTER OUTLINE (cached)
        # -------------------------------------------------------------------
        _update_episode_db(episode_code, status="scripting")
        outline_p = cache_dir / f"{actual_format}_outline.json"
        if outline_p.exists():
            outline_obj = json.loads(outline_p.read_text(encoding="utf-8"))
            _log(f"♻️ تم تحميل مخطط الفصول المحفوظ ({len(outline_obj.get('chapters') or [])} فصول).")
        else:
            _log(f"2/4 بناء خطة الفصول والعناوين والثمنيلز ({ch_min}-{ch_max} فصول • هدف ~{target_words_total} كلمة)...")
            outline_prompt = (
                "You are the Head Story Architect for 'Explainer' (English YouTube channel; Tagline: 'Stay curious.').\n"
                f"Playlist: {display_name} | Inspired by: {inspired_by} | Format: {actual_format}\n"
                f"Brand Colors: background_hex={bg_hex}, accent_hex={ac_hex}\n"
                f"Thumbnail Rule: {thumbnail_style}\n"
                f"Word Budget: EXACTLY {min_words} to {max_words} spoken words total (aim for ~{target_words_total} words) split across {ch_min} to {ch_max} chapters.\n"
                "Each scene inside a chapter must stay ~45-65 words (~18-26 seconds), so compute realistic `scenes_count` per chapter (e.g., 270 words -> 5 scenes, 400 words -> 7 scenes).\n\n"
                f"VIDEO.MD BLUEPRINT:\n{video_md[:4500]}\n\n"
                "RULES:\n"
                "- Give EVERY chapter a completely distinct visual theme & unique concrete objects (NEVER repeat close-up hands/palms or metallic gears/clockwork across chapters!).\n"
                "- Keep titles sharp, curiosity-driven, <= 62 characters, zero clickbait lying.\n"
                "- Every chapter must end with a natural curiosity bridge into the next chapter.\n\n"
                "Return ONLY valid JSON matching this schema:\n"
                "{\n"
                '  "final_title_en": "Sharp curiosity-driven title (<= 62 chars)",\n'
                '  "alt_titles_en": ["Alt 1", "Alt 2", "Alt 3"],\n'
                '  "hook_en": "1-sentence arresting opening curiosity hook",\n'
                '  "description_en": "Clean 2-3 sentence YouTube description",\n'
                '  "tags_en": ["tag1", "tag2", "tag3", "tag4", "tag5", "tag6"],\n'
                '  "thumbnail_concepts": [\n'
                '    {"overlay_text": "2-4 words MAX", "visual_brief": "Single bold focal visual + hex colors"},\n'
                '    {"overlay_text": "2-4 words MAX", "visual_brief": "Alternative visual angle"},\n'
                '    {"overlay_text": "2-4 words MAX", "visual_brief": "Third high-CTR angle"}\n'
                "  ],\n"
                '  "chapters": [\n'
                "    {\n"
                '      "chapter_id": 1,\n'
                '      "chapter_title": "Short punchy chapter title",\n'
                '      "goal": "Narrative purpose + retention hook/payoff",\n'
                '      "target_words": 280,\n'
                '      "scenes_count": 5,\n'
                '      "visual_theme": "Unique physical world/location/objects for this chapter",\n'
                '      "suggested_motifs": ["motif1", "motif2"]\n'
                "    }\n"
                "  ]\n"
                "}"
            )
            outline_obj, out_model = call_explainer_llm(
                outline_prompt,
                agent_name=f"ExplainerOutline:{episode_code}",
                expect_json=True,
                temperature=0.42,
                max_tokens=3200,
            )
            chs_raw = outline_obj.get("chapters") or []
            if not chs_raw:
                raise RuntimeError("فشل مخطط الفصول: لم يُرجع الموديل قائمة chapters.")
            outline_p.write_text(json.dumps(outline_obj, ensure_ascii=False, indent=2), encoding="utf-8")
            _log(f"✅ اكتمل مخطط {len(chs_raw)} فصول عبر {out_model}.")
            time.sleep(1.5)

        chapters_meta: List[Dict[str, Any]] = []
        for idx, ch in enumerate(outline_obj.get("chapters") or [], 1):
            if not isinstance(ch, dict):
                continue
            cid = int(ch.get("chapter_id") or idx)
            tw = max(180, int(ch.get("target_words") or (target_words_total // max(1, len(outline_obj["chapters"])))))
            sc_cnt = max(3, min(9, int(ch.get("scenes_count") or round(tw / 55.0))))
            chapters_meta.append({
                "chapter_id": cid,
                "chapter_title": str(ch.get("chapter_title") or f"Chapter {cid}").strip(),
                "goal": str(ch.get("goal") or "").strip(),
                "target_words": tw,
                "scenes_count": sc_cnt,
                "visual_theme": str(ch.get("visual_theme") or "").strip(),
                "suggested_motifs": [str(x) for x in (ch.get("suggested_motifs") or [])][:4],
            })

        sum_tw = sum(c["target_words"] for c in chapters_meta)
        if sum_tw < min_words:
            ratio = target_words_total / max(1, sum_tw)
            for c in chapters_meta:
                c["target_words"] = max(200, int(round(c["target_words"] * ratio)))
                c["scenes_count"] = max(4, min(9, int(round(c["target_words"] / 54.0))))

        ordered_cids = [c["chapter_id"] for c in chapters_meta]

        # -------------------------------------------------------------------
        # STEP 2B: CHAPTER-BY-CHAPTER SCRIPTWRITER (resumable cache)
        # -------------------------------------------------------------------
        def _write_chapter(
            ch_info: Dict[str, Any],
            prev_closing: str,
            used_motifs: Dict[str, int],
            revision_note: str = "",
            extra_scenes_mode: bool = False,
        ) -> List[Dict[str, Any]]:
            cid = ch_info["chapter_id"]
            is_first = cid == ordered_cids[0]
            is_last = cid == ordered_cids[-1]
            banned_m = [
                m for m, cnt in used_motifs.items()
                if (m in ("glowing brain", "hand/palm macro") and cnt >= 2)
                or (m not in ("glowing brain", "hand/palm macro") and cnt >= 1)
            ]
            banned_txt = ", ".join(banned_m) if banned_m else "none yet"
            open_rule = (
                "OPENING CHAPTER RULE: Scene 1 MUST hit the viewer with a visceral curiosity hook in the first 5 seconds (NO 'welcome', NO 'in today's video')."
                if is_first else
                f"TRANSITION RULE: Flow seamlessly from the end of the previous chapter: \"{prev_closing[-260:]}\""
            )
            close_rule = (
                "FINAL CHAPTER RULE: Close the final scene naturally with a memorable insight and Explainer's tagline 'Stay curious.'"
                if is_last else
                "BRIDGE RULE: End the final scene of this chapter with a crisp open-loop question pulling the viewer into the next chapter."
            )
            rev_txt = f"\nREVISION / EXPANSION INSTRUCTIONS (APPLY STRICTLY):\n{revision_note}\n" if revision_note else ""
            mix_rule = (
                f"For `visual_direction`, aim for ~{video_pct_target}% real-world filmable action/locations/science B-roll (engine_hint='pixabay_motion') and ~{ai_pct_target}% vivid symbolic dark visuals (engine_hint='vimax_cinematic'). Avoid text-heavy machines/screens/oscilloscopes inside images."
                if pkey == "strange_but_true" else
                f"Use playlist style ({visual_style}) with brand colors BG={bg_hex}, Accent={ac_hex} and zero text typos inside scenes."
            )
            sc_count = 3 if extra_scenes_mode else ch_info["scenes_count"]
            word_goal = int(ch_info["target_words"]) if not extra_scenes_mode else 180

            ch_prompt = (
                f"You are the Head Scriptwriter for 'Explainer' ({display_name}, inspired by {inspired_by}).\n"
                f"Episode Title: {outline_obj.get('final_title_en') or ep['title_en']}\n"
                f"Chapter {cid}/{len(chapters_meta)}: \"{ch_info['chapter_title']}\"\n"
                f"Chapter Goal: {ch_info['goal']}\n"
                f"Chapter Visual Theme: {ch_info['visual_theme']}\n"
                f"Character Bible: {json.dumps(char_bible, ensure_ascii=False)}\n"
                f"Allowed engine_hint values: {engine_choices}\n\n"
                f"TARGET: Write EXACTLY {sc_count} scenes totaling ~{word_goal} spoken words (~48-64 words per scene, crisp spoken English).\n"
                f"{open_rule}\n{close_rule}\n{rev_txt}\n"
                "STRICT QUALITY & ANTI-REPETITION RULES:\n"
                f"- BANNED VISUAL MOTIFS (DO NOT USE AGAIN): {banned_txt}\n"
                "- Do NOT overuse close-up hands/palms or metallic gears/clockwork.\n"
                "- NEVER use AI clichés: delve, tapestry, buckle up, in today's video, let's dive in, imagine a world where, testament to, ever-changing, symphony of.\n"
                f"- {mix_rule}\n"
                f"- Diagram hints (only where helpful): {diagram_skill[:350]}\n\n"
                "Return ONLY valid JSON object:\n"
                "{\n"
                '  "scenes": [\n'
                "    {\n"
                '      "chapter_label": "Short 2-4 word label",\n'
                '      "narration_en": "48-64 words of vivid, factual, spoken English narration",\n'
                '      "visual_direction": "Concrete visual composition, objects, lighting, and movement — zero printed text",\n'
                '      "mascot_expression": "curious_thinking|amazed_surprised|explaining_pointing|warm_inspired",\n'
                f'      "engine_hint": "{default_engine}",\n'
                '      "on_screen_text": "0 to 4 crisp uppercase words",\n'
                '      "sfx_cue": "subtle sound cue"\n'
                "    }\n"
                "  ]\n"
                "}"
            )
            res, mod = call_explainer_llm(
                ch_prompt,
                agent_name=f"ExplainerChapter:{episode_code}:CH{cid:02d}",
                expect_json=True,
                temperature=0.45,
                max_tokens=4096,
            )
            norm = _normalize_chapter_scenes(res.get("scenes") or [], cid, ch_info["chapter_title"], pkey, default_engine)
            if not norm:
                raise RuntimeError(f"الفصل {cid} رجع بدون مشاهد صالحة.")
            _log(f"   ✍️ فصل {cid}/{len(chapters_meta)} «{ch_info['chapter_title']}»: {len(norm)} مشاهد • {sum(_word_count(s['narration_en']) for s in norm)} كلمة ({mod})")
            return norm

        chapters_scenes: Dict[int, List[Dict[str, Any]]] = {}
        running_motifs: Dict[str, int] = {}
        prev_tail = ""

        _log(f"2/4 كتابة الفصول بالتتابع ({len(chapters_meta)} فصول)...")
        for ch_info in chapters_meta:
            cid = ch_info["chapter_id"]
            ch_file = cache_dir / f"{actual_format}_ch_{cid:02d}.json"
            if ch_file.exists():
                cached_sc = json.loads(ch_file.read_text(encoding="utf-8"))
                if isinstance(cached_sc, list) and cached_sc:
                    chapters_scenes[cid] = cached_sc
                    _log(f"   ♻️ فصل {cid}: محمّل من الكاش ({len(cached_sc)} مشاهد).")
                else:
                    chapters_scenes[cid] = _write_chapter(ch_info, prev_tail, running_motifs)
                    ch_file.write_text(json.dumps(chapters_scenes[cid], ensure_ascii=False, indent=2), encoding="utf-8")
                    time.sleep(1.5)
            else:
                chapters_scenes[cid] = _write_chapter(ch_info, prev_tail, running_motifs)
                ch_file.write_text(json.dumps(chapters_scenes[cid], ensure_ascii=False, indent=2), encoding="utf-8")
                time.sleep(1.5)

            for sc in chapters_scenes[cid]:
                for m in _detect_motifs(f"{sc.get('visual_direction', '')} {sc.get('on_screen_text', '')}"):
                    running_motifs[m] = running_motifs.get(m, 0) + 1
            prev_tail = str(chapters_scenes[cid][-1].get("narration_en") or "")

        flat_scenes = _flatten_and_reindex(chapters_scenes, ordered_cids)
        total_words = sum(_word_count(s["narration_en"]) for s in flat_scenes)
        if total_words < min_words:
            deficit = min_words - total_words
            _log(f"📏 طول المسودة ({total_words} كلمة) أقل من الحد الأدنى ({min_words}) بـ {deficit} كلمة — جاري توسيع أقصر فصلين...")
            ratios = []
            for ch_info in chapters_meta:
                cid = ch_info["chapter_id"]
                cur_w = sum(_word_count(s["narration_en"]) for s in chapters_scenes[cid])
                ratios.append((cur_w / max(1, ch_info["target_words"]), cid, ch_info))
            ratios.sort(key=lambda x: x[0])
            for _, cid, ch_info in ratios[:2]:
                if total_words >= min_words:
                    break
                cur_list = chapters_scenes[cid]
                insert_tail = cur_list[-2]["narration_en"] if len(cur_list) >= 2 else cur_list[-1]["narration_en"]
                extra = _write_chapter(
                    ch_info,
                    insert_tail,
                    running_motifs,
                    revision_note="Add 3 NEW concrete follow-up scenes deepening this chapter with a real scientific experiment, unexpected statistic, or vivid analogy. Do NOT repeat earlier lines.",
                    extra_scenes_mode=True,
                )
                if len(cur_list) >= 2:
                    chapters_scenes[cid] = cur_list[:-1] + extra + [cur_list[-1]]
                else:
                    chapters_scenes[cid] = cur_list + extra
                (cache_dir / f"{actual_format}_ch_{cid:02d}.json").write_text(
                    json.dumps(chapters_scenes[cid], ensure_ascii=False, indent=2), encoding="utf-8"
                )
                total_words += sum(_word_count(s["narration_en"]) for s in extra)
                time.sleep(1.5)
            flat_scenes = _flatten_and_reindex(chapters_scenes, ordered_cids)

        # -------------------------------------------------------------------
        # STEP 3: FULL-SCRIPT SELF-CRITIQUE & TARGETED CHAPTER REVISION
        # -------------------------------------------------------------------
        _update_episode_db(episode_code, status="critiquing")
        _log("3/4 بوابة النقد الذاتي ومراجعة التكرار البصري على كامل السكريبت...")

        def _evaluate_script(all_scenes: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
            audit = _audit_visual_variety(all_scenes)
            w_total = sum(_word_count(s["narration_en"]) for s in all_scenes)
            est_s = sum(int(s["duration_est_sec"]) for s in all_scenes)
            compact_scenes = "\n".join(
                f"[S{s['scene_id']}|Ch{s['chapter_id']}] {s['chapter_label']}: {s['narration_en']} (VIS: {s['visual_direction'][:90]})"
                for s in all_scenes
            )
            if len(compact_scenes) > 22000:
                compact_scenes = compact_scenes[:11000] + "\n...[MIDDLE OMITTED FOR LENGTH]...\n" + compact_scenes[-10500:]

            critic_prompt = (
                "You are a ruthlessly honest Senior YouTube Producer & Anti-AI-Slop Critic reviewing a full longform Explainer script.\n"
                f"Playlist: {display_name} ({inspired_by} spirit) | Format: {actual_format}\n"
                f"Target Word Range: {min_words}-{max_words} words | Actual Words: {w_total} (~{est_s / 60.0:.1f} min)\n"
                f"Automated Visual/Cliché Audit: {json.dumps(audit, ensure_ascii=False)}\n"
                f"ANTI-SLOP PRINCIPLES:\n{hallmark_skill[:450]}\n{impeccable_skill[:450]}\n\n"
                f"TITLE: {outline_obj.get('final_title_en')}\nHOOK: {outline_obj.get('hook_en')}\n"
                f"FULL SCRIPT DIGEST:\n{compact_scenes}\n\n"
                "Score 0-100 across 5 dimensions (each 0-20):\n"
                "1) hook_strength\n2) originality\n3) playlist_fidelity\n4) anti_ai_slop\n5) visual_renderability_and_variety\n"
                "Also return `weak_chapter_ids`: up to 2 chapter IDs (integers) that most need tightening/upgrading if overall_score < 84.\n"
                "Return ONLY valid JSON:\n"
                '{"overall_score": 88, "breakdown": {"hook_strength": 18, "originality": 18, "playlist_fidelity": 18, "anti_ai_slop": 17, "visual_renderability": 17}, "strengths": ["..."], "issues_to_fix": ["..."], "weak_chapter_ids": [], "verdict": "pass|revise"}'
            )
            res, _ = call_explainer_llm(
                critic_prompt,
                agent_name=f"ExplainerCritic:{episode_code}",
                expect_json=True,
                temperature=0.2,
                max_tokens=1800,
            )
            return res, audit

        critique_obj, audit_obj = _evaluate_script(flat_scenes)
        score = float(critique_obj.get("overall_score") or 0)
        revisions_done = 0
        _log(f"🔎 التقييم الأولي: {score:.0f}/100 ({critique_obj.get('verdict', 'pass')}) | الكلمات: {sum(_word_count(s['narration_en']) for s in flat_scenes)}")

        if score < 84.0 or audit_obj["warnings"]:
            issues = list(critique_obj.get("issues_to_fix") or []) + list(audit_obj["warnings"])
            weak_ids = [int(x) for x in (critique_obj.get("weak_chapter_ids") or []) if int(x) in chapters_scenes]
            for wc_id in (audit_obj.get("warning_chapter_ids") or []):
                if wc_id in chapters_scenes and wc_id not in weak_ids:
                    weak_ids.append(wc_id)
            weak_ids = weak_ids[:2] or [ordered_cids[0]]
            _log(f"🔁 تشغيل مراجعة مستهدفة على الفصول {weak_ids} لمعالجة ملاحظات النقد والتكرار...")
            fb_txt = "\n".join(f"- {it}" for it in issues[:10])
            for wid in weak_ids:
                ch_info = next(c for c in chapters_meta if c["chapter_id"] == wid)
                pos = ordered_cids.index(wid)
                ptail = chapters_scenes[ordered_cids[pos - 1]][-1]["narration_en"] if pos > 0 else ""
                revised_ch = _write_chapter(ch_info, ptail, running_motifs, revision_note=fb_txt)
                chapters_scenes[wid] = revised_ch
                (cache_dir / f"{actual_format}_ch_{wid:02d}.json").write_text(
                    json.dumps(revised_ch, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                time.sleep(1.5)
            flat_scenes = _flatten_and_reindex(chapters_scenes, ordered_cids)
            critique_obj, audit_obj = _evaluate_script(flat_scenes)
            score = float(critique_obj.get("overall_score") or score)
            revisions_done = 1
            _log(f"✨ بعد المراجعة المستهدفة: التقييم {score:.0f}/100.")

        # -------------------------------------------------------------------
        # STEP 4: SAVE ARTIFACTS & UPDATE POSTGRES
        # -------------------------------------------------------------------
        total_words = sum(_word_count(s["narration_en"]) for s in flat_scenes)
        total_sec = sum(int(s["duration_est_sec"]) for s in flat_scenes)
        total_min = round(total_sec / 60.0, 2)

        script_obj: Dict[str, Any] = {
            "episode_code": episode_code,
            "playlist_key": pkey,
            "playlist_name": display_name,
            "format_mode": actual_format,
            "target_minutes_range": [min_min, max_min],
            "target_word_range": [min_words, max_words],
            "actual_word_count": total_words,
            "estimated_total_sec": total_sec,
            "estimated_total_min": total_min,
            "final_title_en": str(outline_obj.get("final_title_en") or ep["title_en"]).strip()[:200],
            "alt_titles_en": outline_obj.get("alt_titles_en") or [],
            "hook_en": str(outline_obj.get("hook_en") or ep.get("hook_en") or "").strip()[:500],
            "description_en": str(outline_obj.get("description_en") or "").strip(),
            "tags_en": outline_obj.get("tags_en") or [],
            "thumbnail_concepts": outline_obj.get("thumbnail_concepts") or [],
            "chapters": chapters_meta,
            "scenes": flat_scenes,
            "visual_variety_audit": audit_obj,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "revisions_done": revisions_done,
        }

        critique_obj["revisions_done"] = revisions_done
        critique_obj["actual_word_count"] = total_words
        critique_obj["estimated_total_min"] = total_min
        critique_obj["visual_variety_audit"] = audit_obj

        script_json_p = ep_out / "episode_script.json"
        script_md_p = ep_out / "episode_script.md"
        critique_json_p = ep_out / "critique_report.json"

        script_json_p.write_text(json.dumps(script_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        critique_json_p.write_text(json.dumps(critique_obj, ensure_ascii=False, indent=2), encoding="utf-8")
        script_md_p.write_text(_render_script_markdown(script_obj, critique_obj), encoding="utf-8")

        rel_script_path = str(script_json_p.relative_to(ROOT))
        final_title = script_obj["final_title_en"]
        final_hook = script_obj["hook_en"]
        note_txt = (
            f"سكريبت طويل جاهز ({actual_format} • {len(flat_scenes)} مشهد • {total_words} كلمة • ~{total_min:.1f} د • نقد {score:.0f}/100)"
        )

        _update_episode_db(
            episode_code,
            title_en=final_title,
            hook_en=final_hook,
            status="script_ready",
            script_path=rel_script_path,
            critic_score=round(score, 1),
            notes=note_txt,
        )
        if ep.get("source_video_id"):
            with get_pool().connection() as conn:
                conn.execute(
                    "UPDATE competitor_videos SET status = 'adapted', updated_at = NOW() WHERE video_id = %s",
                    (ep["source_video_id"],),
                )

        _log(f"🎉 اكتمل {episode_code}: {final_title} ({total_words} كلمة • ~{total_min:.1f} د • {score:.0f}/100)")
        return {
            "episode_code": episode_code,
            "format_mode": actual_format,
            "final_title_en": final_title,
            "chapters_count": len(chapters_meta),
            "scenes_count": len(flat_scenes),
            "actual_word_count": total_words,
            "estimated_total_sec": total_sec,
            "estimated_total_min": total_min,
            "critic_score": score,
            "visual_variety_warnings": audit_obj["warnings"],
            "script_path": rel_script_path,
        }
    except Exception as exc:
        _update_episode_db(episode_code, status="failed", notes=f"خطأ في المرحلة 3 (V2): {str(exc)[:240]}")
        _log(f"❌ فشل عقل Explainer V2: {str(exc)[:260]}")
        raise


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--episode", type=str, default="CUR-ST-002")
    p.add_argument("--format", type=str, default=None, help="single_deep | compilation | standard")
    a = p.parse_args()
    print(json.dumps(run_explainer_brain(a.episode, format_mode=a.format), ensure_ascii=False, indent=2))
