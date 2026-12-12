"""GharKidhar end-to-end API tests, offline (local storage, no API keys spent).

The language model is switched OFF here (ai._chat raises), so every rider turn
goes through the deterministic rules; the assertions check the route STATE
(position, selected segment id), not just words in the reply.
Live Groq/ElevenLabs behaviour is checked separately by scripts/live_check.py.
"""
import copy

import pytest
from fastapi.testclient import TestClient

from app import ai, config, demo_data, drafting, gk_api, guard, main, voice
from app.storage import LocalStore

WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 2000


@pytest.fixture
def c(tmp_path, monkeypatch):
    store = LocalStore(tmp_path)
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "make_store", lambda: store)
    monkeypatch.setattr(gk_api, "_cache", {})
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path / "cache")
    guard.limiter.reset()
    guard.budget.reset()
    guard.stage_ids.clear()
    guard.stage_tags.clear()
    guard.set_payer("")

    async def no_llm(*a, **k):
        raise ai.AIError("test: language model off")

    async def fake_speak(text, lang="hi"):
        return b"ID3fake" if text else None

    heard = {"next": "East Gate pe hoon"}

    async def fake_transcribe(data, ct, provider=None, lang="hi", fallback=True, duration_ms=None, max_s=60.0):
        return heard["next"]

    async def fake_extract(text, base=None, gap=None, hint=""):
        if "partial" in text:
            r = {"landmarks": [copy.deepcopy(demo_data.RAILWAY_ROUTE["landmarks"][0]), copy.deepcopy(demo_data.RAILWAY_ROUTE["landmarks"][2])],
                 "segments": [copy.deepcopy(demo_data.RAILWAY_ROUTE["segments"][2])], "destination": {}}
        else:
            r = {k: copy.deepcopy(demo_data.RAILWAY_ROUTE[k]) for k in ("landmarks", "segments", "destination")}
        for s in r["segments"]:
            s.pop("via_point", None)  # Groq gives no positions
            for f in ("text", "facing"):
                if s.get(f):
                    s[f] = {"hi_latn": s[f]["hi_latn"], "hi": s[f]["hi"]}  # drafts have no translations yet
        for lm in r["landmarks"]:
            for k in ("lat", "lng", "pin_source"):
                lm.pop(k, None)
        r["destination"] = {k: v for k, v in r.get("destination", {}).items() if k not in ("lat", "lng")}
        r["gaps"] = drafting.compute_gaps(r)
        return r, []

    async def fake_translate(route):
        # Stands in for Groq: the hand-checked translations of the railway fixture
        # (corrected texts have no stored translation -> they keep the Hindi wording).
        route = copy.deepcopy(route)
        ref = {s["id"]: s for s in demo_data.RAILWAY_ROUTE["segments"]}
        for s in route["segments"]:
            for f in ("text", "facing"):
                r = (ref.get(s["id"]) or {}).get(f)
                if s.get(f) and r and r["hi_latn"] == s[f]["hi_latn"]:
                    s[f]["mr"], s[f]["en"] = r["mr"], r["en"]
        return route, []

    monkeypatch.setattr(ai, "_chat", no_llm)
    monkeypatch.setattr(voice, "speak", fake_speak)
    monkeypatch.setattr(voice, "transcribe", fake_transcribe)
    monkeypatch.setattr(drafting, "extract", fake_extract)
    monkeypatch.setattr(drafting, "translate", fake_translate)
    with TestClient(main.app) as client:
        client.heard = heard
        client.store = store
        yield client


def demo(c):
    d = c.get("/api/gk/demo").json()
    return {o["display_id"]: o for o in d["orders"]}


def owner(o):
    return {"x-owner-token": o["owner_token"]}


def rider(o):
    return {"x-rider-token": o["rider_token"]}


def publish_railway(c, o, text=demo_data.DEMO_SCRIPT):
    a = c.post(f"/api/gk/addresses/{o['address_id']}/draft", json={"text": text}, headers=owner(o)).json()
    assert a["ok"]
    v = a["address"]["draft"]["version"]
    r = c.post(f"/api/gk/addresses/{o['address_id']}/publish", json={"version": v}, headers=owner(o))
    assert r.status_code == 200, r.text
    return r.json()["address"]


class Rider:
    def __init__(self, c, o, lang="hi"):
        self.c, self.o, self.seq = c, o, 0
        c.post(f"/api/gk/orders/{o['order_id']}/session", json={"lang": lang, "restart": True}, headers=rider(o))

    def say(self, text=None, choice=None, turn_id=None, seq=None, audio=None):
        self.seq += 1
        data = {"turn_id": turn_id or f"t-{self.seq:04d}-x", "seq": seq if seq is not None else self.seq, "want_audio": "1"}
        if text:
            data["text"] = text
        if choice:
            data["choice"] = choice
        files = {"audio": ("q.webm", audio, "audio/webm")} if audio else None
        if audio:
            data["duration_ms"] = "2000"
        r = self.c.post(f"/api/gk/orders/{self.o['order_id']}/turn", data=data, files=files, headers=rider(self.o))
        assert r.status_code == 200, r.text
        return r.json()

    def state(self):
        return self.c.get(f"/api/gk/orders/{self.o['order_id']}", headers=rider(self.o)).json()


# ------------------------------------------------------------------ scope / isolation

def test_scoped_credentials_and_isolation(c):
    o = demo(c)
    a, b = o["GK-1042"], o["GK-2077"]
    assert a["owner_token"] != b["owner_token"] and a["rider_token"] != b["rider_token"]
    assert c.get(f"/api/gk/addresses/{b['address_id']}", headers=owner(a)).status_code == 403
    assert c.get(f"/api/gk/orders/{b['order_id']}", headers=rider(a)).status_code == 403
    # a rider token never opens the owner's address API
    assert c.get(f"/api/gk/addresses/{a['address_id']}", headers={"x-owner-token": a["rider_token"]}).status_code == 403
    # owner read-back audio is owner-scoped too
    assert c.get(f"/api/gk/addresses/{b['address_id']}/audio?which=published&sid=s1", headers=owner(a)).status_code == 403


# ------------------------------------------------------------------ customer journey

def test_customer_draft_correct_confirm_publish_then_rider_hears_it(c):
    o = demo(c)["GK-1042"]
    aid = o["address_id"]
    a = c.post(f"/api/gk/addresses/{aid}/draft", json={"text": demo_data.DEMO_SCRIPT}, headers=owner(o)).json()["address"]
    assert [s["id"] for s in a["draft"]["segments"]] == ["s1", "s2", "s3"]
    assert a["published"] is None  # nothing saved for riders yet
    v = a["draft"]["version"]
    r = c.post(f"/api/gk/addresses/{aid}/draft/correct", json={"text": "Teesra nahi, chautha ghar.", "version": v}, headers=owner(o)).json()
    assert r["ok"]
    p = r["pending"]
    assert p["segment_id"] == "s3" and "chautha" in p["after"]["hi_latn"] and "चौथा" in p["after"]["hi"]
    assert "teesra" in p["before"]["hi_latn"].lower()
    v = r["address"]["draft"]["version"]
    # publish is blocked while a correction waits for confirmation
    assert c.post(f"/api/gk/addresses/{aid}/publish", json={"version": v}, headers=owner(o)).status_code == 409
    # read-back of the proposed change
    assert c.get(f"/api/gk/addresses/{aid}/audio?which=pending&pid={p['id']}", headers=owner(o)).status_code == 200
    a = c.post(f"/api/gk/addresses/{aid}/draft/pending/{p['id']}", json={"action": "confirm", "version": v}, headers=owner(o)).json()["address"]
    s3 = next(s for s in a["draft"]["segments"] if s["id"] == "s3")
    assert "chautha" in s3["text"]["hi_latn"].lower() and "teesra" not in s3["text"]["hi_latn"].lower()
    # stale version is rejected (optimistic check)
    assert c.post(f"/api/gk/addresses/{aid}/publish", json={"version": v}, headers=owner(o)).status_code == 409
    r = c.post(f"/api/gk/addresses/{aid}/publish", json={"version": a["draft"]["version"]}, headers=owner(o))
    assert r.status_code == 200 and r.json()["address"]["rev"] == 1
    # rider (fresh load, like after a refresh) gets the confirmed version
    rd = Rider(c, o)
    st = rd.state()
    assert st["route"]["rev"] == 1
    res = rd.say("Main already Amul ke saamne hoon.")
    assert res["action"] == "instruct" and res["segment_id"] == "s3" and res["position"] == "l3"
    assert "chautha" in res["display"].lower() and "teesra" not in res["display"].lower()
    # facing is said BEFORE left
    assert res["display"].lower().index("taraf") < res["display"].lower().index("left")


def test_new_edit_is_a_draft_and_published_stays_until_confirmed(c):
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    a = c.post(f"/api/gk/addresses/{o['address_id']}/edit", headers=owner(o)).json()["address"]
    v = a["draft"]["version"]
    c.post(f"/api/gk/addresses/{o['address_id']}/draft/correct", json={"text": "teesra nahi chautha", "version": v}, headers=owner(o))
    res = Rider(c, o).say("Amul ke saamne hoon")
    assert "teesra" in res["display"].lower()  # rider still on published rev 1


def test_partial_route_publishes_and_gap_is_explained(c):
    o = demo(c)["GK-1042"]
    a = c.post(f"/api/gk/addresses/{o['address_id']}/draft", json={"text": "partial: Amul se aage"}, headers=owner(o)).json()["address"]
    gaps = a["draft"]["gaps"]
    assert gaps and gaps[0]["from"] == "l1" and gaps[0]["to"] == "l3"
    assert "East Gate" in gaps[0]["question"]["hi_latn"] and "Amul" in gaps[0]["question"]["hi_latn"]
    r = c.post(f"/api/gk/addresses/{o['address_id']}/publish", json={"version": a["draft"]["version"]}, headers=owner(o))
    assert r.status_code == 200
    res = Rider(c, o).say("East Gate pe hoon")
    assert res["action"] == "clarify" and res["reason"] == "missing_segment"
    assert "Amul se ghar" in res["display"] and res["segment_id"] is None
    assert [x["id"] for x in res["options"]] == ["l3"]


# ------------------------------------------------------------------ rider table

def test_east_gate_uses_flyover_segment_and_asks_for_next_landmark(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    res = Rider(c, o).say("East Gate pe hoon.")
    assert (res["action"], res["segment_id"], res["position"]) == ("instruct", "s1", "l1")
    assert "flyover" in res["display"] and "West Gate pahunch kar batana" in res["display"]


def test_correction_east_gate_to_amul_switches_to_final_approach(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    assert rd.say("East Gate pe hoon")["segment_id"] == "s1"
    res = rd.say("East Gate nahi, Amul ke saamne hoon.")
    assert (res["action"], res["segment_id"], res["position"]) == ("instruct", "s3", "l3")
    assert res["interpretation"]["denied"] == ["l1"]


@pytest.mark.parametrize("utt,lang,display_has", [
    ("ईस्ट गेट नहीं, अमूल के सामने हूँ", "hi", "teesra"),
    ("मी अमूल समोर आहे", "mr", "तिसरे"),
    ("I'm standing in front of Amul", "en", "third"),
    ("Main amool ke saamne hoon", "hi", "teesra"),
])
def test_mixed_scripts_and_languages_reach_amul(c, utt, lang, display_has):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    res = Rider(c, o, lang=lang).say(utt)
    assert res["segment_id"] == "s3" and res["lang"] == lang
    assert display_has in res["display"]


def test_destination_is_not_a_location(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    res = Rider(c, o).say("Amul jaana hai.")
    assert res["action"] == "clarify" and res["position"] is None and res["segment_id"] is None


def test_negated_observation_keeps_last_confirmed_position(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    rd.say("East Gate pe hoon")
    res = rd.say("Amul dikh nahi raha.")
    assert res["action"] == "clarify" and res["position"] == "l1"
    assert "l3" not in [x["id"] for x in res["options"]]


def test_vague_station_asks_discriminating_question(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    res = rd.say("Station ke paas hoon.")
    assert res["action"] == "clarify" and [x["id"] for x in res["options"]] == ["l1", "l3"]
    # refresh: the open question survives a reload
    st = rd.state()
    assert st["session"]["pending"]["options"] == ["l1", "l3"]
    res = rd.say(choice="l3")
    assert res["segment_id"] == "s3"


def test_ack_and_repeat_keep_the_same_step(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    first = rd.say("East Gate pe hoon")
    ack = rd.say("Haan, samjha")
    assert ack["action"] == "ack" and ack["segment_id"] == "s1" and ack["position"] == "l1"
    rep = rd.say("Phir se bolo")
    assert rep["action"] == "repeat" and rep["segment_id"] == "s1" and rep["speak"] == first["speak"]


def test_flyover_closed_without_alternate_offers_handoff(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    rd.say("East Gate pe hoon")
    res = rd.say("Flyover band hai.")
    assert res["action"] == "handoff_offer" and res["reason"] == "segment_blocked_no_alternate"
    assert rd.state()["session"]["blocked"] == ["s1"]
    h = c.post(f"/api/gk/orders/{o['order_id']}/handoff", json={"reason": res["reason"]}, headers=rider(o)).json()
    assert "No call was placed" in h["message"]


def test_arrival_ends_guidance_but_does_not_deliver(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    rd.say("Amul ke saamne hoon")
    res = rd.say("Pahunch gaya.")
    assert res["action"] == "arrived"
    st = rd.state()
    assert st["session"]["ended"] is True
    assert "delivered" not in str(st["order"]).lower()
    m = c.get(f"/api/gk/orders/{o['order_id']}/metrics", headers=rider(o)).json()
    assert m["completed"] == 1 and len(m["guidance_ms"]) == 1


def test_clipped_word_then_repeated_failure_offers_choices(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    res = rd.say("Gate pe hoon")
    assert res["action"] == "clarify" and sorted(x["id"] for x in res["options"]) == ["l1", "l2"]
    res = rd.say("ssshhh")
    assert res["action"] == "offer_choices" and res["offer_typing"] and res["offer_handoff"]
    assert {"l1", "l3"} <= {x["id"] for x in res["options"]}


def test_unknown_landmark(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    res = Rider(c, o).say("Main Big Bazaar ke paas hoon")
    assert res["action"] == "clarify" and res["position"] is None


# ------------------------------------------------------------------ turn ids, retries, stale, revisions

def test_retry_of_same_turn_does_not_create_a_second_turn(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    a = rd.say("East Gate pe hoon", turn_id="turn-abc-1", seq=1)
    b = rd.say("East Gate pe hoon", turn_id="turn-abc-1", seq=1)
    assert b.get("replayed") and b["segment_id"] == a["segment_id"]
    assert len(rd.state()["session"]["turns"]) == 1


def test_late_older_turn_is_stale_and_changes_nothing(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    rd.say("Amul ke saamne hoon", turn_id="turn-new-2", seq=20)
    late = rd.say("East Gate pe hoon", turn_id="turn-old-1", seq=10)
    assert late["action"] == "stale"
    assert rd.state()["session"]["position"] == "l3"


def test_route_republished_mid_trip_reestablishes_location(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    rd.say("East Gate pe hoon")
    publish_railway(c, o)  # owner publishes rev 2
    res = rd.say("Haan samjha")
    assert res["reason"] == "route_updated" and res["position"] is None and res["route_rev"] == 2
    assert rd.say("Amul ke saamne hoon")["segment_id"] == "s3"


def test_audio_turn_checks_and_transcribes(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    c.heard["next"] = "East Gate nahi, Amul ke saamne hoon"
    res = rd.say(audio=WEBM)
    assert res["segment_id"] == "s3" and res["transcript"].startswith("East Gate nahi")
    bad = c.post(f"/api/gk/orders/{o['order_id']}/turn", data={"turn_id": "t-bad-0001", "seq": 99},
                 files={"audio": ("q.webm", b"hello" * 400, "audio/webm")}, headers=rider(o))
    assert bad.status_code == 415
    empty = c.post(f"/api/gk/orders/{o['order_id']}/turn", data={"turn_id": "t-bad-0002", "seq": 100},
                   files={"audio": ("q.webm", b"\x1a\x45\xdf\xa3", "audio/webm")}, headers=rider(o))
    assert empty.status_code == 422


def test_transcription_failure_keeps_state_and_offers_typing(c, monkeypatch):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    rd.say("East Gate pe hoon")

    async def boom(*a, **k):
        raise voice.VoiceError("timeout")
    monkeypatch.setattr(voice, "transcribe", boom)
    res = rd.say(audio=WEBM)
    assert res["action"] == "stt_failed" and res["offer_typing"]
    st = rd.state()["session"]
    assert st["position"] == "l1" and st["active_segment"] == "s1"


def test_missing_credentials_text_journey_still_works(c, monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    monkeypatch.setattr(config, "ELEVENLABS_API_KEY", "")
    cap = c.get("/api/gk/capabilities").json()
    assert cap["speech"]["ready"] is False and cap["language_model"]["ready"] is False
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    assert Rider(c, o).say("Amul ke saamne hoon")["segment_id"] == "s3"


# ------------------------------------------------------------------ second route: duplicates, blocked alternate, isolation

def test_duplicate_shop_names_ask_using_owner_feature(c):
    o = demo(c)["GK-2077"]
    rd = Rider(c, o)
    res = rd.say("Apollo Medical ke saamne hoon")
    assert res["action"] == "clarify" and res["question_kind"] == "dup" and sorted(x["id"] for x in res["options"]) == ["l2", "l4"]
    res = rd.say("School wala")
    assert res["segment_id"] == "s4" and res["position"] == "l4"


def test_blocked_lane_uses_customer_confirmed_alternate_from_rider_position(c):
    o = demo(c)["GK-2077"]
    rd = Rider(c, o)
    assert rd.say("Bus depot pe hoon")["segment_id"] == "s1"
    res = rd.say("Market gali band hai")
    assert res["action"] == "instruct" and res["segment_id"] == "s5" and res["reason"] == "alternate_after_block"


def test_other_orders_rider_never_gets_this_route(c):
    d = demo(c)
    publish_railway(c, d["GK-1042"])
    b_segments = {"s1", "s2", "s3", "s4", "s5"}
    rd = Rider(c, d["GK-2077"])
    for utt in ["Amul ke saamne hoon", "East Gate pe hoon", "Flyover band hai", "Shiv Mandir pe hoon"]:
        res = rd.say(utt)
        assert res.get("segment_id") in b_segments | {None}
        assert "Amul" not in res["display"] or res["action"] != "instruct"
    # and the B session's shiv mandir instruction is B's s3 text
    assert "Shanti Niwas" in res["display"]


def test_long_marathi_instruction_is_returned_whole(c):
    o = demo(c)["GK-2077"]
    res = Rider(c, o, lang="mr").say("Shiv Mandir pe hoon")
    assert res["segment_id"] == "s3" and res["lang"] == "mr" and "शेवटच्या दरवाज्यापर्यंत" in res["display"]


def test_changing_language_resays_the_same_step(c):
    o = demo(c)["GK-1042"]; publish_railway(c, o)
    rd = Rider(c, o)
    a = rd.say("Amul ke saamne hoon")
    c.post(f"/api/gk/orders/{o['order_id']}/session", json={"lang": "mr"}, headers=rider(o))
    b = rd.say("repeat")
    assert b["segment_id"] == a["segment_id"] == "s3" and b["lang"] == "mr" and "तिसरे" in b["display"]


def test_map_positions_are_suggested_for_the_demo_and_reach_the_rider(c):
    """Map card: approximate key-point positions (display only)."""
    o = demo(c)["GK-1042"]
    publish_railway(c, o)
    route = c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()["route"]
    lms = {lm["name"]: lm for lm in route["landmarks"]}
    assert lms["Amul"]["lat"] == demo_data.ADDRESSES["addr-a"]["places"]["amul"][0]
    assert lms["Amul"]["pin_source"] == "suggested"
    assert route["segments"][0]["via_point"] == demo_data.ADDRESSES["addr-a"]["via_places"]["flyover"]
    assert [route["destination"]["lat"], route["destination"]["lng"]] == demo_data.ADDRESSES["addr-a"]["pin"]
    assert route["sketch"]["type"] == "railway"


def test_unknown_names_get_no_position():
    route = {"landmarks": [{"id": "l1", "name": "Big Bazaar"}], "segments": [], "destination": {}}
    out = gk_api.suggest_positions({"places": {"amul": [1, 2]}, "pin": None}, route)
    assert "lat" not in out["landmarks"][0] and "lat" not in out["destination"]


def test_demo_passcode_gate(c, monkeypatch):
    monkeypatch.setattr(config, "DEMO_PASSCODE", "chai123")
    assert c.get("/", follow_redirects=False).status_code == 303
    assert c.get("/api/gk/demo").status_code == 401
    assert "Open demo" in c.post("/gate", data={"passcode": "wrong"}).text
    c.post("/gate", data={"passcode": "chai123"})
    assert c.get("/api/gk/demo").status_code == 200
