"""'Why this reply?': a plain account of one rider turn, for the rider's history and
the host page. Three parts:

  heard       the rider's own words (or the place they tapped)
  understood  what the understanding step picked out, ONLY as landmarks of this order
              (validated ids turned back into the customer's names)
  decided     which rule in code chose the reply, in one sentence

Built from validated ids and the resolver's own reason code. Place names come from the
customer's saved landmarks. The only other words shown (a place that isn't on the route,
what was said to be closed) appear only if the rider actually said them: the model can't
put words here the rider didn't say.
English only: it is for judges and support staff, not read aloud to the rider."""

from __future__ import annotations

from .lang import skeleton, words
from .resolver import _echo, lm_by_id, option_label


def _said(text: str, heard: str) -> str:
    """`text` cleaned, but only if every word of it is in what the rider said; else ""."""
    t = _echo(text or "")
    if not t:
        return ""
    have = {skeleton(w) for w in words(heard or "")}
    return t if all(skeleton(w) in have for w in words(t) if skeleton(w)) else ""

ENGINES = {"rules": "built-in rules", "groq+rules": "Groq model, checked by rules", "tap": "tapped on screen",
           "offline": "offline, on the phone"}

INTENTS = {"repeat": "asked to repeat", "ack": "understood the step", "arrived": "has reached", "no": "said no",
           "vague": "no place named", "unclear": "couldn't tell", "not_seen": "can't see a place",
           "passed": "already passed a place"}


def _name(lms: dict, lid: str) -> str:
    if lid == "home":
        return "the door"
    return (lms.get(lid) or {}).get("name", "")


def _uniq(xs: list[str]) -> list[str]:
    out = []
    for x in xs:
        if x and x not in out:
            out.append(x)
    return out


def understood(it: dict, route: dict | None, heard: str = "") -> list[dict]:
    """Chips: {"k": at|not|to|passed|blocked|closed|unknown|intent, "t": text}."""
    lms = lm_by_id(route or {})
    segs = {s["id"]: s for s in (route or {}).get("segments", [])}
    out: list[dict] = []
    for g in it.get("at") or []:
        g = [i for i in g if i in lms]
        if not g:
            continue
        names = _uniq([lms[i]["name"] for i in g])
        t = names[0] if len(names) == 1 else " or ".join(names)
        if len(g) > 1 and len(names) == 1:
            t = f"{names[0]} ({len(g)} on this route)"
        out.append({"k": "at", "t": t})
    for n in _uniq([_name(lms, i) for i in it.get("denied") or [] if i in lms]):
        out.append({"k": "not", "t": n})
    for g in it.get("going_to") or []:
        n = _uniq([_name(lms, i) for i in g if i in lms])
        if n:
            out.append({"k": "to", "t": n[0]})
    for n in _uniq([_name(lms, i) for i in it.get("passed") or [] if i in lms]):
        out.append({"k": "passed", "t": n})
    b = it.get("blocked") or {}
    if b:
        vias = _uniq([segs[x].get("via") or _name(lms, segs[x].get("to", "")) for x in b.get("segment_ids") or [] if x in segs])
        out.append({"k": "blocked", "t": vias[0] if vias else (_said(b.get("mention"), heard) or "a way")})
    for n in _uniq([_name(lms, i) for i in it.get("gone") or [] if i in lms]):
        out.append({"k": "closed", "t": n})
    for p in (it.get("unknown_places") or [])[:1]:
        out.append({"k": "unknown", "t": _said(p, heard) or "a place not on this route"})
    if not out and it.get("intent") in INTENTS:
        out.append({"k": "intent", "t": INTENTS[it["intent"]]})
    return out


def decided(r: dict, it: dict, route: dict | None) -> tuple[str, str]:
    """(rule code, one sentence) for the reply the resolver chose."""
    lms = lm_by_id(route or {})
    segs = {s["id"]: s for s in (route or {}).get("segments", [])}
    a, why, kind = r.get("action"), r.get("reason"), r.get("question_kind")
    ids = [i for i in r.get("landmark_ids") or [] if i in lms]
    first = _name(lms, ids[0]) if ids else ""
    seg = segs.get(r.get("segment_id") or "")

    def same_name(lid: str) -> int:
        n = (lms.get(lid) or {}).get("name", "").strip().lower()
        return sum(1 for x in lms.values() if x.get("name", "").strip().lower() == n) if n else 0

    if a == "arrived":
        return "arrived", "The rider said they've reached, so guidance ended."
    if a == "repeat":
        return "repeat", "Said the same step again. Nothing about the rider's place changed."
    if a == "ack":
        return "ack", "Kept the same step. It moves on only when the rider names a new place."
    if a == "instruct" and seg:
        frm, to = _name(lms, seg["from"]), _name(lms, seg.get("to", ""))
        step = f"the customer's saved step {frm} → {to}"
        if why == "alternate_after_block":
            bl = [segs[x] for x in ((it.get("blocked") or {}).get("segment_ids") or []) if x in segs]
            b = (bl or [segs.get(seg.get("alternate_for") or "") or {}])[0]
            via = b.get("via") or "The usual way"
            return "alternate_after_block", f"{via} is blocked for this trip, so it gave {step}, the customer's other way."
        if why == "closed_at_this_hour":
            return "closed_at_this_hour", f"The usual way is closed at this hour (the customer's note), so it gave {step}."
        if r.get("engine") == "tap":
            return "step_tap", f"The rider tapped {frm}, so it gave {step}."
        if same_name(seg["from"]) > 1:
            feat = (lms.get(seg["from"]) or {}).get("feature")
            how = f" by \"{feat}\"" if feat else ""
            return "step_feature", f"There are {same_name(seg['from'])} places called {frm}; this one was picked{how}. Then it gave {step}."
        den = _uniq([_name(lms, i) for i in it.get("denied") or [] if i in lms])
        if den:
            return "step_after_not", f"Skipped {', '.join(den)} because the rider said \"not\", and gave {step}."
        return "step_unique", f"Only one {frm} on this route, so no question was needed: it gave {step}."
    if why == "route_updated":
        return "route_updated", "The customer saved new directions, so it asked where the rider is now instead of using an old step."
    if why == "unknown_place":
        p = _echo(r.get("unknown_place") or "") or "That place"
        return "unknown_place", f"\"{p}\" isn't in this customer's directions. It asked about a saved place and sent the question to the customer."
    if why == "landmark_gone":
        names = _uniq([_name(lms, i) for i in r.get("gone_ids") or it.get("gone") or [] if i in lms])
        n = names[0] if names else "A place"
        return "landmark_gone", f"Noted that {n} may have closed and asked the customer. A rider's words never change the saved route."
    if why == "landmark_closed":
        return "landmark_closed", f"The customer confirmed {first or 'that place'} has closed, so it won't start from there."
    if why == "missing_segment":
        if a == "handoff_offer":
            return "missing_segment", f"The customer saved no directions from {first or 'there'} onward, so it offered the customer."
        return "missing_segment", f"The customer saved no directions from {first or 'there'}, so it pointed to where their directions start."
    if why == "repeated_unclear":
        return "repeated_unclear", "Two unclear answers in a row, so it offered taps, typing or the customer instead of guessing."
    if why == "duplicate_landmark_no_feature":
        return "duplicate_no_feature", f"There are two places called {first or 'that'} and the customer gave no way to tell them apart, so it offered the customer."
    if why in ("segment_blocked_no_alternate", "segment_blocked_unknown"):
        return "blocked_no_alternate", "That way is blocked and the customer saved no other way, so it offered the customer."
    if why == "segment_closed_now":
        return "closed_no_alternate", "That way is closed at this hour and there's no other saved way, so it offered the customer."
    if why == "no_route":
        return "no_route", "This order has no saved directions yet, so it offered the customer."
    if kind == "dup":
        n = _name(lms, ids[0]) if ids else "that place"
        return "ask_duplicate", f"There are two places called {n} on this route. It asked using the customer's own way to tell them apart."
    if kind == "conflict":
        return "ask_conflict", "Heard two different places, so it asked which one instead of guessing."
    if it.get("intent") == "destination":
        to = _uniq([_name(lms, g[0]) for g in it.get("going_to") or [] if g and g[0] in lms])
        return "ask_destination", f"{to[0] if to else 'That place'} is where the rider is going, not where they are. It asked what they see now."
    if it.get("intent") in ("not_seen", "passed"):
        return "ask_not_seen", "The rider can't see that place, so it kept their last confirmed place and asked what they see."
    if it.get("intent") == "vague" and r.get("options"):
        return "ask_vague", "No saved place was named, so it asked one question using the customer's saved places."
    if len(r.get("options") or []) > 1 and any(c["k"] == "at" for c in understood(it, route)):
        return "ask_which", "More than one saved place fits what was said, so it asked which one."
    return "ask_locate", "Couldn't place the rider on the saved route, so it asked what they can see. It never guesses."


def explain(r: dict, it: dict | None, route: dict | None, heard: str, engine: str) -> dict:
    it = it or {}
    r = dict(r)
    if r.get("unknown_place"):
        r["unknown_place"] = _said(r["unknown_place"], heard) or "That place"
    rule, text = decided(r | {"engine": engine}, it, route)
    chips = understood(it, route, heard)
    seg = next((x for x in (route or {}).get("segments", []) if x["id"] == r.get("segment_id")), None)
    if rule in ("step_feature", "step_tap") and seg and not any(c["k"] == "at" for c in chips):
        # "School wala" answers the open question: the place comes from the question, not the words alone.
        chips = [{"k": "at", "t": option_label(route, seg["from"])}] + [c for c in chips if c["k"] != "intent"]
    if r.get("gone_ids") and rule != "landmark_gone":
        lms = lm_by_id(route or {})
        n = _uniq([_name(lms, i) for i in r["gone_ids"] if i in lms])
        if n:
            text += f" It also asked the customer whether {n[0]} has closed."
    return {"heard": str(heard or "")[:300], "by": ENGINES.get(engine, engine or ""),
            "understood": chips, "decided": text, "rule": rule}
