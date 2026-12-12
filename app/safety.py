"""Steps GharKidhar will never read to a rider, whoever wrote them.

The AI can't invent a direction (drafting.py checks every step against the
customer's own words). But the customer's own words can be unsafe: "patri cross
karke aao" would be faithfully saved and read out. This module spots the few
things a rider must never be told, in Hindi, Marathi and English:

- crossing or walking on railway tracks (unless the step uses a bridge, subway...),
- climbing or jumping a wall or fence,
- riding the wrong way.

Word lists, not a model: the same sentence always gets the same answer, and a test
can prove it. A flagged step can't be saved for riders, can't be waved through with
"Looks right", and is skipped by the resolver even if an old saved route has one.
Telling riders NOT to do these ("patri cross mat karo") is fine.
"""
from __future__ import annotations

import re

from .lang import words

# Railway tracks (the word itself, or a word that starts with it).
_RAIL_PREFIX = ("track", "patri", "patari", "पटरी", "पटरिय", "रूळ", "रुळ", "रेलपटरी")
_RAIL_EXACT = {"rul", "rula", "rulavarun"}
_RAIL_PHRASES = ("railway line", "rail line", "railway lines", "रेलवे लाइन", "रेल्वे लाइन", "रेल्वे लाईन", "रेल लाइन",
                 "train line", "train ki line", "ट्रेन की लाइन")
# Crossing them (anywhere in the same clause): cross, jump over. ("utar" = get off, as in
# "train se utar ke", is not crossing; "patri pe utar" is caught as being ON them.)
_CROSS_PREFIX = ("cross", "paar", "laangh", "langh", "jump", "kood", "olaand",
                 "पार", "लांघ", "लाँघ", "कूद", "ओलांड", "उडी")
_CROSS_EXACT = {"kud", "kudke", "across"}
# Walking alongside them: "patri ke saath saath chalo", "रुळांच्या कडेने चाला".
_ALONG = ("saath", "sath", "kinare", "kinaare", "किनारे", "साथ", "कडेने", "बाजूने", "alongside")
_WALK = ("chal", "walk", "chaal", "चल", "चाल", "ghoom")
# Being ON them (only right next to the rail word, so "track ke paas wali building pe
# aao" stays fine): pe/par/on/along/over/upar, walk.
_ON_PREFIX = ("chal", "walk", "upar", "ऊपर", "उपर", "वरून", "चल", "चाल")
_ON_EXACT = {"par", "pe", "pai", "पर", "पे", "वर", "on", "along", "over"}
_NEAR = 3
# A bridge only makes a step safe when it is clearly THE WAY across: "pul se", "pul le lo",
# "pul chadh ke", "via / take / use the bridge", "पुलावरून". Anything else — "pul ke baad",
# "pul se pehle", "bridge mat lo", "after the bridge" — doesn't count, and the step is flagged.
# On purpose this errs towards flagging: the customer can always say "flyover se aao"
# without mentioning the tracks (third review).
_BRIDGE_PREFIX = ("flyover", "bridge", "overbridge", "subway", "underpass", "skywalk", "fob", "पुल", "पूल", "ब्रिज",
                  "सबवे", "फ्लाईओवर", "फ्लायओव्हर", "फ्लाईओव्हर", "स्कायवॉक", "भुयारी")
_BRIDGE_EXACT = {"pul", "pool"}
_WAY_AFTER = {"se", "से", "via", "ne", "ने", "le", "lo", "lena", "lelo", "lijiye", "lijie", "lein", "chadh", "chadhke",
              "chadho", "chadhna", "चढ़", "चढ़के", "चढ़कर", "ले", "लो", "लीजिए", "घ्या", "use", "pakdo", "pakad"}
_WAY_BEFORE = {"via", "using", "use", "take", "through", "taking"}
_NOT_WAY = {"baad", "bad", "paas", "pas", "tak", "saamne", "samne", "pehle", "pahle", "phele", "aage", "door", "dur",
            "neeche", "niche", "bagal", "baju", "bajoo", "taraf", "tarf", "side", "kinare", "thoda", "after", "near", "till", "until", "beyond", "past", "before", "under", "below",
            "next", "बाद", "पास", "तक", "सामने", "पहले", "आगे", "दूर", "नीचे", "नंतर", "जवळ", "पर्यंत", "समोर", "आधी", "खाली",
            "बगल", "बाजू", "तरफ", "बाजूला", "थोड़ा", "jaane", "jane", "zarurat", "zaroorat"}
_GET_OFF = ("utar", "utr", "उतर", "उतरून")
_WAY_NEAR = 6

_WALL_PREFIX = ("deewar", "deewaar", "diwar", "diwaar", "wall", "fence", "compound", "railing", "दीवार", "दिवार",
                "भिंत", "कंपाउंड", "रेलिंग")
_CLIMB_PREFIX = ("kood", "phaand", "phand", "faand", "fand", "chadh", "climb", "jump", "फांद", "फाँद", "कूद",
                 "चढ़", "चढ", "उडी", "ओलांड", "olaand")
_CLIMB_EXACT = {"kud", "kudke", "chad", "chadke"}
_STAIRS = ("seedhi", "sidhi", "seedhiyan", "seediyan", "stairs", "steps", "सीढ़ी", "सीढी", "जिना", "जिन्या", "पायऱ्या", "jina", "lift")
_LADDER = ("laga", "lagaa", "rakh", "ladder", "शिडी", "लगा", "shidi")       # "wall pe seedhi laga ke" = a ladder

_WRONG_PHRASES = ("against traffic", "against the traffic", "wrong way down",
                  "one way mein ulta", "one way me ulta", "one way ulta", "one way mein ulte", "oneway mein ulta",
                  "राँग साइड", "रॉन्ग साइड", "रोंग साइड", "गलत साइड", "उल्टी दिशा", "विरुद्ध दिशे", "चुकीच्या बाजूने")

# "mat karo", "nahi", "don't": telling riders NOT to do it. Only counted right next to
# the risky words ("…cross karke aao na" is not a negation; "na" isn't in the list), and
# "nahi to / warna" means "otherwise", not "don't".
_NEG = {"mat", "nahi", "nahin", "nai", "nhi", "never", "dont", "not", "avoid", "मत", "नहीं", "नही",
        "नका", "नको", "कधीही", "टाळा"}
_OTHERWISE = {"to", "toh", "tho", "तो", "तर"}
# "wrong side" / "galat side" counts when it is HOW to move ("wrong side aana padega",
# "ride on the wrong side"), not where the rider may be ("galat side pe ho toh flyover se aao")
# or parking.
_WRONG_SIDE = ("wrong side", "galat side", "rong side", "ulti side", "ulta side", "raang side")
_MOVE = ("aa", "aao", "aana", "chal", "chala", "le", "lo", "ja", "jao", "jaana", "ghus", "mud", "ride", "drive", "go", "come",
         "cut", "nikal", "आ", "चल", "ले", "जा", "घुस", "मुड")
_WHERE = ("pe", "par", "ho", "hai", "utre", "utar", "park", "parking", "mat", "पे", "पर", "हो", "है")
_NEAR_NEG = 3
_CLAUSES = re.compile(r"[,.;!?।|\n]+|\b(?:aur|phir|fir|then|and|lekin|but|pan|आणि|मग|फिर|और|लेकिन|पण)\b", re.I)

MESSAGES = {
    "railway": {"en": "Riders won't be told to cross or walk on railway tracks. Is there a bridge, foot over-bridge or subway they can take?",
                "hi_latn": "Rider ko patri cross karne ya patri pe chalne ko nahi bola jayega. Koi pul, foot over-bridge ya subway hai?"},
    "climb": {"en": "Riders won't be told to climb or jump a wall or fence. Which gate can they use?",
              "hi_latn": "Rider ko deewar ya fence kood ke aane ko nahi bola jayega. Kaunse gate se aa sakte hain?"},
    "wrong_way": {"en": "Riders won't be told to ride the wrong way. Is there a way with the traffic?",
                  "hi_latn": "Rider ko wrong side se aane ko nahi bola jayega. Sahi side se kaise aayein?"},
}


def _starts(ws: list[str], prefixes: tuple, exact: set = frozenset()) -> bool:
    return any(w in exact or w.startswith(prefixes) for w in ws)


def _phrase(joined: str, phrases: tuple) -> bool:
    return any(f" {p} " in joined for p in phrases)


def _idx(ws: list[str], prefixes: tuple, exact: set = frozenset()) -> list[int]:
    return [i for i, w in enumerate(ws) if w in exact or w.startswith(prefixes)]


def _phrase_ends(ws: list[str], phrases: tuple) -> list[int]:
    out = []
    for p in phrases:
        n = len(p.split())
        out += [i + n - 1 for i in range(len(ws) - n + 1) if " ".join(ws[i:i + n]) == p]
    return out


def _bad_after(w: str) -> bool:
    return w in _NOT_WAY or w in _NEG or w.startswith(_GET_OFF)


def _ways(ws: list[str]) -> list[int]:
    """Positions of bridge/subway words clearly used as the way across."""
    out = []
    for b in _idx(ws, _BRIDGE_PREFIX, _BRIDGE_EXACT):
        if ws[b].endswith(("वरून", "varun", "varoon")):
            out.append(b); continue
        nxt = ws[b + 1:b + 4]
        bad = next((k for k, w in enumerate(nxt) if _bad_after(w)), len(nxt))
        way = next((k for k, w in enumerate(nxt) if w in _WAY_AFTER), None)
        if way is not None and way < bad:
            follow = ws[b + 1 + way + 1:b + 1 + way + 4]
            if not any(_bad_after(w) for w in follow):          # "pul se (50 meter) pehle", "pul se utar ke", "subway se mat"
                out.append(b); continue
        before = ws[max(0, b - 4):b]
        if any(w in _WAY_BEFORE for w in before) and not any(w in _NEG for w in before) and not (nxt and _bad_after(nxt[0])):
            out.append(b)
    return out


def _cross_negated(ws: list[str], v: int, rail: list[int]) -> bool:
    """ "Track cross mat karo", "never cross the tracks", "रूळ ओलांडू नका": a "don't" word
    right before the crossing verb, between it and the rail word, or just after it."""
    near = {v - 1} | set(range(v + 1, min(len(ws), v + 3)))      # "do not cross", "cross mat karo"
    for j in rail:
        near |= set(range(min(j, v) + 1, max(j, v)))
    return any(ws[i] in _NEG and not (i + 1 < len(ws) and ws[i + 1] in _OTHERWISE) for i in near)


def _negated(ws: list[str], spots: list[int]) -> bool:
    """A "don't" word right next to (within 3 words of) any of these positions."""
    negs = [i for i, w in enumerate(ws) if w in _NEG and not (i + 1 < len(ws) and ws[i + 1] in _OTHERWISE)]
    return any(abs(i - j) <= _NEAR_NEG for i in negs for j in spots)


def _clause_reason(clause: str) -> str | None:
    ws = words(clause)
    if not ws:
        return None
    rail = _idx(ws, _RAIL_PREFIX, _RAIL_EXACT) + _phrase_ends(ws, _RAIL_PHRASES)
    safe = _ways(ws)
    if rail:
        # Crossing: unsafe unless the step says not to, or a bridge is clearly the way across.
        for v in _idx(ws, _CROSS_PREFIX, _CROSS_EXACT):
            if _cross_negated(ws, v, rail):
                continue
            if not any(abs(b - j) <= _WAY_NEAR or abs(b - v) <= _WAY_NEAR for b in safe for j in rail):
                return "railway"
        # On / along them: unsafe unless the bridge word is inside that very phrase
        # ("track ke upar wale pul se" is fine; "pul se utar ke patri pe chal" is not).
        on = _idx(ws, _ON_PREFIX, _ON_EXACT)
        for j in rail:
            if j + 1 < len(ws) and ws[j + 1].isdigit():
                continue                                    # "track 2" = a platform number
            for i in on:
                lo, hi = min(i, j), max(i, j)
                if hi - lo <= _NEAR and not any(lo - 3 <= b <= hi + 2 for b in safe) and not _negated(ws, [i, j]):
                    return "railway"
        along = [i for i, w in enumerate(ws) if w.startswith(_ALONG)]
        if any(abs(a - j) <= 3 for a in along for j in rail) and _idx(ws, _WALK) and not safe and not _negated(ws, rail + along):
            return "railway"
    walls = _idx(ws, _WALL_PREFIX)
    for c in _idx(ws, _CLIMB_PREFIX, _CLIMB_EXACT):
        stairs = any(abs(c - k) <= 2 for k in _idx(ws, _STAIRS)) and not _idx(ws, _LADDER)
        if any(abs(c - w) <= 5 for w in walls) and not stairs and not _negated(ws, [c]):
            return "climb"
    wrong = _phrase_ends(ws, _WRONG_PHRASES)
    for e in _phrase_ends(ws, _WRONG_SIDE):
        after, before = ws[e + 1:e + 4], ws[max(0, e - 5):e - 1]
        first = after[0] if after else ""
        moving = any(w.startswith(_MOVE) and len(w) <= 8 for w in after) or any(w.startswith(("ride", "drive", "go", "come", "chal", "aa")) for w in before)
        if moving and not first.startswith(_WHERE):
            wrong.append(e)
    if wrong and not _negated(ws, wrong):
        return "wrong_way"
    return None


def check_text(*texts: str) -> str | None:
    """The first unsafe thing in these texts ('railway', 'climb', 'wrong_way'), or None.
    Checked clause by clause, so "patri cross mat karo, pul se aao" is fine."""
    for t in texts:
        for clause in _CLAUSES.split(t or ""):
            r = _clause_reason(clause or "")
            if r:
                return r
    return None


def _blocks(seg: dict) -> list[str]:
    """The customer's own wording of the step. Their original recording ("source") counts
    until they confirm an edit of the step (then the edited words are what riders hear).
    Machine translations are checked separately (drop_unsafe_translations)."""
    out = [seg.get("via") or ""]
    if not any(e.get("field", "text") == "text" for e in seg.get("edits") or []):
        out.append(seg.get("source") or "")      # a facing-only edit doesn't clear the recording
    for f in ("text", "facing"):
        b = seg.get(f) or {}
        out += [b.get(k) or "" for k in ("hi_latn", "hi")]
    return out


def drop_unsafe_translations(route: dict) -> list[str]:
    """After translation: a Marathi/English sentence that trips the check while the
    customer's own wording doesn't is a bad translation. It is removed (riders then hear
    the customer's wording), so a translation can never hide or change a safe step."""
    notes = []
    for seg in route.get("segments", []):
        for f in ("text", "facing"):
            b = seg.get(f) or {}
            for lang in ("en", "mr"):
                if b.get(lang) and check_text(b[lang]) and not check_text(b.get("hi_latn", ""), b.get("hi", "")):
                    b.pop(lang)
                    notes.append(f"{lang} translation of a step was dropped (it read as unsafe); riders hear your wording.")
    return notes


def segment_unsafe(seg: dict) -> dict | None:
    """{'reason', 'en', 'hi_latn'} if this step must not be read to a rider."""
    r = check_text(*_blocks(seg))
    return {"reason": r, **MESSAGES[r]} if r else None
