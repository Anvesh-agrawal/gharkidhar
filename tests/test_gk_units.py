"""Safety checks around the language model: it may propose, never decide."""
import asyncio
import copy

from app import ai, drafting, interpret
from app.demo_data import DEMO_SCRIPT, RAILWAY_ROUTE as R
from app.lang import same_meaning, skeleton
from app.resolver import new_session, resolve
from app.rider_rules import interpret_rules


def run(coro):
    return asyncio.run(coro)


def test_model_dropping_nahi_is_caught_and_asked(monkeypatch):
    """Critical case: the model reads 'East Gate nahi, Amul ke saamne' as AT East Gate."""
    async def bad_model(*a, **k):
        return {"intent": "location", "at": [{"mention": "East Gate", "landmark_ids": ["l1"]}], "denied": []}
    monkeypatch.setattr(ai, "_chat", bad_model)
    s = new_session(1, "hi", "now", "x")
    it, engine, _ = run(interpret.interpret("East Gate nahi, Amul ke saamne hoon", R, s))
    assert engine == "groq+rules" and "conflict" in it
    res, _ = resolve(R, s, it, "East Gate nahi, Amul ke saamne hoon")
    assert res["action"] == "clarify" and res["segment_id"] is None  # never sends the flyover direction


def test_transcript_that_lost_nahi_with_two_places_asks_instead_of_guessing():
    s = new_session(1, "hi", "now", "x")
    it = interpret_rules("East Gate Amul ke saamne hoon", R["landmarks"], R["segments"])
    res, s2 = resolve(R, s, it, "")
    assert res["action"] == "clarify" and s2["position"] is None


def test_model_cannot_invent_landmark_ids(monkeypatch):
    async def model(*a, **k):
        return {"intent": "location", "at": [{"mention": "Big Bazaar", "landmark_ids": ["l99", "Big Bazaar"]}]}
    monkeypatch.setattr(ai, "_chat", model)
    it, _, _ = run(interpret.interpret("Big Bazaar ke paas hoon", R, new_session(1, "hi", "now", "x")))
    assert it["at"] == []


def test_model_picking_one_of_two_same_named_shops_is_not_trusted(monkeypatch):
    from app.demo_data import SECOND_ROUTE as B

    async def model(*a, **k):
        return {"intent": "location", "at": [{"mention": "Apollo", "landmark_ids": ["l2"]}]}
    monkeypatch.setattr(ai, "_chat", model)
    s = new_session(1, "hi", "now", "x")
    it, _, _ = run(interpret.interpret("Apollo Medical ke saamne hoon", B, s))
    res, _ = resolve(B, s, it, "Apollo Medical ke saamne hoon")
    assert res["question_kind"] == "dup"


def test_translation_that_swaps_left_right_is_rejected(monkeypatch):
    async def model(*a, **k):
        return {"items": [{"id": "s3.text", "mr": "Right च्या गल्लीत तिसरे घर", "en": "Third house in the lane on the right"},
                          {"id": "s3.facing", "mr": "Amul कडे तोंड करून उभे राहा", "en": "Stand facing Amul"}]}
    monkeypatch.setattr(ai, "_chat", model)
    route = {"segments": [copy.deepcopy(R["segments"][2])]}
    for f in ("text", "facing"):
        route["segments"][0][f] = {k: route["segments"][0][f][k] for k in ("hi_latn", "hi")}
    out, issues = run(drafting.translate(route))
    seg = out["segments"][0]
    assert "mr" not in seg["text"] and "en" not in seg["text"]  # falls back to Hindi wording
    assert seg["facing"]["en"] == "Stand facing Amul"
    assert any("s3 mr" in i for i in issues)


def test_extraction_drops_invented_landmarks_and_flags_changed_direction():
    out = {"landmarks": [{"key": "L1", "name": "Amul"}, {"key": "L2", "name": "Big Bazaar"}],
           "segments": [{"from": "L1", "to": "HOME", "facing_hi_latn": "Amul ki taraf muh karke khade ho",
                         "text_hi_latn": "right wali gali mein teesra ghar", "text_hi": "right वाली गली में तीसरा घर",
                         "source": "Amul ki taraf muh karke khade ho, toh left wali gali mein teesra ghar mera hai."}]}
    route, issues = drafting.merge_extraction(out, DEMO_SCRIPT, {"landmarks": [], "segments": [], "destination": {}})
    assert [lm["name"] for lm in route["landmarks"]] == ["Amul"]
    assert any("Big Bazaar" in i for i in issues)
    assert route["segments"][0]["confirmed"] is False and "left/right" in route["segments"][0]["check"]


def test_segment_start_must_be_named_in_customer_words():
    """'Riders East Gate pe atak jaate hain. Amul ki taraf muh karke...' must NOT
    become East Gate -> left lane (that would send riders the wrong way)."""
    t = "Riders hamesha East Gate pe atak jaate hain. Amul ki taraf muh karke khade ho, toh left wali gali mein teesra ghar mera hai."
    out = {"landmarks": [{"key": "L1", "name": "East Gate"}, {"key": "L2", "name": "Amul"}],
           "segments": [{"from": "L1", "to": "HOME", "facing_hi_latn": "Amul ki taraf muh karke khade ho",
                         "text_hi_latn": "left wali gali mein teesra ghar mera hai", "text_hi": "left वाली गली में तीसरा घर मेरा है",
                         "source": "Amul ki taraf muh karke khade ho, toh left wali gali mein teesra ghar mera hai."}],
           "stuck_points": ["L1"]}
    route, _ = drafting.merge_extraction(out, t, {"landmarks": [], "segments": [], "destination": {}})
    assert route["segments"][0]["from"] == "l2"
    assert route["gaps"][0]["from"] == "l1" and route["gaps"][0]["to"] == "l2"


def test_spoken_correction_rules():
    route = {"segments": copy.deepcopy(R["segments"])}
    p = drafting.correct_rules(route, "Teesra nahi, chautha ghar.")
    assert p["segment_id"] == "s3" and p["after"]["hi_latn"] == "Left wali gali mein chautha ghar mera hai."
    assert p["after"]["hi"] == "Left वाली गली में चौथा घर मेरा है।" and p["phrase"] == "chautha ghar"
    p = drafting.correct_rules(route, "तीसरा नहीं, चौथा घर")
    assert p and "चौथा" in p["after"]["hi"]
    p = drafting.correct_rules(route, "left nahi, right")
    assert p and p["after"]["hi_latn"].startswith("Right") and p["after"]["hi"].startswith("Right")


def test_spelling_tolerant_matching():
    assert skeleton("Amul") == skeleton("अमूल") == skeleton("amool")
    assert skeleton("Station") == skeleton("स्टेशन")
    ok, _ = same_meaning("left wali gali mein teesra ghar", "डावीकडच्या गल्लीत तिसरे घर")
    assert ok


def test_repeated_facing_phrase_is_said_once():
    """Live run: Groq put 'Amul ki taraf ... khade ho' in facing AND twice in the text."""
    t = "Amul ki taraf munh karke khade ho to left wali gali me teesra ghar mera hai."
    out = {"landmarks": [{"key": "L1", "name": "Amul"}],
           "segments": [{"from": "L1", "to": "HOME", "facing_hi_latn": "Amul ki taraf munh karke khade ho",
                         "text_hi_latn": "Amul ki taraf munh karke khade ho Amul ki taraf munh karke khade ho to left wali gali me teesra ghar mera hai.",
                         "text_hi": "Amul की तरफ मुंह करके खड़े हो तो left वाली गली में तीसरा घर मेरा है।", "source": t}]}
    route, _ = drafting.merge_extraction(out, t, {"landmarks": [], "segments": [], "destination": {}})
    seg = route["segments"][0]
    assert seg["text"]["hi_latn"] == "Left wali gali me teesra ghar mera hai."
    assert seg["text"]["hi"].startswith("Left वाली")


def test_candidates_with_different_names_get_which_one_question():
    """Live run: 'station ke paas' -> model gave [East Gate, West Gate]; must not say
    'there are two East Gates'."""
    s = new_session(1, "hi", "now", "x")
    it = {"intent": "location", "at": [["l1", "l2"]], "denied": [], "going_to": [], "passed": [], "blocked": None,
          "unknown_places": [], "fragments": []}
    res, s2 = resolve(R, s, it, "station ke paas hoon")
    assert res["action"] == "clarify" and res["question_kind"] == "locate"
    assert sorted(o["id"] for o in res["options"]) == ["l1", "l2"] and "do East Gate" not in res["display"]
    assert s2["position"] is None


def test_generic_feature_is_dropped():
    t = "Station ke East Gate pe ho toh flyover se aao."
    out = {"landmarks": [{"key": "L1", "name": "East Gate", "feature": "Station ke"}],
           "segments": [{"from": "L1", "to": "HOME", "text_hi_latn": "flyover se aao", "text_hi": "flyover से आओ",
                         "source": "Station ke East Gate pe ho toh flyover se aao."}]}
    route, _ = drafting.merge_extraction(out, t, {"landmarks": [], "segments": [], "destination": {}})
    assert route["landmarks"][0]["feature"] == ""
