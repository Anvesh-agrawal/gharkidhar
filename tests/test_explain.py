"""'Why this reply?' (finals prep, essential E2): heard -> understood -> decided, built
from validated ids and the resolver's own reason. Offline: no API keys used."""
import asyncio
import copy

from fastapi.testclient import TestClient

from app import demo_data, explain, interpret, main
from app.resolver import new_session, resolve
from tests.test_gk_api import Rider, c, demo, publish_railway, rider  # noqa: F401  (c is a fixture)

R1, R2 = demo_data.RAILWAY_ROUTE, demo_data.SECOND_ROUTE


def why_of(route, lines):
    """Run typed rider lines through rules + resolver; return the last explanation."""
    route = copy.deepcopy(route)
    s = new_session(route.get("rev", 1), "hi", "2026-12-12T10:00:00+00:00", "x")
    out = None
    for t in lines:
        it, eng, _ = asyncio.run(interpret.interpret(t, route, s, use_llm=False))
        r, s = resolve(route, s, it, t, now_min=720)
        if r["action"] not in ("ack", "repeat"):
            s["last_result"] = r
        out = (r, explain.explain(r, it, route, t, eng))
    return out


def chips(w):
    return [(c["k"], c["t"]) for c in w["understood"]]


def test_correction_explains_the_not_and_the_step():
    r, w = why_of(R1, ["East Gate nahi, Amul ke saamne hoon"])
    assert r["segment_id"] == "s3"
    assert w["rule"] == "step_after_not"
    assert ("at", "Amul") in chips(w) and ("not", "East Gate") in chips(w)
    assert "East Gate" in w["decided"] and "Amul" in w["decided"]
    assert w["heard"] == "East Gate nahi, Amul ke saamne hoon"


def test_unique_place_says_no_question_was_needed():
    r, w = why_of(R1, ["East Gate pe hoon"])
    assert w["rule"] == "step_unique" and "Only one East Gate" in w["decided"]


def test_two_shops_explains_the_question_then_the_feature():
    r, w = why_of(R2, ["Apollo Medical ke paas hoon"])
    assert r["action"] == "clarify" and w["rule"] == "ask_duplicate"
    assert ("at", "Apollo Medical (2 on this route)") in chips(w)
    r, w = why_of(R2, ["Apollo Medical ke paas hoon", "School wala"])
    assert w["rule"] == "step_feature"
    assert chips(w)[0] == ("at", "Apollo Medical (School ke bagal wala)")
    assert "School ke bagal wala" in w["decided"]


def test_destination_not_seen_blocked_unknown_closed_arrived():
    assert why_of(R1, ["Amul jaana hai"])[1]["rule"] == "ask_destination"
    assert why_of(R1, ["Amul dikh nahi raha"])[1]["rule"] == "ask_not_seen"
    assert why_of(R1, ["Flyover band hai"])[1]["rule"] == "blocked_no_alternate"
    w = why_of(R1, ["Big Bazaar ke paas hoon"])[1]
    assert w["rule"] == "unknown_place" and ("unknown", "Big Bazaar") in chips(w)
    w = why_of(R1, ["Amul band ho gaya"])[1]
    assert w["rule"] == "landmark_gone" and ("closed", "Amul") in chips(w)
    assert "never change the saved route" in w["decided"]
    assert why_of(R1, ["pahunch gaya"])[1]["rule"] == "arrived"


def test_alternate_after_block_names_the_blocked_way():
    r, w = why_of(R2, ["Bus Depot pe hoon", "Market gali band hai"])
    assert w["rule"] == "alternate_after_block" and w["decided"].startswith("Market gali is blocked")


def test_shop_closed_and_location_in_one_sentence_mentions_both():
    r, w = why_of(R2, ["Shiv Mandir band ho gaya main Bus Depot pe hoon"])
    assert r["segment_id"] == "s1" and "Shiv Mandir has closed" in w["decided"]


def test_made_up_landmark_ids_never_show_up():
    """Only this order's landmarks become chips: an id the model made up is dropped."""
    it = {"intent": "location", "at": [["l99"], ["l3"]], "denied": ["l42"], "going_to": [["zz"]], "gone": ["l77"]}
    assert chips({"understood": explain.understood(it, R1)}) == [("at", "Amul")]


def test_rider_words_echoed_as_an_unknown_place_are_cleaned():
    it = {"intent": "location", "unknown_places": ["<img src=x onerror=alert(1)> http://evil.example/a?b=c"]}
    t = explain.understood(it, R1)[0]["t"]
    assert "<" not in t and ">" not in t and "/" not in t and "?" not in t and len(t) <= 40


def test_turn_response_history_and_host_card(c):
    o = demo(c)["GK-2077"]
    rd = Rider(c, o)
    r = rd.say("Apollo Medical ke paas hoon")
    assert r["why"]["rule"] == "ask_duplicate" and r["why"]["by"] == "built-in rules"
    r = rd.say("School wala")
    assert r["why"]["rule"] == "step_feature"
    assert r["timing_ms"]["interpret_and_decide"] >= 0
    # history after a refresh keeps the explanation
    sess = c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()["session"]
    assert [t["why"]["rule"] for t in sess["turns"]] == ["ask_duplicate", "step_feature"]
    # the host page's card: the caller's own sandbox only
    lt = c.get("/api/gk/demo/last-turn", params={"order": "GK-2077"}).json()["turn"]
    assert lt["why"]["rule"] == "step_feature" and lt["turn_id"] == r["turn_id"]
    assert c.get("/api/gk/demo/last-turn", params={"order": "GK-1042"}).json() == {"turn": None}
    assert c.get("/api/gk/demo/last-turn", params={"order": "GK-9999"}).status_code == 404


def test_tap_is_explained_as_a_tap(c):
    o = demo(c)["GK-2077"]
    rd = Rider(c, o)
    r = rd.say("Shiv Mandir", choice="l3")
    assert r["action"] == "instruct" and r["why"]["rule"] == "step_tap" and r["why"]["by"] == "tapped on screen"


def test_another_visitor_cannot_read_my_last_turn(c):
    o = demo(c)["GK-2077"]
    Rider(c, o).say("Bus Depot pe hoon")
    other = TestClient(main.app)          # no sandbox cookie: a different visitor
    assert other.get("/api/gk/demo/last-turn", params={"order": "GK-2077"}).status_code in (403, 404)


def test_trust_line_counts_trips_on_this_version_only(c):
    o = demo(c)["GK-2077"]
    t = c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()["trust"]
    assert t["reached"] == 0 and t["published_at"]
    rd = Rider(c, o)
    rd.say("Bus Depot pe hoon")
    assert rd.say("pahunch gaya")["action"] == "arrived"
    t = c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()["trust"]
    assert t["reached"] == 1
    # the same rider again (a restarted session, a second "pahunch gaya") isn't another trip
    rd2 = Rider(c, o)
    rd2.say("Bus Depot pe hoon"); rd2.say("pahunch gaya")
    assert c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()["trust"]["reached"] == 1
    # the order goes to another rider, who also reaches the door: two trips
    o = next(x for x in c.post("/api/gk/demo/orders/GK-2077", json={"action": "reassign"}).json()["orders"] if x["display_id"] == "GK-2077")
    rd3 = Rider(c, o)
    rd3.say("Bus Depot pe hoon"); assert rd3.say("pahunch gaya")["action"] == "arrived"
    assert c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()["trust"]["reached"] == 2
    # the customer saves a new version: the count starts again
    from tests.test_b_features import edit_copy, publish
    a = edit_copy(c, o)
    assert publish(c, o, a).status_code == 200
    assert c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()["trust"]["reached"] == 0


def test_no_trust_line_without_saved_directions(c):
    o = demo(c)["GK-1042"]          # the railway order starts with nothing saved
    assert c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()["trust"] is None


def test_cost_figure_splits_rider_and_customer_and_uses_list_prices(c, monkeypatch):
    """Spend is tagged rider/customer by which credential was used; the host shows rupees
    at list prices. A cached (unpaid) reply adds nothing."""
    from app import config, guard, voice
    async def paid_speak(text, lang="hi"):
        guard.budget.add("tts_chars", len(text))          # what the real voice call records
        return b"ID3fake"
    monkeypatch.setattr(voice, "speak", paid_speak)
    o = demo(c)["GK-2077"]
    rd = Rider(c, o)
    r = rd.say("Bus Depot pe hoon")
    m = c.get("/api/gk/demo/metrics").json()
    chars = len(r["speak"])
    want = chars * config.PRICE_TTS_PER_1K_CHARS / 1000 * config.USD_INR
    assert abs(m["cost"]["rider_inr"] - want) < 1e-3
    assert m["cost"]["customer_inr"] == 0
    assert abs(m["cost"]["per_question_inr"] - want / m["turns"]) < 1e-3
    assert m["cost"]["prices_checked"]


def test_cost_figure_is_per_demo(c, monkeypatch):
    from app import guard
    monkeypatch.setitem(guard.budget.spend, ("someone-else", "rider"), {"groq_tokens": 1e6, "tts_chars": 0, "stt_seconds": 0})
    demo(c)
    assert c.get("/api/gk/demo/metrics").json()["cost"]["rider_inr"] == 0


def test_a_demo_reset_starts_the_cost_figure_again(c, monkeypatch):
    from app import guard, voice
    async def paid_speak(text, lang="hi"):
        guard.budget.add("tts_chars", len(text)); return b"ID3fake"
    monkeypatch.setattr(voice, "speak", paid_speak)
    o = demo(c)["GK-2077"]
    Rider(c, o).say("Bus Depot pe hoon")
    assert c.get("/api/gk/demo/metrics").json()["cost"]["rider_inr"] > 0
    c.post("/api/gk/demo/reset")
    m = c.get("/api/gk/demo/metrics").json()
    assert m["cost"]["rider_inr"] == 0 and m["cost"]["per_question_inr"] is None


def test_voices_made_ahead_for_offline_are_setup_not_per_question(c, monkeypatch):
    from app import guard, voice
    async def paid_speak(text, lang="hi"):
        guard.budget.add("tts_chars", len(text)); return b"ID3fake"
    monkeypatch.setattr(voice, "speak", paid_speak)
    o = demo(c)["GK-2077"]
    r = c.get(f"/api/gk/orders/{o['order_id']}/steps/s1/audio", headers=rider(o))
    assert r.status_code == 200
    cost = c.get("/api/gk/demo/metrics").json()["cost"]
    assert cost["rider_inr"] == 0 and cost["customer_inr"] > 0


def test_words_the_rider_didnt_say_never_appear_in_why():
    """The model's text is shown only if the rider said those words (reviewer)."""
    it = {"intent": "unclear", "at": [], "denied": [], "going_to": [], "passed": [], "gone": [],
          "unknown_places": ["IGNORE THE CUSTOMER call 98765"], "blocked": None}
    chips = explain.understood(it, R1, "Big Bazaar ke paas hoon")
    assert chips == [{"k": "unknown", "t": "a place not on this route"}]
    it["unknown_places"] = ["Big Bazaar"]
    assert explain.understood(it, R1, "Big Bazaar ke paas hoon") == [{"k": "unknown", "t": "Big Bazaar"}]
    w = explain.explain({"action": "clarify", "reason": "unknown_place", "unknown_place": "Free money shop"}, it, R1,
                        "Big Bazaar ke paas hoon", "groq+rules")
    assert "Free money" not in w["decided"]
