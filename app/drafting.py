"""Customer side: turn a spoken explanation into a route DRAFT, apply spoken
corrections, find gaps, and translate on publish.

Groq proposes; this module checks. Every proposed piece must be grounded in what
the customer actually said:
- a landmark name must occur in the transcript,
- a segment's `source` must be (nearly) a verbatim excerpt of the transcript,
- the instruction may not add or drop left/right or change a number vs. its source,
- a correction may only introduce words/numbers/directions the customer said.
Anything failing a check is dropped or flagged for the customer, never published silently.
"""
import copy
import json
import re

from . import ai, hours
from .lang import ORD_FORMS, overlap, same_meaning, signature, skeleton, words

# ------------------------------------------------------------------ prompts

EXTRACT_SYSTEM = """You turn a Mumbai resident's spoken explanation of how to reach their home into a route for delivery riders.
The explanation may be Hindi, Marathi, English or a mix, in Devanagari or Roman script.
Use ONLY what the person said. Never invent a landmark, a turn, a shortcut or a connection.

Return JSON:
{"landmarks": [{"key": "L1", "name": "<as written on the sign / as said, e.g. East Gate, Amul>",
                "aliases": ["<other ways a rider may say it, incl. Devanagari spelling>"],
                "feature": "<distinguishing detail the person gave for this place, e.g. 'West Gate ke bahar', else ''>",
                "side": "east" | "west" | "", "not_on_route": false}],
 "segments": [{"from": "L1", "to": "L2" | "HOME",
               "via": "<road/bridge/lane used, e.g. 'Station Road flyover', else ''>",
               "facing_hi_latn": "<orientation phrase if said, e.g. 'Amul ki taraf muh karke khade ho', else ''>",
               "facing_hi": "<same in Devanagari, names in English letters>",
               "text_hi_latn": "<the move, short, in the person's own Roman-script words>",
               "text_hi": "<same in Devanagari, landmark names in English letters>",
               "source": "<the exact words from the transcript this segment comes from, copied verbatim>",
               "closed_from": "<HH:MM 24h, ONLY if the person said this way is closed at certain hours, else ''>",
               "closed_to": "<HH:MM 24h, else ''>"}],
 "destination": {"hi_latn": "<final door description>", "hi": "<Devanagari>"},
 "stuck_points": ["<keys of places where riders get stuck / call from>"]}

Rules:
- Landmarks are things a rider can SEE and recognise: gates, shops, signboards, temples, buildings, chowks.
  A road/bridge/lane used to move is "via", not a landmark. A general area ("station", "west side") is not a landmark.
  The person's own home/building is HOME, never a landmark.
- aliases: the English and Devanagari spellings and common equivalents (East Gate = ईस्ट गेट = पूर्व गेट = Purv Gate).
- A segment = one move the person described. "from" = the landmark where that move starts (it must be named in "source").
  "to" = the next landmark the person mentions after this move, in their order, or HOME for the last stretch to the door.
- "X ke bahar/saamne Y hai" describes where Y is: a segment from X to Y with that sentence.
- Put orientation ("Amul ki taraf muh karke khade ho") in facing, NOT in text. Keep left/right exactly as said; never swap them.
- Keep numbers and ordinals exactly (teesra = third). Keep names exactly; never translate a name.
- Places where riders get stuck / call from go in stuck_points, even if no move from them was described.
- If the person describes only part of the way, return only that part. Do not fill gaps.
- If the person says two places share a name, create BOTH (different keys, each with its feature) and set "not_on_route": true
  on the one the route does NOT pass. Use "feature" only to tell same-named places apart or where the person located a place.
- If the person says a way is closed at some hours ("raat 11 baje ke baad market gali band hoti hai, tab depot ke peeche se aao"),
  give that segment closed_from/closed_to ("23:00"/"06:00"; if no end time was said, use "06:00" for night closings),
  and make the other way a second segment with the same from/to and its own via."""

GAP_HINT = "\nThe person is answering this specific question: how do riders get from {frm} to {to}? Existing landmark keys you may reuse: {keys}."

# A customer answering a rider's question from their inbox (F-36). The answer usually
# starts at the place the rider named and ends at a place already in the route.
ANSWER_HINT = ("\nThe person is answering a delivery rider's question about a place. Their answer describes how to go"
               " from that place to a place already in their directions, or to HOME. Existing landmark keys you may"
               " reuse (use the key, don't create a duplicate): {keys}.")
ANSWER_RETRY = ("\nIMPORTANT: return at least one segment if the person described any move at all. The place they start"
                " from is a landmark even if it is new; the place they end at is usually one of the existing keys.")


def answer_hint(base: dict) -> str:
    """Only the customer's own saved landmark names: the rider's words (even the place
    name they said) never go to the model (F-36)."""
    keys = json.dumps([{"key": lm["id"], "name": lm["name"]} for lm in (base or {}).get("landmarks", [])], ensure_ascii=False)
    return ANSWER_HINT.format(keys=keys)

CORRECT_SYSTEM = """A resident is correcting ONE detail of their saved delivery directions by voice.
You get the current segments and the spoken correction. Find which segment and which phrase it changes.
Return JSON: {"segment_id": "<id>", "field": "text" | "facing",
 "old_phrase": "<words in the current text being replaced, Roman script>",
 "new_phrase": "<replacement words, Roman script>",
 "new_text_hi_latn": "<whole corrected sentence, Roman script>",
 "new_text_hi": "<whole corrected sentence in Devanagari, names in English letters>"}
Change ONLY what the correction says. If it is not clear which segment, return {"segment_id": ""}."""

TRANSLATE_SYSTEM = """Translate short delivery directions from Hindi into Marathi and into English.
Keep every landmark/sign name exactly in English letters (East Gate, Amul, Station Road).
Keep left/right, east/west, numbers and ordinals EXACTLY. Do not add or remove any step.
Marathi must be natural spoken Marathi in Devanagari. English must be a clear instruction to a rider.
"<road/bridge> se <place/side> aao" means TAKE that road/bridge TO get there (it is the way, not the starting point).
Examples:
- "Station Road flyover से west side आओ" -> en "Take the Station Road flyover to the west side.", mr "Station Road flyover ने west बाजूला या."
- "Amul की तरफ़ मुँह करके खड़े हो" -> en "Stand facing Amul.", mr "Amul कडे तोंड करून उभे राहा."
- "Left वाली गली में तीसरा घर" -> en "The third house in the lane on the left.", mr "Left च्या गल्लीत तिसरे घर."
Return JSON: {"items": [{"id": "<id>", "mr": "...", "en": "..."}]}"""


# ------------------------------------------------------------------ helpers

def _norm_name(n: str) -> str:
    return " ".join(skeleton(w) for w in words(n))


def _appears(name: str, transcript: str) -> bool:
    return overlap(name, transcript) >= 0.5


def _lr(text: str) -> set:
    return signature(text)["dirs"] & {"L", "R"}


def grounded(instr: str, source: str) -> tuple[bool, str]:
    """An instruction may not change left/right or numbers relative to its source,
    and may not mention east/west unless the source does."""
    a, b = signature(source), signature(instr)
    if _lr(instr) != _lr(source):
        return False, f"left/right differs from your words ({sorted(_lr(source))} vs {sorted(_lr(instr))})"
    if b["ords"] != a["ords"] and b["ords"]:
        return False, "a number differs from your words"
    if not (b["dirs"] - {"L", "R"}) <= a["dirs"]:
        return False, "a compass direction isn't in your words"
    return True, ""


def compute_gaps(route: dict) -> list[dict]:
    lms = {lm["id"]: lm for lm in route.get("landmarks", [])}
    segs = route.get("segments", [])
    out_edges = {}
    for s in segs:
        out_edges.setdefault(s.get("from"), []).append(s.get("to"))

    def reaches_home(lid, seen=()):
        if lid == "home":
            return True
        return any(t not in seen and reaches_home(t, seen + (lid,)) for t in out_edges.get(lid, []))

    roots = [s["from"] for s in segs if s.get("from") and reaches_home(s["from"])
             and not any(x.get("to") == s["from"] for x in segs)]
    gaps = []
    if not segs:
        if lms:
            first = next(iter(lms))
            gaps.append({"id": f"g-{first}-home", "from": first, "to": "home"})
        return gaps
    if not any(s.get("to") == "home" for s in segs):
        last = segs[-1].get("to")
        if last and last != "home":
            gaps.append({"id": f"g-{last}-home", "from": last, "to": "home"})
    for lid in lms:
        if lms[lid].get("off_route"):
            continue
        if not reaches_home(lid):
            if lid in out_edges or any(s.get("to") == lid for s in segs):
                # dead end in the middle of the route
                if lid not in out_edges:
                    gaps.append({"id": f"g-{lid}-home", "from": lid, "to": roots[0] if roots else "home"})
            else:
                gaps.append({"id": f"g-{lid}", "from": lid, "to": roots[0] if roots else "home"})
    seen, uniq = set(), []
    for g in gaps:
        if g["id"] not in seen:
            seen.add(g["id"]); uniq.append(g)
    return uniq


def gap_question(route: dict, gap: dict) -> dict:
    lms = {lm["id"]: lm["name"] for lm in route.get("landmarks", [])}
    frm = lms.get(gap["from"], "?")
    to = "ghar" if gap["to"] == "home" else lms.get(gap["to"], "?")
    to_en = "your door" if gap["to"] == "home" else lms.get(gap["to"], "?")
    return {"hi_latn": f"Riders {frm} se {to} tak kaise aayein?", "en": f"How do riders get from {frm} to {to_en}?"}


_FACING = re.compile(
    r"^(?P<f>.*?(?:taraf|ki or|kade|ओर|तरफ़|तरफ|कडे|towards|facing).*?(?:karke|karun|kar ke|करके|कर के|करून)"
    r"(?:\s*(?:khade|khada|khadi|khade raho|ubhe raha|खड़े|खड़े|खड़ा|उभे)\s*(?:ho|raho|हो|रहो|राहा|रहा)?)?)"
    r"\s*[,।.]?\s*(?:to|toh|तो|तर|then)?\s*[,]?\s*(?P<t>.+)$", re.I)


def _strip_facing(text: str, facing: str) -> str:
    for _ in range(3):
        f, rest = split_facing(text)
        if f and overlap(f, facing) >= 0.6 and rest:
            text = rest
        else:
            break
    return text


def split_facing(text: str) -> tuple[str, str]:
    """'Amul ki taraf muh karke khade ho, toh left wali gali...' ->
    ('Amul ki taraf muh karke khade ho', 'left wali gali...')."""
    m = _FACING.match(text or "")
    if not m or len(m.group("t")) < 4:
        return "", text
    f = m.group("f").strip(" ,")
    t = m.group("t").strip()
    return f, t[:1].upper() + t[1:] if t[:1].isascii() else t


def _next_id(prefix: str, existing: list[str]) -> str:
    n = 1
    while f"{prefix}{n}" in existing:
        n += 1
    return f"{prefix}{n}"


# ------------------------------------------------------------------ extraction

async def extract(transcript: str, base: dict | None = None, gap: dict | None = None,
                  hint: str = "") -> tuple[dict, list[str]]:
    """Returns (route_part, issues). route_part has landmarks/segments/destination
    merged onto `base` (for gap answers) with ids assigned. Raises ai.AIError if
    Groq is unavailable (caller offers manual entry). Temperature 0: the same words
    give the same draft as far as the model allows (BUG-044)."""
    base = copy.deepcopy(base) if base else {"landmarks": [], "segments": [], "destination": {}}
    system = EXTRACT_SYSTEM
    user = f"TRANSCRIPT:\n{transcript}"
    if gap:
        names = {lm["id"]: lm["name"] for lm in base["landmarks"]}
        system += GAP_HINT.format(frm=names.get(gap["from"], "?"), to="HOME" if gap["to"] == "home" else names.get(gap["to"], "?"),
                                  keys=json.dumps([{"key": lm["id"], "name": lm["name"]} for lm in base["landmarks"]], ensure_ascii=False))
    system += hint or ""
    out = await ai._chat(system, user, 0.0, max_tokens=2500, timeout=40)
    return merge_extraction(out, transcript, base)


def merge_extraction(out: dict, transcript: str, base: dict) -> tuple[dict, list[str]]:
    issues: list[str] = []
    route = copy.deepcopy(base)
    lms = route.setdefault("landmarks", [])
    key_to_id: dict[str, str] = {lm["id"]: lm["id"] for lm in lms}

    for raw in out.get("landmarks") or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or "").strip()[:60]
        key = str(raw.get("key") or "").strip()
        if not name or not key:
            continue
        if not _appears(name, transcript) and key not in key_to_id:
            issues.append(f"Ignored \"{name}\": you didn't say it.")
            continue
        feature = str(raw.get("feature") or "").strip()[:80]
        if feature and overlap(feature, transcript) < 0.6:
            feature = ""
        # A feature must actually tell places apart: "Station ke" (only generic words)
        # made two different gates look like same-name twins in a live run (BUG-030).
        if feature:
            from .rider_rules import GENERIC, STOP
            own = {skeleton(w) for w in words(name)}
            if not ({skeleton(w) for w in words(feature)} - STOP - GENERIC - own - {skeleton(x) for x in ("pe", "par", "ke", "ki", "wala", "wali")}):
                feature = ""
        existing = next((lm for lm in lms if _norm_name(lm["name"]) == _norm_name(name)
                         and (lm.get("feature") or "") in ("", feature)), None)
        if key in key_to_id:
            continue
        if existing and not (existing.get("feature") and feature and existing["feature"] != feature):
            key_to_id[key] = existing["id"]
            continue
        lid = _next_id("l", [x["id"] for x in lms])
        aliases = [str(a).strip()[:40] for a in (raw.get("aliases") or []) if str(a).strip()][:6]
        side = raw.get("side") if raw.get("side") in ("east", "west") else ""
        lms.append({"id": lid, "name": name, "aliases": aliases, "feature": feature, "side": side,
                    "off_route": bool(raw.get("not_on_route"))})
        key_to_id[key] = lid

    segs = route.setdefault("segments", [])
    for raw in out.get("segments") or []:
        if not isinstance(raw, dict):
            continue
        frm = key_to_id.get(str(raw.get("from") or ""))
        to_raw = str(raw.get("to") or "")
        to = "home" if to_raw.upper() == "HOME" else key_to_id.get(to_raw)
        if not frm or not to or frm == to:
            continue
        src = str(raw.get("source") or "").strip()
        text_l = str(raw.get("text_hi_latn") or "").strip()
        text_d = str(raw.get("text_hi") or "").strip() or text_l
        face_l = str(raw.get("facing_hi_latn") or "").strip()
        face_d = str(raw.get("facing_hi") or "").strip() or face_l
        if not text_l:
            continue
        if not face_l:
            face_l, text_l = split_facing(text_l)
            face_d, text_d = split_facing(text_d)
            if bool(face_l) != bool(face_d):
                face_d, text_d = face_l, text_l
        else:
            # The model sometimes repeats the facing phrase inside the text too
            # ("Amul ki taraf ... khade ho Amul ki taraf ... khade ho to left ..."): say it once.
            text_l = _strip_facing(text_l, face_l)
            text_d = _strip_facing(text_d, face_d)
        # The start landmark must be named in the customer's words for this move
        # (stops "East Gate -> left wali gali" when they only described Amul onward).
        src_for_anchor = f"{src} {face_l}"
        named = [lm["id"] for lm in lms if lm["id"] != to and _appears(lm["name"], src_for_anchor)
                 and not lm.get("off_route")]
        frm_lm = next(lm for lm in lms if lm["id"] == frm)
        if not _appears(frm_lm["name"], src_for_anchor):
            if len(named) == 1:
                frm = named[0]
            else:
                issues.append(f"Couldn't tell where \"{text_l[:40]}\" starts. Add it as a step.")
                continue
        if frm == to:
            continue
        seg = {"id": _next_id("s", [x["id"] for x in segs]), "from": frm, "to": to,
               "via": str(raw.get("via") or "").strip()[:60], "source": src, "alternate_for": None,
               "facing": {"hi_latn": face_l, "hi": face_d} if face_l else None,
               "text": {"hi_latn": text_l, "hi": text_d}, "confirmed": True, "check": ""}
        if overlap(src, transcript) < 0.7:
            seg["confirmed"], seg["check"] = False, "Couldn't find these words in your recording. Please check."
        # Night-time closing (B4): kept only if the customer actually said those times.
        closed = hours.valid({"from": raw.get("closed_from"), "to": raw.get("closed_to")})
        if closed:
            if hours.said_in(closed, f"{src} {transcript}"):
                seg["closed"] = closed
            else:
                issues.append(f"Not saved: closing time for \"{text_l[:30]}\" (couldn't find those times in your words). Add it on the step if you want.")
        ok, why = grounded(f"{face_l} {text_l}", src or transcript)
        if not ok:
            seg["confirmed"], seg["check"] = False, f"Check this: {why}."
        ok_d, _ = same_meaning(text_l, text_d)
        if not ok_d:
            seg["text"]["hi"] = text_l  # spoken as written rather than risk a changed meaning
        if face_l and not same_meaning(face_l, face_d)[0]:
            seg["facing"]["hi"] = face_l
        # Same move twice from the same place = alternate route (only if the customer
        # actually gave a different way, i.e. a different via)
        twin = next((x for x in segs if x["from"] == frm and x["to"] == to), None)
        if twin:
            if seg["via"] and seg["via"] != twin.get("via"):
                seg["alternate_for"] = twin["id"]
            else:
                continue
        segs.append(seg)

    stuck = {key_to_id.get(str(k)) for k in (out.get("stuck_points") or [])}
    used = {x["from"] for x in segs} | {x["to"] for x in segs}
    route["landmarks"] = [lm for lm in lms if lm["id"] in used or lm["id"] in stuck or lm.get("off_route")
                          or lm["id"] in {b["id"] for b in base.get("landmarks", [])}]
    d = out.get("destination") if isinstance(out.get("destination"), dict) else {}
    if d.get("hi_latn") and not route.get("destination", {}).get("hi_latn"):
        route["destination"] = {"hi_latn": str(d["hi_latn"])[:120], "hi": str(d.get("hi") or d["hi_latn"])[:120]}
    route["gaps"] = compute_gaps(route)
    for g in route["gaps"]:
        g["question"] = gap_question(route, g)
    return route, issues


# ------------------------------------------------------------------ manual entry (no AI)

def add_manual_segment(route: dict, from_name: str, to_name: str, text: str, facing: str = "") -> dict:
    """Customer types one segment. No AI: used when Groq is down, or to fill a gap."""
    route = copy.deepcopy(route)
    lms = route.setdefault("landmarks", [])

    def lid_for(name):
        if name.strip().lower() in ("home", "ghar", "घर", "house"):
            return "home"
        m = next((lm for lm in lms if _norm_name(lm["name"]) == _norm_name(name)), None)
        if m:
            return m["id"]
        new = {"id": _next_id("l", [x["id"] for x in lms]), "name": name.strip()[:60], "aliases": [], "feature": "", "side": ""}
        lms.append(new)
        return new["id"]

    frm, to = lid_for(from_name), lid_for(to_name)
    segs = route.setdefault("segments", [])
    segs.append({"id": _next_id("s", [x["id"] for x in segs]), "from": frm, "to": to, "via": "", "source": text,
                 "alternate_for": None, "facing": {"hi_latn": facing, "hi": facing} if facing else None,
                 "text": {"hi_latn": text.strip(), "hi": text.strip()}, "confirmed": True, "check": ""})
    route["gaps"] = compute_gaps(route)
    for g in route["gaps"]:
        g["question"] = gap_question(route, g)
    return route


# ------------------------------------------------------------------ corrections

_ORD_LATN = {1: ("pehla", "pehli", "pehle"), 2: ("doosra", "doosri", "doosre"), 3: ("teesra", "teesri", "teesre"),
             4: ("chautha", "chauthi", "chauthe"), 5: ("paanchva", "paanchvi", "paanchve"), 6: ("chhatha", "chhathi", "chhathe")}
_ORD_DEV = {1: ("पहला", "पहली", "पहले"), 2: ("दूसरा", "दूसरी", "दूसरे"), 3: ("तीसरा", "तीसरी", "तीसरे"),
            4: ("चौथा", "चौथी", "चौथे"), 5: ("पाँचवाँ", "पाँचवीं", "पाँचवें"), 6: ("छठा", "छठी", "छठे")}
_DIR_SWAP = {"L": ("left", "बाएँ"), "R": ("right", "दाएँ")}


def _replace_ord(text: str, old: int, new: int) -> tuple[str, bool]:
    done = False

    def sub_word(m):
        nonlocal done
        w = m.group(0)
        lw = w.lower()
        for forms, table in ((ORD_FORMS[old], None),):
            pass
        if lw in [x.lower() for x in ORD_FORMS[old]]:
            # keep the grammatical ending (-a / -i / -e) of the original word
            if re.search("[ऀ-ॿ]", w):
                end = {"ा": 0, "ी": 1, "े": 2}.get(w[-1], 0)
                done = True
                return _ORD_DEV[new][end]
            end = {"a": 0, "i": 1, "e": 2}.get(lw[-1], 0)
            done = True
            rep = _ORD_LATN[new][end]
            return rep.capitalize() if w[0].isupper() else rep
        return w
    out = re.sub(r"[A-Za-z0-9ऀ-ॣ०-ॿ]+", sub_word, text)
    return out, done


def correct_rules(route: dict, utterance: str) -> dict | None:
    """'Teesra nahi, chautha ghar' / 'left nahi, right'. Deterministic; returns a
    pending correction or None if the pattern isn't recognised or is ambiguous."""
    ws = words(utterance)
    neg = [i for i, w in enumerate(ws) if w in {"nahi", "nahin", "nai", "not", "नहीं", "नही", "नाही"}]
    if not neg:
        return None
    from .lang import WORD_TO_DIR, WORD_TO_ORD
    ords = [(i, WORD_TO_ORD[w]) for i, w in enumerate(ws) if w in WORD_TO_ORD]
    old = next((o for i, o in ords if i < neg[0]), None)
    new = next((o for i, o in ords if i > neg[0]), None)
    if old and new and old != new:
        hits = []
        for seg in route.get("segments", []):
            for field in ("text", "facing"):
                blk = seg.get(field)
                if blk and old in signature(blk.get("hi_latn", ""))["ords"]:
                    hits.append((seg, field))
        if len(hits) == 1:
            seg, field = hits[0]
            nl, _ = _replace_ord(seg[field]["hi_latn"], old, new)
            nd, _ = _replace_ord(seg[field]["hi"], old, new)
            return _pending(seg, field, nl, nd, phrase=_ORD_LATN[new][0] + _tail(ws, neg[0]), utterance=utterance)
    dirs = [(i, WORD_TO_DIR[w]) for i, w in enumerate(ws) if WORD_TO_DIR.get(w) in ("L", "R")]
    old_d = next((d for i, d in dirs if i < neg[0]), None)
    new_d = next((d for i, d in dirs if i > neg[0]), None)
    if old_d and new_d and old_d != new_d:
        hits = [(seg, f) for seg in route.get("segments", []) for f in ("text", "facing")
                if seg.get(f) and old_d in signature(seg[f].get("hi_latn", ""))["dirs"]]
        if len(hits) == 1:
            seg, field = hits[0]
            nl = _swap_dir(seg[field]["hi_latn"], old_d, new_d)
            nd = _swap_dir(seg[field]["hi"], old_d, new_d)
            return _pending(seg, field, nl, nd, phrase=_DIR_SWAP[new_d][0], utterance=utterance)
    return None


def _tail(ws, neg_i):
    # "teesra nahi, chautha ghar" -> " ghar"
    after = ws[neg_i + 1:]
    from .lang import WORD_TO_ORD
    k = next((i for i, w in enumerate(after) if w in WORD_TO_ORD), None)
    if k is not None and k + 1 < len(after):
        return " " + after[k + 1]
    return ""


def _swap_dir(text, old, new):
    from .lang import WORD_TO_DIR
    def sub_word(m):
        w = m.group(0)
        if WORD_TO_DIR.get(w.lower()) == old:
            rep = _DIR_SWAP[new][1] if re.search("[ऀ-ॿ]", w) else _DIR_SWAP[new][0]
            return rep.capitalize() if w[0].isupper() else rep
        return w
    return re.sub(r"[A-Za-zऀ-ॣ०-ॿ]+", sub_word, text)


def _pending(seg, field, new_l, new_d, phrase, utterance):
    return {"id": f"p-{seg['id']}-{field}", "segment_id": seg["id"], "field": field,
            "before": copy.deepcopy(seg[field]), "after": {"hi_latn": new_l, "hi": new_d},
            "phrase": phrase.strip(), "utterance": utterance}


async def correct(route: dict, utterance: str) -> tuple[dict | None, str]:
    """Rules first (exact, instant); Groq for anything else, validated."""
    p = correct_rules(route, utterance)
    if p:
        return p, "rules"
    segs = [{"id": s["id"], "text": s["text"]["hi_latn"], "facing": (s.get("facing") or {}).get("hi_latn", "")}
            for s in route.get("segments", [])]
    out = await ai._chat(CORRECT_SYSTEM, json.dumps({"segments": segs, "correction": utterance}, ensure_ascii=False), 0.1, 500)
    seg = next((s for s in route.get("segments", []) if s["id"] == out.get("segment_id")), None)
    field = out.get("field") if out.get("field") in ("text", "facing") else "text"
    if not seg or not seg.get(field):
        return None, "groq"
    new_l = str(out.get("new_text_hi_latn") or "").strip()
    new_d = str(out.get("new_text_hi") or "").strip() or new_l
    old_l = seg[field]["hi_latn"]
    if not new_l or new_l == old_l:
        return None, "groq"
    # Grounding: every new word/number/direction must come from the old text or the correction.
    allowed = {skeleton(w) for w in words(old_l) + words(utterance)}
    added = [w for w in words(new_l) if skeleton(w) not in allowed]
    s_new, s_old, s_utt = signature(new_l), signature(old_l), signature(utterance)
    if added or not (s_new["ords"] - s_old["ords"]) <= s_utt["ords"] or not (s_new["dirs"] - s_old["dirs"]) <= s_utt["dirs"]:
        return None, "groq"
    if not same_meaning(new_l, new_d)[0]:
        new_d = new_l
    return _pending(seg, field, new_l, new_d, phrase=str(out.get("new_phrase") or "").strip()[:40] or new_l[:40],
                    utterance=utterance), "groq"


# ------------------------------------------------------------------ translation at publish

async def translate(route: dict) -> tuple[dict, list[str]]:
    """Adds mr/en to every segment text/facing. Each translation must keep
    left/right, east/west, numbers and sign names; otherwise that language falls
    back to the Hindi wording (never a possibly-wrong translation)."""
    route = copy.deepcopy(route)
    items = []
    for s in route.get("segments", []):
        items.append({"id": f"{s['id']}.text", "hi": s["text"]["hi"]})
        if s.get("facing"):
            items.append({"id": f"{s['id']}.facing", "hi": s["facing"]["hi"]})
    issues = []
    if not items:
        return route, issues
    todo = {i["id"]: i for i in items}
    for attempt in range(2):
        if not todo:
            break
        try:
            out = await ai._chat(TRANSLATE_SYSTEM, json.dumps({"items": list(todo.values())}, ensure_ascii=False), 0.1, 2500, 40)
        except ai.AIError as e:
            issues.append(f"Translation unavailable: {e}")
            break
        for it in out.get("items") or []:
            iid = it.get("id")
            if iid not in todo:
                continue
            src = todo[iid]["hi"]
            sid, field = iid.split(".")
            seg = next(x for x in route["segments"] if x["id"] == sid)
            good = True
            for lang in ("mr", "en"):
                t = str(it.get(lang) or "").strip()
                ok, why = same_meaning(src, t)
                if t and ok:
                    seg[field][lang] = t
                else:
                    good = False
                    if attempt == 1:
                        issues.append(f"{sid} {lang}: {why or 'empty'} — using Hindi wording")
            if good:
                todo.pop(iid)
    return route, issues
