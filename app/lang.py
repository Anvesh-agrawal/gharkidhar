"""Text helpers for Hindi / Marathi / English / Hinglish in either script.

- `skeleton()` lets "अमूल", "Amul" and "amool" match the same saved landmark.
- `signature()` pulls out the parts of a direction that must never change when it
  is rewritten or translated: left/right, east/west, house/floor numbers and sign
  names. Translations and corrections are checked against it.
"""
import re
import unicodedata

# ------------------------------------------------------------------ Devanagari -> rough Roman

_CONS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "f", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "ळ": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h", "क़": "k", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "r", "ढ़": "rh", "फ़": "f",
}
_VOW = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ii", "उ": "u", "ऊ": "uu", "ऋ": "ri", "ए": "e", "ऐ": "ai",
        "ओ": "o", "औ": "au", "ऑ": "o", "ॲ": "e"}
_MATRA = {"ा": "aa", "ि": "i", "ी": "ii", "ु": "u", "ू": "uu", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o",
          "ौ": "au", "ॉ": "o", "ॅ": "e"}
_VIRAMA, _NUKTA = "्", "़"
DEVANAGARI = re.compile("[ऀ-ॿ]")


def translit(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    out, i = [], 0
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if nxt == _NUKTA:
            ch, i = ch + _NUKTA, i + 1
            nxt = text[i + 1] if i + 1 < len(text) else ""
        if ch in _CONS:
            out.append(_CONS[ch])
            if nxt in _MATRA:
                out.append(_MATRA[nxt]); i += 1
            elif nxt == _VIRAMA:
                i += 1
            elif nxt and DEVANAGARI.match(nxt) and nxt not in "ंँः।॥":
                out.append("a")
            elif nxt in "ंँ":
                out.append("a")
        elif ch in _VOW:
            out.append(_VOW[ch])
        elif ch in "ंँ":
            out.append("n")
        elif ch == "ः":
            out.append("h")
        elif ch in "।॥":
            out.append(".")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


WORD = re.compile("[a-z0-9\u0900-\u0963\u0966-\u097F]+", re.I)  # letters/digits, not the danda । ॥


def words(text: str) -> list[str]:
    return [w.lower() for w in WORD.findall(unicodedata.normalize("NFC", text or ""))]


def roman_words(text: str) -> list[str]:
    """Every word in Roman letters (Devanagari words transliterated)."""
    return [translit(w) if DEVANAGARI.search(w) else w for w in words(text)]


def skeleton(word: str) -> str:
    """Spelling-tolerant key: 'Amul'/'amool'/'अमूल' -> 'Vml'; 'East'/'ईस्ट' -> 'Vst'."""
    w = translit(word) if DEVANAGARI.search(word) else word.lower()
    w = re.sub(r"[^a-z0-9]", "", w)
    if not w:
        return ""
    w = w.replace("tion", "shan").replace("ph", "f").replace("w", "v").replace("z", "j").replace("q", "k").replace("ck", "k")
    if not DEVANAGARI.search(word):
        # English spellings say "c" as k or s: "School"/"स्कूल", "Medical"/"मेडिकल",
        # "Centre"/"सेंटर" must meet. ("ch" is left alone.)
        w = re.sub(r"^sch(?=[aeiou])", "sk", w)
        w = re.sub(r"c(?=[eiy])", "s", w)
        w = re.sub(r"c(?!h)", "k", w)
    w = w.replace("sh", "s").replace("chh", "ch")
    first = "V" if w[0] in "aeiouy" else w[0]
    rest = re.sub(r"[aeiouyh]", "", w[1:])
    rest = re.sub(r"(.)\1+", r"\1", rest)
    return first + rest


# ------------------------------------------------------------------ meaning signature

_DIR_WORDS = {
    "L": ["left", "lefts", "baayen", "baaye", "bayen", "baye", "baayein", "baen", "बाएं", "बाएँ", "बाये", "बायें", "बाईं",
          "डावीकडे", "डावीकडच्या", "डावीकडची", "डाव्या", "डावी", "डावं", "लेफ्ट"],
    "R": ["right", "daayen", "daaye", "dayen", "daaen", "dahine", "दाएं", "दाएँ", "दायें", "दाहिने", "दाईं", "उजवीकडे",
          "उजवीकडच्या", "उजव्या", "उजवी", "राइट", "राईट"],
    "E": ["east", "purv", "poorv", "purab", "पूर्व", "ईस्ट", "पूर्वेकडे", "पूर्वेला", "पूर्वेकडच्या"],
    "W": ["west", "paschim", "pashchim", "पश्चिम", "वेस्ट", "पश्चिमेकडे", "पश्चिमेला", "पश्चिमेकडच्या"],
}
_ORD_WORDS = {
    1: ["pehla", "pahla", "pehli", "pahli", "first", "1st", "पहला", "पहली", "पहिले", "पहिल्या", "पहिला", "पहिली"],
    2: ["doosra", "dusra", "doosri", "dusri", "second", "2nd", "दूसरा", "दूसरी", "दुसरा", "दुसरी", "दुसरे", "दुसऱ्या"],
    3: ["teesra", "tisra", "teesri", "tisri", "teesre", "third", "3rd", "तीसरा", "तीसरी", "तीसरे", "तिसरा", "तिसरी",
        "तिसरे", "तिसऱ्या"],
    4: ["chautha", "chauthi", "chauthe", "chotha", "fourth", "4th", "चौथा", "चौथी", "चौथे", "चौथ्या"],
    5: ["paanchva", "panchva", "paanchvi", "fifth", "5th", "पाँचवाँ", "पांचवा", "पाँचवा", "पाँचवीं", "पाचवे", "पाचवा",
        "पाचव्या", "पाचवी"],
    6: ["chhatha", "chhata", "sixth", "6th", "छठा", "छठी", "सहावे", "सहावा", "सहाव्या"],
}
WORD_TO_DIR = {w.lower(): k for k, ws in _DIR_WORDS.items() for w in ws}
WORD_TO_ORD = {w.lower(): k for k, ws in _ORD_WORDS.items() for w in ws}
ORD_FORMS = _ORD_WORDS


# Roman Marathi/Hindi spellings vary ("daavikade", "daveekadche"): match by prefix.
# Careful: Hindi "daaye(n)" = RIGHT, Marathi "daavi" = LEFT (y vs v).
_DIR_PREFIX = [("daav", "L"), ("davi", "L"), ("daave", "L"), ("baay", "L"), ("baae", "L"),
               ("daay", "R"), ("daye", "R"), ("dahin", "R"), ("ujav", "R"), ("ujv", "R"),
               ("paschim", "W"), ("pashchim", "W"), ("purv", "E"), ("poorv", "E")]


def _dir_of(w: str):
    if w in WORD_TO_DIR:
        return WORD_TO_DIR[w]
    if w.isascii():
        for p, d in _DIR_PREFIX:
            if w.startswith(p):
                return d
    return None


def signature(text: str) -> dict:
    """Facts a rewrite/translation must keep: directions, ordinals, sign names."""
    ws = words(text)
    dirs = {d for d in (_dir_of(w) for w in ws) if d}
    ords = {WORD_TO_ORD[w] for w in ws if w in WORD_TO_ORD}
    ords |= {int(w) for w in ws if w.isdigit() and len(w) < 3}
    names = {w.lower() for w in re.findall(r"\b[A-Z][A-Za-z0-9]+\b", text or "")}
    return {"dirs": dirs, "ords": ords, "names": names}


def same_meaning(src: str, out: str, check_names: bool = True) -> tuple[bool, str]:
    a, b = signature(src), signature(out)
    if a["dirs"] != b["dirs"]:
        return False, f"directions changed {sorted(a['dirs'])} -> {sorted(b['dirs'])}"
    if a["ords"] != b["ords"]:
        return False, f"numbers changed {sorted(a['ords'])} -> {sorted(b['ords'])}"
    if check_names:
        missing = {n for n in a["names"] if n not in (out or "").lower() and n not in {w.lower() for w in WORD_TO_DIR}}
        if missing:
            return False, f"names missing {sorted(missing)}"
    return True, ""


def overlap(part: str, whole: str) -> float:
    """Share of `part`'s words (by skeleton) that occur in `whole`."""
    p = [skeleton(w) for w in words(part)]
    if not p:
        return 0.0
    w = {skeleton(x) for x in words(whole)}
    return sum(1 for x in p if x in w) / len(p)
