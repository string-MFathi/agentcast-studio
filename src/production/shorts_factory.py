"""AgentCast Newsroom 5-Short Daily Factory (Wired to NewsroomMediaHunter + Gemini Egyptian TTS)."""
from __future__ import annotations

import json
import os
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
from dotenv import load_dotenv

from src.visuals.frame_engine import NewsroomFrameEngine
from src.visuals.media_hunter import NewsroomMediaHunter
from src.visuals.studio_and_cards import (
    render_comic_2d_panel,
    render_debate_vs_slide,
    render_news_studio_slide,
    try_generate_ai_art,
)
from src.voice.newsroom_voice import NewsroomVoiceEngine, get_ffmpeg_bin, probe_duration

load_dotenv(dotenv_path=Path(".env"))


def _llm_json(prompt: str, fallback: Dict[str, Any]) -> Dict[str, Any]:
    base = os.getenv("FREELM_BASE_URL", "http://localhost:3001/v1").rstrip("/")
    key = os.getenv("FREELM_API_KEY", "free")
    try:
        with httpx.Client(timeout=60.0) as client:
            r = client.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={
                    "model": "auto",
                    "temperature": 0.55,
                    "messages": [
                        {"role": "system", "content": "Return strict valid JSON only in Egyptian Arabic."},
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            if r.status_code == 200:
                txt = r.json()["choices"][0]["message"]["content"]
                m = re.search(r"\{[\s\S]*\}", txt)
                if m:
                    return json.loads(m.group(0))
    except Exception:
        pass
    try:
        from src.explainer.explainer_brain import call_explainer_llm
        res, _ = call_explainer_llm(prompt, agent_name="NewsroomShortsLLM", expect_json=True, temperature=0.55, max_tokens=1200)
        if isinstance(res, dict) and res:
            return res
    except Exception as exc:
        print(f"  [Shorts-LLM] استخدام القالب الاحتياطي الذكي ({str(exc)[:65]})")
    return fallback


class NewsroomShortsFactory:
    def __init__(self) -> None:
        self.ffmpeg = get_ffmpeg_bin()
        self.voice = NewsroomVoiceEngine()
        self.frame = NewsroomFrameEngine()
        self.hunter = NewsroomMediaHunter()

    def _make_studio_bed(self, out_wav: Path, duration: float = 35.0) -> Path:
        if out_wav.exists() and out_wav.stat().st_size > 10000:
            return out_wav
        out_wav.parent.mkdir(parents=True, exist_ok=True)
        expr = "0.07*sin(2*PI*110*t)+0.04*sin(2*PI*165*t)+0.02*sin(2*PI*220*t)*(0.5+0.5*sin(2*PI*2*t))"
        subprocess.run(
            [self.ffmpeg, "-y", "-f", "lavfi", "-i", f"aevalsrc={expr}:s=44100:d={duration:.1f}", "-af", "lowpass=f=320", "-ac", "2", str(out_wav)],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return out_wav

    def _image_audio_to_segment(self, img_path: Path, wav_path: Path, out_mp4: Path, zoom_speed: float = 0.0007) -> Path:
        dur = probe_duration(wav_path)
        frames = max(30, int(round(dur * 30)))
        vf = (
            f"scale=1188:2112,zoompan=z='min(1.10,1.0+{zoom_speed}*on)':"
            f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps=30,format=yuv420p"
        )
        subprocess.run(
            [
                self.ffmpeg, "-y", "-loop", "1", "-t", f"{dur:.2f}", "-i", str(img_path),
                "-i", str(wav_path),
                "-vf", vf, "-t", f"{dur:.2f}",
                "-c:v", "libx264", "-preset", "fast", "-crf", "20",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(out_mp4),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return out_mp4

    def _concat_segments(self, segments: List[Path], out_mp4: Path) -> Path:
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        list_file = out_mp4.parent / f"_concat_{out_mp4.stem}.txt"
        list_file.write_text("\n".join(f"file '{p.resolve()}'" for p in segments), encoding="utf-8")
        subprocess.run(
            [
                self.ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
                "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2",
                str(out_mp4),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        return out_mp4

    # SHORT #1: 11 PM News Bulletin (50-59s, Santy Live + FilGoal/KoraPlus/Cairo24 + Circular Anchor PiP)
    def build_short_01_news(self, brief: Dict[str, Any], out_dir: Path) -> Path:
        from src.shorts.short_news_anchor import build_news_anchor_short
        out_mp4 = out_dir / "01_news_11pm.mp4"
        return build_news_anchor_short(out_mp4=out_mp4, approved_stories=(brief.get("stories") or None))

    # SHORT #2: Top 5 Historic Newsroom Goals & Moments (50-59s, @kingdomofnewsroom20 + Goal-Synced Crowd Roar)
    def build_short_02_comedy_2d(self, brief: Dict[str, Any], out_dir: Path) -> Path:
        from src.shorts.short_top5_historic import build_top5_historic_short
        out_mp4 = out_dir / "02_top5_historic_moments.mp4"
        return build_top5_historic_short(out_mp4=out_mp4)

    # SHORT #3: Community Pulse & Crowd Atmosphere (50-59s HD Pro Montage, ZERO Voiceover)
    def build_short_03_fans_reaction(
        self,
        brief: Dict[str, Any],
        out_dir: Path,
        manual_comments: Optional[List[str]] = None,
    ) -> Path:
        from src.shorts.short_community_pulse import build_community_pulse_short
        out_mp4 = out_dir / "03_fans_chants.mp4"
        return build_community_pulse_short(out_mp4=out_mp4)

    # SHORT #4: Mystery Player Quiz ("مين اللاعب ده؟") — Linked to Legend of the Day
    def build_short_04_mystery_legend(self, brief: Dict[str, Any], out_dir: Path) -> Path:
        legend = brief.get("legend_of_the_day", {})
        name_ar = legend.get("name_ar", "حمادة إمام")
        nickname = legend.get("nickname", "الثعلب")
        era = legend.get("era", "1957-1974")
        pos = legend.get("position", "مهاجم")
        day_num = int(legend.get("day") or legend.get("ep") or 1)
        print(f"\n🕵️ [الشورت 4/5] إنتاج لغز «مين اللاعب ده؟» (مربوط بحلقة اليوم: {name_ar})...")

        work = out_dir / "_work_short04"
        work.mkdir(parents=True, exist_ok=True)
        bed = self._make_studio_bed(work / "bed.wav")

        fallback = {
            "hook": "تحدى نفسك كمتابع.. تقدر تعرف مين الأسطورة المخفي ده في 3 تلميحات بس؟",
            "clue_1": f"التلميح الأول: لعب في مركز {pos} وصنع تاريخ لا يُنسى في فترة {era}.",
            "clue_2": "التلميح الثاني: الجمهور لقبّه بلقب شهير جداً وترك بصمة لا تُنسى في البطولات المحلية والأفريقية.",
            "clue_3": "التلميح الثالث: كان رمزاً للأخلاق والمهارة وصاحب بصمة تاريخية في المصدر الرئيسي.",
            "reveal": f"الإجابة الصحيحة هي الأسطورة {name_ar}، {nickname}! الحكاية الكاملة في الفيديو الطويل اللي تحت!",
        }
        quiz = _llm_json(
            f"اكتب 3 تلميحات ذكية ومتدرجة الصعوبة بالعامية المصرية للغز «مين اللاعب ده؟» عن أسطورة غرفة الأخبار: {name_ar} (اللقب: {nickname}، المركز: {pos}، الفترة: {era}).\n"
            "شرط صارم: ممنوع ذكر اسمه أو لقبه في التلميحات الثلاثة؛ يظهر الاسم واللقب فقط في حقل reveal مع توجيه المشاهد للفيديو الطويل أسفل الشورت.\n"
            'أعد JSON فقط: {"hook": "...", "clue_1": "...", "clue_2": "...", "clue_3": "...", "reveal": "..."}',
            fallback,
        )

        media_dir = Path(f"assets/legends_media/day_{day_num:02d}")
        user_clips = sorted(
            [p for p in media_dir.glob("*") if p.suffix.lower() in {".mp4", ".mov", ".jpg", ".png"}]
        ) if media_dir.exists() else []
        hero_media = (
            user_clips[0] if user_clips
            else (
                self.hunter.fetch_web_photo(f"{name_ar} {nickname} لاعب الأخبار التقنية")
                or self.frame.make_placeholder_stadium_image(work / "legend_card.jpg", f"{name_ar}\n({nickname})")
            )
        )

        beats = [
            ("لغز اليوم", quiz["hook"], True, "مين الأسطورة المخفي؟"),
            ("تلميح 1 من 3", quiz["clue_1"], True, "تلميح رقم 1 — ركّز كويس!"),
            ("تلميح 2 من 3", quiz["clue_2"], True, "تلميح رقم 2 — قربت تعرفه؟"),
            ("تلميح 3 من 3", quiz["clue_3"], True, "آخر فرصة قبل الكشف!"),
            (f"الإجابة: {name_ar}", quiz["reveal"], False, "الحكاية الكاملة في الفيديو تحت!"),
        ]

        segs: List[Path] = []
        for idx, (tag, line, is_blurred, ticker) in enumerate(beats, 1):
            raw_w, _, _ = self.voice.synthesize(line, work / f"m_{idx:02d}_raw.wav", speaker="narrator_main")
            mix_w = self.voice.mix_with_ambient_or_crowd(raw_w, bed, work / f"m_{idx:02d}_mix.wav", bg_volume=0.14)
            seg = self.frame.render_framed_clip(
                media_source=hero_media,
                audio_wav=mix_w,
                out_mp4=work / f"m_{idx:02d}.mp4",
                orientation="9x16",
                top_title="استوديو الأخبار",
                badge_tag=tag,
                bottom_headline=ticker,
                subtitle_text=line[:95],
                ticker_label="لغز" if is_blurred else "أسطورة",
                mystery_blur=is_blurred,
                keep_source_audio=False,
            )
            segs.append(seg)

        out_mp4 = out_dir / "04_guess_the_legend.mp4"
        self._concat_segments(segs, out_mp4)
        print(f"  ✅ تم إنتاج الشورت #4: {out_mp4} ({probe_duration(out_mp4):.1f}s)")
        return out_mp4

    # SHORT #5: Friendly Debate ("صح ولا غلط؟")
    def build_short_05_debate_vs(self, brief: Dict[str, Any], out_dir: Path) -> Path:
        print("\n🔥 [الشورت 5/5] إنتاج شورت الجدل الودي (صح ولا غلط؟)...")
        work = out_dir / "_work_short05"
        work.mkdir(parents=True, exist_ok=True)
        bed = self._make_studio_bed(work / "bed.wav")

        q_seed = brief.get("news", {}).get("debate_question") or "هل أولوية غرفة الأخبار الآن فك القيد أم الصفقات الجديدة؟"
        fallback = {
            "question": q_seed,
            "side_a_label": "التمسك بالثلاثي لتثبيت الفريق",
            "side_b_label": "البيع الفوري لحل أزمة الفيفا",
            "intro_vo": f"سؤال النهاردة في صح ولا غلط هيقسم جمهور غرفة الأخبار نصين: {q_seed}",
            "side_a_vo": "الفريق الأول شايف إن الحفاظ على القوام الأساسي هو أهم حاجة عشان المنافسة على البطولات.",
            "side_b_vo": "لكن الفريق التاني بيقولك حل أزمة الـ 600 ألف دولار أولوية قصوى لإنهاء مشاكل القيد فوراً.",
            "outro_vo": "إنت مع الرأي الأول ولا التاني؟ اكتب صح ولا غلط ورأيك في الكومنتات عشان نناقشه بكرة!",
        }
        deb = _llm_json(
            f"حوّل هذا السؤال إلى شورت «صح ولا غلط؟» تفاعلي ودي بالعامية المصرية لقناة استوديو الأخبار: {q_seed}\n"
            'أعد JSON فقط: {"question": "السؤال مختصر", "side_a_label": "الرأي الأول في 6 كلمات", "side_b_label": "الرأي الثاني في 6 كلمات", "intro_vo": "جملة افتتاحية مثيرة", "side_a_vo": "شرح الرأي الأول في جملة", "side_b_vo": "شرح الرأي الثاني في جملة", "outro_vo": "خاتمة تشعل الكومنتات"}',
            fallback,
        )

        beats = [
            ("both", 50, deb["intro_vo"]),
            ("a", 62, deb["side_a_vo"]),
            ("b", 44, deb["side_b_vo"]),
            ("both", 55, deb["outro_vo"]),
        ]
        segs: List[Path] = []
        for idx, (hl, pct, line) in enumerate(beats, 1):
            raw_w, _, _ = self.voice.synthesize(line, work / f"d_{idx:02d}_raw.wav", speaker="anchor_male")
            mix_w = self.voice.mix_with_ambient_or_crowd(raw_w, bed, work / f"d_{idx:02d}_mix.wav", bg_volume=0.14)
            jpg = render_debate_vs_slide(
                work / f"d_{idx:02d}.jpg",
                question=deb["question"],
                side_a=deb["side_a_label"],
                side_b=deb["side_b_label"],
                pct_a=pct,
                highlight_side=hl,
            )
            segs.append(self._image_audio_to_segment(jpg, mix_w, work / f"d_{idx:02d}.mp4", zoom_speed=0.0007))

        out_mp4 = out_dir / "05_true_false_debate.mp4"
        self._concat_segments(segs, out_mp4)
        print(f"  ✅ تم إنتاج الشورت #5: {out_mp4} ({probe_duration(out_mp4):.1f}s)")
        return out_mp4

    def build_all_daily_shorts(self, brief: Dict[str, Any], out_dir: Path, manual_comments: Optional[List[str]] = None) -> List[Path]:
        out_dir.mkdir(parents=True, exist_ok=True)
        return [
            self.build_short_01_news_studio(brief, out_dir),
            self.build_short_02_comedy_2d(brief, out_dir),
            self.build_short_03_fans_reaction(brief, out_dir, manual_comments=manual_comments),
            self.build_short_04_mystery_legend(brief, out_dir),
            self.build_short_05_debate_vs(brief, out_dir),
        ]

    # SHORT #4: Newsroom Quiz & Golden Fact (21s, NO voiceover — Music + Countdown Ticks + Newsroom Crowd Roar)
    def build_short_04_quiz(self, brief: Dict[str, Any], out_dir: Path) -> Path:
        from src.shorts.short_quiz_trivia import build_quiz_short
        out_mp4 = out_dir / "04_newsroom_quiz_trivia.mp4"
        return build_quiz_short(out_mp4=out_mp4)

    # SHORT #5: Promo Highlight from Latest Full Documentary Episode (45-55s, Pitch-Green + Live Waveform + CTA)
    def build_short_05_promo(self, brief: Dict[str, Any], out_dir: Path, episode_num: int = 1) -> Path:
        from src.shorts.short_promo_episode import build_promo_short_from_episode
        out_mp4 = out_dir / f"05_promo_ep{episode_num:02d}_highlight.mp4"
        return build_promo_short_from_episode(episode_num=episode_num, out_mp4=out_mp4)
