"""PostgreSQL Store & 90-Day Strategy Constitution for Channel #3: ShortsStudio | Before You Build (/shorts_studio)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

from src.db.postgres_store import get_pool

ROOT = Path(__file__).resolve().parent.parent.parent
SHORTS_STUDIO_OUT_DIR = ROOT / "output/shorts_studio"

BRAND_CONSTITUTION: Dict[str, Any] = {
    "public_name": os.getenv("STUDIO_BRAND_NAME", "Demo Shorts Studio").strip(),
    "series_name": os.getenv("STUDIO_SERIES_NAME", "AI Engineering Shorts").strip(),
    "email": os.getenv("STUDIO_CONTACT_EMAIL", "").strip(),
    "platforms": ["YouTube Shorts", "X", "LinkedIn"],
    "positioning": "Concise, evidence-backed technical breakdowns of AI engineering systems, architectures, and guardrails.",
    "bio": "Demo Shorts Studio — practical AI engineering breakdowns and production lessons.",
    "character_spec": {
        "name": "Host",
        "glasses": False,
        "eye_color": "neutral",
        "shirt_color": "#0E3A40",
        "accent_orange": "#E4632B",
        "canvas_cream": "#F7EDE0",
        "eye_hex": "#1F8A5B",
        "expressions": ["excited", "skeptical", "shocked", "thinking", "happy"],
        "supporting_cast": ["Builder", "Bot"],
    },
    "guardrails": [
        "Never cite unverified metrics, client names, or unsupported claims.",
        "Label experimental demos clearly before publication.",
        "Block any term listed in the BLOCKED_BRANDS environment variable.",
    ],
    "proven_demos": [
        "1-call batched TTS + FFmpeg silencedetect splitting (80% API quota reduction).",
        "LangGraph PostgresSaver HITL interrupt() / Command(resume=...) approval gate.",
    ],
}

SEED_READY_DAYS: List[Dict[str, Any]] = [
    {
        "day_num": 1,
        "pillar": "before_you_build",
        "title_ar": "زي أوبر بس بميزانية شاورما",
        "hook_text": "أبغى تطبيق زي أوبر… بس بميزانية شاورما",
        "is_experimental": False,
        "script_json": {
            "hook_text": "أبغى تطبيق زي أوبر… بس بميزانية شاورما",
            "is_experimental": False,
            "example_badge": "",
            "beats": [
                {"type": "hook", "speaker": "shorts_studio", "expression": "skeptical", "on_screen": "أبغى تطبيق زي أوبر… بس بميزانية شاورما", "spoken": "أبغى تطبيق زي أوبر… بس بميزانية شاورما!"},
                {"type": "dialogue", "speaker": "abualfikra", "expression": "excited", "on_screen": "عندي فكرة تطبيق زي أوبر للغسيل!", "spoken": "عندي فكرة! تطبيق زي أوبر، بس للغسيل."},
                {"type": "dialogue", "speaker": "shorts_studio", "expression": "skeptical", "on_screen": "حلو. كم مغسلة كلمت؟", "spoken": "حلو. كم مغسلة كلمت؟"},
                {"type": "dialogue", "speaker": "abualfikra", "expression": "shocked", "on_screen": "ولا وحدة… بس الشعار جاهز!", "spoken": "ولا وحدة. بس الشعار جاهز!"},
                {"type": "steps", "speaker": "shorts_studio", "expression": "thinking", "title": "قبل الشعار، سوّ ثلاث أشياء:", "steps": ["كلّم 10 مغاسل", "استقبل الطلبات بواتساب أسبوعين", "عدّ مين دفع فعلاً"], "spoken": "قبل الشعار، سوّ ثلاث أشياء. كلّم عشر مغاسل، استقبل الطلبات بواتساب أسبوعين، وعدّ مين دفع فعلاً."},
                {"type": "takeaway", "speaker": "shorts_studio", "expression": "happy", "on_screen": "إذا ما طلب أحد بالواتساب، التطبيق ما راح يقنعه.", "spoken": "إذا ما طلب أحد بالواتساب، التطبيق ما راح يقنعه."},
                {"type": "cta", "speaker": "shorts_studio", "expression": "happy", "on_screen": "اكتب فكرتك في 3 أسطر، وأرد عليك بأول سؤال.", "spoken": "اكتب فكرتك في ثلاث أسطر، وأرد عليك بأول سؤال."},
            ],
        },
        "post_text": "أبغى تطبيق زي أوبر… بس بميزانية شاورما.\n\nكثير أصحاب أفكار يبدأون بالشعار والتصميم والبرمجة قبل ما يكلمون عميل واحد.\nالنتيجة؟ شهور شغل وميزانية تضيع على تطبيق ما يستخدمه أحد.\n\nاستوديو الشورتس أي سطر كود:\n• كلّم 10 عملاء أو مزودي خدمة بنفسك.\n• استقبل الطلبات بواتساب أسبوعين.\n• عدّ كم واحد دفع فعلاً مو بس قال «فكرة حلوة».\n\nوش أكثر فكرة سمعتها تبدأ بجملة «زي أوبر بس…»؟\n\nفتحي | استوديو الشورتس",
    },
    {
        "day_num": 2,
        "pillar": "before_you_build",
        "title_ar": "بسيطة… يومين وتخلص",
        "hook_text": "بسيطة… يومين وتخلص",
        "is_experimental": False,
        "script_json": {
            "hook_text": "بسيطة… يومين وتخلص",
            "is_experimental": False,
            "example_badge": "",
            "beats": [
                {"type": "hook", "speaker": "shorts_studio", "expression": "shocked", "on_screen": "بسيطة… يومين وتخلص!", "spoken": "بسيطة… يومين وتخلص!"},
                {"type": "dialogue", "speaker": "abualfikra", "expression": "excited", "on_screen": "بس زر دفع. يومين!", "spoken": "بس زر دفع. يومين وتخلص!"},
                {"type": "steps", "speaker": "shorts_studio", "expression": "skeptical", "title": "الزر يومين… والباقي؟", "steps": ["حالة الاسترجاع", "إصدار الفاتورة", "الدفع اللي انخصم وما وصل"], "spoken": "الزر يومين. بس الاسترجاع، والفاتورة، والدفع اللي انخصم وما وصل؟"},
                {"type": "takeaway", "speaker": "shorts_studio", "expression": "thinking", "on_screen": "اسأل قبل أي ميزة: وش يصير لما تفشل؟", "spoken": "اسأل قبل أي ميزة: وش يصير لما تفشل؟ هنا يطلع الوقت الحقيقي."},
                {"type": "cta", "speaker": "shorts_studio", "expression": "happy", "on_screen": "الميزة مو الزر… الميزة كل اللي يصير بعده.", "spoken": "الميزة مو الزر. الميزة كل اللي يصير بعده. وش أكثر ميزة انقال لك عنها يومين؟"},
            ],
        },
        "post_text": "«بسيطة… زر دفع ويومين وتخلص».\n\nأغلب تأخير المشاريع التقنية ما يجي من الميزة نفسها، يجي من الحالات اللي تصير لما شي يفشل.\n\nقبل ما تقدّر وقت أي ميزة:\n• اسأل وش يصير في الاسترجاع والإلغاء.\n• احسب الفاتورة والإشعارات والسجلات.\n• خطط لحالة الدفع اللي انخصم وما وصل.\n\nوش أكثر ميزة سمعت عنها «بسيطة يومين» وأخذت شهر؟\n\nفتحي | استوديو الشورتس",
    },
    {
        "day_num": 3,
        "pillar": "agents_no_chaos",
        "title_ar": "البوت اللي وعد العميل بكل شي",
        "hook_text": "البوت قال للعميل: أبشر!",
        "is_experimental": True,
        "script_json": {
            "hook_text": "البوت قال للعميل: أبشر!",
            "is_experimental": True,
            "example_badge": "مثال تجريبي على متجر وهمي",
            "beats": [
                {"type": "hook", "speaker": "shorts_studio", "expression": "shocked", "on_screen": "البوت قال للعميل: أبشر!", "spoken": "البوت قال للعميل: أبشر!"},
                {"type": "dialogue", "speaker": "abualfikra", "expression": "excited", "on_screen": "أبغى أرجّع المنتج بعد 3 شهور", "spoken": "العميل يقول: أبغى أرجّع المنتج بعد ثلاثة شهور."},
                {"type": "dialogue", "speaker": "bot", "expression": "excited", "on_screen": "أبشر! رجعنا لك فلوسك!", "spoken": "البوت يرد بكل ثقة: أبشر، رجعنا لك فلوسك!"},
                {"type": "steps", "speaker": "shorts_studio", "expression": "skeptical", "title": "قاعدة الوكيل الآمن:", "steps": ["الـ AI يفهم الكلام فقط", "قرار الفلوس تحكمه قواعد مكتوبة", "الحالات الغريبة تروح لموظف"], "spoken": "مين قال؟ القاعدة: الذكاء الاصطناعي يفهم الكلام. قرار الفلوس تحكمه قواعد مكتوبة، والحالات الغريبة تروح لموظف."},
                {"type": "example", "speaker": "shorts_studio", "expression": "thinking", "title": "من مشروعي (نسخة تجريبية):", "points": ["وكيل مرتجعات على متجر وهمي", "يحكمه 6 قواعد سياسة صارمة", "اجتاز 19 من 19 اختباراً"], "spoken": "في مشروعي التجريبي: وكيل مرتجعات على متجر وهمي، فيه ست قواعد سياسة، واجتاز تسعطعش من تسعطعش اختبار."},
                {"type": "cta", "speaker": "shorts_studio", "expression": "happy", "on_screen": "وش أكثر سؤال يتكرر على فريقك؟", "spoken": "وش أكثر سؤال يتكرر على فريقك اليوم؟"},
            ],
        },
        "post_text": "البوت قال للعميل: أبشر، رجّعنا لك فلوسك! (بعد 3 شهور من الشراء).\n\nأخطر غلطة في وكلاء خدمة العملاء إنك تعطي النموذج حرية القرار المالي بدون قواعد مكتوبة.\n\nالقاعدة العملية:\n• الـ AI يفهم نية العميل فقط.\n• قرار الفلوس والاسترجاع تحكمه قواعد سياسة ثابتة.\n• أي حالة استثنائية تروح لموظف بشري.\n(في مشروعي التجريبي على متجر وهمي: 6 قواعد سياسة، اجتازت 19/19 اختبار).\n\nوش أكثر سؤال يتكرر يومياً على فريق خدمة العملاء عندكم؟\n\nفتحي | استوديو الشورتس",
    },
    {
        "day_num": 4,
        "pillar": "agents_no_chaos",
        "title_ar": "خليته يشتغل 13 يوم وما أرسل شي",
        "hook_text": "خليته يشتغل 13 يوم… وما خليته يرسل شي",
        "is_experimental": True,
        "script_json": {
            "hook_text": "خليته يشتغل 13 يوم… وما خليته يرسل شي",
            "is_experimental": True,
            "example_badge": "تجربة DRY_RUN تجريبية",
            "beats": [
                {"type": "hook", "speaker": "shorts_studio", "expression": "thinking", "on_screen": "خليته يشتغل 13 يوم… وما أرسل شي!", "spoken": "خليته يشتغل ثلاثطعش يوم… وما خليته يرسل شي."},
                {"type": "example", "speaker": "shorts_studio", "expression": "skeptical", "title": "نتائج وضع DRY_RUN التجريبي:", "points": ["يقترح الإجراء وما ينفّذ تلقائياً", "25 طلب إجراء للوكلاء احتاج موافقة", "رفضت 8 طلبات تحكم منها قبل التنفيذ"], "spoken": "جرّبت نظام وكلاء بوضع تجريبي، يقترح وما ينفذ. خمسة وعشرين طلب إجراء للوكلاء احتاج موافقة، ورفضت ثمانية طلبات تحكم منها قبل التنفيذ."},
                {"type": "dialogue", "speaker": "bot", "expression": "shocked", "on_screen": "كنت واثق!", "spoken": "البوت زعلان يقول: كنت واثق!"},
                {"type": "steps", "speaker": "shorts_studio", "expression": "happy", "title": "الثقة مو دليل — التدرج الصح:", "steps": ["ابدأ بالاقتراح فقط", "ثم الموافقة البشرية", "ثم أعطِه الصلاحية شوي شوي"], "spoken": "الثقة مو دليل. ابدأ بالاقتراح، ثم الموافقة، ثم أعطِه الصلاحية شوي شوي."},
                {"type": "cta", "speaker": "shorts_studio", "expression": "happy", "on_screen": "وكيل بلا زر «لا» مو مساعد… مغامرة.", "spoken": "وكيل بلا زر لا مو مساعد، مغامرة."},
            ],
        },
        "post_text": "خليته يشتغل 13 يوم… وما خليته يرسل شي تلقائياً.\n\nفي تجربة DRY_RUN تجريبية لنظام وكلاء، طلع 25 طلب إجراء وتحكم محتاج موافقة بشرية — ورفضت 8 طلبات منها قبل التنفيذ.\n\nالتدرّج الآمن لأي Agent في شركتك:\n• ابدأ بوضع الاقتراح فقط (DRY_RUN).\n• أضف موافقة بشرية على الإجراءات الحساسة.\n• افتح الصلاحية تدريجياً بعد ما تثبت النتائج.\n\nلو بتشغّل وكيل ذكي في شغلك اليوم، وش الإجراء اللي مستحيل تخليه ينفذه بدون موافقتك؟\n\nفتحي | استوديو الشورتس",
    },
    {
        "day_num": 5,
        "pillar": "agents_no_chaos",
        "title_ar": "أحسن إجابة للبوت: ما أدري",
        "hook_text": "أحسن إجابة للبوت: ما أدري",
        "is_experimental": False,
        "script_json": {
            "hook_text": "أحسن إجابة للبوت: ما أدري",
            "is_experimental": False,
            "example_badge": "",
            "beats": [
                {"type": "hook", "speaker": "shorts_studio", "expression": "thinking", "on_screen": "أحسن إجابة للبوت: ما أدري", "spoken": "أحسن إجابة للبوت: ما أدري!"},
                {"type": "dialogue", "speaker": "abualfikra", "expression": "excited", "on_screen": "كم رصيد إجازاتي؟", "spoken": "الموظف يسأل: كم رصيد إجازاتي؟"},
                {"type": "dialogue", "speaker": "bot", "expression": "excited", "on_screen": "النسخة الغلط: 45 يوم! استمتع", "spoken": "البوت الغلط يرد بثقة: خمسة وأربعين يوم! استمتع."},
                {"type": "steps", "speaker": "shorts_studio", "expression": "skeptical", "title": "قاعدة المصادر والصلاحيات:", "steps": ["ما في مصدر؟ ما في إجابة", "ما عندك صلاحية؟ ما تشوف", "«ما لقيت المعلومة» إجابة ذكية"], "spoken": "النسخة الصح تقول: ما لقيت المعلومة في المستندات المسموحة لك. إذا ما في مصدر، ما في إجابة. وإذا ما عندك صلاحية، ما تشوف."},
                {"type": "cta", "speaker": "shorts_studio", "expression": "happy", "on_screen": "«ما أدري» أرخص من إجابة غلط بثقة.", "spoken": "ما أدري أرخص من إجابة غلط بثقة."},
            ],
        },
        "post_text": "أحسن إجابة للبوت: «ما أدري».\n\nأكبر خطر في بوتات الشركات مو إنها ما تعرف الجواب، الخطر إنها تألّف جواب غلط بكل ثقة.\n\nعشان تبني بوت يعتمد عليه:\n• اربطه بمصادر رسمية فقط (ما في مصدر = ما في إجابة).\n• طبّق صلاحيات الوصول قبل استرجاع المعلومة.\n• اعتبر «ما لقيت المعلومة» علامة نجاح مو فشل.\n\nهل سبق وبوت أعطاك إجابة واثقة وطلعت غلط بالكامل؟\n\nفتحي | استوديو الشورتس",
    },
    {
        "day_num": 6,
        "pillar": "idea_on_table",
        "title_ar": "فكرة SaaS: متابعة ضمان الأجهزة للمنشآت",
        "hook_text": "فكرة SaaS: متابعة ضمان الأجهزة للمنشآت",
        "is_experimental": False,
        "script_json": {
            "hook_text": "فكرة SaaS: متابعة ضمان الأجهزة للمنشآت",
            "is_experimental": False,
            "example_badge": "",
            "beats": [
                {"type": "hook", "speaker": "shorts_studio", "expression": "thinking", "on_screen": "فكرة SaaS: متابعة ضمان الأجهزة للمنشآت", "spoken": "فكرة SaaS على الطاولة: متابعة ضمان الأجهزة للمنشآت."},
                {"type": "dialogue", "speaker": "shorts_studio", "expression": "shocked", "on_screen": "المكيف خرب… وفاتورة الضمان في جوال موظف استقال!", "spoken": "المكيف خرب، وفاتورة الضمان؟ في جوال موظف استقال!"},
                {"type": "steps", "speaker": "shorts_studio", "expression": "happy", "title": "الحل المقترح + اختبار الجدوى:", "steps": ["صورة الفاتورة فقط", "تنبيه قبل انتهاء الضمان", "اسأل 10 مكاتب كم خسروا فعلاً"], "spoken": "الحل: صورة الفاتورة وتنبيه قبل انتهاء الضمان. بس قبل البناء، اسأل عشر مكاتب: كم دفعتوا على شي كان تحت الضمان؟"},
                {"type": "cta", "speaker": "shorts_studio", "expression": "skeptical", "on_screen": "إذا الجواب «ولا ريال»… اترك الفكرة!", "spoken": "إذا الجواب ولا ريال، اترك الفكرة. وش رأيك فيها؟"},
            ],
        },
        "post_text": "فكرة SaaS على الطاولة: متابعة ضمان الأجهزة للمنشآت والمكاتب.\n\nالمكيف أو الطابعة تخرب، وتكتشف إن فاتورة الضمان ضايعة في جوال موظف استقال من سنة.\n\nقبل ما تكتب سطر كود للفكرة:\n• الفكرة ببساطة: تصوير الفاتورة + تنبيه قبل انتهاء الضمان.\n• الاختبار الحقيقي: اسأل 10 مكاتب كم دفعوا السنة الماضية على صيانة أجهزة كانت تحت الضمان.\n• إذا الجواب «ولا ريال»، اترك الفكرة فوراً.\n\nتتوقع الشركات تدفع اشتراك شهري لحل هذه المشكلة ولا يكفيهم ملف Drive؟\n\nفتحي | استوديو الشورتس",
    },
]

SEED_EXTRA_TITLES: List[tuple[str, str]] = [
    ("before_you_build", "عميلك يقول «أبغى كل شي». وش تحذف؟"),
    ("before_you_build", "الـMVP مو تطبيق ناقص."),
    ("before_you_build", "مين المستخدم ومين الدافع؟"),
    ("before_you_build", "دراسة جدوى في صفحة واحدة."),
    ("before_you_build", "«آخر تعديل» رقم 14."),
    ("before_you_build", "متى يكفيك Excel؟"),
    ("agents_no_chaos", "متى تحتاج Agent ومتى يكفي زر؟"),
    ("agents_no_chaos", "RAG بدون مصطلحات: المكتبة والموظف الجديد."),
    ("agents_no_chaos", "الـPrompt مو نظام أمان."),
    ("agents_no_chaos", "كيف تختبر بوت قبل ما يشوفه العميل؟"),
    ("agents_no_chaos", "البوت يفهم الخليجي؟ جرّبه."),
    ("agents_no_chaos", "تكلفة الرسالة الواحدة: من يحسبها؟"),
    ("before_you_build", "تسليم المشروع: وش لازم تستلم من المطور؟"),
    ("behind_scenes", "الاجتماع اللي كان ممكن يكون رسالة."),
    ("before_you_build", "سبع أسئلة قبل ما توقع مع شركة برمجة."),
    ("behind_scenes", "فريقك 9 أشخاص: من يقرر؟ (يحتاج قصتك الحقيقية)"),
    ("before_you_build", "ميزة ما استخدمها أحد."),
    ("idea_on_table", "أول 10 عملاء بدون إعلانات."),
    ("behind_scenes", "غلطة تعلمتها من إدارة العمليات (يحتاج قصتك الحقيقية)"),
    ("behind_scenes", "ليش قلت للعميل: لا تبني هذا (يحتاج قصتك الحقيقية)"),
]

DEFAULT_NEXT90_STRATEGY: Dict[str, Any] = {
    "version": 1,
    "summary": "مسودة استراتيجية الـ 90 يوماً التالية (اليوم 91 إلى 180) — تتطور تلقائياً مع مشرفك الذكي بناءً على الفيديوهات التي تجلب أعلى محادثات خاصة ومكالمات تشخيص.",
    "winning_pillars_to_double_down": [
        "رصد أعلى محور جلب محادثات خاصة (DM) ومكالمات 20 دقيقة خلال أول 30 و60 و90 يوم.",
        "تحويل أكثر 5 أسئلة تكررت في التعليقات إلى سلسلة «دراسة حالة حيّة» مع فريق التطوير.",
    ],
    "viral_patterns_detected": [
        "خطافات المواقف الواقعية القصيرة (0–3ث) بمفارقة ساخرة خفيفة بدون استهزاء بأحد.",
        "أمثلة الوكلاء الآمنة بوسم «تجريبي» وأرقام حقيقية قابلة للإثبات.",
    ],
    "offer_and_funnel_upgrades": [
        "تحويل قائمة فحص «استوديو الشورتس» (صفحة واحدة) إلى Lead Magnet يرفع المحادثات الخاصة.",
        "تجهيز باقة أسبوعين «نموذج أولي + وكيل تجريبي بموافقة بشرية» بسعر واضح.",
    ],
    "platform_expansion_rules": [
        "التركيز في أول 90 يوم على X وTikTok وFacebook فقط، وبعد ثبات القالب يتم تقييم التوسع إلى منصات أخرى.",
    ],
    "next_experiments": [
        "مقارنة توقيت النشر (8 صباحاً مقابل 8 مساءً بتوقيت الرياض) بعد أول 14 يوم.",
        "اختبار فيديوهات حوارية بين فتحي والمُحاوِر مقابل فيديوهات شاشة مباشرة للوكيل.",
    ],
}


def init_shorts_studio_schema() -> None:
    with get_pool().connection() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shorts_studio_days (
                day_num INTEGER PRIMARY KEY,
                pillar TEXT NOT NULL DEFAULT 'before_you_build',
                day_of_week TEXT NOT NULL DEFAULT '',
                format_type TEXT NOT NULL DEFAULT '',
                title_ar TEXT NOT NULL DEFAULT '',
                hook_text TEXT NOT NULL DEFAULT '',
                is_experimental BOOLEAN NOT NULL DEFAULT FALSE,
                script_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                post_text TEXT NOT NULL DEFAULT '',
                x_thread_json JSONB NOT NULL DEFAULT '[]'::jsonb,
                status TEXT NOT NULL DEFAULT 'planned',
                video_path TEXT NOT NULL DEFAULT '',
                viral_notes TEXT NOT NULL DEFAULT '',
                metrics_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shorts_studio_chat_messages (
                id SERIAL PRIMARY KEY,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                meta_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shorts_studio_next90_strategy (
                id INTEGER PRIMARY KEY DEFAULT 1,
                strategy_json JSONB NOT NULL DEFAULT '{}'::jsonb,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS shorts_studio_weekly_metrics (
                week_num INTEGER PRIMARY KEY,
                private_dms INTEGER NOT NULL DEFAULT 0,
                diagnostic_calls INTEGER NOT NULL DEFAULT 0,
                written_proposals INTEGER NOT NULL DEFAULT 0,
                paid_wins INTEGER NOT NULL DEFAULT 0,
                hold_3s_pct NUMERIC(5,2) NOT NULL DEFAULT 0,
                shares_saves INTEGER NOT NULL DEFAULT 0,
                top_video_day INTEGER,
                learnings TEXT NOT NULL DEFAULT '',
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            """
        )

        cnt = conn.execute("SELECT COUNT(*) AS c FROM shorts_studio_days").fetchone()["c"]
        if int(cnt) == 0:
            sched = BRAND_CONSTITUTION["weekly_schedule"]
            ready_map = {d["day_num"]: d for d in SEED_READY_DAYS}
            pillar_cycle = ["before_you_build", "agents_no_chaos", "before_you_build", "idea_on_table", "agents_no_chaos", "behind_scenes", "before_you_build"]
            for day in range(1, 91):
                dow, fmt = sched[(day - 1) % 7]
                if day in ready_map:
                    item = ready_map[day]
                    conn.execute(
                        """
                        INSERT INTO shorts_studio_days (day_num, pillar, day_of_week, format_type, title_ar, hook_text, is_experimental, script_json, post_text, status)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, 'script_ready')
                        """,
                        (
                            day, item["pillar"], dow, fmt, item["title_ar"], item["hook_text"],
                            bool(item["is_experimental"]),
                            json.dumps(item["script_json"], ensure_ascii=False),
                            item["post_text"],
                        ),
                    )
                elif 7 <= day <= 26:
                    pil, ttl = SEED_EXTRA_TITLES[day - 7]
                    conn.execute(
                        """
                        INSERT INTO shorts_studio_days (day_num, pillar, day_of_week, format_type, title_ar, hook_text, status)
                        VALUES (%s, %s, %s, %s, %s, %s, 'planned')
                        """,
                        (day, pil, dow, fmt, ttl, ttl),
                    )
                else:
                    pil = pillar_cycle[(day - 1) % len(pillar_cycle)]
                    month_idx = 1 if day <= 30 else (2 if day <= 60 else 3)
                    m_focus = {1: "استوديو الشورتس", 2: "وكلاء بلا فوضى", 3: "من الفكرة إلى SaaS"}[month_idx]
                    conn.execute(
                        """
                        INSERT INTO shorts_studio_days (day_num, pillar, day_of_week, format_type, title_ar, status)
                        VALUES (%s, %s, %s, %s, %s, 'planned')
                        """,
                        (day, pil, dow, fmt, f"اليوم {day} — {m_focus}: {fmt}"),
                    )

        scnt = conn.execute("SELECT COUNT(*) AS c FROM shorts_studio_next90_strategy").fetchone()["c"]
        if int(scnt) == 0:
            conn.execute(
                "INSERT INTO shorts_studio_next90_strategy (id, strategy_json) VALUES (1, %s::jsonb)",
                (json.dumps(DEFAULT_NEXT90_STRATEGY, ensure_ascii=False),),
            )

        mcnt = conn.execute("SELECT COUNT(*) AS c FROM shorts_studio_chat_messages").fetchone()["c"]
        if int(mcnt) == 0:
            welcome = (
                "أهلاً بك يا فتحي في استوديو «استوديو الشورتس» (خطة الـ 90 يوم).\n\n"
                "أنا مشرفك الاستراتيجي ومبدع المحتوى اليومي — حافظ استراتيجيتك بالكامل، وقواعدك الـ 3 الذهبية "
                "(لا رقم بلا دليل، وسم «تجريبي» بوضوح، وعدم ذكر أي عميل سري بلا إذن).\n\n"
                "الأيام 1 إلى 6 سكريبتاتها وبوستاتها جاهزة للرندر الفوري بلهجة سعودية بيضاء، والعناوين 7 إلى 26 مُجدولة قدامك.\n"
                "كلمني في أي وقت عشان نكتب أو نطوّر سكريبت وبوست اليوم، نحلل فكرة فيرال، أو نحدّث استراتيجية الـ 90 يوم التالية."
            )
            conn.execute(
                "INSERT INTO shorts_studio_chat_messages (role, content) VALUES ('assistant', %s)",
                (welcome,),
            )


def get_shorts_studio_overview() -> Dict[str, Any]:
    init_shorts_studio_schema()
    with get_pool().connection() as conn:
        days = [dict(r) for r in conn.execute("SELECT * FROM shorts_studio_days ORDER BY day_num ASC").fetchall()]
        msgs = [dict(r) for r in conn.execute("SELECT id, role, content, created_at::text AS created_at FROM shorts_studio_chat_messages ORDER BY id DESC LIMIT 40").fetchall()]
        msgs.reverse()
        strat_row = conn.execute("SELECT strategy_json, updated_at::text AS updated_at FROM shorts_studio_next90_strategy WHERE id = 1").fetchone()
        weeks = [dict(r) for r in conn.execute("SELECT * FROM shorts_studio_weekly_metrics ORDER BY week_num ASC").fetchall()]

    ready_vids = sum(1 for d in days if d.get("video_path"))
    scripted = sum(1 for d in days if d.get("status") in ("script_ready", "ready", "published"))
    published = sum(1 for d in days if d.get("status") == "published")

    return {
        "brand": BRAND_CONSTITUTION,
        "kpi": {
            "total_days": len(days),
            "scripted_days": scripted,
            "ready_videos": ready_vids,
            "published_days": published,
            "private_dms": sum(int(w.get("private_dms") or 0) for w in weeks),
            "diagnostic_calls": sum(int(w.get("diagnostic_calls") or 0) for w in weeks),
            "written_proposals": sum(int(w.get("written_proposals") or 0) for w in weeks),
            "paid_wins": sum(int(w.get("paid_wins") or 0) for w in weeks),
        },
        "days": days,
        "chat": msgs,
        "next90_strategy": (strat_row["strategy_json"] if strat_row else DEFAULT_NEXT90_STRATEGY),
        "next90_updated_at": (strat_row["updated_at"] if strat_row else ""),
        "weeks": weeks,
    }


def get_shorts_studio_day(day_num: int) -> Optional[Dict[str, Any]]:
    init_shorts_studio_schema()
    with get_pool().connection() as conn:
        row = conn.execute("SELECT * FROM shorts_studio_days WHERE day_num = %s", (day_num,)).fetchone()
    return dict(row) if row else None


def update_shorts_studio_day(day_num: int, **fields: Any) -> Dict[str, Any]:
    init_shorts_studio_schema()
    allowed = {
        "pillar", "title_ar", "hook_text", "is_experimental", "script_json",
        "post_text", "x_thread_json", "status", "video_path", "viral_notes", "metrics_json",
    }
    sets, vals = [], []
    for k, v in fields.items():
        if k not in allowed:
            continue
        if k in ("script_json", "x_thread_json", "metrics_json"):
            sets.append(f"{k} = %s::jsonb")
            vals.append(json.dumps(v, ensure_ascii=False))
        else:
            sets.append(f"{k} = %s")
            vals.append(v)
    if not sets:
        return get_shorts_studio_day(day_num) or {}
    sets.append("updated_at = NOW()")
    vals.append(day_num)
    with get_pool().connection() as conn:
        row = conn.execute(
            f"UPDATE shorts_studio_days SET {', '.join(sets)} WHERE day_num = %s RETURNING *",
            tuple(vals),
        ).fetchone()
    return dict(row) if row else {}


def save_weekly_metric(week_num: int, data: Dict[str, Any]) -> Dict[str, Any]:
    init_shorts_studio_schema()
    with get_pool().connection() as conn:
        row = conn.execute(
            """
            INSERT INTO shorts_studio_weekly_metrics (week_num, private_dms, diagnostic_calls, written_proposals, paid_wins, hold_3s_pct, shares_saves, top_video_day, learnings, updated_at)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
            ON CONFLICT (week_num) DO UPDATE SET
                private_dms = EXCLUDED.private_dms,
                diagnostic_calls = EXCLUDED.diagnostic_calls,
                written_proposals = EXCLUDED.written_proposals,
                paid_wins = EXCLUDED.paid_wins,
                hold_3s_pct = EXCLUDED.hold_3s_pct,
                shares_saves = EXCLUDED.shares_saves,
                top_video_day = EXCLUDED.top_video_day,
                learnings = EXCLUDED.learnings,
                updated_at = NOW()
            RETURNING *
            """,
            (
                int(week_num),
                int(data.get("private_dms") or 0),
                int(data.get("diagnostic_calls") or 0),
                int(data.get("written_proposals") or 0),
                int(data.get("paid_wins") or 0),
                float(data.get("hold_3s_pct") or 0.0),
                int(data.get("shares_saves") or 0),
                int(data["top_video_day"]) if data.get("top_video_day") else None,
                str(data.get("learnings") or "").strip(),
            ),
        ).fetchone()
    return dict(row)
