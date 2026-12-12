"""Consent and "delete my directions" (DPDP framing, optional tier). Offline: no API keys used."""
from app import config, demo_data, gk_api, voice
from tests.test_b_features import edit_copy, inbox, publish
from tests.test_gk_api import Rider, c, demo, owner, rider  # noqa: F401  (c is a fixture)


def _addr(c, o):
    return c.get(f"/api/gk/addresses/{o['address_id']}", headers=owner(o)).json()


def test_saving_records_consent_with_the_notice_version(c):
    o = demo(c)["GK-2077"]
    a = edit_copy(c, o)
    assert publish(c, o, a).status_code == 200
    con = _addr(c, o)["consent"]
    assert con["notice"] == gk_api.CONSENT_NOTICE and con["at"]


def test_delete_removes_directions_questions_and_rider_access_at_once(c):
    o = demo(c)["GK-2077"]
    rd = Rider(c, o)
    rd.say("Big Bazaar ke paas hoon")                 # a rider question lands in the customer's inbox
    assert inbox(c, o)
    r = c.delete(f"/api/gk/addresses/{o['address_id']}/directions", headers=owner(o))
    assert r.status_code == 200
    a = _addr(c, o)
    assert a["published"] is None and a["draft"] is None and a["inbox"] == []
    res = rd.say("Bus Depot pe hoon")                  # the rider who had it open gets no step
    assert res["action"] == "handoff_offer" and not res.get("segment_id")
    assert c.get(f"/api/gk/orders/{o['order_id']}/pack", headers=rider(o)).json().get("steps") in ([], None)


def test_delete_removes_this_addresss_cached_voices_but_not_the_shared_demo_ones(c, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(config, "ELEVENLABS_VOICE_ID", "v1")
    o = demo(c)["GK-1042"]
    own = c.post(f"/api/gk/addresses/{o['address_id']}/draft/segments", headers=owner(o),
                 json={"from_name": "Amul", "to_name": "home", "text": "Amul ke left mein peeli building, doosri manzil"}).json()
    assert publish(c, o, own["address"]).status_code == 200
    route = _addr(c, o)["published"]
    mine = [gk_api.instruction(route, s, lang)[0] for s in route["segments"] for lang in ("hi", "mr", "en")]
    shared = gk_api.instruction(demo_data.SECOND_ROUTE, demo_data.SECOND_ROUTE["segments"][0], "hi")[0]
    for t in mine + [shared]:
        voice._cache_path("v1", t, voice.TTS_LANG["hi"]).write_bytes(b"ID3")
        voice._cache_path("v1", t, "en").write_bytes(b"ID3")
    assert c.delete(f"/api/gk/addresses/{o['address_id']}/directions", headers=owner(o)).status_code == 200
    assert not any(voice._cache_path("v1", t, code).exists() for t in mine for code in ("hi", "en"))
    assert voice._cache_path("v1", shared, "hi").exists()       # other judges' demo voices are kept


def test_delete_needs_the_owner(c):
    o = demo(c)["GK-2077"]
    assert c.delete(f"/api/gk/addresses/{o['address_id']}/directions", headers=rider(o)).status_code == 403
    assert _addr(c, o)["published"]


def test_after_delete_the_customer_card_names_no_place_from_the_old_directions(c):
    o = demo(c)["GK-2077"]
    Rider(c, o).say("Bus Depot pe hoon")
    live = c.get(f"/api/gk/addresses/{o['address_id']}/live", headers=owner(o)).json()["orders"]
    assert live and live[0]["at"]
    c.delete(f"/api/gk/addresses/{o['address_id']}/directions", headers=owner(o))
    live = c.get(f"/api/gk/addresses/{o['address_id']}/live", headers=owner(o)).json()["orders"]
    assert all(x.get("at") is None and x.get("step") is None for x in live)


def test_after_a_new_save_the_card_doesnt_name_a_place_from_the_old_version(c):
    o = demo(c)["GK-2077"]
    Rider(c, o).say("Bus Depot pe hoon")
    a = edit_copy(c, o)
    assert publish(c, o, a).status_code == 200            # a new version: ids may mean other places now
    live = c.get(f"/api/gk/addresses/{o['address_id']}/live", headers=owner(o)).json()["orders"]
    assert all(x.get("at") is None for x in live)


def test_delete_leaves_no_step_in_the_riders_session_or_the_why_card(c):
    o = demo(c)["GK-2077"]
    rd = Rider(c, o)
    assert rd.say("Bus Depot pe hoon")["segment_id"] == "s1"
    c.delete(f"/api/gk/addresses/{o['address_id']}/directions", headers=owner(o))
    od = c.get(f"/api/gk/orders/{o['order_id']}", headers=rider(o)).json()
    assert "Market gali" not in str(od.get("session"))                 # no old step, transcript or why note
    assert c.get("/api/gk/demo/last-turn", params={"order": "GK-2077"}).json()["turn"] is None


def test_deleting_one_copy_keeps_the_shared_sample_listen_clips(c, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(config, "ELEVENLABS_VOICE_ID", "v1")
    o = demo(c)["GK-2077"]
    seg = demo_data.SECOND_ROUTE["segments"][0]
    readback = " ".join(x for x in [(seg.get("facing") or {}).get("hi", ""), seg["text"]["hi"]] if x)
    voice._cache_path("v1", readback, "hi").write_bytes(b"ID3")
    c.delete(f"/api/gk/addresses/{o['address_id']}/directions", headers=owner(o))
    assert voice._cache_path("v1", readback, "hi").exists()
