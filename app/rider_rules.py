"""Rule-based reading of a rider's utterance — no network.

Two jobs:
1. The fallback interpreter when Groq is unavailable (the app keeps working).
2. A cross-check on Groq: if the rules see "Amul nahi" and the model says the
   rider is AT Amul, GharKidhar asks instead of guessing (dropped-"nahi" guard).

Output has the same shape as the Groq interpreter (see interpret.py).
"""
import re

import unicodedata

from .lang import WORD, skeleton, words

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
# B3: a shop or sign that is no longer there ("Amul band ho gaya", "Amul ab nahi raha").
# Checked before the "nahi" rule, so "nahi raha" isn't read as "I can't see it".
GONE_PHRASES = ("band ho gaya", "band ho gayi", "band ho gai", "band ho gya", "band ho chuka", "band ho chuki", "band hogaya",
                "nahi raha", "nahi rahi", "nahin raha", "nahin rahi", "ab nahi hai", "ab nahin hai", "hat gaya", "hat gayi",
                "hata diya", "shift ho gaya", "shift ho gayi", "closed down", "shut down", "no longer", "not there anymore",
                "isn not there anymore", "is not there anymore", "doesn not exist", "does not exist", "has closed", "has shut", "is gone",
                "बंद हो गया", "बंद हो गई", "बंद हो गयी", "बंद हो चुका", "नहीं रहा", "नहीं रही", "अब नहीं है", "हट गया", "हट गई",
                "शिफ्ट हो गया", "बंद झालं", "बंद झाले", "बंद झाला", "बंद झाली", "राहिलं नाही", "राहिले नाही", "आता नाही")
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


# Words that can't be (part of) a place name in "<place> ke paas hoon".
NOT_PLACE = {skeleton(w) for w in ["yahan", "yaha", "idhar", "wahan", "udhar", "kidhar", "kahan", "kaha", "abhi", "main",
                                    "mai", "mein", "bhai", "bhaiya", "sir", "madam", "ji", "toh", "to", "bas", "ek", "koi",
                                    "kisi", "kuch", "is", "us", "iss", "uss", "this", "that", "the", "a", "an", "i", "im",
                                    "am", "near", "at", "opposite", "front", "of", "in", "right", "left", "seedha", "here",
                                    "there", "where", "now", "my", "your", "apna", "aapke", "tumhare", "maza", "mi",
                                    "इधर", "यहाँ", "यहां", "वहाँ", "अभी", "मैं", "भाई", "इथे", "तिथे", "आता"]}
EN_PRE = {"near", "at", "opposite", "outside", "beside", "behind"}


def unknown_place(text: str) -> str:
    """The place named in a location report, e.g. 'Big Bazaar ke paas hoon' ->
    'Big Bazaar', 'I'm near Croma' -> 'Croma'. Used only when no saved landmark
    matched; the name is shown to the customer as a question, never used as a step."""
    toks = WORD.findall(unicodedata.normalize("NFC", text or ""))
    low = [t.lower() for t in toks]
    homeish = {skeleton(w) for w in HOME} | {skeleton(w) for w in ARRIVE}
    loc_idx = [i for i, w in enumerate(low) if w in {x.lower() for x in LOCATION} and w not in ("at", "near", "here")]
    cand: list[str] = []
    for i in loc_idx:                      # "<place> ke paas hoon"
        j, got = i - 1, []
        while j >= 0 and skeleton(low[j]) in STOP and len(got) == 0 and i - j <= 3:
            j -= 1
        while j >= 0 and len(got) < 3:
            sk = skeleton(low[j])
            if not sk or sk in STOP or sk in NOT_PLACE or low[j] in LOCATION:
                break
            got.insert(0, toks[j]); j -= 1
        if got:
            cand = got
            break
    if not cand:                           # English: "near <place>", "at <place>"
        for i, w in enumerate(low):
            if w in EN_PRE:
                got, j = [], i + 1
                while j < len(toks) and skeleton(low[j]) in {skeleton("the")}:
                    j += 1
                while j < len(toks) and len(got) < 3:
                    sk = skeleton(low[j])
                    if not sk or sk in STOP or sk in NOT_PLACE:
                        break
                    got.append(toks[j]); j += 1
                if got:
                    cand = got
                    break
    sks = {skeleton(t) for t in cand}
    if not cand or not (sks - GENERIC - STOP - NOT_PLACE) or sks & homeish:
        return ""
    name = " ".join(cand)[:40]
    return name.title() if name.isascii() and name.islower() else name


def _via_hit(clause_words: list[str], segments: list[dict]) -> bool:
    """Does the clause name a road/bridge/lane a step uses ('flyover', 'market gali')?"""
    keys = {skeleton(w) for w in clause_words} - STOP - GENERIC
    return any(keys & ({skeleton(w) for w in words(s.get("via") or "")} - STOP - GENERIC) for s in segments)


_ENG_NEG = re.compile(r"\b(can|don|isn|won|couldn|didn|doesn|aren|wasn|haven)\s*['’]?\s*t\b", re.I)


def expand_negation(text: str) -> str:
    """"I can't see Amul" -> "I can not see Amul": the apostrophe split "can't" into
    "can" + "t", so the "not" was lost and the rider was placed AT Amul (BUG-045)."""
    return _ENG_NEG.sub(lambda m: f"{m.group(1)} not", text or "")


_ROAD = ("raast", "rast", "road", "gali", "lane", "रास्त", "रस्त", "गली", "रोड", "path", "galli", "गल्ली", "marg")


def _road_before(ws: list[str], at: int, segments: list[dict], start: int = 0) -> bool:
    """A road word, or a road/bridge one of the steps uses, between the place's name (ending
    at `start`) and the "closed" words. The place's own name doesn't count: "Bus Depot band
    ho gaya" is the depot, even though a step goes "depot ke peeche" (third review)."""
    near = ws[max(start, at - 3):at]
    if any(w.startswith(_ROAD) for w in near):
        return True
    vias = {skeleton(w) for s in segments for w in words(s.get("via") or "")} - STOP - GENERIC
    return any(skeleton(w) in vias for w in near)


def _gone_spans(ws: list[str], seeing: bool) -> list[tuple[int, int]]:
    """Word spans of "band ho gaya"-type phrases. With a seeing word ("dikh nahi raha"),
    the "nahi raha / ab nahi" ones are left out: that's "I can't see it"."""
    out = []
    for p in GONE_PHRASES:
        if seeing and ("rah" in p or "रह" in p or "राहि" in p or p.startswith(("ab ", "अब ", "आता"))):
            continue
        pw = p.split()
        out += [(i, i + len(pw)) for i in range(len(ws) - len(pw) + 1) if ws[i:i + len(pw)] == pw]
    return sorted(out)


def interpret_rules(text: str, landmarks: list[dict], segments: list[dict] | None = None) -> dict:
    text = expand_negation(text)
    segments = segments or []
    out = {"intent": "unclear", "at": [], "denied": [], "going_to": [], "passed": [], "blocked": None,
           "unknown_places": [], "fragments": [], "gone": [], "source": "rules"}
    clauses = [c for c in CLAUSE_SPLIT.split(text or "") if c and c.strip()]
    all_ws = words(text)
    any_loc = False
    for clause in clauses:
        ws = words(clause)
        mentions, frags = find_mentions(clause, landmarks)
        out["fragments"] += [f for f in frags if f not in out["fragments"]]
        negs = _has(ws, NEG)
        joined = " " + " ".join(ws) + " "
        # "Amul dikh nahi raha" = I can't SEE it (not_seen), not "it's gone": with a seeing
        # word, only the unambiguous "band ho gaya"-type phrases count.
        seeing = any(w.startswith(("dikh", "दिख", "दिस", "nazar", "dekh", "देख", "visib")) or w in ("see", "seen") for w in ws)
        cue = [] if not mentions else _gone_spans(ws, seeing)
        free = [w for i, w in enumerate(ws) if not any(m["start"] <= i < m["end"] for m in mentions)]   # not inside a place name
        road = any(w.startswith(_ROAD) for w in free)
        if cue:
            named = [m for m in mentions if m["end"] <= cue[0][0]]
            if _road_before(ws, cue[0][0], segments, named[-1]["end"] if named else 0):
                cue = []        # "raasta / gali / flyover band ho gaya" = a closed road, not a closed shop
        if cue:
            out["gone_phrase"] = True
        if mentions and not cue and _has(ws, BLOCK) and not _via_hit(free, segments) and not road:
            cue = [(i, i + 1) for i in _has(ws, BLOCK)]          # "Amul band hai": no road of the route named
        consumed = False
        if cue:
            # A shop/sign that has closed or gone (not a closed road). Only the place named
            # just before the words counts: "Shiv Mandir band ho gaya main Bus Depot pe hoon"
            # = Shiv Mandir gone, rider AT Bus Depot (reviewer finding 3).
            c0, c1 = cue[0]
            before = [m for m in mentions if m["end"] <= c0]
            hit = before[-1] if before else next((m for m in mentions if m["start"] >= c1), None)
            if hit:
                out["gone"] += [i for i in hit["ids"] if i not in out["gone"]]
                mentions = [m for m in mentions if m is not hit]
                negs = [n for n in negs if not any(a <= n < b for a, b in cue)]
                consumed = True
                if not mentions:
                    continue
        if _has(ws, BLOCK) and not consumed:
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
    elif out["gone"]:
        out["intent"] = "gone"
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
        place = unknown_place(text)
        if place:
            out["unknown_places"] = [place]
    return out


def _is_repeat(ws: list[str]) -> bool:
    if any(w in REPEAT_WORDS for w in ws):
        return True
    for i in range(len(ws)):
        if (ws[i],) in REPEAT_PAIRS or (i + 1 < len(ws) and (ws[i], ws[i + 1]) in REPEAT_PAIRS):
            return True
    return False
