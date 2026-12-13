"""Deterministic route decision: (saved route, rider session, interpreted utterance)
-> one instruction, one question, or a handoff offer.

The language model only says what the rider MEANT (at / denied / going to ...).
Everything spoken as a direction is a customer-confirmed segment of THIS order's
published route. Nothing here invents a connection, reverses a segment, or
guesses a side of the tracks.
"""
import copy
import re

from . import hours, phrases, safety
from .lang import skeleton, words
from .rider_rules import CLAUSE_SPLIT, NEG, STOP, expand_negation

_FEATURE_NOISE = {skeleton(w) for w in ["saamne", "samne", "bagal", "paas", "pas", "wala", "wali", "wale", "bahar",
                                        "peeche", "andar", "side", "near", "next", "opposite"]}


# ------------------------------------------------------------------ route helpers

def _echo(text: str) -> str:
    """A few of the rider's own words that the reply repeats back (a closed road, an
    unknown shop): letters, digits and spaces only, short, so the voice can't be made
    to read out links or long messages (security review, finding 10)."""
    t = re.sub(r"[^\w\s\u0900-\u097F'-]", " ", str(text or ""))
    return re.sub(r"\s+", " ", t).strip()[:40]


def lm_by_id(route: dict) -> dict:
    return {lm["id"]: lm for lm in route.get("landmarks", [])}


def lm_name(route: dict, lid: str) -> str:
    return lm_by_id(route).get(lid, {}).get("name", lid)


def option_label(route: dict, lid: str) -> str:
    lms = lm_by_id(route)
    lm = lms.get(lid, {})
    same = [x for x in lms.values() if x.get("name", "").lower() == lm.get("name", "").lower()]
    if len(same) > 1 and lm.get("feature"):
        return f"{lm['name']} ({lm['feature']})"
    return lm.get("name", lid)


def unusable(route: dict) -> set[str]:
    """Saved steps that are never read to a rider: unsafe ones (safety.py) and ones from or
    to a landmark the CUSTOMER confirmed is gone (B3). A rider's word alone never does this."""
    gone = {lm["id"] for lm in route.get("landmarks", []) if lm.get("gone_at")}
    return {s["id"] for s in route.get("segments", [])
            if s.get("from") in gone or s.get("to") in gone or safety.segment_unsafe(s)}


def closed_now(route: dict, now_min: int | None) -> set[str]:
    """Steps closed at this hour by the customer's own night-time note (B4)."""
    return {s["id"] for s in route.get("segments", []) if hours.is_closed(s.get("closed"), now_min)}


def outgoing(route: dict, lid: str, blocked) -> dict | None:
    segs = [s for s in route.get("segments", []) if s.get("from") == lid and s.get("confirmed", True)]
    primary = [s for s in segs if not s.get("alternate_for") and s["id"] not in blocked]
    if primary:
        return primary[0]
    alts = [s for s in segs if s.get("alternate_for") and s["id"] not in blocked]
    return alts[0] if alts else None


def incoming(route: dict, lid: str) -> list[dict]:
    return [s for s in route.get("segments", []) if s.get("to") == lid]


def start_options(route: dict, exclude: tuple = ()) -> list[str]:
    """Landmarks worth asking about: where the route begins and where the final
    approach begins (e.g. "East Gate" and "Amul")."""
    segs = route.get("segments", [])
    froms = [s["from"] for s in segs if s.get("from") and not s.get("alternate_for")]
    roots = [f for f in froms if not incoming(route, f)]
    final = [s["from"] for s in segs if s.get("to") == "home" and s.get("from")]
    out = []
    for lid in roots[:1] + final[:1] + roots[1:] + froms:
        if lid and lid not in out and lid not in exclude:
            out.append(lid)
    return out[:2] if len(out) > 2 else out


def _text(block: dict | None, lang: str, spoken: bool) -> str:
    if not block:
        return ""
    if lang == "hi":
        return block.get("hi" if spoken else "hi_latn") or block.get("hi_latn") or block.get("hi") or ""
    return block.get(lang) or block.get("hi" if spoken else "hi_latn") or ""


def _end(t: str) -> str:
    """Close a sentence so the next one isn't run on ("aao West Gate pahunch...")."""
    t = (t or "").strip()
    if not t or t[-1] in ".?!।॥:":
        return t
    return t + ("।" if re.search("[\u0900-\u097F]", t[-3:]) else ".")


def _cap(t: str) -> str:
    return t[:1].upper() + t[1:] if t[:1].isascii() else t


def instruction(route: dict, seg: dict, lang: str) -> tuple[str, str]:
    """Facing first, then the move (so 'left' is never said before the rider knows
    which way to face), then ask them to report the next landmark."""
    sp, dp = [], []
    if seg.get("facing"):
        sp.append(_end(_text(seg["facing"], lang, True))); dp.append(_end(_text(seg["facing"], lang, False)))
    sp.append(_end(_text(seg["text"], lang, True))); dp.append(_end(_text(seg["text"], lang, False)))
    sp, dp = [_cap(x) for x in sp], [_cap(x) for x in dp]
    if seg.get("to") and seg["to"] != "home":
        a, b = phrases.say("report_next", lang, to=lm_name(route, seg["to"]))
        sp.append(a); dp.append(b)
    return " ".join(x for x in sp if x), " ".join(x for x in dp if x)


# ------------------------------------------------------------------ results

def _result(action, lang, speak_disp, **kw):
    sp, dp = speak_disp
    r = {"action": action, "speak": sp, "display": dp, "lang": lang, "segment_id": None, "landmark_ids": [],
         "options": [], "reason": None, "offer_handoff": False, "offer_typing": False, "question_kind": None}
    r.update(kw)
    return r


def _opts(route, ids):
    return [{"id": i, "label": option_label(route, i)} for i in ids]


def new_session(rev: int, lang: str, now_iso: str, sid: str) -> dict:
    return {"id": sid, "rev": rev, "lang": lang if lang in phrases.LANGS else "hi", "started_at": now_iso,
            "position": None, "active_segment": None, "blocked": [],
            "pending": {"kind": "locate", "options": [], "attempts": 0},
            "last_seq": 0, "last_result": None, "turns": [], "ended": False, "ended_reason": None}


# ------------------------------------------------------------------ main entry

def resolve(route: dict | None, session: dict, it: dict, transcript: str = "",
            now_min: int | None = None) -> tuple[dict, dict]:
    """Returns (result, new_session). Never mutates the inputs.
    now_min: minutes after midnight (Mumbai), for the customer's night-time notes."""
    s = copy.deepcopy(session)
    lms = lm_by_id(route or {})
    # B3: landmarks the rider says have closed. Noted once per trip (and reported to the
    # customer by the caller); kept out of this trip's questions. The route is unchanged.
    new_gone = [i for i in dict.fromkeys(it.get("gone") or []) if i in lms and i not in (s.get("gone") or [])]
    if new_gone:
        s["gone"] = (s.get("gone") or []) + new_gone
    result, s = _resolve(route, s, it, transcript, now_min)
    if new_gone:
        result["gone_ids"] = new_gone
        result["reason"] = result.get("reason") or "landmark_gone"
    return result, s


def _resolve(route: dict | None, s: dict, it: dict, transcript: str, now_min: int | None) -> tuple[dict, dict]:
    lang = s.get("lang", "hi")
    if not route or not route.get("segments"):
        return _result("handoff_offer", lang, phrases.say("no_route", lang), reason="no_route", offer_handoff=True), s

    lms = lm_by_id(route)
    intent = it.get("intent", "unclear")
    # A rider who says a way is closed is never sent down it, whatever else the sentence
    # says ("मार्केट गली बंद है, बस डिपो पे हूँ" read as a plain location gave the closed
    # lane, BUG-050). A known closed segment turns a location report into "blocked", whose
    # branch starts from the place they named and takes the customer's other way.
    bsegs = {x["id"] for x in route["segments"]} & set((it.get("blocked") or {}).get("segment_ids") or [])
    if bsegs and intent in ("location", "passed", "not_seen", "unclear", "vague", "destination"):
        intent = "blocked"
    pend = s.get("pending") or None
    denied = [i for i in it.get("denied", []) if i in lms]
    never = unusable(route)
    shut = closed_now(route, now_min)
    gone_lms = {lm["id"] for lm in route.get("landmarks", []) if lm.get("gone_at")}
    skip_opts = tuple(gone_lms | set(s.get("gone") or []))

    def starts(exclude=()):
        return start_options(route, exclude=tuple(exclude) + skip_opts)

    def times(c: dict) -> dict:
        return {"from_": hours.say_time(c["from"], lang), "to": hours.say_time(c["to"], lang),
                "from_d": hours.say_time_dev(c["from"]) if lang == "hi" else hours.say_time(c["from"], lang),
                "to_d": hours.say_time_dev(c["to"]) if lang == "hi" else hours.say_time(c["to"], lang)}

    def at(lid: str, prefix: tuple[str, str] | None = None):
        s["pending"] = None
        if lid in gone_lms:
            # The customer confirmed this place is gone: never send the rider from it.
            s["position"], s["active_segment"] = None, None
            opts = starts(exclude=(lid,))
            if opts:
                s["pending"] = {"kind": "locate", "options": opts, "attempts": 0}
                return _result("clarify", lang, phrases.say("lm_gone", lang, name=lm_name(route, lid), opts=[option_label(route, i) for i in opts]),
                               options=_opts(route, opts), question_kind="locate", reason="landmark_closed", landmark_ids=[lid])
            return _result("handoff_offer", lang, phrases.say("lm_gone_none", lang, name=lm_name(route, lid)),
                           reason="landmark_closed", offer_handoff=True, landmark_ids=[lid])
        seg = outgoing(route, lid, list(s["blocked"]) + sorted(never | shut))
        primary_shut = next((x for x in route["segments"] if x["from"] == lid and not x.get("alternate_for")
                             and x["id"] in shut and x["id"] not in never), None)
        if seg:
            s["position"], s["active_segment"] = lid, seg["id"]
            sp, dp = instruction(route, seg, lang)
            if primary_shut and seg.get("alternate_for") and not prefix:
                c = hours.valid(primary_shut["closed"])
                prefix = phrases.say("closed_now_alt", lang, via=primary_shut.get("via") or lm_name(route, primary_shut["to"]), **times(c))
            if prefix:
                sp, dp = f"{prefix[0]} {sp}", f"{prefix[1]} {dp}"
            r = _result("instruct", lang, (sp, dp), segment_id=seg["id"], landmark_ids=[lid])
            if primary_shut and seg.get("alternate_for"):
                r["reason"] = "closed_at_this_hour"
            return r
        s["position"], s["active_segment"] = lid, None
        if primary_shut:
            c = hours.valid(primary_shut["closed"])
            return _result("handoff_offer", lang, phrases.say("closed_now_none", lang, via=primary_shut.get("via") or lm_name(route, primary_shut["to"]), **times(c)),
                           reason="segment_closed_now", offer_handoff=True, landmark_ids=[lid])
        if any(x["from"] == lid and x["id"] not in never for x in route["segments"]):  # every way out is blocked
            seg_b = next(x for x in route["segments"] if x["from"] == lid)
            return _result("handoff_offer", lang, phrases.say("blocked_none", lang, via=seg_b.get("via") or lm_name(route, seg_b["to"])),
                           reason="segment_blocked_no_alternate", offer_handoff=True, landmark_ids=[lid])
        if not incoming(route, lid):
            # Known place but the customer never said how to go on from it: point to
            # where the saved directions DO start.
            st = starts(exclude=(lid,))
            if st:
                s["pending"] = {"kind": "locate", "options": st[:1], "attempts": 0}
                return _result("clarify", lang, phrases.say("gap_before", lang, from_=lm_name(route, st[0])),
                               options=_opts(route, st[:1]), landmark_ids=[lid], question_kind="locate",
                               offer_handoff=True, reason="missing_segment")
        return _result("handoff_offer", lang, phrases.say("gap_after", lang, from_=lm_name(route, lid)),
                       reason="missing_segment", offer_handoff=True, landmark_ids=[lid])

    def ask(kind: str, key: str, options: list[str], **kw):
        """A clarifying question. Two unresolved answers to the same question ->
        offer picks, typing and the customer (no endless loop)."""
        attempts = 0
        if pend and pend.get("kind") == kind:
            attempts = pend.get("attempts", 0) + 1
        if attempts >= 2:
            allopts = [i for i in starts()] + [l for l in lms if l not in starts() and l not in skip_opts]
            s["pending"] = {"kind": kind, "options": allopts, "attempts": attempts}
            return _result("offer_choices", lang, phrases.say("offer_choices", lang), options=_opts(route, allopts),
                           offer_typing=True, offer_handoff=True, question_kind=kind, reason="repeated_unclear")
        s["pending"] = {"kind": kind, "options": options, "attempts": attempts}
        names = [option_label(route, i) for i in options]
        return _result("clarify", lang, phrases.say(key, lang, opts=names, **kw), options=_opts(route, options),
                       question_kind=kind, offer_typing=attempts >= 1)

    # --- explicit model/rule disagreement (dropped "nahi" guard) ---
    if it.get("conflict"):
        ids = [i for i in it["conflict"] if i in lms]
        return ask("conflict", "conflict", ids), s

    # --- answers to an open question by feature ("School wala") ---
    # "Depot wala" answering "which Apollo?" names the Bus Depot only as the shop's
    # feature: with a "wala" answer to that question, the feature wins (eval set s12).
    if pend and pend.get("options") and intent not in ("arrived", "repeat", "blocked", "ack") and (
            not it.get("at") or (pend.get("kind") == "dup" and _feature_answer(transcript, route, pend["options"])
                                 and _only_option_words(route, pend["options"], it.get("at")))):
        hit = _feature_match(route, pend["options"], transcript, it.get("denied"))
        if hit:
            return at(hit), s
    # "Mandir wala" to "which Apollo?": a "wala" about a place that is neither option nor
    # in their descriptions. Ask the same question again, don't start from the mandir
    # (reviewer, round 3).
    if pend and pend.get("kind") == "dup" and pend.get("options") and _wala_on_other_place(route, transcript, pend["options"]):
        g = [i for i in pend["options"] if i in lms]
        if len(g) > 1 and all(lms[i].get("feature") for i in g):
            name, attempts = lms[g[0]]["name"], pend.get("attempts", 0) + 1
            if attempts >= 2:
                return ask("dup", "which_dup", g, name=name), s
            s["pending"] = {"kind": "dup", "options": g, "attempts": attempts}
            return _result("clarify", lang, phrases.say("which_dup", lang, name=name, opts=[lms[i]["feature"] for i in g]),
                           options=[{"id": i, "label": lms[i]["feature"]} for i in g], question_kind="dup", landmark_ids=g), s

    if intent == "arrived":
        s["ended"], s["ended_reason"], s["pending"] = True, "arrived", None
        return _result("arrived", lang, phrases.say("arrived", lang), landmark_ids=[]), s

    def gone_stale(seg_id) -> bool:
        """A step given earlier that may no longer be read: it closed for the night since,
        the customer confirmed a place on it is gone, or the rider said it's blocked."""
        return bool(seg_id) and (seg_id in never or seg_id in shut or seg_id in (s.get("blocked") or []))

    if intent == "repeat":
        last = s.get("last_result")
        # "Phir se bolo" after the step closed (11 pm) or its shop was confirmed gone:
        # never replay it; answer afresh from where the rider is (fact-check, 13 Dec).
        if last and gone_stale(last.get("segment_id")) and s.get("position"):
            return at(s["position"]), s
        if last and last.get("speak"):
            r = dict(last); r["action"] = "repeat"
            seg = next((x for x in route["segments"] if x["id"] == last.get("segment_id")), None)
            if seg and last.get("lang") != lang and last.get("action") in ("instruct", "repeat", "ack"):
                # Same confirmed step, re-said in the rider's newly chosen language.
                r["speak"], r["display"] = instruction(route, seg, lang)
                r["lang"] = lang
            return r, s
        return _result("clarify", lang, phrases.say("ask_start", lang), question_kind="locate"), s

    if intent == "ack":
        if pend and pend.get("kind") in ("confirm", "locate") and len(pend.get("options") or []) == 1:
            return at(pend["options"][0]), s
        if s.get("active_segment") and gone_stale(s["active_segment"]) and s.get("position"):
            return at(s["position"]), s           # "haan samjha" to a step that has since closed
        if s.get("active_segment"):
            seg = next((x for x in route["segments"] if x["id"] == s["active_segment"]), None)
            if seg:
                a = phrases.say("ack", lang)
                if seg.get("to") and seg["to"] != "home":
                    b = phrases.say("report_next", lang, to=lm_name(route, seg["to"]))
                    a = (f"{a[0]} {b[0]}", f"{a[1]} {b[1]}")
                return _result("ack", lang, a, segment_id=seg["id"], landmark_ids=[s["position"]] if s["position"] else []), s
        return ask("locate", "vague", starts()), s

    if intent == "no":
        return ask("locate", "not_seen", starts()), s

    if intent == "blocked":
        b = it.get("blocked") or {}
        segs = [x for x in (b.get("segment_ids") or []) if any(y["id"] == x for y in route["segments"])]
        if not segs and s.get("active_segment"):
            segs = [s["active_segment"]]
        if not segs:
            via = _echo(b.get("mention")) or "—"
            return _result("handoff_offer", lang, phrases.say("blocked_none", lang, via=via),
                           reason="segment_blocked_unknown", offer_handoff=True), s
        for x in segs:
            if x not in s["blocked"]:
                s["blocked"].append(x)
        bseg = next(y for y in route["segments"] if y["id"] == segs[0])
        via = bseg.get("via") or lm_name(route, bseg.get("to"))
        here = list(dict.fromkeys(g[0] for g in it.get("at") or [] if len(g) == 1 and g[0] in lms and g[0] not in denied))
        if len(here) == 1:
            # The rider said where they are in the same breath (eval set s19): start there,
            # avoiding the blocked way.
            lid = here[0]
            r = at(lid, prefix=phrases.say("blocked_alt", lang, via=via) if lid == bseg["from"] else None)
            if r["action"] == "instruct" and lid == bseg["from"]:
                r["reason"] = "alternate_after_block"
            return r, s
        pos = s.get("position") or (bseg["from"] if s.get("active_segment") == bseg["id"] else None)
        alt = next((y for y in route["segments"] if y["id"] not in s["blocked"] and pos and y["from"] == pos
                    and y["id"] not in never and y["id"] not in shut and y.get("confirmed", True)
                    and (y.get("alternate_for") == bseg["id"] or y.get("to") == bseg.get("to"))), None)
        if alt:
            s["position"], s["active_segment"], s["pending"] = pos, alt["id"], None
            sp, dp = instruction(route, alt, lang)
            pre = phrases.say("blocked_alt", lang, via=via)
            return _result("instruct", lang, (f"{pre[0]} {sp}", f"{pre[1]} {dp}"), segment_id=alt["id"],
                           landmark_ids=[pos], reason="alternate_after_block"), s
        return _result("handoff_offer", lang, phrases.say("blocked_none", lang, via=via),
                       reason="segment_blocked_no_alternate", offer_handoff=True, blocked_segment_id=bseg["id"]), s

    if intent == "gone" and not it.get("at"):
        # "Amul band ho gaya": tell the customer (caller), ask what else the rider sees.
        names = [lm_name(route, i) for i in (it.get("gone") or []) if i in lms][:1] or ["—"]
        opts = starts()
        if opts:
            r = ask("locate", "gone_noted", opts, name=names[0])
            r["reason"] = "landmark_gone"
            return r, s
        s["pending"] = {"kind": "locate", "options": [], "attempts": 0}
        return _result("clarify", lang, phrases.say("gone_noted_none", lang, name=names[0]), question_kind="locate",
                       reason="landmark_gone", offer_handoff=True), s

    groups = [[i for i in g if i in lms and i not in denied] for g in it.get("at", [])]
    groups = [g for g in groups if g]
    if intent == "location" and groups:
        # "Apollo ke paas hoon, bus depot wala": the second clause is the distinguishing
        # feature of one Apollo, not a second place.
        for k, g in enumerate(groups):
            if len(g) > 1:
                hit = _feature_match(route, g, transcript, denied)
                if hit:
                    feat = {skeleton(w) for w in words(lms[hit].get("feature", ""))}
                    groups = [[hit] if j == k else x for j, x in enumerate(groups)
                              if j == k or not ({skeleton(w) for w in words(lms[x[0]].get("name", ""))} & feat)]
                    break
        distinct = []
        for g in groups:
            if g not in distinct:
                distinct.append(g)
        if len(distinct) > 1:
            ids = [g[0] if len(g) == 1 else g[0] for g in distinct]
            return ask("conflict", "conflict", ids), s
        g = distinct[0]
        if len(g) > 1 and len({lms[i]["name"].strip().lower() for i in g}) > 1:
            # Several DIFFERENT places fit ("station" -> East Gate / West Gate): ask which.
            hit = _feature_match(route, g, transcript, denied)
            if hit:
                return at(hit), s
            return ask("locate", "which_of", g), s
        if len(g) > 1:
            hit = _feature_match(route, g, transcript, denied)
            if hit:
                return at(hit), s
            name = lms[g[0]]["name"]
            if all(lms[i].get("feature") for i in g):
                feats = [lms[i]["feature"] for i in g]
                attempts = pend.get("attempts", 0) + 1 if pend and pend.get("kind") == "dup" else 0
                if attempts >= 2:
                    return ask("dup", "which_dup", g, name=name), s
                s["pending"] = {"kind": "dup", "options": g, "attempts": attempts}
                return _result("clarify", lang, phrases.say("which_dup", lang, name=name, opts=feats),
                               options=[{"id": i, "label": lms[i]["feature"]} for i in g], question_kind="dup", landmark_ids=g), s
            s["pending"] = None
            return _result("handoff_offer", lang, phrases.say("dup_no_feature", lang, name=name),
                           reason="duplicate_landmark_no_feature", offer_handoff=True, landmark_ids=g), s
        return at(g[0]), s

    if it.get("fragments"):
        f = it["fragments"][0]
        ids = [i for i in f.get("ids", []) if i in lms]
        if len(ids) >= 2:
            return ask("locate", "fragment", ids, frag=f.get("text", "")), s

    if intent == "destination":
        tgt = next((g[0] for g in it.get("going_to", []) if g and g[0] in lms), None)
        r = ask("locate", "not_seen", starts())
        if tgt:
            r["speak"], r["display"] = phrases.say("destination", lang, to=lm_name(route, tgt))
        return r, s

    if intent in ("not_seen", "passed"):
        opts = [i for i in starts(exclude=tuple(denied))] or starts()
        return ask("locate", "not_seen", opts), s

    if it.get("unknown_places"):
        place = _echo(it["unknown_places"][0])
        st = starts()
        if len(st) == 1:
            r = ask("locate", "gap_before", st, from_=lm_name(route, st[0]))
            r["speak"], r["display"] = phrases.say("gap_before", lang, from_=lm_name(route, st[0]))
            r["reason"], r["unknown_place"] = "unknown_place", place
            return r, s
        r = ask("locate", "unknown_place", st, place=place)
        r["reason"], r["unknown_place"] = "unknown_place", place
        return r, s

    if intent == "vague":
        return ask("locate", "vague", starts()), s

    return ask("locate", "unclear", starts()), s


_WALA = {"wala", "wali", "wale", "vala", "vali", "vale", "waala", "waali", "walla", "one", "वाला", "वाली", "वाले", "वाल्या"}


_WALA_GLUED = ("वाला", "वाली", "वाले", "चा", "ची")
_WALA_LINK = {"ke", "ki", "ka", "के", "की", "का", "the"}


def _feature_answer(transcript: str, route: dict | None = None, options: list[str] | None = None) -> bool:
    """'Depot wala', 'the school one', 'डेपोसमोरचा': picking one of two same-named places.
    The "wala" must sit right after a word of an option's own feature: in "depot ke peeche
    wali service road" the "wali" is about the road, not the shop (reviewer, round 2)."""
    ws = [w.lower() for w in words(transcript)]
    lms = lm_by_id(route or {})
    keys = set()
    for i in options or []:
        fw = [x for x in words(lms.get(i, {}).get("feature", "")) if x.lower() not in _WALA]
        keys |= {skeleton(x) for x in fw} - STOP - _FEATURE_NOISE
        if fw:
            keys.add(skeleton(fw[-1]))          # "... ke saamne wala": its own last word counts
    for i, w in enumerate(ws):
        if w in _WALA:
            j = i - 1
            while j >= 0 and ws[j] in _WALA_LINK:
                j -= 1
            if j >= 0 and (not route or skeleton(ws[j]) in keys):
                return True
        elif w.endswith(_WALA_GLUED):        # one glued Marathi word ("डेपोसमोरचा") can't describe a road
            return True
    return False


def _wala_on_other_place(route: dict, transcript: str, options: list[str]) -> bool:
    """A place named right before "wala" that is neither one of the options nor a place
    their descriptions name: "mandir wala" while asking which Apollo."""
    from .rider_rules import find_mentions
    ws = [w.lower() for w in words(transcript)]
    ms, _ = find_mentions(transcript, route.get("landmarks", []))
    lms = lm_by_id(route)
    allowed = set(options)
    for i in options:
        fm, _ = find_mentions(lms.get(i, {}).get("feature", ""), route.get("landmarks", []))
        allowed |= {x for m in fm for x in m["ids"]}
    for m in ms:
        if set(m["ids"]) <= allowed:
            continue
        j = m["end"]
        while j < len(ws) and ws[j] in _WALA_LINK:
            j += 1
        if j < len(ws) and ws[j] in _WALA:
            return True
    return False


def _only_option_words(route: dict, options: list[str], at_groups) -> bool:
    """A "wala" answer may override a place only if that place IS one of the options or
    the place an option's feature names ("Bus Depot ke saamne wala"). "Shiv Mandir pe
    hoon, school wali gali mein" names Shiv Mandir itself: that's where the rider is
    (reviewer, essential tier)."""
    from .rider_rules import find_mentions
    allowed = set(options)
    lms = lm_by_id(route)
    for i in options:
        ms, _ = find_mentions(lms.get(i, {}).get("feature", ""), route.get("landmarks", []))
        allowed |= {x for m in ms for x in m["ids"]}
    return all(x in allowed for g in (at_groups or []) for x in g)


def _affirmed_words(transcript: str) -> list[str]:
    """Words the rider did NOT negate: "Bus Depot nahi, Apollo ke saamne" keeps only
    the second clause. A feature must never be matched on something the rider denied."""
    out = []
    for clause in CLAUSE_SPLIT.split(expand_negation(transcript or "")):
        ws = words(clause or "")
        if ws and not any(w in NEG for w in ws):
            out += ws
    return out


def _feature_match(route: dict, ids: list[str], transcript: str, denied: list[str] | None = None) -> str | None:
    lms = lm_by_id(route)
    said = {skeleton(w) for w in _affirmed_words(transcript)} - STOP - _FEATURE_NOISE
    for d in denied or []:   # names of places the rider said they are NOT at
        for n in [lms.get(d, {}).get("name", "")] + list(lms.get(d, {}).get("aliases") or []):
            said -= {skeleton(w) for w in words(n)}
    if not said:
        return None
    hits = []
    for i in ids:
        lm = lms.get(i) or {}
        keys = {skeleton(w) for w in words(lm.get("feature", ""))} - STOP - _FEATURE_NOISE
        if keys & said:
            hits.append(i)
    if len(hits) == 1:
        return hits[0]
    if not hits:
        # "डेपोसमोरचा" (the one in front of the depot): the depot is named only through its
        # Marathi spelling, glued to the ending. Match the PLACE the rider named against the
        # place each option's description names (Bus Depot ke saamne wala -> Bus Depot).
        from .rider_rules import find_mentions
        ms, _ = find_mentions(" ".join(_affirmed_words(transcript)), route.get("landmarks", []))
        named = {x for m in ms for x in m["ids"]} - set(denied or []) - set(ids)
        if named:
            by_place = []
            for i in ids:
                fm, _ = find_mentions(lms.get(i, {}).get("feature", ""), route.get("landmarks", []))
                if named & {x for m in fm for x in m["ids"]}:
                    by_place.append(i)
            if len(by_place) == 1:
                return by_place[0]
    # A single-option question answered with that option's name ("Amul" to "Can you see Amul?")
    return None
