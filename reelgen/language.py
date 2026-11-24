"""A story's language: Hinglish (the default, as before), English or Hindi (decision 0020).

The script keeps its two text fields whatever the language: `hinglish` is what the captions show and `devanagari` is
what the voice reads. Hinglish: Roman Hinglish captions, Devanagari for the voice. English: the English line in both.
Hindi: the Devanagari line in both (captions in Devanagari).

`prompt_vars` fills the language placeholders of the script, hooks and retention prompts. The script checks accept the
words of all three languages (a turn may open with "lekin", "but" or "लेकिन"), so one checker serves every story;
their messages use the story's own examples (`spec(...)`).
"""
from __future__ import annotations

import re

LANGUAGES = ("hinglish", "english", "hindi")
DEFAULT = "hinglish"
LABELS = {"hinglish": "Hinglish", "english": "English", "hindi": "Hindi"}

SPEC: dict[str, dict[str, str]] = {
    "hinglish": {
        "language_rules": (
            "**Language: easy, spoken Hinglish.** Write the way a young person in Lucknow tells a story to friends (a "
            "scary one for horror, an excited \"you won't believe this\" one for a tech or real-life story): whole "
            "spoken sentences (complete thoughts, never chopped into notes), everyday Hindi words, English words where people naturally use them (\"phone\", \"torch\", "
            "\"light\", \"software\", \"PDF\", \"subscription\"). No difficult, literary or Sanskritised words "
            "(\"vyakti\", \"parantu\", \"atyant\", \"drishya\"): say \"aadmi\", \"lekin\", \"bahut\", \"dikha\". Read "
            "each line aloud in your head; if it sounds like a news anchor or a textbook, rewrite it."),
        "language_short": "Keep the language the script's: easy spoken Hinglish, no literary Hindi.",
        "turn_words": "lekin / isliye / tabhi / par / magar / achanak",
        "banned_openers": '"aur phir" or "aur bhi"',
        "context_example": '"Lekin Arjun ke phone mein sirf 2 percent battery thi"',
        "recap_words": '"pichhle part"',
        "line_fields": ("the line in **Roman Hinglish** (`hinglish`, used for captions) and the same line in "
                        "**Devanagari** (`devanagari`, used for the voice; same words, Hindi spelling, English words "
                        "written as they sound)"),
        "relative_words": "jo/jis",
        "send_to_example": '"us dost ko jo har mahine subscription bharta hai"',
        "hook_examples": '("Mujhe PDF ke liye login maanga" / "Aap bhi 15000 ka software kharidte ho?")',
        "vague_examples": "hazaaron, laakhon, kai, bahut saare",
        "hook_fields": ("`hinglish` (easy spoken Hinglish, Roman script), `devanagari` (the same words in Devanagari, "
                        "English words written as they sound)"),
        "card_language": "Roman Hinglish/English",
        "card_example": ('(voice "PDF ke liye login maanga" → card "PDF KHOLNE KE LIYE LOGIN?!"; voice "15,000 ka '
                         'software, 10 dollar mein" → card "₹15,000 → $10")'),
        "send_line_rule": ('("Ye us dost ko bhejo jo har mahine ₹5,000 ka software bharta hai"): it must contain '
                           'bhejo / send / share / tag AND a jo/jis clause naming that person. Never a generic '
                           '"share karo" or "friends ko bhejo".'),
        "vote_example": '"A ya B?"',
        "cta_card_examples": 'a send card like "BHEJO US DOST KO", or a question card like "AAP KYA KARTE?"',
        "voice_note": ("A native Hindi speaker from North India who talks in natural Hinglish with a natural Hindi "
                       "intonation; a clear, expressive voice for animated storytelling."),
    },
    "english": {
        "language_rules": (
            "**Language: plain, spoken English.** Write the way a young Indian storyteller tells a story to friends "
            "in English (a scary one for horror, an excited \"you won't believe this\" one for a tech or real-life "
            "story): whole spoken sentences (complete thoughts, never chopped into notes), everyday words, contractions (it's, didn't, you'll). Never written or formal "
            "English (\"utilise\", \"commence\", \"subsequently\", \"individual\"): say \"use\", \"start\", \"then\", "
            "\"person\". Read each line aloud in your head; if it sounds like a news anchor or a textbook, rewrite it."),
        "language_short": "Keep the language the script's: plain spoken English, never formal or written English.",
        "turn_words": "but / so / then / until / suddenly / that's when",
        "banned_openers": '"and then" or "and also"',
        "context_example": "\"But Arjun's phone was on 2 percent\"",
        "recap_words": '"last part" or "previously"',
        "line_fields": ("the line in **English** (`hinglish`, used for captions) and the same English line again "
                        "(`devanagari`, used for the voice; write numbers and amounts the way they should be said)"),
        "relative_words": "who/whose",
        "send_to_example": '"the friend who pays for three streaming apps every month"',
        "hook_examples": '("They asked me to log in just to open a PDF" / "You paid 15,000 for software too?")',
        "vague_examples": "thousands, millions, many, a lot of",
        "hook_fields": ("`hinglish` (plain spoken English, used for captions), `devanagari` (the same English line, "
                        "read by the voice)"),
        "card_language": "English",
        "card_example": ('(voice "They asked me to log in just to open a PDF" → card "LOGIN TO OPEN A PDF?!"; voice '
                         '"15,000 rupees of software, for 10 dollars" → card "₹15,000 → $10")'),
        "send_line_rule": ('("Send this to the friend who pays ₹5,000 a month for software"): it must contain send / '
                           'share / tag AND a who clause naming that person. Never a generic "share this" or '
                           '"send it to your friends".'),
        "vote_example": '"A or B?"',
        "cta_card_examples": 'a send card like "SEND THIS TO THEM", or a question card like "WHAT WOULD YOU DO?"',
        "voice_note": ("A young Indian English speaker with a light, natural Indian accent; a clear, expressive voice "
                       "for animated storytelling."),
    },
    "hindi": {
        "language_rules": (
            "**Language: easy, spoken Hindi, written in Devanagari.** Write the way a young person in Lucknow tells a "
            "story to friends (a scary one for horror, an excited \"you won't believe this\" one for a tech or "
            "real-life story): whole spoken sentences (complete thoughts, never chopped into notes), everyday Hindi, and English words people really use written in "
            "Devanagari as they sound (फ़ोन, टॉर्च, सॉफ़्टवेयर, पीडीएफ़, सब्सक्रिप्शन). No difficult, literary or "
            "Sanskritised words (व्यक्ति, परंतु, अत्यंत, दृश्य): say आदमी, लेकिन, बहुत, दिखा. Read each line aloud in "
            "your head; if it sounds like a news anchor or a textbook, rewrite it."),
        "language_short": "Keep the language the script's: easy spoken Hindi in Devanagari, no literary Hindi.",
        "turn_words": "लेकिन / इसलिए / तभी / पर / मगर / अचानक",
        "banned_openers": '"और फिर" or "और भी"',
        "context_example": '"लेकिन अर्जुन के फ़ोन में सिर्फ़ 2 परसेंट बैटरी थी"',
        "recap_words": '"पिछले पार्ट"',
        "line_fields": ("the line in **Devanagari** (`hinglish`, used for captions, which are shown in Devanagari) and "
                        "the same Devanagari line again (`devanagari`, used for the voice; English words written as "
                        "they sound)"),
        "relative_words": "जो/जिस",
        "send_to_example": '"उस दोस्त को जो हर महीने सब्सक्रिप्शन भरता है"',
        "hook_examples": '("मुझसे पीडीएफ़ के लिए लॉगिन माँगा" / "आप भी 15000 का सॉफ़्टवेयर ख़रीदते हो?")',
        "vague_examples": "हज़ारों, लाखों, कई, बहुत सारे",
        "hook_fields": ("`hinglish` (easy spoken Hindi in Devanagari, used for captions), `devanagari` (the same "
                        "Devanagari line, read by the voice)"),
        "card_language": "Devanagari Hindi (digits and ₹ allowed)",
        "card_example": ('(voice "पीडीएफ़ के लिए लॉगिन माँगा" → card "पीडीएफ़ खोलने के लिए लॉगिन?!"; voice "15,000 का '
                         'सॉफ़्टवेयर, 10 डॉलर में" → card "₹15,000 → $10")'),
        "send_line_rule": ('("ये उस दोस्त को भेजो जो हर महीने ₹5,000 का सॉफ़्टवेयर भरता है"): it must contain भेजो / '
                           'शेयर / टैग AND a जो/जिस clause naming that person. Never a generic "शेयर करो" or '
                           '"दोस्तों को भेजो".'),
        "vote_example": '"A या B?"',
        "cta_card_examples": 'a send card like "उस दोस्त को भेजो", or a question card like "आप क्या करते?"',
        "voice_note": ("A native Hindi speaker from North India with a natural Hindi intonation; a clear, expressive "
                       "voice for animated storytelling."),
    },
}

# Words the checks accept in any of the three languages.
TURN_STARTS = ("lekin", "par", "magar", "isliye", "isi liye", "tabhi", "aur tabhi", "lekin tabhi", "toh",
               "phir bhi", "achanak", "but", "so", "then", "until", "suddenly", "that's when", "except", "still",
               "लेकिन", "पर", "मगर", "इसलिए", "इसी लिए", "तभी", "और तभी", "लेकिन तभी", "तो", "फिर भी", "अचानक")
BANNED_STARTS = ("aur phir", "aur bhi", "and then", "and also", "और फिर", "और भी")
RELATIVE = re.compile(r"(?<![\wऀ-ॿ])(jo|jis|jise|jisko|jinko|jiska|jiski|jiske|jisne|jinhe|jinka|who|whose|"
                      r"जो|जिस|जिसे|जिसको|जिनको|जिसका|जिसकी|जिसके|जिसने|जिन्हें|जिनका)(?![\wऀ-ॿ])", re.I)
RECAP = re.compile(r"\b(pichh?le|pichh?li)\s+(part|episode|baar|video)\b|\b(last|previous)\s+(part|episode)\b|"
                   r"\bpreviously\b|(पिछले|पिछली)\s+(पार्ट|एपिसोड|बार|वीडियो)", re.I)
VAGUE_WORDS_EXTRA = {"thousands", "millions", "lots", "हज़ारों", "हजारों", "लाखों", "कई"}
BOUNDARY = r"(?![\wऀ-ॿ])"


def normalise(language: str | None) -> str:
    return language if language in LANGUAGES else DEFAULT


def spec(language: str | None) -> dict[str, str]:
    return SPEC[normalise(language)]


def prompt_vars(language: str | None) -> dict[str, str]:
    """The language placeholders of the script, hooks and retention prompts."""
    s = spec(language)
    return {k: s[k] for k in ("language_rules", "language_short", "turn_words", "banned_openers", "context_example",
                              "recap_words", "line_fields", "relative_words", "send_to_example", "hook_examples",
                              "vague_examples", "hook_fields", "card_language", "card_example", "send_line_rule",
                              "vote_example", "cta_card_examples")}
