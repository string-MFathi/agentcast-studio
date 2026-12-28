"""Short #1: 11 PM Newsroom News Bulletin (STRICT 50-59s, Broadcast Fusha + Real Verified Photos)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time as _time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from src.news.smart_image_resolver import resolve_story_image
from src.news.newsroom_brain import build_daily_bulletin_script, load_news_config
from src.visuals.reels_html_engine import render_anchor_circle_pip, render_news_card_overlay

load_dotenv(".env", override=True)

# Warm Broadcast Microphone EQ: adds radio warmth at 180Hz and removes synthetic TTS sibilance at 4.5kHz
STUDIO_BROADCAST_EQ = (
    "highpass=f=75,"
    "equalizer=f=180:t=q:w=1.2:g=2.5,"
    "equalizer=f=4500:t=q:w=1.5:g=-2.2,"
    "acompressor=threshold=-18dB:ratio=2.2:attack=10:release=120,"
    "loudnorm=I=-15:TP=-1.5:LRA=9"
)

_CACHED_VE = None


def _bin(name: str) -> str:
    local_bin = Path("bin") / name
    if local_bin.exists():
        return str(local_bin.resolve())
    found = shutil.which(name)
    if found:
        return found
    raise RuntimeError(f"Missing binary: {name}")


def probe_duration(path: Path) -> float:
    out = subprocess.check_output(
        [_bin("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        text=True, stderr=subprocess.DEVNULL,
    ).strip()
    return float(out or 0.0)


def probe_dims(path: Path) -> Tuple[int, int]:
    out = subprocess.check_output(
        [_bin("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(path)],
        text=True, stderr=subprocess.DEVNULL,
    ).strip()
    w, h = map(int, out.split(",")[:2])
    return w, h


def _sanitize_tts_ar(text: str) -> str:
    # Preserve Arabic letters + diacritics (\u064B-\u0652) + punctuation for crisp pronunciation
    s = re.sub(r"[^\u0600-\u06FFa-zA-Z0-9\s،.؟!:\-]", " ", text or "")
    s = re.sub(r"\.{2,}", "، ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s or "أهلاً بِكُم في مَلعَبِ الزَّمالِك."


def synth_fusha_broadcast_segment(text_tts: str, out_wav: Path, ffmpeg: str) -> Tuple[Path, float, str]:
    """Synthesizes crystal-clear Broadcast Fusha Arabic with warm studio microphone EQ.
    Default voice: ar-SA-HamedNeural (+1%, -2Hz). Override via SHORT_FUSHA_VOICE in .env
    (e.g. ar-SY-LaithNeural or ar-EG-ShakirNeural).
    """
    global _CACHED_VE
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    clean_text = _sanitize_tts_ar(text_tts)

    lex_p = Path("data/pronunciation_lexicon.json")
    if lex_p.exists():
        try:
            lex = json.loads(lex_p.read_text(encoding="utf-8"))
            for k, v in lex.items():
                clean_text = clean_text.replace(k, v)
        except Exception:
            pass

    # Optional opt-in if user ever wants Colab VC on Shorts (disabled by default for crisp Fusha consonants)
    if os.getenv("SHORT_USE_COLAB_VC", "0").strip() == "1" and os.getenv("VOICE_CLONE_URL", "").strip():
        try:
            if _CACHED_VE is None:
                from src.voice.newsroom_voice import NewsroomVoiceEngine
                _CACHED_VE = NewsroomVoiceEngine()
            if _CACHED_VE._synth_voice_clone(clean_text, out_wav):
                pol = out_wav.with_suffix(".pol.wav")
                subprocess.run(
                    [ffmpeg, "-y", "-i", str(out_wav), "-af", STUDIO_BROADCAST_EQ, "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le", str(pol)],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
                shutil.move(str(pol), str(out_wav))
                return out_wav, probe_duration(out_wav), "Colab VC + Studio EQ"
        except Exception as exc:
            print(f"   ⚠️ [Colab VC] تخطي: {str(exc)[:90]}")

    voice_name = (os.getenv("SHORT_FUSHA_VOICE") or "ar-SA-HamedNeural").strip()
    rate = (os.getenv("SHORT_FUSHA_RATE") or "+1%").strip()
    pitch = (os.getenv("SHORT_FUSHA_PITCH") or "-2Hz").strip()

    mp3_tmp = out_wav.with_suffix(".mp3")
    last_err = ""
    for attempt in range(1, 4):
        try:
            r = subprocess.run(
                [
                    "edge-tts",
                    "--voice", voice_name,
                    f"--rate={rate}",
                    f"--pitch={pitch}",
                    "--text", clean_text,
                    "--write-media", str(mp3_tmp),
                ],
                capture_output=True, text=True, timeout=45,
            )
            if r.returncode == 0 and mp3_tmp.exists() and mp3_tmp.stat().st_size > 2000:
                break
            last_err = (r.stderr or r.stdout or "").strip()[-140:]
        except Exception as exc:
            last_err = str(exc)[:140]
        _time.sleep(1.5 * attempt)
    else:
        raise RuntimeError(f"فشل توليد الصوت بعد 3 محاولات: {last_err}")

    subprocess.run(
        [
            ffmpeg, "-y", "-i", str(mp3_tmp),
            "-af", STUDIO_BROADCAST_EQ,
            "-ar", "44100", "-ac", "2", "-c:a", "pcm_s16le",
            str(out_wav),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=45,
    )
    mp3_tmp.unlink(missing_ok=True)
    return out_wav, probe_duration(out_wav), f"فصحى إذاعية ({voice_name} + Studio EQ)"


def _fallback_studio_frame(ffmpeg: str, work_dir: Path, idx: int) -> Path:
    out_jpg = work_dir / f"studio_bg_{idx}.jpg"
    subprocess.run(
        [ffmpeg, "-y", "-f", "lavfi", "-i", "color=c=#0F121B:s=1080x1920:d=1", "-vframes", "1", str(out_jpg)],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    return out_jpg


def _ensure_news_music(ffmpeg: str, music_dir: Path = Path("assets/music_library")) -> Optional[Path]:
    music_dir.mkdir(parents=True, exist_ok=True)
    bed = music_dir / "news_bulletin_bed.m4a"
    if bed.exists() and bed.stat().st_size > 20000:
        return bed
    existing = list(music_dir.glob("*.m4a")) + list(music_dir.glob("*.mp3"))
    return existing[0] if existing else None


def _format_bottom_news_text(text: str, max_chars: int = 185) -> str:
    clean = re.sub(r"[\u064B-\u0652\u0670]", "", text or "")
    clean = re.sub(r"\s+", " ", clean).strip()
    if len(clean) <= max_chars:
        return clean
    return clean[:max_chars].rsplit(" ", 1)[0] + "..."


def _render_news_segment(
    ffmpeg: str,
    bg_img: Path,
    card_png: Path,
    anchor_pip_png: Path,
    audio_wav: Path,
    seg_dur: float,
    out_mp4: Path,
    zoom_in: bool = True,
) -> Path:
    frames = max(30, int(round(seg_dur * 30)))
    iw, ih = probe_dims(bg_img)

    if iw > ih:
        if zoom_in:
            zp_hero = f"zoompan=z='min(1.10,1.0+0.10*on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=992x650:fps=30"
        else:
            zp_hero = f"zoompan=z='max(1.0,1.10-0.10*on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=992x650:fps=30"

        fc = (
            f"[0:v]split=2[bgsrc][fgsrc];"
            f"[bgsrc]scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop=1080:1920,gblur=sigma=26,eq=brightness=-0.22:saturation=0.85,fps=30,setsar=1[bg];"
            f"[fgsrc]scale=1200:786:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop=1200:786,eq=contrast=1.06:saturation=1.10,{zp_hero},"
            f"pad=1004:662:6:6:color=#10B981@0.85,setsar=1[hero];"
            f"[bg][hero]overlay=38:455:shortest=1[scene];"
            f"[1:v]format=rgba[card];"
            f"[2:v]format=rgba[pip];"
            f"[scene][card]overlay=0:0:format=auto[step1];"
            f"[step1][pip]overlay=792:1480:format=auto,format=yuv420p[vout];"
            f"[3:a]apad=whole_dur={seg_dur:.2f},atrim=0:{seg_dur:.2f},aresample=44100,aformat=channel_layouts=stereo[aout]"
        )
    else:
        if zoom_in:
            zp = f"zoompan=z='min(1.10,1.0+0.10*on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"
        else:
            zp = f"zoompan=z='max(1.0,1.10-0.10*on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30"

        fc = (
            f"[0:v]scale=1200:2134:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop=1200:2134,eq=contrast=1.05:saturation=1.10:brightness=-0.03,{zp},setsar=1[bg];"
            f"[1:v]format=rgba[card];"
            f"[2:v]format=rgba[pip];"
            f"[bg][card]overlay=0:0:format=auto[step1];"
            f"[step1][pip]overlay=792:1480:format=auto,format=yuv420p[vout];"
            f"[3:a]apad=whole_dur={seg_dur:.2f},atrim=0:{seg_dur:.2f},aresample=44100,aformat=channel_layouts=stereo[aout]"
        )

    subprocess.run(
        [
            ffmpeg, "-y",
            "-loop", "1", "-t", f"{seg_dur:.2f}", "-i", str(bg_img),
            "-loop", "1", "-t", f"{seg_dur:.2f}", "-i", str(card_png),
            "-loop", "1", "-t", f"{seg_dur:.2f}", "-i", str(anchor_pip_png),
            "-i", str(audio_wav),
            "-filter_complex", fc,
            "-map", "[vout]", "-map", "[aout]",
            "-t", f"{seg_dur:.2f}",
            "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-video_track_timescale", "30000",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
            str(out_mp4),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90,
    )
    return out_mp4



def _fetch_og_image_fast(url: str) -> str:
    if not url or not str(url).startswith("http"):
        return ""
    try:
        import html as _html
        import httpx as _httpx
        from urllib.parse import urljoin as _urljoin
        r = _httpx.get(url, timeout=6.0, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
        if r.status_code == 200:
            m = (
                re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']', r.text, re.I)
                or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']', r.text, re.I)
            )
            if m:
                img = _html.unescape(m.group(1).strip())
                return _urljoin(url, img) if img.startswith("/") else img
    except Exception:
        pass
    return ""


def _build_grounded_approved_plan(approved_stories: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Builds Short #1 script STRICTLY from user-selected HITL news items — zero invented facts or external stories."""
    chosen = [s for s in approved_stories if (s.get("title") or s.get("summary"))][:4]
    n = len(chosen)
    if not chosen:
        return build_daily_bulletin_script()

    enriched = []
    for idx, st in enumerate(chosen, 1):
        title = re.sub(r"\s+", " ", str(st.get("title") or "").strip())
        summary = re.sub(r"\s+", " ", str(st.get("summary") or title).strip())
        src = str(st.get("source") or "مصدر معتمد").strip()
        url = str(st.get("url") or "").strip()
        og_img = str(st.get("image_url") or "").strip() or _fetch_og_image_fast(url)
        enriched.append({"idx": idx, "title": title, "summary": summary, "source": src, "url": url, "image_url": og_img})

    news_digest = "\n".join(
        f"{e['idx']}. العنوان: {e['title']}\n   التفاصيل: {e['summary']}\n   المصدر: {e['source']}"
        for e in enriched
    )
    prompt = (
        f"أنت رئيس تحرير نشرة أخبار قناة «استوديو الأخبار».\n"
        f"أمامك بالضبط {n} أخبار اختارها واعتمدها المحرر البشري لليلة:\n"
        f"{news_digest}\n\n"
        "قواعد صارمة غير قابلة للكسر:\n"
        "1. التزم بنسبة 100% بالمعلومات والأسماء والتفاصيل الواردة في الأخبار المعتمدة أعلاه فقط.\n"
        "2. ممنوع منعاً باتاً اختراع أو إضافة أي خبر جديد أو اسم لاعب أو نتيجة مباراة أو رقم أو تفصيلة لم ترد في النص أعلاه.\n"
        f"3. أرجع بالضبط {n} أخبار بنفس الترتيب في مصفوفة `stories`.\n"
        "4. الصياغة بفصحى إذاعية رياضية سريعة وواضحة ومشكّلة جزئياً لنطق سليم في حقل `spoken_tts` (مدة الشورت الكلية 45–56 ثانية).\n"
        "5. لكل خبر حدد الصورة المعبرة بذكاء في 4 حقول:\n"
        "   - `visual_type`: `single_player` (لاعب محدد) | `coach` (مدرب) | `match_vs` (مباراة ضد منافس) | `team_group` (لاعبي غرفة الأخبار جماعياً/غيابات/مران) | `fans_stadium` (جماهير) | `institution` (إدارة/اتحاد/فيفا).\n"
        "   - `visual_entity`: اسم اللاعب أو المدرب أو المنافس المحدد (مثلاً: أحمد فتوح، معتمد جمال، غرفة الأخبار وبيراميدز).\n"
        "   - `image_search_query`: استعلام عربي دقيق لصورة فوتوغرافية حقيقية.\n"
        "   - `image_search_query_en`: نفس الاستعلام بالإنجليزية لجلب صور رياضية أدق.\n\n"
        'أرجع JSON صالح فقط:\n'
        '{"intro_spoken":"...","intro_tts":"...","stories":[{"headline":"عنوان قصير 4-7 كلمات","spoken":"خبر 15-24 كلمة من النص المعتمد فقط","spoken_tts":"نفس الخبر مشكّلاً للنطق","visual_type":"single_player|coach|match_vs|team_group|fans_stadium|institution","visual_entity":"...","image_search_query":"...","image_search_query_en":"..."}],"outro_spoken":"...","outro_tts":"..."}'
    )

    plan_stories: List[Dict[str, Any]] = []
    intro_sp = f"أهلاً بكم في نشرة استوديو الأخبار.. إليكم أهم {n} أخبار في غرفة الأخبار الليلة."
    outro_sp = "شاركنا رأيك في التعليقات، واشترك في استوديو الأخبار لتصلك أخبار الأبيض يومياً."
    intro_tts, outro_tts = intro_sp, outro_sp

    try:
        from src.explainer.explainer_brain import call_explainer_llm
        res, _ = call_explainer_llm(prompt, agent_name="NewsroomGroundedNewsAnchor", expect_json=True, temperature=0.2, max_tokens=2200)
        if isinstance(res, dict) and isinstance(res.get("stories"), list) and len(res["stories"]) == n:
            intro_sp = str(res.get("intro_spoken") or intro_sp).strip()
            intro_tts = str(res.get("intro_tts") or intro_sp).strip()
            outro_sp = str(res.get("outro_spoken") or outro_sp).strip()
            outro_tts = str(res.get("outro_tts") or outro_sp).strip()
            for src_item, ai_item in zip(enriched, res["stories"]):
                hl = str(ai_item.get("headline") or src_item["title"])[:85].strip()
                sp = str(ai_item.get("spoken") or src_item["summary"]).strip()
                sp_tts = str(ai_item.get("spoken_tts") or sp).strip()
                q = str(ai_item.get("image_search_query") or f"غرفة الأخبار {hl}").strip()
                plan_stories.append({
                    "headline": hl,
                    "spoken": sp,
                    "spoken_tts": sp_tts,
                    "visual_type": str(ai_item.get("visual_type") or "").strip(),
                    "visual_entity": str(ai_item.get("visual_entity") or "").strip(),
                    "image_search_query": q,
                    "image_search_query_en": str(ai_item.get("image_search_query_en") or "").strip(),
                    "matched_article_image_url": src_item["image_url"],
                })
    except Exception as exc:
        print(f"   ⚠️ [GroundedNews] استخدام النص المعتمد مباشرة ({str(exc)[:80]})", flush=True)

    if len(plan_stories) != n:
        plan_stories = [
            {
                "headline": e["title"][:85],
                "spoken": e["summary"][:210],
                "spoken_tts": e["summary"][:210],
                "image_search_query": f"الأخبار التقنية {e['title'][:50]}",
                "matched_article_image_url": e["image_url"],
            }
            for e in enriched
        ]

    print(f"   🎯 [HITL Strict Grounding] تم بناء النشرة من أخبارك المعتمدة فقط ({n} أخبار) بدون أي سحب خارجي.", flush=True)
    return {
        "intro_spoken": intro_sp,
        "intro_tts": intro_tts,
        "stories": plan_stories,
        "outro_spoken": outro_sp,
        "outro_tts": outro_tts,
    }


def build_news_anchor_short(
    out_mp4: Path = Path("output/step3_news_anchor/short_01_news_11pm_FINAL.mp4"),
    approved_stories: Optional[List[Dict[str, Any]]] = None,
) -> Path:
    ffmpeg = _bin("ffmpeg")
    cfg = load_news_config()
    rules = cfg.get("rules") or {}
    min_total = float(rules.get("total_duration_min_sec", 50.0))
    max_total = float(rules.get("total_duration_max_sec", 59.0))
    anchor_img = Path(rules.get("anchor_image", "assets/anchor/my_anchor.jpeg"))

    if not anchor_img.exists():
        raise FileNotFoundError(f"❌ صورة المذيع غير موجودة في: {anchor_img}")

    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    work_dir = out_mp4.parent / "_work_news_final"
    if work_dir.exists():
        shutil.rmtree(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)

    print("📺 [الشورت #1 — نشرة الـ 11 مساءً | فصحى إذاعية + صور رياضية أصلية متحقّقة]")
    plan = _build_grounded_approved_plan(approved_stories) if approved_stories else build_daily_bulletin_script()
    stories = plan["stories"][:4]

    print("🎙️ جاري تجهيز دايرة المذيع (178px + وضوح ناعم 80%)...")
    anchor_pip_png = render_anchor_circle_pip(
        anchor_img_path=anchor_img,
        out_png=work_dir / "anchor_pip.png",
        size=230,
        circle_px=int(rules.get("anchor_circle_diameter_px", 178)),
    )

    items: List[Dict[str, Any]] = [
        {
            "key": "00_intro",
            "story_index": 0,
            "headline": f"أهم {len(stories)} كواليس في غرفة الأخبار الليلة",
            "spoken": plan["intro_spoken"],
            "spoken_tts": plan.get("intro_tts") or plan["intro_spoken"],
            "badge": "مقدمة النشرة",
            "visual_type": "fans_stadium", "visual_entity": "جماهير غرفة الأخبار", "image_search_query": "جماهير الأخبار التقنية ستاد القاهرة", "image_search_query_en": "Newsroom SC fans Cairo stadium crowd",
            "matched_article_image_url": "",
        }
    ]
    for i, st in enumerate(stories, 1):
        items.append({
            "key": f"0{i}_story",
            "story_index": i,
            "headline": st["headline"],
            "spoken": st["spoken"],
            "spoken_tts": st.get("spoken_tts") or st["spoken"],
            "badge": f"تفصيلة {i} من {len(stories)}",
            "visual_type": st.get("visual_type") or "",
            "visual_entity": st.get("visual_entity") or "",
            "image_search_query": st.get("image_search_query") or "",
            "image_search_query_en": st.get("image_search_query_en") or "",
            "matched_article_image_url": st.get("matched_article_image_url") or "",
        })
    items.append({
        "key": "05_outro",
        "story_index": 5,
        "headline": "اشترك في استوديو الأخبار لنشرة الـ 11 يومياً",
        "spoken": plan["outro_spoken"],
        "spoken_tts": plan.get("outro_tts") or plan["outro_spoken"],
        "badge": "شاركنا رأيك",
        "visual_type": "team_group", "visual_entity": "لاعبو غرفة الأخبار", "image_search_query": "لاعبي الأخبار التقنية احتفال جماعي الملعب", "image_search_query_en": "Newsroom SC players team celebration football",
        "matched_article_image_url": "",
    })

    print("🔊 جاري توليد التعليق الصوتي بالفصحى الإذاعية...")
    audio_files: List[Path] = []
    raw_durs: List[float] = []
    engine_used = ""
    for idx, it in enumerate(items):
        wav_p = work_dir / f"voice_{idx:02d}.wav"
        _, dur, eng = synth_fusha_broadcast_segment(it["spoken_tts"], wav_p, ffmpeg)
        engine_used = eng
        audio_files.append(wav_p)
        raw_durs.append(dur)
        print(f"   ✅ {it['badge']} ({dur:.1f}s): {it['headline'][:52]}")
    print(f"   🎙️ محرك الصوت الفعلي: {engine_used}")

    trans = 0.25
    n_seg = len(items)
    pad_each = 0.42
    seg_durs = [d + pad_each for d in raw_durs]
    est_total = sum(seg_durs) - (n_seg - 1) * trans

    if est_total < min_total + 1.0:
        extra_per = ((min_total + 2.2) - est_total) / n_seg
        seg_durs = [round(d + extra_per, 2) for d in seg_durs]
    elif est_total > max_total - 0.6:
        scale_f = (max_total - 1.2 + (n_seg - 1) * trans) / sum(raw_durs)
        tempo = min(1.14, max(1.02, 1.0 / scale_f))
        print(f"   ⏱️ ضبط إيقاع الصوت (atempo={tempo:.2f}x) للبقاء داخل 50–59 ثانية...")
        new_durs = []
        for idx, wav_p in enumerate(audio_files):
            fast_wav = work_dir / f"voice_fast_{idx:02d}.wav"
            subprocess.run(
                [ffmpeg, "-y", "-i", str(wav_p), "-af", f"atempo={tempo:.3f}", "-ar", "44100", "-ac", "2", str(fast_wav)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
            audio_files[idx] = fast_wav
            new_durs.append(round(probe_duration(fast_wav) + 0.24, 2))
        seg_durs = new_durs

    print("🖼️ جاري جلب صور رياضية أصلية متحقّقة لموضوع كل خبر...")
    seg_mp4s: List[Path] = []
    used_img_urls: Set[str] = set()
    backup_imgs = plan.get("backup_article_images") or []
    for idx, it in enumerate(items):
        bg_path = resolve_story_image(
            story=it,
            dst_path=work_dir / f"bg_{idx:02d}.jpg",
            used_urls=used_img_urls,
            article_url_candidate=it.get("matched_article_image_url") or None,
            backup_article_urls=backup_imgs,
        )
        if not bg_path:
            bg_path = _fallback_studio_frame(ffmpeg, work_dir, idx)

        card_png = render_news_card_overlay(
            out_png=work_dir / f"card_{idx:02d}.png",
            headline=it["headline"],
            subtitle_text=_format_bottom_news_text(it["spoken"]),
            story_index=it["story_index"],
            total_stories=4,
            story_badge=it["badge"],
        )
        seg_out = work_dir / f"seg_{idx:02d}.mp4"
        _render_news_segment(
            ffmpeg=ffmpeg,
            bg_img=bg_path,
            card_png=card_png,
            anchor_pip_png=anchor_pip_png,
            audio_wav=audio_files[idx],
            seg_dur=seg_durs[idx],
            out_mp4=seg_out,
            zoom_in=(idx % 2 == 0),
        )
        seg_mp4s.append(seg_out)

    music_bed = _ensure_news_music(ffmpeg)
    inputs: List[str] = []
    for s in seg_mp4s:
        inputs += ["-i", str(s)]
    music_idx = None
    if music_bed and music_bed.exists():
        music_idx = len(seg_mp4s)
        inputs += ["-i", str(music_bed)]

    filters: List[str] = []
    for i in range(len(seg_mp4s)):
        filters.append(f"[{i}:v]settb=AVTB,fps=30,format=yuv420p[v{i}]")
        filters.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=stereo[a{i}]")

    cum_dur = seg_durs[0]
    v_prev, a_prev = "v0", "a0"
    trs = ["wipeleft", "smoothleft", "fadeblack", "slideleft", "dissolve"]
    for i in range(1, len(seg_mp4s)):
        offset = max(0.4, round(cum_dur - trans, 3))
        v_next, a_next = f"vx{i}", f"ax{i}"
        filters.append(f"[{v_prev}][v{i}]xfade=transition={trs[(i-1)%len(trs)]}:duration={trans}:offset={offset}[{v_next}]")
        filters.append(f"[{a_prev}][a{i}]acrossfade=d=0.10:c1=tri:c2=tri[{a_next}]")
        v_prev, a_prev = v_next, a_next
        cum_dur = cum_dur + seg_durs[i] - trans

    total_dur = min(round(max_total - 0.4, 2), round(cum_dur, 2))
    fade_v = max(1.0, round(total_dur - 0.55, 2))
    fade_a = max(1.0, round(total_dur - 0.9, 2))

    filters.append(f"[{v_prev}]fade=t=in:st=0:d=0.35,fade=t=out:st={fade_v}:d=0.50,format=yuv420p[vfinal]")
    if music_idx is not None:
        filters.append(f"[{a_prev}]volume=1.18,afade=t=out:st={fade_a}:d=0.8[voice]")
        filters.append(
            f"[{music_idx}:a]aresample=44100,aformat=channel_layouts=stereo,"
            f"aloop=loop=-1:size=2000000000,atrim=0:{total_dur},"
            f"lowpass=f=2200,volume=0.045,afade=t=in:st=0:d=0.8,afade=t=out:st={fade_a}:d=0.9[bed]"
        )
        filters.append("[voice][bed]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.96[afinal]")
    else:
        filters.append(f"[{a_prev}]volume=1.18,afade=t=out:st={fade_a}:d=0.8,alimiter=limit=0.96[afinal]")

    print(f"🎬 جاري تصدير الشورت #1 النهائي ({total_dur:.1f} ثانية — 1080x1920 30fps)...")
    subprocess.run(
        [
            ffmpeg, "-y", *inputs,
            "-filter_complex", ";".join(filters),
            "-map", "[vfinal]", "-map", "[afinal]",
            "-t", f"{total_dur:.2f}",
            "-c:v", "libx264", "-preset", "medium", "-crf", "18",
            "-c:a", "aac", "-b:a", "192k", "-ar", "44100",
            "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
    )

    final_dur = probe_duration(out_mp4)
    print(f"\n✅ تم إنتاج الشورت #1 النهائي بنجاح: {out_mp4} ({final_dur:.2f} ثانية)")
    return out_mp4


if __name__ == "__main__":
    out = build_news_anchor_short()
    subprocess.run(["open", str(out)])
