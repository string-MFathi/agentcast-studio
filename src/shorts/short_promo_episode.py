"""Short #5: Episode Highlight Promo Short (60% Vertical Center-Cropped Hero Video + Pitch-Green Frame + Live Waveform)."""
from __future__ import annotations

import argparse
import hashlib
import html as _html
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.visuals.reels_html_engine import render_html_overlay

ROSTER_PATH = Path("config/series_roster.json")
OUT_ROOT = Path("output/longform")


def _bin(name: str) -> str:
    lb = Path("bin") / name
    return str(lb.resolve()) if lb.exists() else (shutil.which(name) or name)


def _probe_dur(path: Path) -> float:
    out = subprocess.check_output(
        [_bin("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True, stderr=subprocess.DEVNULL,
    ).strip()
    return float(out or 0.0)


def _clean_ar_label(raw: str) -> str:
    """Strips leaked English technical template tags (e.g. archival_clip, Hook) from Arabic scene labels."""
    s = str(raw or "")
    s = re.sub(
        r"\b(archival_clip|news_highlight|season_card|stats_card|quote_card|title_intro|archival_photo|Hook|hook)\b",
        "",
        s,
        flags=re.I,
    )
    s = re.sub(r"\(\s*\)", "", s)
    s = re.sub(r"\s*[-–—|]+\s*(?=\+|$)", "", s)
    s = re.sub(r"\s+", " ", s).strip(" -–—|+")
    return s or "لحظة خالدة من تاريخ غرفة الأخبار"


def _render_promo_overlay(
    out_png: Path,
    legend_name: str,
    nickname: str,
    episode_title: str,
    ep_num: int,
    highlight_label: str,
    final_cta_mode: bool = False,
) -> Path:
    """Renders 1080x1920 transparent Pitch-Green promo shell with a 60% height (1080x1152) open video slot at y=336..1488."""
    title_font = 35 if len(episode_title) <= 46 else 30
    cta_block = (
        '<div class="cta-pulse">🔥 القصة الكاملة بانتظارك — اضغط على الفيديو المرتبط 👇</div>'
        if final_cta_mode
        else '<div class="cta-box">👇 شاهد الحلقة الكاملة الآن على قناة <span>استوديو الأخبار</span></div>'
    )

    doc_html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8" />
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@700;800;900&display=swap" rel="stylesheet">
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: 1080px; height: 1920px; background: transparent;
    font-family: 'Cairo', 'Geeza Pro', 'Arial', sans-serif;
    overflow: hidden; position: relative;
  }}
  /* Open 60% hero cinema slot at y=336..1488 (1152px tall) stays 100% crisp & unobstructed */
  .top-scrim {{
    position: absolute; top: 0; left: 0; right: 0; height: 336px;
    background: linear-gradient(180deg, rgba(4, 25, 18, 0.96) 0%, rgba(5, 34, 24, 0.88) 100%);
  }}
  .bot-scrim {{
    position: absolute; top: 1488px; left: 0; right: 0; bottom: 0;
    background: linear-gradient(180deg, rgba(5, 34, 24, 0.90) 0%, rgba(4, 22, 16, 0.98) 100%);
  }}
  .top-accent {{
    position: absolute; top: 0; left: 0; right: 0; height: 8px;
    background: linear-gradient(90deg, #064E3B, #10B981 30%, #A7F3D0 50%, #10B981 70%, #064E3B);
  }}
  .bot-accent {{
    position: absolute; bottom: 0; left: 0; right: 0; height: 8px;
    background: linear-gradient(90deg, #064E3B, #10B981 50%, #064E3B);
  }}
  .top-bar {{
    position: absolute; top: 38px; left: 36px; right: 36px;
    display: flex; align-items: center; justify-content: space-between;
  }}
  .brand-pill {{
    display: flex; align-items: center; gap: 11px;
    padding: 8px 20px; border-radius: 999px;
    background: rgba(6, 38, 27, 0.94);
    border: 2px solid #10B981;
    box-shadow: 0 8px 22px rgba(0,0,0,0.45);
  }}
  .stripes {{
    display: flex; flex-direction: column; gap: 3.5px;
    width: 26px; padding: 4px 3.5px; border-radius: 5px; background: #FFFFFF;
  }}
  .stripe {{ height: 4px; width: 100%; border-radius: 2px; background: #D90429; }}
  .brand-text {{ color: #FFFFFF; font-size: 23px; font-weight: 900; }}
  .promo-pill {{
    padding: 8px 20px; border-radius: 999px;
    background: linear-gradient(90deg, #059669, #047857);
    border: 2px solid #6EE7B7;
    color: #FFFFFF; font-size: 20px; font-weight: 900;
    box-shadow: 0 8px 22px rgba(16,185,129,0.38);
  }}
  .header-card {{
    position: absolute; top: 108px; left: 36px; right: 36px;
    padding: 18px 24px; border-radius: 22px;
    background: rgba(5, 29, 21, 0.90);
    border: 2px solid rgba(52, 211, 153, 0.48);
    border-right: 9px solid #10B981;
    box-shadow: 0 14px 34px rgba(0,0,0,0.50);
    display: flex; flex-direction: column; gap: 7px;
  }}
  .series-row {{
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
  }}
  .series-tag {{ color: #FFD166; font-size: 20px; font-weight: 900; }}
  .ep-badge {{
    padding: 2px 14px; border-radius: 999px;
    background: rgba(16, 185, 129, 0.24); border: 1px solid #34D399;
    color: #A7F3D0; font-size: 18px; font-weight: 900;
  }}
  .ep-title {{
    color: #FFFFFF; font-size: {title_font}px; font-weight: 900; line-height: 1.26;
    text-shadow: 0 3px 10px rgba(0,0,0,0.65);
  }}
  .hl-sub {{ color: #6EE7B7; font-size: 20px; font-weight: 800; }}
  /* Glowing Pitch-Green Cinema Frame hugging y=336..1488 (60% of 1920px) */
  .cinema-bezel {{
    position: absolute; top: 332px; left: 0; right: 0; height: 1160px;
    border-top: 5px solid #10B981;
    border-bottom: 5px solid #10B981;
    box-shadow: 0 0 28px rgba(16, 185, 129, 0.65);
    pointer-events: none;
  }}
  /* Tight, zero-dead-space Bottom Zone (y=1488..1920) above Shorts UI bar */
  .cta-zone {{
    position: absolute; top: 1586px; left: 38px; right: 118px;
    display: flex; flex-direction: column; gap: 14px;
  }}
  .cta-box {{
    padding: 18px 24px; border-radius: 22px;
    background: linear-gradient(135deg, rgba(6, 78, 59, 0.96), rgba(4, 38, 28, 0.98));
    border: 2.5px solid #34D399;
    color: #FFFFFF; font-size: 27px; font-weight: 900; text-align: center;
    line-height: 1.32;
    box-shadow: 0 14px 36px rgba(0,0,0,0.58);
  }}
  .cta-box span {{ color: #FFD166; }}
  .cta-pulse {{
    padding: 19px 24px; border-radius: 22px;
    background: linear-gradient(90deg, #10B981, #059669);
    border: 3px solid #FFFFFF;
    color: #041610; font-size: 27px; font-weight: 900; text-align: center;
    line-height: 1.32;
    box-shadow: 0 0 34px rgba(16, 185, 129, 0.78), 0 14px 36px rgba(0,0,0,0.6);
  }}
  .arrow-hint {{
    align-self: center;
    padding: 8px 22px; border-radius: 999px;
    background: rgba(255, 209, 102, 0.16);
    border: 1.5px solid #FFD166;
    color: #FFD166; font-size: 20px; font-weight: 900;
  }}
  .legend-foot {{
    position: absolute; bottom: 26px; left: 38px; right: 118px;
    text-align: center; color: rgba(167, 243, 208, 0.78);
    font-size: 19px; font-weight: 800;
  }}
</style>
</head>
<body>
  <div class="top-scrim"></div>
  <div class="bot-scrim"></div>
  <div class="top-accent"></div>
  <div class="bot-accent"></div>

  <div class="top-bar">
    <div class="brand-pill">
      <div class="stripes"><div class="stripe"></div><div class="stripe"></div></div>
      <div class="brand-text">استوديو الأخبار</div>
    </div>
    <div class="promo-pill">🔥 مقتطف من الحلقة الكاملة</div>
  </div>

  <div class="header-card">
    <div class="series-row">
      <div class="series-tag">🏆 أسماء أثرت في تاريخ غرفة الأخبار</div>
      <div class="ep-badge">الحلقة #{ep_num}</div>
    </div>
    <div class="ep-title">{_html.escape(episode_title)}</div>
    <div class="hl-sub">🎬 {_html.escape(highlight_label)}</div>
  </div>

  <div class="cinema-bezel"></div>

  <div class="cta-zone">
    {cta_block}
    <div class="arrow-hint">⬇ اضغط على عنوان الفيديو المرتبط لمشاهدة الحلقة كاملة ⬇</div>
  </div>

  <div class="legend-foot">🎙️ {_html.escape(legend_name)} «{_html.escape(nickname)}» • وثائقي حصري على استوديو الأخبار</div>
</body></html>"""
    return render_html_overlay(doc_html, out_png, width=1080, height=1920, transparent=True)


def _compute_scene_timeline(ep_dir: Path, script: Dict[str, Any], voice_name: str = "Charon", use_vc: bool = False) -> List[Dict[str, Any]]:
    scenes = script.get("scenes") or []
    vcache_dir = ep_dir / "_voice_cache"
    timeline: List[Dict[str, Any]] = []
    cur = 0.0
    for idx, sc in enumerate(scenes, 1):
        vo_text = str(sc.get("voiceover_eg") or "").strip()
        h = hashlib.md5(f"{vo_text}|{voice_name}|{use_vc}|1.25x".encode("utf-8")).hexdigest()[:12]
        wav_p = vcache_dir / f"vo_{h}.wav"
        if wav_p.exists() and wav_p.stat().st_size > 4000:
            dur = _probe_dur(wav_p)
        else:
            words = max(12, len(vo_text.split()))
            dur = round(words / 2.7, 2)
        pad = 1.15 if idx == len(scenes) else 0.45
        seg_len = round(dur + pad, 2)
        timeline.append({
            "scene_id": int(sc.get("scene_id") or idx),
            "section": _clean_ar_label(str(sc.get("section") or f"مشهد {idx}")),
            "start": round(cur, 2),
            "end": round(cur + seg_len, 2),
            "dur": seg_len,
        })
        cur += seg_len
    return timeline


def _select_promo_windows(
    timeline: List[Dict[str, Any]],
    script: Dict[str, Any],
    master_dur: float,
    manual_start: Optional[float],
    manual_dur: Optional[float],
) -> Tuple[List[Tuple[float, float]], str]:
    if manual_start is not None:
        st = max(0.0, min(manual_start, max(0.0, master_dur - 15.0)))
        dur = min(55.0, max(15.0, manual_dur or 48.0), master_dur - st)
        return [(round(st, 2), round(dur, 2))], "أقوى لحظة مختارة من الحلقة الكاملة"

    if not timeline:
        return [(0.0, round(min(50.0, master_dur), 2))], "بداية قصة الأسطورة"

    promo_cfg = script.get("short_5_promo_candidate") or {}
    rec_ids = promo_cfg.get("recommended_scene_ids") if isinstance(promo_cfg, dict) else []
    rec_ids = [int(x) for x in (rec_ids or []) if str(x).isdigit()]
    by_id = {t["scene_id"]: t for t in timeline}

    picked = [by_id[i] for i in rec_ids if i in by_id]
    if not picked:
        picked = timeline[:2]

    windows: List[Tuple[float, float]] = []
    labels: List[str] = []
    budget = 53.0
    used = 0.0

    for seg in picked[:2]:
        if seg["start"] >= master_dur - 4.0:
            continue
        avail = min(seg["dur"], master_dur - seg["start"])
        take = min(avail, budget - used)
        if take < 8.0:
            continue
        windows.append((round(seg["start"], 2), round(take, 2)))
        labels.append(seg["section"])
        used += take
        if used >= 44.0:
            break

    if windows and used < 40.0:
        last_st, last_d = windows[-1]
        extra = min(48.0 - used, max(0.0, master_dur - (last_st + last_d)))
        if extra >= 4.0:
            windows[-1] = (last_st, round(last_d + extra, 2))
            used += extra

    if not windows:
        windows = [(0.0, round(min(48.0, master_dur), 2))]
        labels = ["الافتتاحية التشويقية"]

    label_str = _clean_ar_label(" + ".join(dict.fromkeys(labels)))[:62]
    return windows, label_str


def build_promo_short_from_episode(
    episode_num: int = 1,
    out_mp4: Optional[Path] = None,
    manual_start: Optional[float] = None,
    manual_dur: Optional[float] = None,
    voice_name: str = "Charon",
    use_vc: bool = False,
) -> Path:
    ffmpeg = _bin("ffmpeg")
    roster = json.loads(ROSTER_PATH.read_text(encoding="utf-8"))
    legend = next((x for x in roster["legends"] if int(x["ep"]) == episode_num), None)
    if not legend:
        raise ValueError(f"لا توجد حلقة برقم {episode_num} في القائمة.")

    ep_num = int(legend["ep"])
    ep_dir = OUT_ROOT / legend["slug"]
    master_mp4 = ep_dir / f"EP{ep_num:02d}_{legend['slug']}_PRODUCTION_FINAL.mp4"
    if not master_mp4.exists():
        raise FileNotFoundError(f"لم يتم العثور على الحلقة الكاملة: {master_mp4}")

    script_p = ep_dir / "episode_script.json"
    script = json.loads(script_p.read_text(encoding="utf-8")) if script_p.exists() else {}
    ep_title = str(script.get("episode_title") or f"{legend['name_ar']}.. {legend['nickname']}")
    master_dur = _probe_dur(master_mp4)

    timeline = _compute_scene_timeline(ep_dir, script, voice_name=voice_name, use_vc=use_vc)
    windows, hl_label = _select_promo_windows(timeline, script, master_dur, manual_start, manual_dur)

    if out_mp4 is None:
        out_mp4 = ep_dir / f"short_05_promo_EP{ep_num:02d}_{legend['slug']}_FINAL.mp4"
    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)

    work_dir = ep_dir / "_work_short_05_promo"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    print(f"🔥 [الشورت #5 الترويجي — عرض 60% ذكي + إزالة أشرطة الإعلانات واللوجوهات]")
    print(f"   🎞️ المقاطع المختارة: {windows} | المحور: {hl_label}")

    part_mp4s: List[Path] = []
    part_durs: List[float] = []
    for idx, (st, dur) in enumerate(windows, 1):
        p_out = work_dir / f"hl_{idx:02d}.mp4"
        subprocess.run(
            [
                ffmpeg, "-y", "-ss", f"{st:.2f}", "-t", f"{dur:.2f}", "-i", str(master_mp4),
                "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-video_track_timescale", "30000",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(p_out),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90,
        )
        part_mp4s.append(p_out)
        part_durs.append(_probe_dur(p_out))

    merged_hl = work_dir / "merged_highlight.mp4"
    if len(part_mp4s) == 1:
        shutil.copy2(part_mp4s[0], merged_hl)
        total_dur = part_durs[0]
    else:
        tr = 0.40
        off = max(0.5, round(part_durs[0] - tr, 3))
        subprocess.run(
            [
                ffmpeg, "-y", "-i", str(part_mp4s[0]), "-i", str(part_mp4s[1]),
                "-filter_complex",
                f"[0:v]settb=AVTB,fps=30,format=yuv420p[v0];[1:v]settb=AVTB,fps=30,format=yuv420p[v1];"
                f"[v0][v1]xfade=transition=smoothleft:duration={tr}:offset={off},format=yuv420p[vout];"
                f"[0:a][1:a]acrossfade=d=0.25:c1=tri:c2=tri[aout]",
                "-map", "[vout]", "-map", "[aout]",
                "-c:v", "libx264", "-preset", "fast", "-crf", "18",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(merged_hl),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90,
        )
        total_dur = _probe_dur(merged_hl)

    total_dur = min(57.5, round(total_dur, 2))
    cta_start = max(3.0, round(total_dur - 4.5, 2))

    ov_main = _render_promo_overlay(
        work_dir / "ov_main.png", legend["name_ar"], legend["nickname"],
        ep_title, ep_num, hl_label, final_cta_mode=False,
    )
    ov_cta = _render_promo_overlay(
        work_dir / "ov_cta.png", legend["name_ar"], legend["nickname"],
        ep_title, ep_num, hl_label, final_cta_mode=True,
    )

    # Smart center crop: trims top 10% (channel logos/badges) & bottom 12% (ad strips/lower-third tickers),
    # focuses squarely on the center action, and fills 60% of the vertical Reels frame (1080x1152 at y=336..1488).
    fc = (
        f"[0:v]split=2[bgsrc][fgsrc];"
        f"[bgsrc]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop=1080:1920,gblur=sigma=32,eq=brightness=-0.26:saturation=0.88,fps=30,setsar=1[bg];"
        f"[fgsrc]crop=w='trunc(ih*0.78*1080/1152/2)*2':h='trunc(ih*0.78/2)*2':x='(iw-ow)/2':y='trunc(ih*0.10/2)*2',"
        f"scale=1080:1152:flags=lanczos,unsharp=5:5:0.45:5:5:0.0,fps=30,setsar=1[fg];"
        f"[bg][fg]overlay=0:336:shortest=1[base];"
        f"[0:a]aresample=44100,aformat=channel_layouts=stereo,asplit=2[a_mix][a_wave];"
        f"[a_wave]showwaves=s=880x72:mode=cline:rate=30:colors=0x10B981|0x6EE7B7,"
        f"format=rgba,colorkey=0x000000:0.06:0.12[wave];"
        f"[1:v]format=rgba[ov1];"
        f"[2:v]format=rgba[ov2];"
        f"[base][ov1]overlay=0:0:enable='lt(t,{cta_start:.2f})':format=auto[s1];"
        f"[s1][ov2]overlay=0:0:enable='gte(t,{cta_start:.2f})':format=auto[s2];"
        f"[s2][wave]overlay=100:1504:shortest=1:format=auto,"
        f"fade=t=in:st=0:d=0.30,fade=t=out:st={max(1.0, total_dur - 0.55):.2f}:d=0.50,format=yuv420p[vfinal];"
        f"[a_mix]afade=t=in:st=0:d=0.25,afade=t=out:st={max(1.0, total_dur - 0.70):.2f}:d=0.65,alimiter=limit=0.96[afinal]"
    )

    print(f"🎬 جاري تصدير الشورت #5 بالعرض المكبّر 60% ({total_dur:.1f} ثانية • 1080×1920)...")
    subprocess.run(
        [
            ffmpeg, "-y",
            "-i", str(merged_hl),
            "-loop", "1", "-t", f"{total_dur:.2f}", "-i", str(ov_main),
            "-loop", "1", "-t", f"{total_dur:.2f}", "-i", str(ov_cta),
            "-filter_complex", fc,
            "-map", "[vfinal]", "-map", "[afinal]",
            "-t", f"{total_dur:.2f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
    )

    meta_path = out_mp4.parent / f"short_05_EP{ep_num:02d}_metadata.txt"
    meta_txt = (
        f"العنوان المقترح للشورت #5:\n"
        f"{legend['name_ar']} ({legend['nickname']}) 🔥 لحظة لا تُنسى من تاريخ غرفة الأخبار! #shorts\n\n"
        f"الوصف:\n"
        f"مقتطف من الحلقة #{ep_num} من سلسلة «أسماء أثرت في تاريخ غرفة الأخبار» عن الأسطورة {legend['name_ar']}.\n"
        f"👇 شاهد الحلقة الكاملة الآن من الفيديو المرتبط أسفل الشاشة أو عبر قناة استوديو الأخبار!\n\n"
        f"الهاشتاجات:\n"
        f"#غرفة الأخبار #ملعب_غرفة الأخبار #{legend['name_ar'].replace(' ', '_')} #أسماء_أثرت_في_تاريخ_غرفة الأخبار #shorts\n"
    )
    meta_path.write_text(meta_txt, encoding="utf-8")

    final_d = _probe_dur(out_mp4)
    print(f"\n✅ تم إنتاج الشورت #5 بالتصميم المكبّر (60%) بنجاح: {out_mp4} ({final_d:.1f} ثانية)")
    print(f"   📝 ملف النشر: {meta_path}")
    return out_mp4


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--episode", type=int, default=1)
    parser.add_argument("--start", type=float, default=None)
    parser.add_argument("--duration", type=float, default=None)
    args = parser.parse_args()
    out = build_promo_short_from_episode(
        episode_num=args.episode,
        manual_start=args.start,
        manual_dur=args.duration,
    )
    subprocess.run(["open", str(out)])
