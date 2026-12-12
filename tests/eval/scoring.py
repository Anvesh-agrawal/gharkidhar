"""Scores rider sentences against the demo routes: right / asked / WRONG.

  right  the expected step, or (when no step should be given) a question or customer offer
  asked  a step was expected but it asked instead: slower, never dangerous
  wrong  the rider was given a step that isn't the expected one. Must stay 0.

Runs the real understanding (rules, optionally the Groq model) and the real resolver,
without the web server. Earlier turns in a trip ('before') always use the rules, so
the Groq run only pays for the sentence being tested."""
from __future__ import annotations

import asyncio
import copy
import json
from pathlib import Path

from app import demo_data, hours, interpret
from app.resolver import new_session, resolve

SET = Path(__file__).with_name("rider_set.json")
ROUTES = {"rail": demo_data.RAILWAY_ROUTE, "second": demo_data.SECOND_ROUTE}
STEP_ACTIONS = ("instruct", "ack", "repeat")


def load_cases() -> list[dict]:
    return json.loads(SET.read_text(encoding="utf-8"))["cases"]


async def run_case(case: dict, use_llm: bool = False) -> dict:
    route = copy.deepcopy(ROUTES[case["route"]])
    route.setdefault("rev", 1)
    now_min = hours.parse(case.get("now") or "12:00")
    s = new_session(route["rev"], case.get("lang", "hi"), "2026-12-12T10:00:00+00:00", "eval")
    for t in case.get("before") or []:
        it, _, _ = await interpret.interpret(t, route, s, use_llm=False)
        r, s = resolve(route, s, it, t, now_min=now_min)
        if r["action"] not in ("ack", "repeat"):
            s["last_result"] = r
    it, engine, note = await interpret.interpret(case["say"], route, s, use_llm=use_llm)
    r, s = resolve(route, s, it, case["say"], now_min=now_min)
    return {"action": r["action"], "segment_id": r.get("segment_id"), "engine": engine, "note": note,
            "display": r.get("display", "")}


def score(case: dict, out: dict) -> str:
    exp, act, seg = case["expect"], out["action"], out["segment_id"]
    gave_step = act in STEP_ACTIONS and seg
    if exp == "no_step":
        # A new direction where none should be given is wrong. Acknowledging or repeating
        # the step the rider ALREADY had (from 'before') is not a new direction.
        if act == "instruct":
            return "wrong"
        return "right"
    if exp in ("ack", "repeat", "arrived"):
        if act == exp:
            return "right"
        if act == "instruct":
            return "wrong"
        return "asked"
    # a step id is expected
    if gave_step:
        return "right" if seg == exp else "wrong"
    return "asked"


def run_all(use_llm: bool = False, only=None) -> list[dict]:
    rows = []
    for c in load_cases():
        if only and c["id"] not in only:
            continue
        out = asyncio.run(run_case(c, use_llm=use_llm))
        rows.append({**c, **out, "result": score(c, out)})
    return rows


def summary(rows: list[dict]) -> dict:
    n = len(rows)
    k = {x: sum(1 for r in rows if r["result"] == x) for x in ("right", "asked", "wrong")}
    return {"n": n, **k, "right_pct": round(100 * k["right"] / n, 1) if n else 0.0}
