"""Rider utterance -> validated meaning, using Groq with the rules as a guard.

Groq is good at paraphrases ("dairy wali dukaan", Marathi, mixed scripts). The
rules are exact about negation. We take Groq's reading, validate every landmark
id against THIS order's route, and if the two disagree about whether the rider
is AT a place they also negated, we return a `conflict` so the resolver asks.
"""
import json

from . import ai
from .rider_rules import interpret_rules

INTENTS = {"location", "destination", "not_seen", "passed", "ack", "no", "repeat", "blocked", "arrived", "vague", "unclear"}

SYSTEM = """You read ONE short utterance from a delivery rider near a customer's home in Mumbai.
It may be Hindi, Marathi, English or a mix, in Devanagari or Roman script, and may contain speech-recognition errors.
Decide what the rider MEANS. Use only landmark ids from the list. Never invent an id.
Return JSON:
{"intent": "location|destination|not_seen|passed|ack|no|repeat|blocked|arrived|vague|unclear",
 "at": [{"mention": "<words>", "landmark_ids": ["<id>", ...]}],
 "denied": ["<id>"], "going_to": [{"mention": "<words>", "landmark_ids": ["<id>"]}], "passed": ["<id>"],
 "blocked": {"mention": "<what is closed>", "segment_ids": ["<id>"]} or null,
 "unknown_places": ["<named place not in the list>"],
 "fragments": [{"text": "<partial word>", "landmark_ids": ["<id>", ...]}]}
Meanings:
- location: rider says where they are or what they can see now ("X ke saamne hoon", "X pe hoon", "X dikh raha hai", "मी X जवळ आहे").
- destination: where they want to go ("X jaana hai", "X kaise jaun") -> going_to, NOT at.
- not_seen: "X dikh nahi raha", "X nahi hai" -> denied X.
- "X nahi, Y ke saamne hoon" -> intent location, denied [X], at [Y].
- passed: "X peeche chhod diya", "X cross kar liya" -> passed X (NOT at).
- ack: "haan", "samjha", "theek hai", "ok". no: just "nahi". repeat: "phir se bolo", "repeat", "पुन्हा सांगा".
- blocked: a road/bridge/lane is closed ("flyover band hai") -> segment_ids of the segment(s) using it.
- arrived: reached the house / door ("pahunch gaya" with no landmark).
- vague: a place too general to match ("station ke paas hoon").
- unclear: noise or cannot tell.
- If a name matches several landmarks with the same name, list ALL their ids unless the rider said the distinguishing feature.
- If only part of a name was heard (e.g. "gate" when there are East Gate and West Gate), use fragments and leave at empty."""


def _ids(xs, valid) -> list[str]:
    out = []
    for x in xs or []:
        x = str(x)
        if x in valid and x not in out:
            out.append(x)
    return out


def validate(raw: dict, landmarks: list[dict], segments: list[dict]) -> dict:
    valid = {lm["id"] for lm in landmarks}
    segv = {s["id"] for s in segments}
    intent = raw.get("intent") if raw.get("intent") in INTENTS else "unclear"

    def groups(key):
        out = []
        for g in raw.get(key) or []:
            ids = _ids(g.get("landmark_ids") if isinstance(g, dict) else [g], valid)
            if ids:
                out.append(ids)
        return out

    b = raw.get("blocked") if isinstance(raw.get("blocked"), dict) else None
    return {
        "intent": intent,
        "at": groups("at"),
        "denied": _ids(raw.get("denied"), valid),
        "going_to": groups("going_to"),
        "passed": _ids(raw.get("passed"), valid),
        "blocked": {"mention": str(b.get("mention") or "")[:60], "segment_ids": _ids(b.get("segment_ids"), segv)} if b else None,
        "unknown_places": [str(x)[:40] for x in (raw.get("unknown_places") or []) if str(x).strip()][:2],
        "fragments": [{"text": str(f.get("text", ""))[:20], "ids": _ids(f.get("landmark_ids"), valid)}
                      for f in (raw.get("fragments") or []) if isinstance(f, dict)],
        "source": "groq",
    }


def merge(llm: dict, rules: dict) -> dict:
    """Dropped-negation guard: a landmark the rules saw negated must not become
    the rider's position on the model's word alone (and vice versa)."""
    if llm["intent"] in ("unclear", "vague") and not llm["at"] and rules["intent"] not in ("unclear", "vague"):
        return dict(rules, source="rules (model unsure)")
    out = dict(llm)
    llm_at = {i for g in llm["at"] for i in g}
    rule_at = {i for g in rules["at"] for i in g}
    clash = (llm_at & set(rules["denied"])) | (rule_at & set(llm["denied"]))
    if clash:
        out["conflict"] = sorted(clash | (llm_at - clash) | (rule_at - set(rules["denied"]) - set(llm["denied"])))
    # Same-name shops: if the model picked one of several, but the rider didn't say the
    # distinguishing feature, keep all candidates (the resolver decides with the feature).
    for g in rules["at"]:
        if len(g) > 1:
            out["at"] = [sorted(set(x) | set(g)) if set(x) & set(g) else x for x in out["at"]]
    if not out.get("fragments") and rules.get("fragments") and not out["at"]:
        out["fragments"] = rules["fragments"]
    return out


def _context(route: dict, session: dict) -> str:
    lms = [{"id": lm["id"], "name": lm["name"], "aliases": lm.get("aliases", [])[:4], "feature": lm.get("feature", "")}
           for lm in route.get("landmarks", [])]
    name = {lm["id"]: lm["name"] for lm in route.get("landmarks", [])}
    segs = [{"id": s["id"], "from": name.get(s["from"], ""), "to": "HOME" if s["to"] == "home" else name.get(s["to"], ""),
             "via": s.get("via", "")} for s in route.get("segments", [])]
    pend = session.get("pending") or {}
    return json.dumps({
        "landmarks": lms, "segments": segs,
        "last_confirmed_position": name.get(session.get("position"), None),
        "open_question": {"kind": pend.get("kind"), "options": [name.get(i, i) for i in pend.get("options", [])]} if pend else None,
    }, ensure_ascii=False)


async def interpret(transcript: str, route: dict, session: dict, use_llm: bool = True) -> tuple[dict, str, str]:
    """Returns (interpretation, engine, note). engine: 'groq+rules' or 'rules'."""
    rules = interpret_rules(transcript, route.get("landmarks", []), route.get("segments", []))
    if not use_llm:
        return rules, "rules", "language model off"
    try:
        raw = await ai._chat(SYSTEM, f"ROUTE:\n{_context(route, session)}\n\nRIDER SAID: {transcript}", 0.0, 400, timeout=8)
    except ai.AIError as e:
        return rules, "rules", str(e)[:120]
    llm = validate(raw, route.get("landmarks", []), route.get("segments", []))
    return merge(llm, rules), "groq+rules", ""
