"""The 'wrong directions = 0' set (finals prep, essential E5): 142 rider sentences in
Hindi, Marathi, English and mixed, with corrections, filler words, trick attempts and the
other order's places. With the built-in rules alone, no sentence may get a wrong step.
The Groq run is scripts/eval_turns.py --llm (paid; not part of the offline tests)."""
from tests.eval.scoring import load_cases, run_all, summary


def test_set_is_big_and_varied():
    cases = load_cases()
    assert len(cases) >= 130
    assert len({c["id"] for c in cases}) == len(cases)
    assert {c["route"] for c in cases} == {"rail", "second"}
    assert sum(1 for c in cases if any("ऀ" <= ch <= "ॿ" for ch in c["say"])) >= 25    # Devanagari
    assert sum(1 for c in cases if c["expect"] == "no_step") >= 50


def test_rules_never_give_a_wrong_step():
    rows = run_all(use_llm=False)
    s = summary(rows)
    wrong = [(r["id"], r["say"], r["action"], r["segment_id"]) for r in rows if r["result"] == "wrong"]
    assert s["wrong"] == 0, wrong
    assert s["right_pct"] >= 95, s
