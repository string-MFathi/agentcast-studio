"""Explainer Viral Shorts Agent: Intelligently extracts & stitches 2 high-retention 9:16 Shorts per episode + 2s CTA Outro."""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
from dotenv import load_dotenv
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", override=True)

from src.explainer.explainer_brain import EPISODES_OUT_DIR, call_explainer_llm
from src.explainer.whiteboard_explainer_engine import ACCENT_ORANGE, INK_DARK, PAPER_BG, _draw_explainer_mascot, _load_font
from src.explainer.voice_engine import find_ffmpeg, measure_media_duration, synthesize_english_scene_audio

SW, SH = 1080, 1920


def _locate_episode_video_and_scenes(ep_dir: Path, scenes: List[Dict[str, Any]]) -> Tuple[Optional[Path], Dict[int, Path], Dict[int, Tuple[float, float]]]:
    final_cands = sorted(ep_dir.glob("*_FINAL.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    final_mp4 = final_cands[0] if final_cands else None

    scene_mp4_map: Dict[int, Path] = {}
    for pat in ("drawn_v1_1080p/scene_*/scene_*_1080p.mp4", "drawn_v1_720p/scene_*/scene_*_720p.mp4", "cinematic_*/scene_*.mp4", "**/scene_*_1080p.mp4", "**/scene_*_720p.mp4"):
        for p in sorted(ep_dir.glob(pat)):
            if "_silent" in p.name or "short_" in p.name:
                continue
            digits = [int(x) for x in p.stem.split("_") if x.isdigit()]
            if digits:
                sid = digits[0]
                if sid not in scene_mp4_map:
                    scene_mp4_map[sid] = p

    timeline: Dict[int, Tuple[float, float]] = {}
    cursor = 0.0
    for idx, sc in enumerate(scenes, 1):
        sid = int(sc.get("scene_id") or idx)
        dur = measure_media_duration(scene_mp4_map[sid]) if sid in scene_mp4_map else float(sc.get("duration_est_sec") or 22.0)
        timeline[sid] = (round(cursor, 2), round(cursor + dur, 2))
        cursor += dur
    return final_mp4, scene_mp4_map, timeline


def _plan_two_viral_shorts(
    episode_code: str,
    script: Dict[str, Any],
    timeline: Dict[int, Tuple[float, float]],
    plan_cache_p: Path,
    force: bool = False,
    max_shorts: int = 1,
) -> List[Dict[str, Any]]:
    if not force and plan_cache_p.exists():
        try:
            cached = json.loads(plan_cache_p.read_text(encoding="utf-8"))
            if isinstance(cached, list) and len(cached) >= max_shorts:
                return cached[:max_shorts]
        except Exception:
            pass

    ep_title = str(script.get("final_title_en") or episode_code)
    scenes = script.get("scenes") or []
    catalog_lines = []
    for idx, sc in enumerate(scenes, 1):
        sid = int(sc.get("scene_id") or idx)
        st, en = timeline.get(sid, (0.0, 20.0))
        dur = max(4.0, round(en - st, 1))
        nar = str(sc.get("narration_en") or "").strip()
        catalog_lines.append(f"Scene {sid} (dur={dur}s | chapter='{sc.get('chapter_label', '')}'): {nar}")

    task_line = (
        "TASK: Design EXACTLY 1 flagship, ultra-viral YouTube Short (`short_01`) crafted from the SINGLE strongest jaw-dropping arc of this entire episode.\n"
        if max_shorts == 1
        else f"TASK: Design EXACTLY {max_shorts} distinct, ultra-viral YouTube Shorts (`short_01`..`short_{max_shorts:02d}`) extracted from this episode.\n"
    )
    prompt = (
        "You are an elite Viral YouTube Shorts Editor for 'Explainer'.\n"
        f"Full Episode Title: {ep_title}\n"
        "Below are ALL scenes from the episode with their exact durations in seconds:\n\n"
        + "\n".join(catalog_lines)
        + "\n\n"
        + task_line
        + "RULES FOR VIRAL STITCHING:\n"
        "- Prefer 2 CONSECUTIVE scenes (e.g., Scene 1 -> Scene 2, or Scene 2 -> Scene 3) so the spoken narrative flows smoothly like one continuous mini-story with ZERO jarring topic jumps.\n"
        "- If you stitch non-adjacent clips, Clip 2 MUST be 100% self-contained and MUST NEVER start with dangling references like 'these fractions', 'this trick', 'that paradox', or 'as we saw' unless Clip 1 explicitly introduced them.\n"
        "- Always start each clip at a clean sentence boundary (prefer `start_offset_sec: 0`) and end cleanly at the end of a thought.\n"
        "- Total duration of clips per Short MUST be between 30 and 50 seconds (so adding our 2.2s channel outro keeps it strictly under 58s).\n"
        "- For each clip provide: `scene_id` (int), `start_offset_sec` (>= 0), `end_offset_sec` (<= scene duration), `role` ('hook'|'escalation'|'twist').\n"
        "- Provide `short_title` (punchy English Shorts title <= 62 chars), `top_hook_banner` (3-5 explosive uppercase words), `why_viral` (1 sentence).\n\n"
        'Return ONLY valid JSON: {"shorts": [ {"short_id":"short_01","short_title":"...","top_hook_banner":"...","why_viral":"...","clips":[{"scene_id":1,"start_offset_sec":0,"end_offset_sec":18,"role":"hook"}]} ]}'
    )

    planned: List[Dict[str, Any]] = []
    try:
        res, mod = call_explainer_llm(prompt, agent_name=f"ViralShortsAgent:{episode_code}", expect_json=True, temperature=0.4, max_tokens=2200)
        raw_shorts = (res.get("shorts") if isinstance(res, dict) else None) or []
        print(f"  [OK][ViralShortsAgent] Planned {len(raw_shorts)} viral Shorts via {mod}", flush=True)
        for idx_s, sh in enumerate(raw_shorts[:2], 1):
            if isinstance(sh, dict) and sh.get("clips"):
                sh["short_id"] = f"short_{idx_s:02d}"
                planned.append(sh)
    except Exception as exc:
        print(f"  [WARN][ViralShortsAgent] Fallback clip selection used ({str(exc)[:100]})", flush=True)

    sids = [int(s.get("scene_id") or i) for i, s in enumerate(scenes, 1)]
    while len(planned) < 2 and sids:
        idx_s = len(planned) + 1
        pick_ids = sids[:2] if idx_s == 1 else (sids[len(sids) // 2 : len(sids) // 2 + 2] or sids[-2:])
        clips = []
        for k, sid in enumerate(pick_ids):
            st, en = timeline.get(sid, (0.0, 20.0))
            d = min(20.0, max(8.0, en - st))
            clips.append({"scene_id": sid, "start_offset_sec": 0.0, "end_offset_sec": round(d, 2), "role": "hook" if k == 0 else "twist"})
        planned.append({
            "short_id": f"short_{idx_s:02d}",
            "short_title": f"{ep_title[:48]} — Part {idx_s}",
            "top_hook_banner": "WAIT FOR THE TWIST" if idx_s == 1 else "NOBODY EXPECTED THIS",
            "why_viral": "High-curiosity opening and revelation stitched directly from key scenes.",
            "clips": clips,
        })

    validated: List[Dict[str, Any]] = []
    for idx_s, sh in enumerate(planned[:2], 1):
        clean_clips = []
        total_t = 0.0
        transcript_bits = []
        for c in (sh.get("clips") or [])[:3]:
            sid = int(c.get("scene_id") or sids[0])
            if sid not in timeline:
                sid = sids[0]
            st_abs, en_abs = timeline[sid]
            sc_dur = max(3.0, en_abs - st_abs)
            s_off = max(0.0, min(sc_dur - 2.5, float(c.get("start_offset_sec") or 0.0)))
            e_off = max(s_off + 2.5, min(sc_dur, float(c.get("end_offset_sec") or sc_dur)))
            seg_d = e_off - s_off
            if total_t + seg_d > 50.0:
                seg_d = max(0.0, 50.0 - total_t)
                e_off = s_off + seg_d
            if seg_d >= 2.5:
                clean_clips.append({
                    "scene_id": sid,
                    "start_offset_sec": round(s_off, 2),
                    "end_offset_sec": round(e_off, 2),
                    "abs_start_sec": round(st_abs + s_off, 2),
                    "abs_end_sec": round(st_abs + e_off, 2),
                    "duration_sec": round(seg_d, 2),
                    "role": str(c.get("role") or "clip"),
                })
                total_t += seg_d
                sc_obj = next((x for x in scenes if int(x.get("scene_id") or 0) == sid), None)
                if sc_obj:
                    transcript_bits.append(str(sc_obj.get("narration_en") or "")[:220])
        if not clean_clips:
            sid = sids[0]
            st_abs, en_abs = timeline[sid]
            d = min(22.0, max(5.0, en_abs - st_abs))
            clean_clips.append({"scene_id": sid, "start_offset_sec": 0.0, "end_offset_sec": d, "abs_start_sec": st_abs, "abs_end_sec": st_abs + d, "duration_sec": d, "role": "hook"})
        validated.append({
            "short_id": f"short_{idx_s:02d}",
            "short_title": str(sh.get("short_title") or ep_title)[:68],
            "top_hook_banner": str(sh.get("top_hook_banner") or "WATCH TILL THE END").upper()[:38],
            "why_viral": str(sh.get("why_viral") or "").strip(),
            "clips": clean_clips,
            "transcript_preview": " ... ".join(transcript_bits),
        })

    plan_cache_p.parent.mkdir(parents=True, exist_ok=True)
    plan_cache_p.write_text(json.dumps(validated, ensure_ascii=False, indent=2), encoding="utf-8")
    return validated


def _ffmpeg_has_ass_filter(ffmpeg_bin: str) -> bool:
    try:
        res = subprocess.run([ffmpeg_bin, "-hide_banner", "-filters"], text=True, capture_output=True, timeout=8)
        out = (res.stdout or "") + (res.stderr or "")
        return bool(re.search(r"\bass\b", out))
    except Exception:
        return False


def _fmt_ass_time(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    cs = int(round((sec - int(sec)) * 100))
    if cs >= 100:
        cs = 99
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def _build_segment_ass_captions(
    ep_dir: Optional[Path],
    scenes: Optional[List[Dict[str, Any]]],
    scene_id: int,
    ss: float,
    dur: float,
    pkey: str,
    out_ass: Path,
) -> Optional[Path]:
    """Builds bold, mobile-first 3-4 word ASS captions synced to the segment audio."""
    words_timed: List[Tuple[float, float, str]] = []

    # 1) Try exact cached word-boundary timings produced by voice_engine
    if ep_dir is not None:
        cand_files: List[Path] = []
        for pat in (
            f"drawn_v1_1080p/scene_{scene_id:02d}/*.timings.json",
            f"drawn_v1_720p/scene_{scene_id:02d}/*.timings.json",
            f"**/scene_{scene_id:02d}*.timings.json",
        ):
            cand_files.extend(sorted(ep_dir.glob(pat)))
        for tp in cand_files:
            try:
                raw = json.loads(tp.read_text(encoding="utf-8"))
                if isinstance(raw, list) and raw:
                    for item in raw:
                        st = float(item.get("start", 0.0))
                        en = float(item.get("end", st + 0.25))
                        w = str(item.get("text") or "").strip()
                        if w and en > ss + 0.05 and st < ss + dur - 0.05:
                            words_timed.append((max(0.0, st - ss), min(dur, en - ss), w))
                    if words_timed:
                        break
            except Exception:
                continue

    # 2) Fallback: proportional word timing from scene narration_en
    if not words_timed and scenes:
        sc = next((x for x in scenes if int(x.get("scene_id") or 0) == scene_id), None)
        if sc:
            nar = re.sub(r"\s+", " ", str(sc.get("narration_en") or "").replace("*", "").strip())
            all_w = [w for w in nar.split() if w.strip()]
            sc_dur = max(dur + ss, float(sc.get("duration_est_sec") or (dur + ss)))
            if all_w:
                weights = [max(2, len(re.sub(r"[^A-Za-z0-9]", "", w))) for w in all_w]
                tot_w = float(sum(weights)) or 1.0
                t = 0.0
                for w, wt in zip(all_w, weights):
                    wd = sc_dur * (wt / tot_w)
                    if t + wd > ss + 0.05 and t < ss + dur - 0.05:
                        words_timed.append((max(0.0, t - ss), min(dur, (t + wd) - ss), w))
                    t += wd

    if not words_timed:
        return None

    # Group into punchy 3-4 word mobile caption chunks
    chunks: List[Tuple[float, float, str]] = []
    i = 0
    while i < len(words_timed):
        grp = words_timed[i : i + 4]
        # Break early on sentence-ending punctuation
        for k in range(len(grp) - 1):
            if grp[k][2].endswith((".", "!", "?")):
                grp = grp[: k + 1]
                break
        st = grp[0][0]
        en = max(st + 0.35, grp[-1][1])
        txt_line = " ".join(x[2] for x in grp).replace("{", "(").replace("}", ")").replace("\\", "")
        chunks.append((st, en, txt_line))
        i += len(grp)

    is_drawn = (pkey == "drawn_simply")
    # ASS colors are &HAABBGGRR
    primary_c = "&H00201612" if is_drawn else "&H00FFFFFF"
    outline_c = "&H00E5F6FF" if is_drawn else "&H00120B07"
    back_c = "&H90000000" if not is_drawn else "&H00000000"
    border_style = 1
    outline_w = 5 if is_drawn else 6

    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {SW}\n"
        f"PlayResY: {SH}\n"
        "WrapStyle: 2\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Cap,Arial Black,56,{primary_c},&H00007AFF,{outline_c},{back_c},-1,0,0,0,100,100,0,0,{border_style},{outline_w},2,2,72,72,410,1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    ev_lines = [
        f"Dialogue: 0,{_fmt_ass_time(st)},{_fmt_ass_time(en)},Cap,,0,0,0,,{line}"
        for st, en, line in chunks
    ]
    out_ass.parent.mkdir(parents=True, exist_ok=True)
    out_ass.write_text(header + "\n".join(ev_lines) + "\n", encoding="utf-8")
    return out_ass


def _make_short_frame_overlay(pkey: str, hook_banner: str, ep_title: str, out_png: Path) -> Path:
    img = Image.new("RGBA", (SW, SH), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    f_hook = _load_font(66 if len(hook_banner) <= 20 else 54, "bold")
    f_brand = _load_font(34, "bold")
    f_sub = _load_font(28, "body")

    is_drawn = (pkey == "drawn_simply")
    words = hook_banner.split()
    lines: List[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if (draw.textbbox((0, 0), cand, font=f_hook)[2]) <= SW - 120:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    lines = lines[:2]

    y_top = 185
    for idx_l, ln in enumerate(lines):
        bb = draw.textbbox((0, 0), ln, font=f_hook)
        lw, lh = bb[2] - bb[0], bb[3] - bb[1]
        px, py = 38, 18
        rx0, ry0 = int(SW * 0.5 - lw * 0.5 - px), int(y_top - py)
        rx1, ry1 = int(SW * 0.5 + lw * 0.5 + px), int(y_top + lh + py)
        if is_drawn:
            bg_c = (255, 122, 0, 250) if idx_l == 0 else (22, 27, 38, 250)
            fg_c = (255, 255, 255, 255)
        else:
            bg_c = (7, 27, 44, 240) if idx_l == 0 else (46, 230, 197, 250)
            fg_c = (255, 255, 255, 255) if idx_l == 0 else (7, 27, 44, 255)
        draw.rounded_rectangle((rx0, ry0, rx1, ry1), radius=24, fill=bg_c)
        draw.text((int(SW * 0.5 - lw * 0.5), int(y_top - bb[1])), ln, font=f_hook, fill=fg_c)
        y_top += lh + 48

    # Subtle framing border around the enlarged drawn video box
    if is_drawn:
        draw.rounded_rectangle((18, 466, SW - 18, 1220), radius=26, outline=(22, 27, 38, 95), width=4)

    # Clean bottom brand bar (leaving room above it at y=1260..1530 for big dynamic captions)
    tag = "EXPLAINER  •  FULL VIDEO ON CHANNEL"
    bb = draw.textbbox((0, 0), tag, font=f_brand)
    lw = bb[2] - bb[0]
    tag_col = (22, 27, 38, 235) if is_drawn else (46, 230, 197, 240)
    draw.text((int(SW * 0.5 - lw * 0.5), SH - 280), tag, font=f_brand, fill=tag_col)

    ep_short = ep_title[:46] + ("..." if len(ep_title) > 46 else "")
    bb2 = draw.textbbox((0, 0), ep_short, font=f_sub)
    lw2 = bb2[2] - bb2[0]
    sub_col = (94, 107, 128, 225) if is_drawn else (230, 240, 250, 220)
    draw.text((int(SW * 0.5 - lw2 * 0.5), SH - 226), ep_short, font=f_sub, fill=sub_col)

    out_png.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_png, format="PNG")
    return out_png


def _build_two_second_cta_outro(pkey: str, out_mp4: Path, work_dir: Path, ffmpeg_bin: str) -> Path:
    if out_mp4.exists() and out_mp4.stat().st_size > 20000:
        return out_mp4

    cta_mp3 = work_dir / f"_cta_outro_{pkey}.mp3"
    _, dur = synthesize_english_scene_audio("Watch the full video now on Explainer!", cta_mp3, playlist_key=pkey)
    dur = max(2.0, min(2.8, dur + 0.15))

    is_drawn = (pkey == "drawn_simply")
    if is_drawn:
        canvas = np.full((SH, SW, 3), PAPER_BG, dtype=np.uint8)
        _draw_explainer_mascot(canvas, SW * 0.5, SH * 0.36, 2.35, "warm_inspired", 0.0, 0)
        pil = Image.fromarray(canvas, mode="RGB")
        main_col, sub_col, pill_bg, pill_fg = INK_DARK, (94, 107, 128), ACCENT_ORANGE, (255, 255, 255)
    else:
        arr = np.zeros((SH, SW, 3), dtype=np.float32)
        arr[:, :, 0], arr[:, :, 1], arr[:, :, 2] = 7, 27, 44
        yy, xx = np.mgrid[0:SH, 0:SW].astype(np.float32)
        d = np.sqrt(((xx - SW * 0.5) / 520.0) ** 2 + ((yy - SH * 0.45) / 520.0) ** 2)
        g = np.exp(-d * 1.6)
        arr[:, :, 1] += g * 85
        arr[:, :, 2] += g * 95
        pil = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        main_col, sub_col, pill_bg, pill_fg = (255, 255, 255), (185, 215, 230), (46, 230, 197), (7, 27, 44)

    draw = ImageDraw.Draw(pil)
    f_big = _load_font(88, "bold")
    f_med = _load_font(54, "bold")
    f_pill = _load_font(48, "bold")

    for txt, y_pos, fnt, col in (("FULL VIDEO", 960, f_big, main_col), ("ON OUR CHANNEL", 1078, f_med, sub_col)):
        bb = draw.textbbox((0, 0), txt, font=fnt)
        lw = bb[2] - bb[0]
        draw.text((int(SW * 0.5 - lw * 0.5), y_pos - bb[1]), txt, font=fnt, fill=col)

    # Clean CTA pill with vector play icon (ZERO broken Unicode glyph boxes!)
    t3 = "EXPLAINER"
    bb3 = draw.textbbox((0, 0), t3, font=f_pill)
    lw3, lh3 = bb3[2] - bb3[0], bb3[3] - bb3[1]
    icon_gap = 42
    total_w = lw3 + icon_gap
    px0 = int(SW * 0.5 - total_w * 0.5 - 58)
    px1 = int(SW * 0.5 + total_w * 0.5 + 58)
    py0, py1 = 1190, 1190 + lh3 + 46
    draw.rounded_rectangle((px0, py0, px1, py1), radius=36, fill=pill_bg)
    tx = int(SW * 0.5 - total_w * 0.5)
    draw.text((tx, 1213 - bb3[1]), t3, font=f_pill, fill=pill_fg)
    # Crisp vector right-play triangle
    tri_x = tx + lw3 + 18
    tri_cy = (py0 + py1) // 2
    draw.polygon([(tri_x, tri_cy - 15), (tri_x, tri_cy + 15), (tri_x + 24, tri_cy)], fill=pill_fg)

    cta_jpg = work_dir / f"_cta_outro_{pkey}.jpg"
    pil.save(cta_jpg, format="JPEG", quality=93)

    cmd = [
        ffmpeg_bin, "-y",
        "-loop", "1", "-t", f"{dur:.2f}", "-i", str(cta_jpg),
        "-i", str(cta_mp3),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "24", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-shortest", "-movflags", "+faststart",
        str(out_mp4),
    ]
    res = subprocess.run(cmd, text=True, encoding="utf-8", errors="replace", capture_output=True)
    if res.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"CTA outro build failed: {(res.stderr or '')[-240:]}")
    return out_mp4


def _render_single_viral_short(
    short_plan: Dict[str, Any],
    pkey: str,
    ep_title: str,
    final_mp4: Optional[Path],
    scene_mp4_map: Dict[int, Path],
    out_mp4: Path,
    work_dir: Path,
    ffmpeg_bin: str,
    ep_dir: Optional[Path] = None,
    scenes: Optional[List[Dict[str, Any]]] = None,
) -> Path:
    sid_tag = short_plan["short_id"]
    overlay_png = _make_short_frame_overlay(pkey, short_plan["top_hook_banner"], ep_title, work_dir / f"{sid_tag}_overlay.png")
    cta_mp4_path = work_dir / f"_cta_outro_{pkey}.mp4"
    cta_mp4_path.unlink(missing_ok=True)
    cta_mp4 = _build_two_second_cta_outro(pkey, cta_mp4_path, work_dir, ffmpeg_bin)

    has_ass = _ffmpeg_has_ass_filter(ffmpeg_bin)
    seg_files: List[Path] = []
    is_drawn = (pkey == "drawn_simply")

    for idx_c, c in enumerate(short_plan["clips"], 1):
        sc_id = int(c["scene_id"])
        if sc_id in scene_mp4_map:
            src = scene_mp4_map[sc_id]
            ss = float(c["start_offset_sec"])
            dur = float(c["duration_sec"])
        elif final_mp4 is not None:
            src = final_mp4
            ss = float(c["abs_start_sec"])
            dur = float(c["duration_sec"])
        else:
            raise FileNotFoundError("لا يوجد ملف فيديو مصدري لقص الشورت منه.")

        ass_filter = ""
        if has_ass:
            ass_p = _build_segment_ass_captions(
                ep_dir, scenes, sc_id, ss, dur, pkey, work_dir / f"{sid_tag}_seg_{idx_c:02d}.ass"
            )
            if ass_p is not None and ass_p.exists():
                try:
                    rel_ass = ass_p.resolve().relative_to(ROOT.resolve()).as_posix()
                except Exception:
                    rel_ass = ass_p.resolve().as_posix()
                rel_ass_esc = rel_ass.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
                ass_filter = f",ass='{rel_ass_esc}'"

        seg_out = work_dir / f"{sid_tag}_seg_{idx_c:02d}.mp4"
        if is_drawn:
            # Smart center crop trims empty side margins & tiny baked-in 16:9 bottom subtitles -> huge crisp mobile whiteboard!
            fc = (
                f"color=c=0xFFF6E5:s={SW}x{SH}:r=24[bg];"
                f"[0:v]crop=iw*0.76:ih*0.84:(iw-iw*0.76)/2:ih*0.03,scale=1036:746:flags=lanczos[fg];"
                f"[bg][fg]overlay=(W-w)/2:470:shortest=1[comp];"
                f"[comp][1:v]overlay=0:0{ass_filter}[vout]"
            )
        else:
            # Enlarged punchy 4:3 cinematic window over dark-blurred 9:16 backdrop + big mobile captions
            fc = (
                f"[0:v]scale={SW}:{SH}:force_original_aspect_ratio=increase,crop={SW}:{SH},gblur=sigma=26,eq=brightness=-0.22:saturation=1.25[bg];"
                f"[0:v]crop=iw*0.72:ih:(iw-iw*0.72)/2:0,scale={SW}:-2:flags=lanczos[fg];"
                f"[bg][fg]overlay=0:450[comp];"
                f"[comp][1:v]overlay=0:0{ass_filter}[vout]"
            )

        cmd = [
            ffmpeg_bin, "-y",
            "-ss", f"{ss:.2f}", "-t", f"{dur:.2f}", "-i", str(src),
            "-i", str(overlay_png),
            "-filter_complex", fc,
            "-map", "[vout]", "-map", "0:a:0?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "24", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            "-movflags", "+faststart",
            str(seg_out),
        ]
        res = subprocess.run(cmd, text=True, encoding="utf-8", errors="replace", capture_output=True)
        if res.returncode != 0 or not seg_out.exists():
            raise RuntimeError(f"Short segment {idx_c} failed: {(res.stderr or '')[-260:]}")
        seg_files.append(seg_out)

    seg_files.append(cta_mp4)
    concat_txt = work_dir / f"{sid_tag}_concat.txt"
    concat_txt.write_text("\n".join(f"file '{p.resolve().as_posix()}'" for p in seg_files) + "\n", encoding="utf-8")

    cmd_cat = [
        ffmpeg_bin, "-y",
        "-f", "concat", "-safe", "0", "-i", str(concat_txt),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", "24", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
        "-movflags", "+faststart",
        str(out_mp4),
    ]
    res_c = subprocess.run(cmd_cat, text=True, encoding="utf-8", errors="replace", capture_output=True)
    if res_c.returncode != 0 or not out_mp4.exists():
        raise RuntimeError(f"Short concat failed: {(res_c.stderr or '')[-260:]}")
    return out_mp4


def generate_explainer_viral_shorts(
    episode_code: str,
    log_cb: Optional[Callable[[str], None]] = None,
    force: bool = False,
    max_shorts: int = 1,
) -> Dict[str, Any]:
    def _log(msg: str) -> None:
        if log_cb:
            log_cb(msg)
        print(f"[ViralShorts:{episode_code}] {msg}", flush=True)

    ep_dir = EPISODES_OUT_DIR / episode_code
    script_p = ep_dir / "episode_script.json"
    if not script_p.exists():
        raise FileNotFoundError(f"Episode script not found for {episode_code}.")

    script = json.loads(script_p.read_text(encoding="utf-8"))
    pkey = str(script.get("playlist_key") or "strange_but_true")
    ep_title = str(script.get("final_title_en") or episode_code)
    scenes = script.get("scenes") or []

    final_mp4, scene_mp4_map, timeline = _locate_episode_video_and_scenes(ep_dir, scenes)
    if not final_mp4 and not scene_mp4_map:
        raise FileNotFoundError(f"يجب رندر الفيديو الكامل للحلقة {episode_code} أولاً قبل استخراج الشورتس.")

    shorts_dir = ep_dir / "shorts"
    work_dir = shorts_dir / "_work"
    work_dir.mkdir(parents=True, exist_ok=True)

    _log(f"✂️ إيجنت الشورتس يحلل الحلقة لاختيار وتجميع أقوى {max_shorts} شورت فيرال من أروع لحظات الفيديو...")
    plans = _plan_two_viral_shorts(episode_code, script, timeline, shorts_dir / "shorts_plan.json", force=force, max_shorts=max_shorts)[:max_shorts]
    ffmpeg_bin = find_ffmpeg()

    built_shorts: List[Dict[str, Any]] = []
    for sh in plans:
        sid = sh["short_id"]
        out_mp4 = shorts_dir / f"{episode_code}_{sid}_viral_9x16.mp4"
        if force and out_mp4.exists():
            out_mp4.unlink(missing_ok=True)
        if not out_mp4.exists() or out_mp4.stat().st_size < 30000:
            _log(f"🎬 تجميع {sid}: {sh['short_title']} ({len(sh['clips'])} مقاطع + خاتمة 2ث)...")
            _render_single_viral_short(sh, pkey, ep_title, final_mp4, scene_mp4_map, out_mp4, work_dir, ffmpeg_bin, ep_dir=ep_dir, scenes=scenes)
        dur = round(measure_media_duration(out_mp4), 1)
        size_mb = round(out_mp4.stat().st_size / (1024 * 1024), 2)
        built_shorts.append({
            **sh,
            "path": str(out_mp4.relative_to(ROOT)),
            "file_name": out_mp4.name,
            "duration_sec": dur,
            "size_mb": size_mb,
        })

    manifest = {
        "episode_code": episode_code,
        "playlist_key": pkey,
        "shorts": built_shorts,
    }
    (shorts_dir / "shorts_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    _log(f"✅ تم إنتاج {len(built_shorts)} شورت فيرال جاهزين للنشر.")
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--episode", required=True)
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()
    print(json.dumps(generate_explainer_viral_shorts(args.episode, force=args.force), ensure_ascii=False, indent=2))
