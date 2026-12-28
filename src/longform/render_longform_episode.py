"""16:9 (1920x1080) Production Documentary Renderer — Green Identity + Semantic Curated Matcher."""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.longform.doc_html_engine import (
    render_doc_cinema_hud,
    render_doc_news_highlight,
    render_doc_quote_card,
    render_doc_quote_video_overlay,
    render_doc_season_card,
    render_doc_stats_card,
    render_doc_title_intro,
)
from src.longform.longform_voice_engine import probe_duration, synth_documentary_scene_voice

ROSTER_PATH = Path("config/series_roster.json")
OUT_ROOT = Path("output/longform")
MUSIC_DIR = Path("assets/music_library")


def _bin(name: str) -> str:
    lb = Path("bin") / name
    return str(lb.resolve()) if lb.exists() else (shutil.which(name) or name)


def _ensure_doc_music() -> Optional[Path]:
    MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    bed = MUSIC_DIR / "doc_story_piano_bed.m4a"
    if bed.exists() and bed.stat().st_size > 25000:
        return bed
    existing = sorted(list(MUSIC_DIR.glob("*.m4a")) + list(MUSIC_DIR.glob("*.mp3")))
    return existing[0] if existing else None


class SemanticMediaMatcher:
    """Selects verified full atomic clips and era-accurate photos matching each scene's narrative intent."""
    def __init__(self, ep_dir: Path):
        cat_p = ep_dir / "verified_media_catalog.json"
        if not cat_p.exists():
            raise FileNotFoundError(
                f"ملف الكتالوج البصري المتحقّق غير موجود: {cat_p}\n"
                "👉 شغّل أولاً: python src/longform/visual_curator_agent.py --episode 1"
            )
        cat = json.loads(cat_p.read_text(encoding="utf-8"))
        clips = [c for c in (cat.get("verified_clips") or []) if Path(c["path"]).exists()]
        photos = [p for p in (cat.get("verified_photos") or []) if Path(p["path"]).exists()]

        # Respect Director's manual exclusions from review_board.html if approved_media.json exists
        app_p = ep_dir / "approved_media.json"
        if app_p.exists():
            app = json.loads(app_p.read_text(encoding="utf-8"))
            ok_v = set(app.get("approved_clip_ids") or [])
            ok_p = set(app.get("approved_photo_ids") or [])
            if ok_v:
                clips = [c for c in clips if c["clip_id"] in ok_v]
            if ok_p:
                photos = [p for p in photos if p["photo_id"] in ok_p]
            print(f"   ✅ تم تفعيل اختيارات المخرج من approved_media.json ({len(clips)} فيديو | {len(photos)} صورة)")

        self.clips = clips
        self.photos = photos
        self.clip_use_counts: Dict[str, int] = {c["clip_id"]: 0 for c in clips}
        self.photo_use_counts: Dict[str, int] = {p["photo_id"]: 0 for p in photos}

    def pick_clip(self, preferred_tags: List[str]) -> Optional[Dict[str, Any]]:
        if not self.clips:
            return None
        # Score by: least used first, then tag match priority, then confidence
        def score(c: Dict[str, Any]):
            tag = str(c.get("semantic_tag") or "")
            tag_rank = preferred_tags.index(tag) if tag in preferred_tags else len(preferred_tags) + 1
            return (self.clip_use_counts.get(c["clip_id"], 0), tag_rank, -float(c.get("confidence") or 0.0))

        chosen = sorted(self.clips, key=score)[0]
        self.clip_use_counts[chosen["clip_id"]] = self.clip_use_counts.get(chosen["clip_id"], 0) + 1
        return chosen

    def pick_photo(self, preferred_tags: List[str]) -> Optional[Path]:
        if not self.photos:
            return None
        def score(p: Dict[str, Any]):
            tag = str(p.get("semantic_tag") or "")
            tag_rank = preferred_tags.index(tag) if tag in preferred_tags else len(preferred_tags) + 1
            return (self.photo_use_counts.get(p["photo_id"], 0), tag_rank, -float(p.get("confidence") or 0.0))

        chosen = sorted(self.photos, key=score)[0]
        self.photo_use_counts[chosen["photo_id"]] = self.photo_use_counts.get(chosen["photo_id"], 0) + 1
        return Path(chosen["path"])


def _preferred_tags_for_scene(sc: Dict[str, Any]) -> Tuple[List[str], List[str]]:
    tpl = str(sc.get("visual_template") or "").lower()
    pref = str(sc.get("preferred_media_tag") or "").lower()
    sec = str(sc.get("section") or "")
    vo = str(sc.get("voiceover_eg") or "")

    # Video tag preference
    if pref in ("complete_goal", "vintage_match_action", "tv_interview_older", "archive_documentary_broll"):
        v_tags = [pref, "vintage_match_action", "complete_goal", "archive_documentary_broll", "tv_interview_older"]
    elif tpl == "quote_card" or any(k in sec + vo for k in ("التعليق", "الإدارة", "اعتزال", "حوار", "الإرث")):
        v_tags = ["tv_interview_older", "archive_documentary_broll", "vintage_match_action", "complete_goal"]
    else:
        v_tags = ["complete_goal", "vintage_match_action", "archive_documentary_broll", "tv_interview_older"]

    # Photo tag preference (STRICT: Season cards / young era never pick older TV interview photos if playing era exists!)
    if tpl == "season_card" or any(k in sec for k in ("موسم", "النشأة", "بداية", "الطريق")):
        p_tags = ["playing_era_portrait", "team_photo", "vintage_match_action", "archive_documentary_broll"]
    else:
        p_tags = ["playing_era_portrait", "team_photo", "tv_interview_older", "archive_documentary_broll"]

    return v_tags, p_tags


def _render_silent_card_shot(ffmpeg: str, card_png: Path, dur: float, out_mp4: Path, zoom_in: bool = True) -> Path:
    frames = max(15, int(round(dur * 30)))
    if zoom_in:
        zp = f"zoompan=z='min(1.045,1.0+0.045*on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps=30"
    else:
        zp = f"zoompan=z='max(1.0,1.045-0.045*on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps=30"
    subprocess.run(
        [
            ffmpeg, "-y", "-loop", "1", "-t", f"{dur:.2f}", "-i", str(card_png),
            "-vf", f"scale=2048:1152:flags=lanczos,{zp},setsar=1,format=yuv420p",
            "-an", "-t", f"{dur:.2f}",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-video_track_timescale", "30000",
            str(out_mp4),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=110,
    )
    return out_mp4


def _render_silent_photo_hud_shot(ffmpeg: str, photo_p: Path, hud_png: Path, dur: float, out_mp4: Path) -> Path:
    frames = max(15, int(round(dur * 30)))
    fc = (
        f"[0:v]scale=2112:1188:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop=2112:1188,eq=contrast=1.06:saturation=0.95:brightness=-0.03,"
        f"zoompan=z='min(1.08,1.0+0.08*on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps=30,setsar=1[bg];"
        f"[1:v]format=rgba[hud];"
        f"[bg][hud]overlay=0:0:format=auto,format=yuv420p[vout]"
    )
    subprocess.run(
        [
            ffmpeg, "-y", "-loop", "1", "-t", f"{dur:.2f}", "-i", str(photo_p),
            "-loop", "1", "-t", f"{dur:.2f}", "-i", str(hud_png),
            "-filter_complex", fc, "-map", "[vout]", "-an", "-t", f"{dur:.2f}",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-video_track_timescale", "30000",
            str(out_mp4),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=110,
    )
    return out_mp4


def _render_full_atomic_clip_shot(ffmpeg: str, clip_mp4: Path, dur: float, overlay_png: Path, out_mp4: Path) -> Path:
    """Plays the verified atomic clip cleanly from 0.0 to its natural full duration with top-corner logo blur + Green HUD."""
    fc = (
        f"[0:v]setpts=PTS-STARTPTS,"
        f"crop=iw:trunc(ih*0.88/2)*2:0:trunc(ih*0.05/2)*2,"
        f"scale=1920:1080:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop=1920:1080,eq=contrast=1.06:saturation=1.06:brightness=-0.02,fps=30,setsar=1,split=3[base][tl][tr];"
        f"[tl]crop=220:96:16:16,boxblur=14:2[tlb];"
        f"[tr]crop=220:96:1684:16,boxblur=14:2[trb];"
        f"[base][tlb]overlay=16:16[b1];"
        f"[b1][trb]overlay=1684:16[clean];"
        f"[1:v]format=rgba[hud];"
        f"[clean][hud]overlay=0:0:shortest=1:format=auto,format=yuv420p[vout]"
    )
    subprocess.run(
        [
            ffmpeg, "-y",
            "-stream_loop", "-1", "-i", str(clip_mp4),
            "-loop", "1", "-t", f"{dur:.2f}", "-i", str(overlay_png),
            "-filter_complex", fc, "-map", "[vout]", "-an", "-t", f"{dur:.2f}",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-video_track_timescale", "30000",
            str(out_mp4),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
    )
    return out_mp4


def _compose_scene(ffmpeg: str, shot_mp4s: List[Path], audio_wav: Path, seg_dur: float, out_mp4: Path, add_edge_fades: bool) -> Path:
    concat_list = out_mp4.with_suffix(".concat.txt")
    concat_list.write_text("\n".join(f"file '{p.resolve()}'" for p in shot_mp4s) + "\n", encoding="utf-8")
    v_fade = f",fade=t=in:st=0:d=0.22,fade=t=out:st={max(0.5, seg_dur - 0.25):.2f}:d=0.22" if add_edge_fades else ""
    subprocess.run(
        [
            ffmpeg, "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_list),
            "-i", str(audio_wav),
            "-filter_complex",
            f"[0:v]fps=30{v_fade},format=yuv420p[vout];"
            f"[1:a]apad=whole_dur={seg_dur:.2f},atrim=0:{seg_dur:.2f},aresample=44100,aformat=channel_layouts=stereo[aout]",
            "-map", "[vout]", "-map", "[aout]",
            "-t", f"{seg_dur:.2f}",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-video_track_timescale", "30000",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            str(out_mp4),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=160,
    )
    concat_list.unlink(missing_ok=True)
    return out_mp4


def render_episode(episode_num: int, pilot_only: bool = False, use_vc: bool = False, voice_name: str = "Charon") -> Path:
    ffmpeg = _bin("ffmpeg")
    roster = json.loads(ROSTER_PATH.read_text(encoding="utf-8"))
    legend = next((x for x in roster["legends"] if int(x["ep"]) == episode_num), None)
    if not legend:
        raise ValueError(f"لا توجد حلقة برقم {episode_num}.")

    ep_dir = OUT_ROOT / legend["slug"]
    script_path = ep_dir / ("pilot_60s_script.json" if pilot_only else "episode_script.json")
    if not script_path.exists():
        raise FileNotFoundError(f"ملف السكريبت غير موجود: {script_path}")

    script = json.loads(script_path.read_text(encoding="utf-8"))
    scenes = script.get("scenes") or []
    ep_title = str(script.get("episode_title") or f"{legend['name_ar']} ({legend['nickname']})")

    matcher = SemanticMediaMatcher(ep_dir)
    voice_cache_dir = ep_dir / "_voice_cache"
    voice_cache_dir.mkdir(parents=True, exist_ok=True)

    work_dir = ep_dir / ("_work_pilot_green" if pilot_only else "_work_full_production")
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    out_name = f"pilot_60s_{legend['slug']}_CURATED_GREEN.mp4" if pilot_only else f"EP{legend['ep']:02d}_{legend['slug']}_PRODUCTION_FINAL.mp4"
    out_mp4 = ep_dir / out_name

    mode_lbl = "الدقيقة التجريبية المعتمدة (هوية خضراء + لقطات متحقّقة)" if pilot_only else "الحلقة الإنتاجية الكاملة (1920×1080)"
    print(f"🎬 [{mode_lbl}] الحلقة #{legend['ep']}: {legend['name_ar']} — {len(scenes)} مشاهد")

    # 1) Synthesize / Reuse cached Egyptian Arabic voiceover (1.25x Gemini Native TTS)
    print("🎙️ 1/3 جاري تجهيز التعليق الصوتي بالعامية المصرية الرصينة (مع الكاش الذكي • سرعة 1.25x)...")
    wav_files: List[Path] = []
    seg_durs: List[float] = []
    for idx, sc in enumerate(scenes, 1):
        vo_text = str(sc.get("voiceover_eg") or "").strip()
        h = hashlib.md5(f"{vo_text}|{voice_name}|{use_vc}|1.25x".encode("utf-8")).hexdigest()[:12]
        cached_wav = voice_cache_dir / f"vo_{h}.wav"
        if cached_wav.exists() and cached_wav.stat().st_size > 8000:
            dur = probe_duration(cached_wav)
            eng = "Cached Gemini TTS (1.25x)"
        else:
            _, dur, eng = synth_documentary_scene_voice(vo_text, cached_wav, use_colab_vc=use_vc, voice_name=voice_name)
            time.sleep(1.3)
        wav_files.append(cached_wav)
        pad = 1.15 if idx == len(scenes) else 0.45
        seg_durs.append(round(dur + pad, 2))
        print(f"   ✅ مشهد {idx:02d}/{len(scenes)} ({dur:.1f}s | {eng}): {vo_text[:54]}...")

    # 2) Semantic Event-Driven Visual Assembly (plays complete atomic clips, zero arbitrary 4s chops)
    print("🎨 2/3 جاري بناء المشاهد بالهوية الخضراء ومطابقة كل لقطة كاملة مع نصها...")
    seg_mp4s: List[Path] = []
    use_concat_mode = len(scenes) > 8
    total_vid_s, total_card_s = 0.0, 0.0

    for idx, (sc, wav_p, sdur) in enumerate(zip(scenes, wav_files, seg_durs), 1):
        tpl = str(sc.get("visual_template") or "archival_clip").strip().lower()
        section = str(sc.get("section") or f"مشهد {idx}")
        on_screen = str(sc.get("on_screen_text") or section).strip()
        v_tags, p_tags = _preferred_tags_for_scene(sc)
        photo_p = matcher.pick_photo(p_tags)

        shots: List[Path] = []
        remaining = sdur

        # Render punchy Green Identity Card for card-based scenes (5–7s on full episodes, 3–4s on pilot)
        card_png: Optional[Path] = None
        card_dur = 0.0
        if tpl == "title_intro":
            card_png = render_doc_title_intro(
                work_dir / f"s{idx:02d}_card.png",
                legend_name=legend["name_ar"], nickname=legend["nickname"],
                episode_title=ep_title, photo_path=photo_p, ep_num=int(legend["ep"]),
            )
            card_dur = min(5.5 if not pilot_only else 3.2, sdur * 0.45)
        elif tpl == "news_highlight":
            card_png = render_doc_news_highlight(
                work_dir / f"s{idx:02d}_card.png",
                section=section, highlight_sentence=on_screen,
                body_context=str(sc.get("voiceover_eg") or ""), photo_path=photo_p,
            )
            card_dur = min(6.5 if not pilot_only else 3.6, sdur * 0.42)
        elif tpl == "season_card":
            meta = sc.get("season_card_meta") or {}
            card_png = render_doc_season_card(
                work_dir / f"s{idx:02d}_card.png",
                year_label=str(meta.get("year") or legend["era"]),
                club_name=str(meta.get("club") or "الأخبار التقنية"),
                trophies_text=str(meta.get("trophies") or "بطولات غرفة الأخبار"),
                headline=on_screen, photo_path=photo_p,
            )
            card_dur = min(6.5 if not pilot_only else 3.8, sdur * 0.45)
        elif tpl == "stats_card":
            raw_rows = sc.get("stats_rows") or []
            parsed_rows = [(str(r[0]), str(r[1])) for r in raw_rows if isinstance(r, list) and len(r) >= 2]
            card_png = render_doc_stats_card(
                work_dir / f"s{idx:02d}_card.png",
                section=section, headline=on_screen, stats_rows=parsed_rows, photo_path=photo_p,
            )
            card_dur = min(8.0, sdur * 0.55)

        if card_png and card_dur >= 2.2:
            c_mp4 = work_dir / f"s{idx:02d}_shot00_card.mp4"
            _render_silent_card_shot(ffmpeg, card_png, card_dur, c_mp4, zoom_in=(idx % 2 == 0))
            shots.append(c_mp4)
            remaining = round(sdur - card_dur, 2)
            total_card_s += card_dur

        # Prepare transparent Green HUD overlay for live moving footage
        if tpl == "quote_card":
            ov_png = render_doc_quote_video_overlay(
                work_dir / f"s{idx:02d}_hud.png",
                section=section, quote_text=on_screen,
                speaker=str(sc.get("quote_speaker") or legend["name_ar"]),
            )
        else:
            ov_png = render_doc_cinema_hud(
                work_dir / f"s{idx:02d}_hud.png",
                section=section, lower_third_text=on_screen,
            )

        # Fill remaining duration using COMPLETE verified atomic clips (playing each clip to its natural end!)
        shot_idx = 1
        while remaining > 0.5 and matcher.clips:
            chosen = matcher.pick_clip(v_tags)
            if not chosen:
                break
            nat_dur = float(chosen.get("duration") or 10.0)
            # Play the FULL natural clip unless remaining scene time is shorter (or leave < 3.5s tail absorbed)
            if remaining - nat_dur < 3.5:
                play_dur = remaining
            else:
                play_dur = round(min(remaining, nat_dur), 2)
            v_mp4 = work_dir / f"s{idx:02d}_shot{shot_idx:02d}_vid.mp4"
            _render_full_atomic_clip_shot(ffmpeg, Path(chosen["path"]), play_dur, ov_png, v_mp4)
            shots.append(v_mp4)
            remaining = round(remaining - play_dur, 2)
            total_vid_s += play_dur
            shot_idx += 1

        # Clean fallback to verified archival photo with Green HUD only if zero clips passed Vision Gate
        if remaining > 0.5:
            fb_mp4 = work_dir / f"s{idx:02d}_shot{shot_idx:02d}_ph.mp4"
            if photo_p:
                _render_silent_photo_hud_shot(ffmpeg, photo_p, ov_png, remaining, fb_mp4)
            else:
                fb_card = card_png or render_doc_title_intro(work_dir / f"s{idx:02d}_fb.png", legend["name_ar"], legend["nickname"], on_screen)
                _render_silent_card_shot(ffmpeg, fb_card, remaining, fb_mp4)
            shots.append(fb_mp4)
            total_card_s += remaining

        seg_out = work_dir / f"scene_{idx:02d}.mp4"
        _compose_scene(ffmpeg, shots, wav_p, sdur, seg_out, add_edge_fades=use_concat_mode)
        seg_mp4s.append(seg_out)
        print(f"   🎞️ مشهد {idx:02d}/{len(scenes)} اكتمل ({sdur:.1f}s | {len(shots)} لقطة كاملة)")

    vid_pct = 100.0 * total_vid_s / max(1.0, total_vid_s + total_card_s)
    print(f"   📊 التوزيع البصري النهائي: {vid_pct:.1f}% فيديو أرشيفي متحقّق | {100.0 - vid_pct:.1f}% كروت هوية خضراء")

    # 3) Final Production Export (RAM-safe concat for full episodes, xfade for short pilots)
    music_bed = _ensure_doc_music()
    if use_concat_mode:
        master_list = work_dir / "master_concat.txt"
        master_list.write_text("\n".join(f"file '{p.resolve()}'" for p in seg_mp4s) + "\n", encoding="utf-8")
        total_dur = round(sum(seg_durs), 2)
        fade_v = max(1.0, round(total_dur - 0.85, 2))
        fade_a = max(1.0, round(total_dur - 1.15, 2))
        inputs = ["-f", "concat", "-safe", "0", "-i", str(master_list)]
        if music_bed and music_bed.exists():
            inputs += ["-i", str(music_bed)]
            fc = (
                f"[0:v]fps=30,fade=t=in:st=0:d=0.45,fade=t=out:st={fade_v}:d=0.80,format=yuv420p[vfinal];"
                f"[0:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.14,afade=t=out:st={fade_a}:d=1.0[voice];"
                f"[1:a]aresample=44100,aformat=channel_layouts=stereo,aloop=loop=-1:size=2000000000,atrim=0:{total_dur:.2f},"
                f"lowpass=f=2400,volume=0.09,afade=t=in:st=0:d=1.2,afade=t=out:st={fade_a}:d=1.1[bed];"
                f"[voice][bed]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.96[afinal]"
            )
        else:
            fc = (
                f"[0:v]fps=30,fade=t=in:st=0:d=0.45,fade=t=out:st={fade_v}:d=0.80,format=yuv420p[vfinal];"
                f"[0:a]aresample=44100,aformat=channel_layouts=stereo,volume=1.14,afade=t=out:st={fade_a}:d=1.0,alimiter=limit=0.96[afinal]"
            )
    else:
        inputs = []
        for s in seg_mp4s:
            inputs += ["-i", str(s)]
        music_idx = len(seg_mp4s) if (music_bed and music_bed.exists()) else None
        if music_idx is not None:
            inputs += ["-i", str(music_bed)]
        trans = 0.35
        filters = []
        for i in range(len(seg_mp4s)):
            filters.append(f"[{i}:v]settb=AVTB,fps=30,format=yuv420p[v{i}]")
            filters.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo[a{i}]")
        cum_dur = seg_durs[0]
        v_prev, a_prev = "v0", "a0"
        trs = ["dissolve", "fadeblack", "wipeleft", "smoothleft"]
        for i in range(1, len(seg_mp4s)):
            offset = max(0.5, round(cum_dur - trans, 3))
            v_next, a_next = f"vx{i}", f"ax{i}"
            filters.append(f"[{v_prev}][v{i}]xfade=transition={trs[(i-1)%len(trs)]}:duration={trans}:offset={offset}[{v_next}]")
            filters.append(f"[{a_prev}][a{i}]acrossfade=d=0.10:c1=tri:c2=tri[{a_next}]")
            v_prev, a_prev = v_next, a_next
            cum_dur = cum_dur + seg_durs[i] - trans
        total_dur = round(cum_dur + 0.15, 2)
        fade_v = max(1.0, round(total_dur - 0.65, 2))
        fade_a = max(1.0, round(total_dur - 0.90, 2))
        filters.append(f"[{v_prev}]fade=t=in:st=0:d=0.35,fade=t=out:st={fade_v}:d=0.60,format=yuv420p[vfinal]")
        if music_idx is not None:
            filters.append(f"[{a_prev}]volume=1.14,afade=t=out:st={fade_a}:d=0.75[voice]")
            filters.append(
                f"[{music_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
                f"aloop=loop=-1:size=2000000000,atrim=0:{total_dur:.2f},"
                f"lowpass=f=2400,volume=0.095,afade=t=in:st=0:d=0.9,afade=t=out:st={fade_a}:d=0.9[bed]"
            )
            filters.append("[voice][bed]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.96[afinal]")
        else:
            filters.append(f"[{a_prev}]volume=1.14,afade=t=out:st={fade_a}:d=0.75,alimiter=limit=0.96[afinal]")
        fc = ";".join(filters)

    print(f"🎬 3/3 جاري تصدير الفيديو النهائي ({total_dur/60:.2f} دقيقة — Full HD 1920×1080 30fps)...")
    subprocess.run(
        [
            ffmpeg, "-y", *inputs,
            "-filter_complex", fc,
            "-map", "[vfinal]", "-map", "[afinal]",
            "-t", f"{total_dur:.2f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "16", "-profile:v", "high", "-level", "4.2", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
    )

    if not pilot_only:
        try:
            from src.longform.copyright_shield_agent import apply_dynamic_copyright_shield_and_master
            apply_dynamic_copyright_shield_and_master(out_mp4, replace_in_place=True)
        except Exception as exc:
            print(f"⚠️ تنبيه الدرع الأخضر الديناميكي: {exc}")

    final_d = probe_duration(out_mp4)
    print(f"\n✅ تم تصدير {mode_lbl} بنجاح: {out_mp4} ({final_d/60:.2f} دقيقة / {final_d:.1f} ثانية)")
    return out_mp4


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", type=int, default=1)
    parser.add_argument("--pilot", action="store_true", help="رندر الدقيقة التجريبية فقط")
    parser.add_argument("--use-vc", action="store_true", help="تمرير الصوت على بصمتك في Colab")
    parser.add_argument("--voice", type=str, default="Charon")
    args = parser.parse_args()
    out = render_episode(args.episode, pilot_only=args.pilot, use_vc=args.use_vc, voice_name=args.voice)
    subprocess.run(["open", str(out)])
