"""Rule-based reading of a rider's utterance — no network.

Two jobs:
1. The fallback interpreter when Groq is unavailable (the app keeps working).
2. A cross-check on Groq: if the rules see "Amul nahi" and the model says the
   rider is AT Amul, GharKidhar asks instead of guessing (dropped-"nahi" guard).

Output has the same shape as the Groq interpreter (see interpret.py).
"""
import re

from .lang import skeleton, words

GENERIC = {skeleton(w) for w in ["gate", "road", "station", "shop", "dukaan", "dukan", "gali", "lane", "building",
                                  "chowk", "naka", "stop", "side", "wala", "wali", "ki", "ka", "ke", "the", "store",
                                  "गेट", "रोड", "स्टेशन", "दुकान", "गली", "बिल्डिंग"]}
STOP = {skeleton(w) for w in ["ke", "ki", "ka", "se", "pe", "par", "mein", "me", "hai", "hoon", "hu", "the", "a", "at",
                               "is", "to", "toh", "aur", "wala", "wali", "ko", "main", "mai", "i", "am", "abhi",
                               "के", "की", "का", "से", "पे", "पर", "में", "है", "हूँ", "हूं", "मैं", "आहे", "मी"]}

NEG = {"nahi", "nahin", "nai", "nhi", "not", "no", "नहीं", "नही", "नाही", "नको", "isn't", "can't", "cannot", "dont"}
DEST = {"jaana", "jana", "jaun", "jaaun", "jaau", "jau", "jaanа", "going", "reach", "get", "dhundh", "dhoondh",
        "जाना", "जाऊं", "जाऊँ", "जाऊ", "जायचे", "जायचं", "जायचंय", "जायचय", "ढूंढ", "शोधत"}
PASSED = {"chhod", "chod", "chhoda", "chhod", "cross", "crossed", "nikal", "nikla", "passed", "छोड़", "छोड़", "छोड़",
          "ओलांडलं", "ओलांडले", "ओलांडला"}
LOCATION = {"hoon", "hu", "hun", "hoo", "pe", "par", "paas", "pas", "saamne", "samne", "near", "at", "here", "dikh",
            "dikha", "dikhta", "khada", "khade", "opposite", "front", "jawal", "samor", "हूँ", "हूं", "हू", "पे", "पर",
            "पास", "सामने", "दिख", "आहे", "जवळ", "समोर", "दिसत", "दिसतंय", "उभा", "खड़ा"}
ARRIVE = {"pahunch", "pahuch", "pohoch", "pahunche", "reached", "arrived", "पहुंच", "पहुँच", "पहुँचा", "पहुंचा",
          "पोहोचलो", "पोहोचले", "पोहचलो", "पोचलो"}
HOME = {"ghar", "home", "house", "door", "darwaza", "घर", "दरवाज़ा", "दरवाजा"}
ACK = {"haan", "han", "ha", "haa", "ok", "okay", "theek", "thik", "samjha", "samajh", "samjhe", "samjh", "got",
       "understood", "accha", "acha", "हाँ", "हां", "हा", "ठीक", "समझ", "समझा", "समझे", "हो", "समजलं", "समजले",
       "बरं", "अच्छा", "yes", "gaya", "गया", "आहे", "hai", "है", "it"}
REPEAT_WORDS = {"repeat", "dobara", "again", "दोबारा", "पुन्हा"}
REPEAT_PAIRS = {("phir", "se"), ("fir", "se"), ("फिर", "से"), ("परत", "सांगा"), ("one", "more"), ("phirse",), ("firse",)}
BLOCK = {"band", "closed", "blocked", "block", "बंद", "jam", "जाम", "tuta", "टूटा"}
CLAUSE_SPLIT = re.compile(r"[,.;!?।|]+|\b(?:lekin|magar|but|balki|पण|लेकिन|मगर|बल्कि)\b", re.I)


def _name_variants(lm: dict) -> list[list[str]]:
    out = []
    for n in [lm.get("name", "")] + list(lm.get("aliases") or []):
        sk = [skeleton(w) for w in words(n)]
        sk = [s for s in sk if s]
        if sk and sk not in out:
            out.append(sk)
    return out


def find_mentions(text: str, landmarks: list[dict]) -> tuple[list[dict], list[dict]]:
    """Returns (mentions, fragments).
    mention  = {"start", "end", "ids": [...], "text"}  (several ids = same name, e.g. two Amuls)
    fragment = {"text", "ids"}  a generic word like "gate" that fits several landmarks."""
    ws = words(text)
    sk = [skeleton(w) for w in ws]
    hits = []  # (start, end, id)
    partial = {}  # word idx -> set(ids) for generic partial hits
    for lm in landmarks:
        variants = _name_variants(lm)
        found = False
        for v in sorted(variants, key=len, reverse=True):
            n = len(v)
            for i in range(len(sk) - n + 1):
                if sk[i:i + n] == v:
                    hits.append((i, i + n, lm["id"])); found = True
        if found:
            continue
        # Partial: one distinctive word of a multi-word name ("Mandir" for "Shiv Mandir")
        for v in variants:
            if len(v) < 2:
                continue
            for i, s in enumerate(sk):
                if s in v and s not in STOP:
                    if s in GENERIC:
                        partial.setdefault(i, set()).add(lm["id"])
                    else:
                        hits.append((i, i + 1, lm["id"]))
    # Merge hits on the same span; prefer the longest spans
    hits.sort(key=lambda h: (-(h[1] - h[0]), h[0]))
    taken, spans = set(), {}
    for s, e, lid in hits:
        key = (s, e)
        if key in spans:
            if lid not in spans[key]:
                spans[key].append(lid)
            continue
        if any(i in taken for i in range(s, e)):
            continue
        spans[key] = [lid]
        taken.update(range(s, e))
    mentions = [{"start": s, "end": e, "ids": ids, "text": " ".join(ws[s:e])} for (s, e), ids in sorted(spans.items())]
    fragments = [{"text": ws[i], "ids": sorted(ids)} for i, ids in partial.items() if i not in taken and len(ids) >= 2]
    return mentions, fragments


def _has(ws: list[str], vocab: set) -> list[int]:
    v = {x.lower() for x in vocab}
    return [i for i, w in enumerate(ws) if w in v or any(w.startswith(x) and len(x) >= 4 for x in v if x.isascii())]


def _segment_match(clause_words: list[str], segments: list[dict], landmarks: list[dict]) -> list[str]:
    name = {lm["id"]: lm.get("name", "") for lm in landmarks}
    keys = {skeleton(w) for w in clause_words} - STOP - {skeleton(w) for w in BLOCK} - {skeleton(w) for w in ["hai", "aahe", "है", "आहे"]}
    best, out = 0, []
    for seg in segments:
        hay = " ".join([seg.get("via") or "", (seg.get("text") or {}).get("hi_latn", ""), (seg.get("text") or {}).get("hi", ""),
                        name.get(seg.get("from"), ""), name.get(seg.get("to"), "")])
        hs = {skeleton(w) for w in words(hay)}
        via_s = {skeleton(w) for w in words(seg.get("via") or "")}
        score = len(keys & via_s) * 2 + len(keys & hs)
        if score > best:
            best, out = score, [seg["id"]]
        elif score == best and score > 0:
            out.append(seg["id"])
    return out if best > 0 else []


def interpret_rules(text: str, landmarks: list[dict], segments: list[dict] | None = None) -> dict:
    segments = segments or []
    out = {"intent": "unclear", "at": [], "denied": [], "going_to": [], "passed": [], "blocked": None,
           "unknown_places": [], "fragments": [], "source": "rules"}
    clauses = [c for c in CLAUSE_SPLIT.split(text or "") if c and c.strip()]
    all_ws = words(text)
    any_loc = False
    for clause in clauses:
        ws = words(clause)
        mentions, frags = find_mentions(clause, landmarks)
        out["fragments"] += [f for f in frags if f not in out["fragments"]]
        negs = _has(ws, NEG)
        if _has(ws, BLOCK):
            segs = _segment_match(ws, segments, landmarks)
            out["blocked"] = {"mention": clause.strip(), "segment_ids": segs,
                              "landmark_ids": sorted({i for m in mentions for i in m["ids"]})}
            continue
        denied_idx = set()
        for n in negs:
            before = [k for k, m in enumerate(mentions) if m["end"] <= n]
            after = [k for k, m in enumerate(mentions) if m["start"] > n]
            if before:
                denied_idx.add(before[-1])
            elif after:
                denied_idx.add(after[0])
        dest = bool(_has(ws, DEST))
        passed = bool(_has(ws, PASSED))
        if _has(ws, LOCATION):
            any_loc = True
        for k, m in enumerate(mentions):
            if k in denied_idx:
                out["denied"] += [i for i in m["ids"] if i not in out["denied"]]
            elif dest:
                out["going_to"].append(m["ids"])
            elif passed:
                out["passed"] += m["ids"]
            else:
                out["at"].append(m["ids"])
    # Utterance-level intent
    if out["blocked"]:
        out["intent"] = "blocked"
    elif out["at"]:
        out["intent"] = "location"
    elif out["going_to"]:
        out["intent"] = "destination"
    elif out["denied"]:
        out["intent"] = "not_seen"
    elif out["passed"]:
        out["intent"] = "passed"
    elif out["fragments"]:
        out["intent"] = "location"
    elif _has(all_ws, ARRIVE) and (not all_ws or True):
        out["intent"] = "arrived"
    elif _is_repeat(all_ws):
        out["intent"] = "repeat"
    elif all_ws and all(w in {a.lower() for a in ACK} for w in all_ws):
        out["intent"] = "ack"
    elif all_ws and all(w in NEG for w in all_ws):
        out["intent"] = "no"
    elif any_loc:
        out["intent"] = "vague"
    return out


def _is_repeat(ws: list[str]) -> bool:
    if any(w in REPEAT_WORDS for w in ws):
        return True
    for i in range(len(ws)):
        if (ws[i],) in REPEAT_PAIRS or (i + 1 < len(ws) and (ws[i], ws[i + 1]) in REPEAT_PAIRS):
            return True
    return False
