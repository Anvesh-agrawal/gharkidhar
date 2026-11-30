"""Deterministic route decision: (saved route, rider session, interpreted utterance)
-> one instruction, one question, or a handoff offer.

The language model only says what the rider MEANT (at / denied / going to ...).
Everything spoken as a direction is a customer-confirmed segment of THIS order's
published route. Nothing here invents a connection, reverses a segment, or
guesses a side of the tracks.
"""
import copy
import re

from . import phrases
from .lang import skeleton, words
from .rider_rules import STOP

_FEATURE_NOISE = {skeleton(w) for w in ["saamne", "samne", "bagal", "paas", "pas", "wala", "wali", "wale", "bahar",
                                        "peeche", "andar", "side", "near", "next", "opposite"]}


# ------------------------------------------------------------------ route helpers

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


def outgoing(route: dict, lid: str, blocked: list[str]) -> dict | None:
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

def resolve(route: dict | None, session: dict, it: dict, transcript: str = "") -> tuple[dict, dict]:
    """Returns (result, new_session). Never mutates the inputs."""
    s = copy.deepcopy(session)
    lang = s.get("lang", "hi")
    if not route or not route.get("segments"):
        return _result("handoff_offer", lang, phrases.say("no_route", lang), reason="no_route", offer_handoff=True), s

    lms = lm_by_id(route)
    intent = it.get("intent", "unclear")
    pend = s.get("pending") or None
    denied = [i for i in it.get("denied", []) if i in lms]

    def at(lid: str, prefix: tuple[str, str] | None = None):
        s["pending"] = None
        seg = outgoing(route, lid, s["blocked"])
        if seg:
            s["position"], s["active_segment"] = lid, seg["id"]
            sp, dp = instruction(route, seg, lang)
            if prefix:
                sp, dp = f"{prefix[0]} {sp}", f"{prefix[1]} {dp}"
            return _result("instruct", lang, (sp, dp), segment_id=seg["id"], landmark_ids=[lid])
        s["position"], s["active_segment"] = lid, None
        if any(x["from"] == lid for x in route["segments"]):  # every way out is blocked
            seg_b = next(x for x in route["segments"] if x["from"] == lid)
            return _result("handoff_offer", lang, phrases.say("blocked_none", lang, via=seg_b.get("via") or lm_name(route, seg_b["to"])),
                           reason="segment_blocked_no_alternate", offer_handoff=True, landmark_ids=[lid])
        if not incoming(route, lid):
            # Known place but the customer never said how to go on from it: point to
            # where the saved directions DO start.
            starts = start_options(route, exclude=(lid,))
            if starts:
                s["pending"] = {"kind": "locate", "options": starts[:1], "attempts": 0}
                return _result("clarify", lang, phrases.say("gap_before", lang, from_=lm_name(route, starts[0])),
                               options=_opts(route, starts[:1]), landmark_ids=[lid], question_kind="locate",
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
            allopts = [i for i in start_options(route)] + [l for l in lms if l not in start_options(route)]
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
    if pend and pend.get("options") and intent not in ("arrived", "repeat", "blocked", "ack") and not it.get("at"):
        hit = _feature_match(route, pend["options"], transcript)
        if hit:
            return at(hit), s

    if intent == "arrived":
        s["ended"], s["ended_reason"], s["pending"] = True, "arrived", None
        return _result("arrived", lang, phrases.say("arrived", lang), landmark_ids=[]), s

    if intent == "repeat":
        last = s.get("last_result")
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
        if s.get("active_segment"):
            seg = next((x for x in route["segments"] if x["id"] == s["active_segment"]), None)
            if seg:
                a = phrases.say("ack", lang)
                if seg.get("to") and seg["to"] != "home":
                    b = phrases.say("report_next", lang, to=lm_name(route, seg["to"]))
                    a = (f"{a[0]} {b[0]}", f"{a[1]} {b[1]}")
                return _result("ack", lang, a, segment_id=seg["id"], landmark_ids=[s["position"]] if s["position"] else []), s
        return ask("locate", "vague", start_options(route)), s

    if intent == "no":
        return ask("locate", "not_seen", start_options(route)), s

    if intent == "blocked":
        b = it.get("blocked") or {}
        segs = [x for x in (b.get("segment_ids") or []) if any(y["id"] == x for y in route["segments"])]
        if not segs and s.get("active_segment"):
            segs = [s["active_segment"]]
        if not segs:
            via = (b.get("mention") or "").strip() or "—"
            return _result("handoff_offer", lang, phrases.say("blocked_none", lang, via=via),
                           reason="segment_blocked_unknown", offer_handoff=True), s
        for x in segs:
            if x not in s["blocked"]:
                s["blocked"].append(x)
        bseg = next(y for y in route["segments"] if y["id"] == segs[0])
        via = bseg.get("via") or lm_name(route, bseg.get("to"))
        pos = s.get("position") or (bseg["from"] if s.get("active_segment") == bseg["id"] else None)
        alt = next((y for y in route["segments"] if y["id"] not in s["blocked"] and pos and y["from"] == pos
                    and (y.get("alternate_for") == bseg["id"] or y.get("to") == bseg.get("to"))), None)
        if alt:
            s["position"], s["active_segment"], s["pending"] = pos, alt["id"], None
            sp, dp = instruction(route, alt, lang)
            pre = phrases.say("blocked_alt", lang, via=via)
            return _result("instruct", lang, (f"{pre[0]} {sp}", f"{pre[1]} {dp}"), segment_id=alt["id"],
                           landmark_ids=[pos], reason="alternate_after_block"), s
        return _result("handoff_offer", lang, phrases.say("blocked_none", lang, via=via),
                       reason="segment_blocked_no_alternate", offer_handoff=True, blocked_segment_id=bseg["id"]), s

    groups = [[i for i in g if i in lms and i not in denied] for g in it.get("at", [])]
    groups = [g for g in groups if g]
    if intent == "location" and groups:
        # "Apollo ke paas hoon, bus depot wala": the second clause is the distinguishing
        # feature of one Apollo, not a second place.
        for k, g in enumerate(groups):
            if len(g) > 1:
                hit = _feature_match(route, g, transcript)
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
            hit = _feature_match(route, g, transcript)
            if hit:
                return at(hit), s
            return ask("locate", "which_of", g), s
        if len(g) > 1:
            hit = _feature_match(route, g, transcript)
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
        r = ask("locate", "not_seen", start_options(route))
        if tgt:
            r["speak"], r["display"] = phrases.say("destination", lang, to=lm_name(route, tgt))
        return r, s

    if intent in ("not_seen", "passed"):
        opts = [i for i in start_options(route, exclude=tuple(denied))] or start_options(route)
        return ask("locate", "not_seen", opts), s

    if it.get("unknown_places"):
        place = str(it["unknown_places"][0])[:40]
        starts = start_options(route)
        if len(starts) == 1:
            r = ask("locate", "gap_before", starts, from_=lm_name(route, starts[0]))
            r["speak"], r["display"] = phrases.say("gap_before", lang, from_=lm_name(route, starts[0]))
            return r, s
        return ask("locate", "unknown_place", starts, place=place), s

    if intent == "vague":
        return ask("locate", "vague", start_options(route)), s

    return ask("locate", "unclear", start_options(route)), s


def _feature_match(route: dict, ids: list[str], transcript: str) -> str | None:
    lms = lm_by_id(route)
    said = {skeleton(w) for w in words(transcript)} - STOP - _FEATURE_NOISE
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
    # A single-option question answered with that option's name ("Amul" to "Can you see Amul?")
    return None
