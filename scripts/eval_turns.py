"""Run the rider sentence set (tests/eval/rider_set.json) and report right / asked / WRONG.

    .venv/bin/python scripts/eval_turns.py                 # built-in rules only (free)
    .venv/bin/python scripts/eval_turns.py --llm 40        # also 40 sentences through Groq (paid)
    .venv/bin/python scripts/eval_turns.py --llm 40 --max-tokens 60000 --out docs/eval_results.md

The Groq run is paced under the free tier's 8,000 tokens a minute and stops at
--max-tokens, so it can't use up the day's quota before a demo. It picks the sentences
where the model matters most (paraphrases, Marathi, English, tricks) first. Never prints keys.
"""
import argparse
import asyncio
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import config, guard  # noqa: E402
from tests.eval.scoring import load_cases, run_case, score, summary  # noqa: E402

# The model matters most where the rules have the least to go on.
PRIORITY = ("t", "p", "d", "x", "n", "v", "u", "m", "o", "g", "b", "r", "s", "q")


def pick(cases: list[dict], n: int) -> list[dict]:
    order = sorted(cases, key=lambda c: (PRIORITY.index(c["id"][0]) if c["id"][0] in PRIORITY else 99, c["id"]))
    # spread across groups: take every group's first sentences before anyone's second
    groups: dict[str, list] = {}
    for c in order:
        groups.setdefault(c["id"][0], []).append(c)
    out, k = [], 0
    while len(out) < n and any(len(g) > k for g in groups.values()):
        for g in sorted(groups, key=lambda x: PRIORITY.index(x) if x in PRIORITY else 99):
            if len(groups[g]) > k and len(out) < n:
                out.append(groups[g][k])
        k += 1
    return out


def table(rows: list[dict]) -> str:
    s = summary(rows)
    return (f"| Sentences | Right | Asked instead (safe) | **Wrong step** | Right % |\n|---|---|---|---|---|\n"
            f"| {s['n']} | {s['right']} | {s['asked']} | **{s['wrong']}** | {s['right_pct']} |")


def misses(rows: list[dict]) -> str:
    bad = [r for r in rows if r["result"] != "right"]
    if not bad:
        return "_None._"
    return "\n".join(f"- `{r['id']}` {r['result']}: “{r['say']}” — expected {r['expect']}, got {r['action']}"
                     f"{'/' + r['segment_id'] if r.get('segment_id') else ''}" for r in bad)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", type=int, default=0, help="how many sentences to also run through Groq")
    ap.add_argument("--max-tokens", type=int, default=60000, help="stop the Groq run after this many tokens")
    ap.add_argument("--tpm", type=int, default=6500, help="stay under this many Groq tokens a minute")
    ap.add_argument("--out", default="", help="write a markdown report here")
    a = ap.parse_args()

    cases = load_cases()
    rules = []
    for c in cases:
        out = asyncio.run(run_case(c, use_llm=False))
        rules.append({**c, **out, "result": score(c, out)})
    print("Rules only:", summary(rules))

    llm_rows = []
    if a.llm:
        if not config.GROQ_API_KEY:
            print("GROQ_API_KEY is not set: skipping the Groq run.")
        else:
            guard.budget._roll()             # load today's saved meter first, so the counts below are this run's
            spent, window = 0.0, []          # (time, tokens) for pacing
            for c in pick(cases, a.llm):
                if spent >= a.max_tokens:
                    print(f"Stopped at the token cap ({int(spent)} tokens).")
                    break
                while True:
                    now = time.time()
                    window = [(t, n) for t, n in window if now - t < 60]
                    if sum(n for _, n in window) < a.tpm:
                        break
                    time.sleep(2)
                before = guard.budget.used.get("groq_tokens", 0)
                out = asyncio.run(run_case(c, use_llm=True))
                used = guard.budget.used.get("groq_tokens", 0) - before
                spent += used
                window.append((time.time(), used))
                row = {**c, **out, "result": score(c, out), "tokens": used}
                llm_rows.append(row)
                print(f"  {row['result']:6} {c['id']:4} {out['engine']:10} {int(used):5} tok  {c['say']}")
                if out["engine"] != "groq+rules":
                    print(f"    (model not used: {out.get('note', '')[:100]})")
            print("Groq + rules:", summary(llm_rows) if llm_rows else "none run", f"— {int(spent)} tokens")

    if a.out:
        same = {r["id"] for r in llm_rows}
        rules_same = [r for r in rules if r["id"] in same]
        md = [f"# Rider sentence set: wrong directions\n",
              f"Run {datetime.now().strftime('%d %b %Y %H:%M')} on {len(cases)} hand-written rider sentences "
              f"(`tests/eval/rider_set.json`): Hindi, Marathi, English and mixed; corrections, filler words, "
              f"places from the other order, closed shops, blocked ways and trick attempts.\n",
              "**Wrong step** = the rider was given a direction that isn't the right one. "
              "**Asked instead** = it asked a question when it could have answered: slower, never dangerous.\n",
              "## Built-in rules only (no AI, free)\n", table(rules), "\nNot right:\n", misses(rules), ""]
        if llm_rows:
            md += [f"## Groq model + rules, {len(llm_rows)} sentences\n",
                   f"Model `{config.GROQ_CHAT_MODEL or 'openai/gpt-oss-120b'}`, "
                   f"{int(sum(r.get('tokens', 0) for r in llm_rows))} tokens in all. "
                   "The sentences where the model matters most were picked first.\n",
                   table(llm_rows), "\nSame sentences, rules only:\n", table(rules_same),
                   "\nNot right (Groq + rules):\n", misses(llm_rows),
                   "\n\nThe model only fills in fields (which saved place, said 'not', going to, blocked). "
                   "Code checks every place against this order and picks a step the customer confirmed, or asks.\n"]
        Path(a.out).write_text("\n".join(md), encoding="utf-8")
        print("Wrote", a.out)
    wrong = summary(rules)["wrong"] + (summary(llm_rows)["wrong"] if llm_rows else 0)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
