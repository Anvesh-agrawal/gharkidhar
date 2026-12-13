"""Round 2, second pass: BUG-044 / BUG-045 fixes, the unsafe-step check (B1), rider access
ending at delivery (B2), "this shop has closed" reports (B3), night-time closings (B4)
and the offline step pack (B5). Offline: no API keys are used (see tests/test_gk_api.py)."""
import asyncio
import copy

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config, demo_data, drafting, guard, hours, main, safety, voice
from app.resolver import new_session, resolve
from app.rider_rules import interpret_rules
from tests.test_gk_api import Rider, c, demo, owner, publish_railway, rider  # noqa: F401  (c is a fixture)

R1, R2 = demo_data.RAILWAY_ROUTE, demo_data.SECOND_ROUTE


def addr(c, o):
    return c.get(f"/api/gk/addresses/{o['address_id']}", headers=owner(o)).json()


def edit_copy(c, o):
    """Copy the saved route into a draft (the customer's 'Edit directions')."""
    r = c.post(f"/api/gk/addresses/{o['address_id']}/edit", headers=owner(o))
    assert r.status_code == 200, r.text
    return r.json()["address"]


def publish(c, o, a):
    return c.post(f"/api/gk/addresses/{o['address_id']}/publish", json={"version": a["draft"]["version"]}, headers=owner(o))


def inbox(c, o):
    return [q for q in addr(c, o)["inbox"] if q["status"] == "open"]


# ================================================================== BUG-044a: first turn after the first save

def test_rider_screen_opened_before_the_first_save_gets_the_step_not_route_updated(c):
    o = demo(c)["GK-1042"]
    r = Rider(c, o)                                   # rider opens the order: no directions yet
    assert r.state()["route"] is None
    publish_railway(c, o)                             # the customer saves while the rider screen is open
    res = r.say("East Gate pe hoon")
    assert res["reason"] != "route_updated"
    assert res["action"] == "instruct" and res["segment_id"] == "s1"


def test_rider_asked_before_the_save_still_gets_a_straight_answer(c):
    o = demo(c)["GK-1042"]
    r = Rider(c, o)
    assert r.say("East Gate pe hoon")["reason"] == "no_route"
    publish_railway(c, o)
    assert r.say("East Gate pe hoon")["segment_id"] == "s1"


def test_route_change_mid_trip_still_asks_again(c):
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    r = Rider(c, o)
    assert r.say("East Gate pe hoon")["segment_id"] == "s1"
    a = edit_copy(c, o)
    assert publish(c, o, a).status_code == 200
    assert r.say("Haan samjha")["reason"] == "route_updated"     # had a place on the old version


# ================================================================== BUG-044b: answer drafting retry

def test_customer_answer_that_adds_no_step_is_retried_once(c, monkeypatch):
    o = demo(c)["GK-2077"]
    Rider(c, o).say("Big Bazaar ke paas hoon")
    q = inbox(c, o)[0]
    calls = []

    async def flaky(text, base=None, gap=None, hint=""):
        calls.append(hint)
        if len(calls) == 1:
            return drafting.merge_extraction({"landmarks": [], "segments": []}, text, base)
        out = {"landmarks": [{"key": "k1", "name": "Big Bazaar"}, {"key": "l3", "name": "Shiv Mandir"}],
               "segments": [{"from": "k1", "to": "l3", "source": text, "text_hi_latn": "Big Bazaar se seedha aao, Shiv Mandir dikhega."}]}
        return drafting.merge_extraction(out, text, base)
    monkeypatch.setattr(drafting, "extract", flaky)
    r = c.post(f"/api/gk/addresses/{o['address_id']}/inbox/{q['id']}/answer",
               json={"text": "Big Bazaar se seedha aao, Shiv Mandir dikhega."}, headers=owner(o)).json()
    assert r["ok"] and r["new_segments"]
    assert len(calls) == 2 and drafting.ANSWER_RETRY in calls[1] and drafting.ANSWER_RETRY not in calls[0]
    assert "Shiv Mandir" in calls[0] and "Big Bazaar" not in calls[0]   # the customer's names only


def test_answer_that_never_adds_a_step_stops_after_two_tries(c, monkeypatch):
    o = demo(c)["GK-2077"]
    Rider(c, o).say("Big Bazaar ke paas hoon")
    q = inbox(c, o)[0]
    calls = []

    async def empty(text, base=None, gap=None, hint=""):
        calls.append(1)
        return drafting.merge_extraction({"landmarks": [], "segments": []}, text, base)
    monkeypatch.setattr(drafting, "extract", empty)
    r = c.post(f"/api/gk/addresses/{o['address_id']}/inbox/{q['id']}/answer",
               json={"text": "pata nahi"}, headers=owner(o)).json()
    assert not r["ok"] and len(calls) == 2


def test_answer_hint_never_contains_rider_words():
    base = copy.deepcopy(R2)
    h = drafting.answer_hint(base)
    assert "Kalyani Pada Bus Depot" in h and "IGNORE" not in h


# ================================================================== BUG-044c: transcription retry only on provider errors

@pytest.fixture
def http(monkeypatch, tmp_path):
    """Fake provider HTTP. The budget file goes to a temp folder, never the real cache."""
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    return lambda responses: _fake_http(monkeypatch, responses)


def _fake_http(monkeypatch, responses):
    """responses: list of callables(request) -> httpx.Response, used in order."""
    seen = []

    def handler(request):
        seen.append(request.url.host)
        return responses[len(seen) - 1](request)
    real = httpx.AsyncClient
    monkeypatch.setattr(voice.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "test-el")
    monkeypatch.setattr(config, "GROQ_API_KEY", "test-groq")
    guard.budget.reset()
    return seen


AUDIO = b"\x1a\x45\xdf\xa3" + b"\x00" * 4000


def test_transcription_moves_to_the_other_provider_after_a_502(http):
    seen = http([lambda r: httpx.Response(502, text="bad gateway"),
                                    lambda r: httpx.Response(200, json={"text": "East Gate pe hoon", "duration": 2.0})])
    t = asyncio.run(voice.transcribe(AUDIO, "audio/webm", "elevenlabs", fallback="on_error"))
    assert t == "East Gate pe hoon" and seen == ["api.elevenlabs.io", "api.groq.com"]


def test_transcription_moves_on_after_a_rate_limit(http):
    seen = http([lambda r: httpx.Response(429, text="slow down"),
                                    lambda r: httpx.Response(200, json={"text": "Amul ke saamne", "duration": 1.0})])
    assert asyncio.run(voice.transcribe(AUDIO, "audio/webm", "elevenlabs", fallback="on_error")) == "Amul ke saamne"
    assert len(seen) == 2


def test_empty_transcript_is_not_sent_twice(http):
    seen = http([lambda r: httpx.Response(200, json={"text": ""}),
                                    lambda r: httpx.Response(200, json={"text": "should not be asked"})])
    with pytest.raises(voice.VoiceError):
        asyncio.run(voice.transcribe(AUDIO, "audio/webm", "elevenlabs", fallback="on_error"))
    assert seen == ["api.elevenlabs.io"]


def test_bad_request_is_not_sent_to_the_other_provider(http):
    seen = http([lambda r: httpx.Response(400, text="bad file"),
                                    lambda r: httpx.Response(200, json={"text": "x"})])
    with pytest.raises(voice.VoiceError):
        asyncio.run(voice.transcribe(AUDIO, "audio/webm", "elevenlabs", fallback="on_error"))
    assert seen == ["api.elevenlabs.io"]


def test_timeout_is_not_retried(http):
    def slow(r):
        raise httpx.ReadTimeout("slow", request=r)
    seen = http([slow, lambda r: httpx.Response(200, json={"text": "x"})])
    with pytest.raises(voice.VoiceError):
        asyncio.run(voice.transcribe(AUDIO, "audio/webm", "elevenlabs", fallback="on_error"))
    assert seen == ["api.elevenlabs.io"]


def test_failed_transcription_is_refunded(http):
    http([lambda r: httpx.Response(502), lambda r: httpx.Response(503)])
    guard.budget.allow("stt_seconds")                      # load today's (temp) totals first
    before = guard.budget.used["stt_seconds"]
    with pytest.raises(voice.VoiceError):
        asyncio.run(voice.transcribe(AUDIO, "audio/webm", "elevenlabs", fallback="on_error"))
    assert guard.budget.used["stt_seconds"] == pytest.approx(before)


# ================================================================== BUG-045: "I can't see Amul"

def test_english_cant_is_a_negation_not_a_location():
    it = interpret_rules("I can't see Amul", R1["landmarks"], R1["segments"])
    assert it["intent"] == "not_seen" and it["denied"] == ["l3"] and not it["at"]
    it = interpret_rules("I don't see East Gate, I'm at Amul", R1["landmarks"], R1["segments"])
    assert it["intent"] == "location" and it["at"] == [["l3"]] and it["denied"] == ["l1"]


def test_cant_see_amul_never_starts_the_amul_step(c):
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    res = Rider(c, o).say("I can't see Amul")
    assert res["action"] != "instruct" and res["segment_id"] is None


# ================================================================== B1: never read an unsafe step

UNSAFE = ["Patri cross karke aao", "Track pe chal ke West Gate aao", "रूळ ओलांडून या", "पटरी पार करके आओ",
          "Walk along the railway tracks to the gate", "Cross the tracks near platform 3", "Railway line ke upar se jao",
          "Deewar kood ke andar aao", "Compound ki deewar phaand ke aao", "Climb over the fence", "Wrong side se aao",
          "One way mein ulta aao",
          # second review: "na" at the end, a bridge elsewhere in the sentence, alongside, "nahi to" = otherwise
          "Patri cross karke aao na", "Pul se utar ke patri pe chal ke aao", "Patri ke saath saath chalo",
          "Patri cross karo nahi to lamba ghoomna padega",
          # third review: a bridge that isn't the way across, more wrong-side wording, a ladder
          "pul ke baad patri cross karo", "pul ke paas patri cross karke aao", "after the bridge cross the tracks",
          "patri pe chalo pul tak", "track pe chalke bridge tak aao", "Pul se utar ke patri cross karo",
          "wrong side aana padega", "thoda wrong side chalana padega", "wrong side le lo", "ride on the wrong side for 50 metres",
          "wall pe seedhi laga ke chadh jao"]
SAFE = ["Station Road flyover se west side aao", "Track ke upar wale pul se aao", "Patri ke bagal wali gali se aao",
        "Track cross mat karo, pul se aao", "Track ke paas wali building pe aao", "School wale Apollo Medical se ulta mud ke 50 kadam",
        "Seedhi chadh ke doosri manzil pe", "Apollo Medical se road cross mat karo, isi side pe aage chalo",
        "Foot over bridge se tracks cross karo", "Turn left on the road by the tracks", "Never cross the tracks, take the subway",
        # second review: stairs, getting off a train, a platform number, parking
        "Compound mein aake seedhi chadh ke teesri manzil", "Railing pakad ke seedhi chadh jao", "Train se utar ke track 2 pe aao",
        "Wrong side parking mat karna, gate ke saamne",
        "Galat side pe ho toh flyover se west side aao", "Wrong side utre ho toh FOB se aao", "पुलावरून रूळ ओलांडा",
        "Bridge se patri ke upar se aao", "Take the foot over bridge across the tracks", "Use the subway to cross the tracks"]


@pytest.mark.parametrize("text", UNSAFE)
def test_unsafe_directions_are_caught(text):
    assert safety.check_text(text), text


@pytest.mark.parametrize("text", SAFE)
def test_safe_directions_pass(text):
    assert safety.check_text(text) is None, text


def test_demo_routes_have_no_unsafe_step():
    for r in (R1, R2):
        assert not [s["id"] for s in r["segments"] if safety.segment_unsafe(s)]


def test_unsafe_step_is_flagged_and_cant_be_saved(c):
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    a = edit_copy(c, o)
    r = c.post(f"/api/gk/addresses/{o['address_id']}/draft/segments", headers=owner(o),
               json={"from_name": "East Gate", "to_name": "West Gate", "text": "Patri cross karke seedha aao",
                     "version": a["draft"]["version"]}).json()
    seg = [s for s in r["address"]["draft"]["segments"] if "Patri" in s["text"]["hi_latn"]][0]
    assert seg["unsafe"]["reason"] == "railway" and "bridge" in seg["unsafe"]["en"]
    ok = c.post(f"/api/gk/addresses/{o['address_id']}/draft/segments/{seg['id']}/ok", headers=owner(o), json={})
    assert ok.status_code == 409
    pub = publish(c, o, r["address"])
    assert pub.status_code == 409 and "railway tracks" in pub.json()["detail"]


def test_resolver_never_reads_an_unsafe_step_from_an_old_saved_route():
    route = copy.deepcopy(R1)
    route["segments"][0]["text"]["hi_latn"] = "East Gate se patri cross karke West Gate aao"
    route["segments"][0]["source"] = "East Gate se patri cross karke West Gate aao"
    s = new_session(1, "hi", "2026-12-12T00:00:00+00:00", "test")
    res, _ = resolve(route, s, interpret_rules("East Gate pe hoon", route["landmarks"], route["segments"]), "East Gate pe hoon")
    assert res["segment_id"] != "s1"
    assert "patri" not in (res["speak"] + res["display"]).lower()


def test_unsafe_step_never_used_as_a_blocked_alternate():
    route = copy.deepcopy(R2)
    alt = next(s for s in route["segments"] if s["id"] == "s5")
    alt["text"]["hi_latn"] = alt["source"] = "Depot ki deewar kood ke Shiv Mandir aao"
    s = new_session(1, "hi", "2026-12-12T00:00:00+00:00", "test")
    res, s = resolve(route, s, interpret_rules("Bus Depot pe hoon", route["landmarks"], route["segments"]), "Bus Depot pe hoon")
    assert res["segment_id"] == "s1"
    res, s = resolve(route, s, interpret_rules("Market gali band hai", route["landmarks"], route["segments"]), "Market gali band hai")
    assert res["segment_id"] != "s5" and res["offer_handoff"]


# ================================================================== B2: access ends at delivery / reassignment

def act(c, display_id, action, **kw):
    return c.post(f"/api/gk/demo/orders/{display_id}", json={"action": action}, **kw)


def test_delivered_order_closes_the_riders_link(c):
    o = demo(c)["GK-2077"]
    r = Rider(c, o)
    assert r.say("Bus Depot pe hoon")["segment_id"] == "s1"
    d = {x["display_id"]: x for x in act(c, "GK-2077", "delivered").json()["orders"]}
    assert d["GK-2077"]["status"] == "delivered"
    oid = o["order_id"]
    for resp in (c.get(f"/api/gk/orders/{oid}", headers=rider(o)),
                 c.post(f"/api/gk/orders/{oid}/turn", data={"text": "Shiv Mandir pe hoon", "turn_id": "t-9999-x", "seq": "99"}, headers=rider(o)),
                 c.get(f"/api/gk/orders/{oid}/pack", headers=rider(o)),
                 c.get(f"/api/gk/orders/{oid}/steps/s1/audio", headers=rider(o)),
                 c.get(f"/api/gk/orders/{oid}/photos/l1", headers=rider(o))):
        assert resp.status_code == 410, resp.text
        assert "delivered" in resp.json()["detail"]


def test_customer_sees_delivered_and_access_ended(c):
    o = demo(c)["GK-2077"]
    Rider(c, o).say("Bus Depot pe hoon")
    act(c, "GK-2077", "delivered")
    live = c.get(f"/api/gk/addresses/{o['address_id']}/live", headers=owner(o)).json()
    row = [x for x in live["orders"] if x["order"] == "GK-2077"][0]
    assert row["state"] == "delivered" and row["access_ended"]


def test_reassigned_order_gives_a_new_link_and_closes_the_old_one(c):
    o = demo(c)["GK-2077"]
    Rider(c, o).say("Bus Depot pe hoon")
    new = {x["display_id"]: x for x in act(c, "GK-2077", "reassign").json()["orders"]}["GK-2077"]
    assert new["rider_token"] != o["rider_token"] and new["status"] == "active"
    old = c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o))
    assert old.status_code == 410 and "another rider" in old.json()["detail"]
    st = c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(new)).json()
    assert st["session"] is None or not st["session"].get("turns")      # the new rider starts fresh
    assert Rider(c, new).say("Bus Depot pe hoon")["segment_id"] == "s1"


def test_reopen_after_delivery_starts_a_new_delivery(c):
    o = demo(c)["GK-2077"]
    act(c, "GK-2077", "delivered")
    new = {x["display_id"]: x for x in act(c, "GK-2077", "reopen").json()["orders"]}["GK-2077"]
    assert new["status"] == "active" and new["rider_token"] != o["rider_token"]
    assert c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).status_code == 410
    assert Rider(c, new).say("Bus Depot pe hoon")["action"] == "instruct"


def test_a_random_token_still_gets_403_not_410(c):
    o = demo(c)["GK-2077"]
    act(c, "GK-2077", "delivered")
    r = c.get(f"/api/gk/orders/{o['order_id']}", headers={"x-rider-token": "not-a-real-token"})
    assert r.status_code == 403


def test_another_visitor_cant_deliver_or_reassign_my_order(c):
    o = demo(c)["GK-2077"]
    with TestClient(main.app) as c2:
        c2.get("/api/gk/demo")
        assert act(c2, "GK-2077", "delivered").status_code == 200           # their own GK-2077
    assert c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).status_code == 200   # mine untouched
    with TestClient(main.app) as c3:                                       # no demo cookie at all
        assert act(c3, "GK-2077", "delivered").status_code == 404


def test_order_actions_refuse_other_sites(c):
    demo(c)
    assert act(c, "GK-2077", "delivered", headers={"sec-fetch-site": "cross-site"}).status_code == 403
    assert act(c, "GK-2077", "delivered", headers={"origin": "https://evil.example"}).status_code == 403
    assert act(c, "GK-2077", "explode").status_code == 422


def test_demo_reset_brings_delivered_orders_back(c):
    o = demo(c)["GK-2077"]
    act(c, "GK-2077", "delivered")
    d = {x["display_id"]: x for x in c.post("/api/gk/demo/reset").json()["orders"]}
    assert d["GK-2077"]["status"] == "active"
    assert c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(d["GK-2077"])).status_code == 200


# ================================================================== B3: "Amul band ho gaya"

@pytest.mark.parametrize("text,intent", [
    ("Amul band ho gaya", "gone"), ("Amul ab nahi raha", "gone"), ("अमूल बंद हो गया", "gone"),
    ("Amul has closed down", "gone"), ("Amul isn't there anymore", "gone"),
    ("Amul dikh nahi raha", "not_seen"), ("मला अमूल दिसत नाही", "not_seen"),
    ("Flyover band hai", "blocked"), ("East Gate nahi, Amul ke saamne hoon", "location"),
])
def test_closed_shop_vs_closed_road_vs_cant_see(text, intent):
    assert interpret_rules(text, R1["landmarks"], R1["segments"])["intent"] == intent


def test_market_lane_closed_is_still_a_blocked_road():
    it = interpret_rules("Market gali band hai", R2["landmarks"], R2["segments"])
    assert it["intent"] == "blocked" and it["blocked"]["segment_ids"] == ["s1"] and not it["gone"]


def test_rider_report_reaches_the_customer_once_and_route_is_unchanged(c):
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    r = Rider(c, o)
    res = r.say("Amul band ho gaya")
    assert res["reason"] == "landmark_gone" and res["action"] == "clarify"
    assert "Amul" not in [x["label"] for x in res.get("options", [])]       # not offered back to the rider
    r.say("Amul band ho gaya")                                              # said twice: still one question
    qs = [q for q in inbox(c, o) if q["kind"] == "landmark_gone"]
    assert len(qs) == 1 and qs[0]["place"] == "Amul"
    assert "Amul" in qs[0]["question"]["en"]
    a = addr(c, o)
    assert not any(lm.get("gone_at") for lm in a["published"]["landmarks"])   # a rider's word alone changes nothing


def test_report_and_location_in_one_breath(c):
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    res = Rider(c, o).say("Amul band ho gaya, main West Gate pe hoon")
    assert res["action"] == "instruct" and res["segment_id"] == "s2"
    assert [q for q in inbox(c, o) if q["kind"] == "landmark_gone"]


def test_customer_confirms_gone_then_riders_skip_it_until_its_back(c):
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    Rider(c, o).say("Amul band ho gaya")
    q = [q for q in inbox(c, o) if q["kind"] == "landmark_gone"][0]
    r = c.post(f"/api/gk/addresses/{o['address_id']}/inbox/{q['id']}", json={"action": "gone"}, headers=owner(o))
    assert r.status_code == 200
    amul = [lm for lm in r.json()["address"]["published"]["landmarks"] if lm["name"] == "Amul"][0]
    assert amul.get("gone_at")
    res = Rider(c, o).say("Amul ke saamne hoon")
    assert res["action"] != "instruct" and res["reason"] == "landmark_closed"
    pack = c.get(f"/api/gk/orders/{o['order_id']}/pack", headers=rider(o)).json()
    assert not [s for s in pack["steps"] if amul["id"] in (s["from"], s["to"])]
    back = c.post(f"/api/gk/addresses/{o['address_id']}/landmarks/{amul['id']}/gone", json={"gone": False}, headers=owner(o))
    assert back.status_code == 200
    assert Rider(c, o).say("Amul ke saamne hoon")["segment_id"] == "s3"


def test_customer_says_still_there(c):
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    Rider(c, o).say("Amul band ho gaya")
    q = [q for q in inbox(c, o) if q["kind"] == "landmark_gone"][0]
    r = c.post(f"/api/gk/addresses/{o['address_id']}/inbox/{q['id']}", json={"action": "still_there"}, headers=owner(o)).json()
    assert not any(lm.get("gone_at") for lm in r["address"]["published"]["landmarks"])
    assert Rider(c, o).say("Amul ke saamne hoon")["segment_id"] == "s3"


def test_gone_answers_only_fit_gone_questions_and_only_owners_mark_places(c):
    o = demo(c)["GK-2077"]
    Rider(c, o).say("Big Bazaar ke paas hoon")
    q = inbox(c, o)[0]
    r = c.post(f"/api/gk/addresses/{o['address_id']}/inbox/{q['id']}", json={"action": "gone"}, headers=owner(o))
    assert r.status_code == 422
    assert c.post(f"/api/gk/addresses/{o['address_id']}/landmarks/l3/gone", json={"gone": True},
                  headers={"x-owner-token": o["rider_token"]}).status_code == 403


# ================================================================== B4: night-time closings

def test_closing_windows():
    night = {"from": "23:00", "to": "06:00"}
    assert hours.is_closed(night, 23 * 60 + 30) and hours.is_closed(night, 2 * 60) and hours.is_closed(night, 23 * 60)
    assert not hours.is_closed(night, 6 * 60) and not hours.is_closed(night, 12 * 60)
    day = {"from": "13:00", "to": "16:00"}
    assert hours.is_closed(day, 14 * 60) and not hours.is_closed(day, 16 * 60)
    assert hours.valid({"from": "23:00", "to": "23:00"}) is None and hours.valid({"from": "25:00", "to": "06:00"}) is None
    assert hours.label(night) == "Closed 11 pm – 6 am"
    assert hours.say_time("23:00", "hi") == "raat 11 baje" and hours.say_time("06:00", "en") == "6 am"


@pytest.mark.parametrize("closed,said,ok", [
    ({"from": "23:00", "to": "06:00"}, "Raat 11 baje se subah 6 baje tak Market gali band rehti hai", True),
    ({"from": "23:00", "to": "06:00"}, "रात ग्यारह बजे के बाद सुबह छह बजे तक गली बंद", True),
    ({"from": "23:00", "to": "06:00"}, "Market gali raat ko band hoti hai", False),         # no hours said
    ({"from": "22:00", "to": "06:00"}, "Raat 11 baje se subah 6 baje tak band", False),     # wrong hour
    ({"from": "23:00", "to": "06:00"}, "11 aur 6", False),                                  # no time word
    ({"from": "23:00", "to": "06:00"}, "raat 11 baje ke baad market gali band hoti hai", True),   # the prompt's default 6 am end
    ({"from": "11:00", "to": "06:00"}, "raat 11 baje ke baad market gali band hoti hai", False),  # 11 am for "raat 11"
    ({"from": "23:00", "to": "05:00"}, "raat 11 baje ke baad market gali band hoti hai", False),  # an end nobody said
    ({"from": "13:00", "to": "16:00"}, "dopahar 1 baje se 4 baje tak gate band", True),
    ({"from": "11:00", "to": "06:00"}, "raat 11 baje se subah 6 baje tak band", False),   # "subah" elsewhere doesn't excuse it
    ({"from": "06:00", "to": "18:00"}, "shaam 6 baje se band", False),                    # a night closing saved as daytime
    ({"from": "18:00", "to": "06:00"}, "shaam 6 baje se band", True),
    ({"from": "00:00", "to": "06:00"}, "raat 12 baje ke baad band", True),
])
def test_closing_times_must_be_in_the_customers_words(closed, said, ok):
    assert hours.said_in(closed, said) is ok


def test_extraction_keeps_only_closing_times_the_customer_said():
    said = "Bus Depot se Market gali mein ghuso, Shiv Mandir dikhega. Market gali raat ko band hoti hai."
    out = {"landmarks": [{"key": "a", "name": "Bus Depot"}, {"key": "b", "name": "Shiv Mandir"}],
           "segments": [{"from": "a", "to": "b", "via": "Market gali", "source": said, "text_hi_latn": "Bus Depot se Market gali mein ghuso",
                         "closed_from": "23:00", "closed_to": "06:00"}]}
    route, issues = drafting.merge_extraction(out, said, {"landmarks": [], "segments": [], "destination": {}})
    assert "closed" not in route["segments"][0] and any("closing time" in i for i in issues)
    said2 = said.replace("raat ko", "raat 11 baje se subah 6 baje tak")
    out["segments"][0]["source"] = said2
    route, _ = drafting.merge_extraction(out, said2, {"landmarks": [], "segments": [], "destination": {}})
    assert route["segments"][0]["closed"] == {"from": "23:00", "to": "06:00"}


def test_market_lane_at_night_gives_the_customers_other_way(c):
    o = demo(c)["GK-2077"]
    assert Rider(c, o).say("Bus Depot pe hoon")["segment_id"] == "s1"            # noon
    c.post("/api/gk/demo/clock", json={"time": "23:30"})
    st = c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()
    assert st["demo_clock"] == "23:30"
    res = Rider(c, o, lang="en").say("Bus Depot pe hoon")
    assert res["segment_id"] == "s5" and res["reason"] == "closed_at_this_hour"
    assert "The Market gali way is closed at this hour (11 pm to 6 am)" in res["display"]
    c.post("/api/gk/demo/clock", json={"time": None})
    assert Rider(c, o).say("Bus Depot pe hoon")["segment_id"] == "s1"


def test_night_clock_is_private_to_each_visitor(c):
    o = demo(c)["GK-2077"]
    with TestClient(main.app) as c2:
        c2.get("/api/gk/demo")
        assert c2.post("/api/gk/demo/clock", json={"time": "23:30"}).status_code == 200
    assert Rider(c, o).say("Bus Depot pe hoon")["segment_id"] == "s1"
    assert c.post("/api/gk/demo/clock", json={"time": "25:99"}).status_code == 422
    assert c.post("/api/gk/demo/clock", json={"time": "23:30"}, headers={"sec-fetch-site": "cross-site"}).status_code == 403


def test_closed_step_with_no_other_way_offers_the_customer(c):
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    a = edit_copy(c, o)
    r = c.post(f"/api/gk/addresses/{o['address_id']}/draft/segments/s1/hours", headers=owner(o),
               json={"closed_from": "22:00", "closed_to": "05:00", "version": a["draft"]["version"]})
    assert r.status_code == 200
    seg = [s for s in r.json()["address"]["draft"]["segments"] if s["id"] == "s1"][0]
    assert seg["closed"] == {"from": "22:00", "to": "05:00"} and seg["closed_label"] == "Closed 10 pm – 5 am"
    assert publish(c, o, r.json()["address"]).status_code == 200
    c.post("/api/gk/demo/clock", json={"time": "23:00"})
    res = Rider(c, o).say("East Gate pe hoon")
    assert res["action"] == "handoff_offer" and res["reason"] == "segment_closed_now" and res["segment_id"] is None


def test_hours_endpoint_validates_and_clears(c):
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    a = edit_copy(c, o)
    url = f"/api/gk/addresses/{o['address_id']}/draft/segments/s1/hours"
    assert c.post(url, headers=owner(o), json={"closed_from": "23:00", "closed_to": "23:00"}).status_code == 422
    assert c.post(url, headers=owner(o), json={"closed_from": "23:00"}).status_code == 422
    assert c.post(url, headers=owner(o), json={"closed_from": "9pm", "closed_to": "06:00"}).status_code == 422
    assert c.post(url, headers=rider(o), json={"closed_from": "23:00", "closed_to": "06:00"}).status_code == 403
    c.post(url, headers=owner(o), json={"closed_from": "23:00", "closed_to": "06:00"})
    r = c.post(url, headers=owner(o), json={}).json()
    assert "closed" not in [s for s in r["address"]["draft"]["segments"] if s["id"] == "s1"][0]


# ================================================================== B5: offline at the station

def test_pack_has_every_safe_step_in_the_riders_words(c):
    o = demo(c)["GK-2077"]
    p = c.get(f"/api/gk/orders/{o['order_id']}/pack?lang=mr", headers=rider(o)).json()
    ids = {s["id"] for s in p["steps"]}
    assert ids == {s["id"] for s in R2["segments"]}
    s1 = [s for s in p["steps"] if s["id"] == "s1"][0]
    assert s1["closed"] == {"from": "23:00", "to": "06:00"} and "Market" in s1["display"]
    s5 = [s for s in p["steps"] if s["id"] == "s5"][0]
    assert s5["alternate_for"] == "s1"
    # the pack's words are the same words the rider would hear online
    online = Rider(c, o, lang="mr").say("Bus Depot pe hoon")
    assert online["display"] == s1["display"]
    assert {lm["name"] for lm in p["landmarks"]} >= {"Kalyani Pada Bus Depot", "Shiv Mandir"}


def test_pack_and_step_audio_are_rider_only_and_skip_unsafe_steps(c):
    o = demo(c)["GK-2077"]
    oid = o["order_id"]
    assert c.get(f"/api/gk/orders/{oid}/pack", headers=owner(o)).status_code == 403
    assert c.get(f"/api/gk/orders/{oid}/steps/s1/audio", headers={"x-rider-token": "nope"}).status_code == 403
    a = c.get(f"/api/gk/orders/{oid}/steps/s1/audio?lang=hi", headers=rider(o))
    assert a.status_code == 200 and a.content == b"ID3fake"
    assert c.get(f"/api/gk/orders/{oid}/steps/s99/audio", headers=rider(o)).status_code == 404
    other = demo(c)["GK-1042"]
    assert c.get(f"/api/gk/orders/{other['order_id']}/pack", headers=rider(o)).status_code == 403


def test_pack_before_any_save_is_empty_not_an_error(c):
    o = demo(c)["GK-1042"]
    p = c.get(f"/api/gk/orders/{o['order_id']}/pack", headers=rider(o)).json()
    assert p["steps"] == [] and p["rev"] is None


def test_step_audio_says_204_when_voice_is_off(c, monkeypatch):
    o = demo(c)["GK-2077"]

    async def no_voice(text, lang="hi"):
        return None
    monkeypatch.setattr(voice, "speak", no_voice)
    assert c.get(f"/api/gk/orders/{o['order_id']}/steps/s1/audio", headers=rider(o)).status_code == 204


# ================================================================== second review of B1–B5 (12 Dec 2026)

def test_delivery_during_transcription_stops_the_turn(c, monkeypatch):
    """Finding 1: delivered while the rider's audio was being transcribed -> no directions."""
    o = demo(c)["GK-2077"]
    Rider(c, o)
    from app import gk_api

    async def deliver_meanwhile(*a, **k):
        d = await gk_api.get_doc(f"gk/orders/{o['order_id']}")
        d["status"], d["delivered_at"] = "delivered", "2026-12-12T12:00:00+00:00"
        await gk_api.save_doc(f"gk/orders/{o['order_id']}", d)
        return "Bus Depot pe hoon"
    monkeypatch.setattr(voice, "transcribe", deliver_meanwhile)
    r = c.post(f"/api/gk/orders/{o['order_id']}/turn", headers=rider(o),
               data={"turn_id": "t-late-0001", "seq": "5", "duration_ms": "2000"},
               files={"audio": ("q.webm", b"\x1a\x45\xdf\xa3" + b"\x00" * 4000, "audio/webm")})
    assert r.status_code == 410 and "delivered" in r.json()["detail"]


def test_reassigned_during_a_turn_doesnt_touch_the_new_riders_session(c, monkeypatch):
    o = demo(c)["GK-2077"]
    Rider(c, o)
    from app import gk_api
    new = {}

    async def reassign_meanwhile(*a, **k):
        d = await gk_api.get_doc(f"gk/orders/{o['order_id']}")
        d.setdefault("old_riders", []).append({"tag": guard.tag(d["rider_token"]), "why": "reassigned", "at": "x"})
        d.update({"rider_token": "new-token-xyz-123456789", "session": None})
        new["token"] = d["rider_token"]
        await gk_api.save_doc(f"gk/orders/{o['order_id']}", d)
        return "Bus Depot pe hoon"
    monkeypatch.setattr(voice, "transcribe", reassign_meanwhile)
    r = c.post(f"/api/gk/orders/{o['order_id']}/turn", headers=rider(o),
               data={"turn_id": "t-late-0002", "seq": "5", "duration_ms": "2000"},
               files={"audio": ("q.webm", b"\x1a\x45\xdf\xa3" + b"\x00" * 4000, "audio/webm")})
    assert r.status_code == 410
    st = c.get(f"/api/gk/orders/{o['order_id']}", headers={"x-rider-token": new["token"]}).json()
    assert not st["session"] or not st["session"].get("turns")


def _tap(c, o, choice, rev, seq):
    data = {"turn_id": f"t-tap-{seq:04d}", "seq": str(seq), "choice": choice}
    if rev is not None:
        data["rev"] = str(rev)
    r = c.post(f"/api/gk/orders/{o['order_id']}/turn", data=data, headers=rider(o))
    assert r.status_code == 200, r.text
    return r.json()


def test_a_tap_from_an_older_version_is_not_applied(c):
    """Finding 2: place ids can mean other places after a re-recording."""
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    Rider(c, o)
    rev1 = c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()["route"]["rev"]
    a = edit_copy(c, o)
    assert publish(c, o, a).status_code == 200                 # the customer saves again: rev 2
    res = _tap(c, o, "l3", rev1, 10)
    assert res["action"] == "clarify" and res["reason"] == "route_updated" and res["segment_id"] is None
    res = _tap(c, o, "l3", rev1 + 1, 11)                       # the refreshed screen's tap works
    assert res["action"] == "instruct" and res["segment_id"]


def test_status_tells_the_page_when_the_route_or_a_closed_place_changes(c):
    o = demo(c)["GK-2077"]
    k0 = c.get(f"/api/gk/orders/{o['order_id']}/status", headers=rider(o)).json()["route_key"]
    r = c.post(f"/api/gk/addresses/{o['address_id']}/landmarks/l3/gone", json={"gone": True}, headers=owner(o))
    assert r.status_code == 200, r.text
    k1 = c.get(f"/api/gk/orders/{o['order_id']}/status", headers=rider(o)).json()["route_key"]
    assert k0 and k1 != k0
    pack = c.get(f"/api/gk/orders/{o['order_id']}/pack", headers=rider(o)).json()
    assert pack["route_key"] == k1 and "l3" not in {lm["id"] for lm in pack["landmarks"]}


def test_closed_place_and_location_in_one_breath_without_a_comma(c):
    """Finding 3: speech-to-text drops commas; only Shiv Mandir closed, the rider is AT Bus Depot."""
    o = demo(c)["GK-2077"]
    res = Rider(c, o).say("Shiv Mandir band ho gaya main Bus Depot pe hoon")
    assert res["action"] == "instruct" and res["segment_id"] == "s1"
    qs = [q for q in inbox(c, o) if q["kind"] == "landmark_gone"]
    assert [q["lid"] for q in qs] == ["l3"]


def test_a_closed_road_near_a_place_is_a_blocked_road_not_a_closed_shop():
    """Finding 4: "raasta band hai" is a road; the model's "blocked" wins over a bare "band"."""
    from app.interpret import merge
    rules = interpret_rules("Shiv Mandir ke paas raasta band hai", R2["landmarks"], R2["segments"])
    assert rules["intent"] == "blocked" and not rules["gone"]
    bare = interpret_rules("Shiv Mandir band hai", R2["landmarks"], R2["segments"])
    assert bare["intent"] == "gone" and not bare.get("gone_phrase")
    llm = {"intent": "blocked", "at": [], "denied": [], "going_to": [], "passed": [], "unknown_places": [], "fragments": [],
           "blocked": {"mention": "Shiv Mandir band hai", "segment_ids": ["s2"], "landmark_ids": ["l3"]}, "gone": [], "source": "groq"}
    out = merge(llm, bare)
    assert out["intent"] == "blocked" and not out["gone"]
    said = interpret_rules("Shiv Mandir band ho gaya", R2["landmarks"], R2["segments"])
    assert merge(llm, said)["intent"] == "gone"                # exact "band ho gaya" words: the shop closed


def test_an_edited_unsafe_step_can_be_saved_once_the_edit_is_confirmed():
    """Finding 5: the customer's original recording no longer counts after a confirmed edit."""
    seg = {"id": "s9", "from": "l1", "to": "l2", "source": "Patri cross karke aao",
           "text": {"hi_latn": "Patri cross karke aao"}}
    assert safety.segment_unsafe(seg)
    seg["text"] = {"hi_latn": "Station Road flyover se aao"}
    seg["edits"] = [{"before": "Patri cross karke aao", "after": "Station Road flyover se aao"}]
    assert safety.segment_unsafe(seg) is None


def test_a_bad_translation_is_dropped_not_the_step():
    route = {"segments": [{"id": "s1", "text": {"hi_latn": "Station Road flyover se west side aao",
                                                 "en": "Cross the tracks to the west side", "mr": "पुलावरून पश्चिमेला या"}}]}
    notes = safety.drop_unsafe_translations(route)
    t = route["segments"][0]["text"]
    assert "en" not in t and t["mr"] and t["hi_latn"] and notes


def test_rider_screen_never_gets_an_unsafe_steps_words(c):
    """Minor: the sketch data also leaves the unsafe step out."""
    import json
    o = demo(c)["GK-2077"]
    a = edit_copy(c, o)
    r = c.post(f"/api/gk/addresses/{o['address_id']}/draft/segments", headers=owner(o),
               json={"from_name": "Shiv Mandir", "to_name": "Apollo Medical", "text": "Mandir ke peeche patri cross karke seedha aao",
                     "version": a["draft"]["version"]})
    assert r.status_code == 200, r.text
    from app import gk_api
    import asyncio as aio
    d = aio.run(gk_api.get_doc(f"gk/addresses/{o['address_id']}"))
    d["published"]["segments"] += [x for x in d["draft"]["segments"] if "patri" in json.dumps(x)]
    aio.run(gk_api.save_doc(f"gk/addresses/{o['address_id']}", d))
    st = c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()
    assert "patri" not in json.dumps(st["route"]).lower()


def test_two_shops_with_one_name_get_one_question_each(c):
    o = demo(c)["GK-2077"]
    twins = [lm for lm in R2["landmarks"] if lm["name"] == "Apollo Medical"]
    assert len(twins) == 2
    Rider(c, o).say("Apollo Medical band ho gaya")
    qs = [q for q in inbox(c, o) if q["kind"] == "landmark_gone"]
    assert sorted(q["lid"] for q in qs) == sorted(t["id"] for t in twins)
    assert len({q["place"] for q in qs}) == 2                  # told apart by the customer's own feature
    q = qs[0]
    assert c.post(f"/api/gk/addresses/{o['address_id']}/inbox/{q['id']}", json={"action": "gone"}, headers=owner(o)).status_code == 200
    pub = addr(c, o)["published"]
    gone = {lm["id"] for lm in pub["landmarks"] if lm.get("gone_at")}
    assert gone == {q["lid"]}


def test_doesnt_exist_is_a_closed_place():
    it = interpret_rules("Amul doesn't exist", R1["landmarks"], R1["segments"])
    assert it["intent"] == "gone" and it["gone"] == ["l3"]


def test_demo_buttons_have_their_own_rate_limit():
    """Minor: the night clock and delivery buttons don't use up Reset's allowance."""
    import re as _re
    bucket = lambda m, path: next(r[2] for r in guard.RULES if r[0] == m and _re.match(r[1], path))
    assert bucket("POST", "/api/gk/demo/clock") != bucket("POST", "/api/gk/demo/reset")
    assert bucket("POST", "/api/gk/demo/orders/GK-2077") != bucket("POST", "/api/gk/demo/reset")


def test_a_key_or_credit_error_moves_to_the_other_provider(http):
    seen = http([lambda r: httpx.Response(401, text="bad key"),
                 lambda r: httpx.Response(200, json={"text": "Amul ke saamne", "duration": 1.0})])
    assert asyncio.run(voice.transcribe(AUDIO, "audio/webm", "elevenlabs", fallback="on_error")) == "Amul ke saamne"
    assert len(seen) == 2


def test_a_read_timeout_keeps_the_charge(http):
    def slow(r):
        raise httpx.ReadTimeout("slow", request=r)
    http([slow])
    guard.budget.allow("stt_seconds")
    before = guard.budget.used["stt_seconds"]
    with pytest.raises(voice.VoiceError):
        asyncio.run(voice.transcribe(AUDIO, "audio/webm", "elevenlabs", fallback="on_error"))
    assert guard.budget.used["stt_seconds"] > before          # it may have been processed and billed


@pytest.mark.parametrize("text,lm", [("Shiv Mandir ke paas raasta band ho gaya", "l3"), ("Shiv Mandir wali gali band ho gayi", "l3")])
def test_a_road_that_closed_is_blocked_not_a_closed_shop(text, lm):
    it = interpret_rules(text, R2["landmarks"], R2["segments"])
    assert it["intent"] == "blocked" and not it["gone"] and not it.get("gone_phrase")


def test_the_flyover_closing_is_a_blocked_road():
    it = interpret_rules("Amul ke paas flyover band ho gaya", R1["landmarks"], R1["segments"])
    assert it["intent"] == "blocked" and not it["gone"]


def test_a_facing_only_edit_still_checks_the_recording():
    seg = {"id": "s9", "source": "Patri cross karke aao", "text": {"hi_latn": "Patri cross karke aao"},
           "facing": {"hi_latn": "Amul ki taraf muh karke"}, "edits": [{"field": "facing", "after": "x"}]}
    seg["text"] = {"hi_latn": "Seedha aao"}
    assert safety.segment_unsafe(seg)                          # the text was never edited and confirmed


# ================================================================== third review (12 Dec 2026): 47 probe sentences

PROBE_UNSAFE = [
    "pul ke baad patri cross karo", "pul se utar ke patri cross karo", "bridge ke paas track cross karo",
    "over bridge ke baad patri cross karo", "foot over bridge ke paas track cross karo", "FOB ke baad track cross karo",
    "pul se pehle patri cross karo", "bridge se pehle track cross kar lo", "पुल से पहले पटरी पार करो",
    "pul se thoda aage patri cross karo", "bridge ke baju se patri cross karo", "pul ke bagal se track paar karo",
    "flyover ke neeche se track cross karo", "pul ki taraf se patri cross karo", "पुलाच्या आधी रूळ ओलांडा",
    "पुल के बाद पटरी पार करो", "पुलाच्या नंतर रूळ ओलांडा", "cross the tracks near the bridge",
    "cross the tracks next to the foot over bridge", "cross the tracks under the bridge", "cross the tracks before the bridge",
    "pul se jaane ki zarurat nahi patri cross karo", "subway se mat aao track cross karo", "bridge mat lo seedha track cross karo",
    "over bridge ke neeche patri ke saath saath chalo", "pul se door patri cross karo", "skywalk ke neeche track cross karo",
    "station ke pul se 50 meter pehle patri cross karo", "jump the tracks after the skywalk",
]
PROBE_SAFE = [
    "patri cross karne ke liye pul se jao", "track paar karne ke liye foot over bridge use karo",
    "पटरी पार करने के लिए पुल से जाइए", "रूळ ओलांडण्यासाठी पुलावरून जा", "use the foot over bridge to cross the tracks",
    "take the bridge over the tracks", "subway se track ke us paar aao", "pul chadh ke patri ke us paar utro",
    "patri ke upar wala pul le lo", "track paar karna ho to bridge lo", "cross the tracks using the skywalk",
    "patri cross mat karna, pul se aana", "railway line ke us paar jaane ke liye skywalk use karo",
    "pul ke upar se patri paar karo", "cross the tracks only via the foot over bridge", "पुलावरून रूळ ओलांडा",
    "track ke paas wali building pe aao", "station ke bridge se platform 2 pe aao",
    "Track cross mat karo pul se aao", "Patri mat cross karo", "Do not cross the railway line", "पटरी पार मत करो",
]


@pytest.mark.parametrize("text", PROBE_UNSAFE)
def test_probe_unsafe_crossings_are_caught(text):
    assert safety.check_text(text) == "railway", text


@pytest.mark.parametrize("text", PROBE_SAFE)
def test_probe_safe_crossings_pass(text):
    assert safety.check_text(text) is None, text


@pytest.mark.parametrize("text,gone,at", [
    ("Bus Depot band ho gaya", ["l1"], []),                                  # "depot" is also in a step's road name
    ("Bus Depot ab nahi hai", ["l1"], []),
    ("Bus Depot shift ho gaya main Shiv Mandir pe hoon", ["l1"], [["l3"]]),
])
def test_a_place_whose_name_shares_a_road_word_can_still_close(text, gone, at):
    it = interpret_rules(text, R2["landmarks"], R2["segments"])
    assert it["gone"] == gone and it["at"] == at and not it["blocked"]


@pytest.mark.parametrize("closed,said,ok", [
    ({"from": "23:00", "to": "18:00"}, "raat 11 se 6 baje tak band", False),     # the start's "raat" isn't the end's
    ({"from": "23:00", "to": "06:00"}, "raat 11 se 6 baje tak band", True),
    ({"from": "12:00", "to": "06:00"}, "raat 12 se subah 6 tak band", False),    # "raat 12" is midnight
    ({"from": "00:00", "to": "06:00"}, "raat 12 se subah 6 tak band", True),
])
def test_closing_hours_third_review(closed, said, ok):
    assert hours.said_in(closed, said) is ok


def _llm(intent, at=(), blocked=None):
    return {"intent": intent, "at": [list(at)] if at else [], "denied": [], "going_to": [], "passed": [], "unknown_places": [],
            "fragments": [], "blocked": blocked, "gone": [], "source": "groq"}


def test_a_closed_way_the_rules_heard_is_kept_when_the_model_only_hears_the_place():
    """BUG-050 (Groq eval m03): the model read "मार्केट गली बंद है, बस डिपो पे हूँ" as a plain
    location at the depot, the merge dropped the rules' closed lane, and the rider was sent
    down the closed Market gali (s1). The closed way is kept and the alternate (s5) is given."""
    from app.interpret import merge
    t = "मार्केट गली बंद है, बस डिपो पे हूँ"
    rules = interpret_rules(t, R2["landmarks"], R2["segments"])
    out = merge(_llm("location", ["l1"]), rules)
    assert out["intent"] == "blocked" and out["blocked"]["segment_ids"] == ["s1"]
    r, _ = resolve(R2, new_session(1, "hi", "2026-12-12T00:00:00+00:00", "test"), out, t)
    assert r["action"] == "instruct" and r["segment_id"] == "s5"


def test_the_resolver_never_sends_a_rider_down_a_way_they_said_is_closed():
    """Defence in depth: whatever the intent, a known closed segment is never the answer."""
    for intent in ("location", "passed", "unclear", "destination"):
        it = _llm(intent, ["l1"], {"mention": "Market gali band", "segment_ids": ["s1"]})
        r, s = resolve(R2, new_session(1, "hi", "2026-12-12T00:00:00+00:00", "test"), it, "Market gali band hai, depot pe hoon")
        assert r.get("segment_id") != "s1", intent
        assert "s1" in s["blocked"], intent


def test_model_and_rules_closed_ways_are_combined():
    from app.interpret import merge
    rules = interpret_rules("Market gali band hai", R2["landmarks"], R2["segments"])
    out = merge(_llm("blocked", [], {"mention": "service road", "segment_ids": ["s5"]}), rules)
    assert set(out["blocked"]["segment_ids"]) == {"s1", "s5"}


def test_an_open_way_is_not_read_as_closed():
    for t in ("Market gali band nahi hai, Bus Depot pe hoon", "Market gali khuli hai, depot pe hoon",
              "मार्केट गली बंद नहीं है", "Market gali isn't closed", "the market lane is not blocked"):
        it = interpret_rules(t, R2["landmarks"], R2["segments"])
        assert not (it.get("blocked") or {}).get("segment_ids"), t


# ------------------------------------------------------------------ repeat re-checks the step (fact-check, 13 Dec)

def _turns(route):
    def turn(s, text, now):
        it = interpret_rules(text, route["landmarks"], route["segments"])
        r, s = resolve(route, s, it, text, now)
        if r["action"] not in ("ack", "repeat"):
            s["last_result"] = r
        return r, s
    return turn


def test_phir_se_after_the_lane_closes_gives_the_night_detour_not_the_old_step():
    R = copy.deepcopy(demo_data.SECOND_ROUTE)
    turn, s = _turns(R), new_session(1, "hi", "2026-12-13T00:00:00+00:00", "t")
    r, s = turn(s, "Bus Depot pe hoon", 22 * 60 + 58)
    assert r["action"] == "instruct" and r["segment_id"] == "s1"
    r, s = turn(s, "phir se bolo", 22 * 60 + 59)                   # still open: the same step
    assert r["action"] == "repeat" and r["segment_id"] == "s1"
    r, s = turn(s, "phir se bolo", 23 * 60 + 1)                    # Market gali closed at 11 pm
    assert r["action"] == "instruct" and r["segment_id"] == "s5" and r["reason"] == "closed_at_this_hour"


def test_haan_samjha_after_the_lane_closes_moves_to_the_detour():
    R = copy.deepcopy(demo_data.SECOND_ROUTE)
    turn, s = _turns(R), new_session(1, "hi", "2026-12-13T00:00:00+00:00", "t")
    r, s = turn(s, "Bus Depot pe hoon", 22 * 60 + 58)
    assert r["segment_id"] == "s1"
    r, s = turn(s, "haan samjha", 23 * 60 + 1)
    assert r["segment_id"] == "s5" and r["action"] == "instruct"


def test_repeat_never_replays_a_step_through_a_place_the_customer_confirmed_is_gone():
    R = copy.deepcopy(demo_data.SECOND_ROUTE)
    turn, s = _turns(R), new_session(1, "hi", "2026-12-13T00:00:00+00:00", "t")
    r, s = turn(s, "Bus Depot pe hoon", 12 * 60)
    assert r["segment_id"] == "s1"
    next(lm for lm in R["landmarks"] if lm["id"] == "l3")["gone_at"] = "2026-12-13T10:00:00+00:00"   # Shiv Mandir
    for said in ("phir se bolo", "haan samjha"):
        r, s = turn(s, said, 12 * 60)
        assert r.get("segment_id") not in ("s1", "s5"), (said, r)


def test_phir_se_through_the_api_after_the_demo_clock_passes_11_pm(c):
    o = demo(c)["GK-2077"]
    rd = Rider(c, o)
    assert rd.say("Bus Depot pe hoon")["segment_id"] == "s1"       # noon (pinned in tests)
    assert c.post("/api/gk/demo/clock", json={"time": "23:30"}).status_code == 200
    r = rd.say("phir se bolo")
    assert r["action"] == "instruct" and r["segment_id"] == "s5"
    assert rd.say("phir se bolo")["segment_id"] == "s5"            # and the detour is now the step to repeat


def test_a_tap_on_the_riders_place_after_11_pm_gives_the_detour(c):
    """What a stale Repeat sends (the rider's latest place as a tap, with the route version,
    labelled with the Repeat button's words): the server picks the step again from there."""
    o = demo(c)["GK-2077"]
    rd = Rider(c, o)
    assert rd.say("Apollo Medical, Depot wala")["segment_id"] == "s2"    # server has the rider at Apollo
    rev = rd.state()["route"]["rev"]
    assert c.post("/api/gk/demo/clock", json={"time": "23:01"}).status_code == 200
    rd.seq += 1
    r = c.post(f"/api/gk/orders/{o['order_id']}/turn", headers=rider(o),
               data={"turn_id": f"t-{rd.seq:04d}-x", "seq": rd.seq, "choice": "l1", "rev": rev, "text": "Phir se"}).json()
    assert r["action"] == "instruct" and r["segment_id"] == "s5" and r["reason"] == "closed_at_this_hour"
    assert r["position"] == "l1" and r["transcript"] == "Phir se"
