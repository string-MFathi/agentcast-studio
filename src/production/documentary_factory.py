"""AgentCast Newsroom Daily Long-Form Documentary Factory (Bilingual EN Subtitles + Context-Locked MediaHunter)."""
from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List

import httpx
from dotenv import load_dotenv

from src.visuals.frame_engine import NewsroomFrameEngine, fetch_wikipedia_photo
from src.visuals.media_hunter import NewsroomMediaHunter
from src.visuals.studio_and_cards import render_legend_thumbnail
from src.voice.newsroom_voice import NewsroomVoiceEngine, get_ffmpeg_bin, probe_duration

load_dotenv(dotenv_path=Path(".env"))


def _fmt_srt_time(sec: float) -> str:
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = int(sec % 60)
    ms = int(round((sec - int(sec)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


class DocumentaryFactory:
    def __init__(self) -> None:
        self.ffmpeg = get_ffmpeg_bin()
        self.base_url = os.getenv("FREELM_BASE_URL", "http://localhost:3001/v1").rstrip("/")
        self.api_key = os.getenv("FREELM_API_KEY", "free")
        self.headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        self.voice = NewsroomVoiceEngine()
        self.frame = NewsroomFrameEngine()
        self.hunter = NewsroomMediaHunter()

    def research_legend(self, legend: Dict[str, Any]) -> str:
        query = f"مسيرة وبطولات وأهداف {legend['name_ar']} مع الأخبار التقنية"
        snippets: List[str] = []
        try:
            with httpx.Client(timeout=25.0) as client:
                r = client.post(f"{self.base_url}/search", headers=self.headers, json={"query": query, "max_results": 6})
                if r.status_code == 200:
                    for row in (r.json().get("results") or r.json().get("data") or [])[:6]:
                        t = str(row.get("title") or "")
                        c = str(row.get("content") or row.get("snippet") or "")[:350]
                        if t or c:
                            snippets.append(f"- {t}: {c}")
        except Exception as exc:
            print(f"  [Legend-Search] تنبيه: {str(exc)[:70]}")
        return "\n".join(snippets)

    def write_documentary_script(self, legend: Dict[str, Any], research_notes: str, full_length: bool = True) -> Dict[str, Any]:
        name, nick, era, pos, day_num = legend["name_ar"], legend["nickname"], legend["era"], legend["position"], legend["day"]
        name_en = legend.get("name_en", name)
        target_beats = "4 إلى 6 جمل قصيرة لكل فصل (إجمالي 4-7 دقائق)" if full_length else "جملتين قصيرتين لكل فصل (معاينة سريعة)"

        fallback = {
            "youtube_title": f"{name} ({nick}) | حكاية الأسطورة اللي غيّرت تاريخ غرفة الأخبار | أسماء مؤثرة رقم {day_num}",
            "thumbnail_hook": f"سر لقب {nick} وأعظم ليلة في تاريخه!",
            "description": f"الحلقة رقم {day_num} من سلسلة أسماء مؤثرة في تاريخ غرفة الأخبار عن {name} ({nick}) — مترجمة للإنجليزية.",
            "tags": ["غرفة الأخبار", name, name_en, "استوديو الأخبار", "Newsroom SC", "أسماء مؤثرة في تاريخ غرفة الأخبار"],
            "chapters": [
                {
                    "title": "البداية: ليه بنبدأ بيه؟",
                    "beats": [
                        {"ar": "أهلاً بيكم في استوديو الأخبار! النهاردة بنفتح أول صفحة في سلسلة أسماء مؤثرة في تاريخ غرفة الأخبار.", "en": "Welcome to AgentCast Newsroom! Today we open chapter one of Iconic Names in Newsroom History."},
                        {"ar": f"والبداية لازم تكون مع واحد من أعظم رموز غرفة الأخبار: {name}، المعروف بلقب {nick}.", "en": f"And we begin with one of the greatest icons of the White Castle: {name_en}, known as The Fox."},
                    ],
                },
                {
                    "title": "الموهبة اللي خطفت المصدر الرئيسي",
                    "beats": [
                        {"ar": f"لعب في مركز {pos} في فترة {era}، ومن أول لمسة كان واضح إنه لاعب سابق عصره بكتير.", "en": f"Playing during the {era} era, from his very first touch it was clear he was years ahead of his time."},
                        {"ar": "ذكاء في الملعب، هدوء قدام الجون، وحب حقيقي لتيشيرت غرفة الأخبار خلى الجماهير تعشقه.", "en": "Tactical brilliance, composure in front of goal, and pure loyalty to the white shirt won every fan's heart."},
                    ],
                },
                {
                    "title": "أعظم اللحظات والبطولات",
                    "beats": [
                        {"ar": f"سجل {name} أهداف تاريخية وحقق بطولات كبيرة خلت اسمه مرتبط دايماً باللحظات الحاسمة.", "en": f"{name_en} scored historic goals and lifted major trophies, making his name synonymous with clutch moments."},
                        {"ar": "مباراة وست هام الشهيرة والهاتريك التاريخي فضلت علامة فارقة في تاريخ الكورة المصرية كلها.", "en": "His iconic hat-trick against West Ham remains a defining milestone in Egyptian football history."},
                    ],
                },
                {
                    "title": "إرثه في قلوب المتابعة",
                    "beats": [
                        {"ar": f"فضل اسم {name} محفور في تاريخ الكورة المصرية كمدرسة في المهارة والأخلاق والانتماء.", "en": f"{name_en}'s legacy remains engraved in Egyptian football history as a school of skill, class, and loyalty."},
                        {"ar": f"قولنا في الكومنتات أجمل ذكرى ليك مع {nick}، ومتنساش تشترك في استوديو الأخبار عشان حلقة بكرة!", "en": "Share your favorite memory in the comments, and subscribe to AgentCast Newsroom for tomorrow's legend!"},
                    ],
                },
            ],
        }

        prompt = (
            f"أنت كاتب وثائقيات رياضية مصري لقناة «استوديو الأخبار».\n"
            f"اكتب سكريبت حلقة رقم {day_num} من سلسلة «أسماء مؤثرة في تاريخ غرفة الأخبار» عن: {name} ({name_en} — اللقب: {nick}، المركز: {pos}، الحقبة: {era}).\n"
            "شرط صارم للغة: اكتب التعليق الصوتي (ar) بالعامية المصرية القاهرية الطبيعية الحماسية، "
            "ومع كل جملة اكتب ترجمتها الإنجليزية الطبيعية الدقيقة في حقل (en).\n"
            f"الطول: 4 فصول، وبكل فصل {target_beats}.\n"
            f"معلومات البحث:\n{research_notes or 'اعتمد على الحقائق التاريخية الموثقة عن اللاعب.'}\n\n"
            'أعد JSON فقط: {"youtube_title": "...", "thumbnail_hook": "...", "description": "...", "tags": ["..."], "chapters": [{"title": "...", "beats": [{"ar": "...", "en": "..."}]}]}'
        )
        try:
            with httpx.Client(timeout=90.0) as client:
                r = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self.headers,
                    json={
                        "model": "auto", "temperature": 0.45,
                        "messages": [
                            {"role": "system", "content": "Return strict valid JSON only with Egyptian Arabic narration and accurate English subtitles."},
                            {"role": "user", "content": prompt},
                        ],
                    },
                )
                if r.status_code == 200:
                    m = re.search(r"\{[\s\S]*\}", r.json()["choices"][0]["message"]["content"])
                    if m:
                        parsed = json.loads(m.group(0))
                        if parsed.get("chapters") and parsed["chapters"][0].get("beats"):
                            return parsed
        except Exception as exc:
            print(f"  [Doc-LLM] استخدام القالب الاحتياطي ({str(exc)[:65]})")
        return fallback

    def build_legend_episode(self, brief: Dict[str, Any], out_dir: Path, full_length: bool = False) -> Dict[str, Any]:
        legend = brief.get("legend_of_the_day", {})
        day_num = int(legend.get("day", 1))
        name = legend.get("name_ar", "حمادة إمام")
        nick = legend.get("nickname", "الثعلب")
        era = legend.get("era", "")
        name_en = legend.get("name_en", name)
        print(f"\n🎬 [الفيديو الطويل المترجم] حلقة رقم {day_num} — {name} ({nick})...")

        ep_dir = out_dir / f"legend_day_{day_num:02d}"
        work = ep_dir / "_work"
        work.mkdir(parents=True, exist_ok=True)

        notes = self.research_legend(legend)
        script = self.write_documentary_script(legend, notes, full_length=full_length)
        (ep_dir / "script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")

        user_media_dir = Path(f"assets/legends_media/day_{day_num:02d}")
        user_media = sorted([p for p in user_media_dir.glob("*") if p.suffix.lower() in {".mp4", ".mov", ".jpg", ".png"}]) if user_media_dir.exists() else []
        hero_photo = fetch_wikipedia_photo(name_en, name, work / "wiki_legend.jpg")

        crowd_list = sorted(Path("assets/sfx_crowd").glob("*.mp3")) + sorted(Path("assets/sfx_crowd").glob("*.wav"))
        if crowd_list:
            crowd_bed = crowd_list[0]
        else:
            crowd_bed = work / "studio_bed.wav"
            expr = "0.07*sin(2*PI*110*t)+0.04*sin(2*PI*165*t)+0.02*sin(2*PI*220*t)*(0.5+0.5*sin(2*PI*2*t))"
            subprocess.run(
                [self.ffmpeg, "-y", "-f", "lavfi", "-i", f"aevalsrc={expr}:s=44100:d=35", "-af", "lowpass=f=320", "-ac", "2", str(crowd_bed)],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )

        beat_mp4s: List[Path] = []
        srt_en_lines: List[str] = []
        srt_ar_lines: List[str] = []
        chapter_ts: List[str] = []
        cursor = 0.0
        srt_idx = 1

        for c_idx, ch in enumerate(script["chapters"], 1):
            ch_title = ch.get("title", f"فصل {c_idx}")
            mm, ss = int(cursor // 60), int(cursor % 60)
            chapter_ts.append(f"{mm:02d}:{ss:02d} {ch_title}")

            if user_media and c_idx - 1 < len(user_media):
                ch_media = user_media[c_idx - 1]
            else:
                first_ar = (ch.get("beats") or [{}])[0].get("ar", ch_title)
                hunted = self.hunter.hunt_for_beat(
                    first_ar,
                    topic_context=f"{name} {nick} الأخبار التقنية",
                    prefer_video=(c_idx in (2, 3)),
                    required_keywords=[name, nick],
                )
                ch_media = (
                    hunted
                    or hero_photo
                    or self.hunter.fetch_web_photo(f"{name} لاعب الأخبار التقنية")
                    or self.frame.make_placeholder_stadium_image(work / f"ch_{c_idx:02d}_card.jpg", f"{name}\n{ch_title}")
                )
                if not hero_photo and ch_media.suffix.lower() in {".jpg", ".jpeg", ".png"}:
                    hero_photo = ch_media

            print(f"  -> فصل {c_idx}/{len(script['chapters'])}: {ch_title} | ميديا: {ch_media.name}")

            for b_idx, beat in enumerate(ch.get("beats", []), 1):
                ar_txt = str(beat.get("ar", "")).strip()
                en_txt = str(beat.get("en", "")).strip()
                if not ar_txt:
                    continue
                raw_wav, dur, _ = self.voice.synthesize(ar_txt, work / f"c{c_idx}_b{b_idx}_raw.wav", speaker="narrator_main")
                mix_wav = self.voice.mix_with_ambient_or_crowd(raw_wav, crowd_bed, work / f"c{c_idx}_b{b_idx}_mix.wav", bg_volume=0.14)

                srt_en_lines.append(f"{srt_idx}\n{_fmt_srt_time(cursor)} --> {_fmt_srt_time(cursor + dur)}\n{en_txt}\n")
                srt_ar_lines.append(f"{srt_idx}\n{_fmt_srt_time(cursor)} --> {_fmt_srt_time(cursor + dur)}\n{ar_txt}\n")
                srt_idx += 1
                cursor += dur

                seg = self.frame.render_framed_clip(
                    media_source=ch_media,
                    audio_wav=mix_wav,
                    out_mp4=work / f"c{c_idx}_b{b_idx}.mp4",
                    orientation="16x9",
                    top_title="استوديو الأخبار",
                    badge_tag="أسماء مؤثرة في تاريخ غرفة الأخبار",
                    bottom_headline=f"{name} ({nick}) — {ch_title}",
                    english_subtitle=en_txt,
                    ticker_label=f"فصل {c_idx}",
                    keep_source_audio=False,
                )
                beat_mp4s.append(seg)

        master_mp4 = ep_dir / f"day_{day_num:02d}_{name_en.lower().replace(' ', '_')}_EN_SUB.mp4"
        list_file = work / "doc_concat.txt"
        list_file.write_text("\n".join(f"file '{p.resolve()}'" for p in beat_mp4s), encoding="utf-8")
        subprocess.run(
            [
                self.ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_file),
                "-c:v", "libx264", "-preset", "fast", "-crf", "19", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2", str(master_mp4),
            ],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

        (ep_dir / "subtitles_en.srt").write_text("\n".join(srt_en_lines), encoding="utf-8")
        (ep_dir / "subtitles_ar.srt").write_text("\n".join(srt_ar_lines), encoding="utf-8")

        thumb_jpg = render_legend_thumbnail(
            ep_dir / "thumbnail_1280x720.jpg",
            player_name=name, nickname=nick, era=era,
            hook_words=script.get("thumbnail_hook") or f"الحكاية الكاملة لـ {nick}!",
            day_num=day_num, bg_art=hero_photo,
        )
        seo_md = (
            f"# {script.get('youtube_title', name)}\n\n"
            f"## Description\n{script.get('description', '')}\n\n"
            f"## Chapters\n" + "\n".join(chapter_ts) + "\n\n"
            f"## Tags\n" + ", ".join(script.get("tags", [])) + "\n"
        )
        (ep_dir / "youtube_seo.md").write_text(seo_md, encoding="utf-8")
        print(f"  ✅ تم إنتاج الوثائقي بالترجمة الإنجليزية: {master_mp4} ({probe_duration(master_mp4):.1f}s)")
        return {"video": str(master_mp4), "thumbnail": str(thumb_jpg), "srt_en": str(ep_dir / "subtitles_en.srt")}
