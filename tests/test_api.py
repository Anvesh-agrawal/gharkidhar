"""API tests that run offline: local file storage + fake AI/voice. No keys, no credits.
Run: .venv/bin/python -m pytest -q
"""
import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import ai, main, voice
from app.storage import LocalStore

STEPS = [
    (19.07600, 72.87770, "Station Road pe aao, Maximal ke paas"),
    (19.07650, 72.87810, "Navrang Hotel ke saamne Amul"),
    (19.07690, 72.87860, "B wing, teesri manzil"),
]


@pytest.fixture
def client(tmp_path, monkeypatch):
    store = LocalStore(tmp_path)
    monkeypatch.setattr(main.config, "CLASSIC_ENABLED", True)   # the first prototype is off by default
    monkeypatch.setattr(main, "store", store)
    monkeypatch.setattr(main, "make_store", lambda: store)

    async def fake_clean(raw, n, prev):
        return {"instruction_hi": f"स्टेप {n}: {raw}", "instruction_display": raw, "landmark": ""}

    async def fake_speak(text):
        return b"ID3fake-mp3"

    async def fake_transcribe(data, ct, provider=None):
        if len(data) < 800:
            raise voice.VoiceError("too short")
        return "main Maximal pe hoon"

    monkeypatch.setattr(ai, "clean_step", fake_clean)
    monkeypatch.setattr(voice, "speak", fake_speak)
    monkeypatch.setattr(voice, "transcribe", fake_transcribe)
    with TestClient(main.app) as c:
        c.store = store
        yield c


def make_route(c, finish=True):
    r = c.post("/api/routes", json={"customer_name": "Test", "destination_note": "Flat 302"}).json()
    h = {"x-edit-token": r["edit_token"]}
    for la, ln, t in STEPS:
        assert c.post(f"/api/routes/{r['code']}/steps", data={"lat": la, "lng": ln, "text": t}, headers=h).status_code == 200
    if finish:
        assert c.post(f"/api/routes/{r['code']}/finish", json={}, headers=h).status_code == 200
    return r["code"], h


def test_create_and_read_route(client):
    code, _ = make_route(client)
    assert len(code) == 6 and code.isdigit()
    r = client.get(f"/api/routes/{code}").json()
    assert r["finished"] is True
    assert len(r["steps"]) == 3
    assert "edit_token" not in r                      # never leaked to riders
    assert r["share_url"].endswith(f"/r/{code}")


def test_share_link_https_for_public_hosts(client):
    """BUG-012: tunnels forward plain http; public hosts must still get https links."""
    code, _ = make_route(client)
    pub = client.get(f"/api/routes/{code}", headers={"host": "abc123.lhr.life"}).json()["share_url"]
    assert pub == f"https://abc123.lhr.life/r/{code}"
    lan = client.get(f"/api/routes/{code}", headers={"host": "192.168.29.70:8000"}).json()["share_url"]
    assert lan.startswith("http://192.168.29.70:8000/")
    loc = client.get(f"/api/routes/{code}", headers={"host": "localhost:8000"}).json()["share_url"]
    assert loc.startswith("http://localhost:8000/")


def test_editing_requires_token(client):
    code, _ = make_route(client, finish=False)
    assert client.post(f"/api/routes/{code}/steps", data={"text": "x"}).status_code == 403
    assert client.post(f"/api/routes/{code}/steps", data={"text": "x"}, headers={"x-edit-token": "wrong"}).status_code == 403
    assert client.post(f"/api/routes/{code}/finish", json={}).status_code == 403


def test_empty_step_rejected(client):
    r = client.post("/api/routes", json={}).json()
    res = client.post(f"/api/routes/{r['code']}/steps", data={"text": "  "}, headers={"x-edit-token": r["edit_token"]})
    assert res.status_code == 422


def test_cannot_finish_without_steps(client):
    r = client.post("/api/routes", json={}).json()
    assert client.post(f"/api/routes/{r['code']}/finish", json={}, headers={"x-edit-token": r["edit_token"]}).status_code == 422


def test_photo_upload_and_serving(client):
    r = client.post("/api/routes", json={}).json()
    h = {"x-edit-token": r["edit_token"]}
    s = client.post(f"/api/routes/{r['code']}/steps", data={"text": "gate", "lat": 19.0, "lng": 72.0},
                    files={"photo": ("p.jpg", b"\xff\xd8\xff fake jpeg", "image/jpeg")}, headers=h).json()
    assert s["photo_url"]
    # non-images are refused
    bad = client.post(f"/api/routes/{r['code']}/steps", data={"text": "x"},
                      files={"photo": ("p.txt", b"hello", "text/plain")}, headers=h)
    assert bad.status_code == 415


def test_delete_and_edit_step(client):
    code, h = make_route(client, finish=False)
    steps = client.get(f"/api/routes/{code}").json()["steps"]
    e = client.patch(f"/api/routes/{code}/steps/{steps[0]['id']}", json={"instruction_display": "Edited"}, headers=h)
    assert e.json()["instruction_display"] == "Edited"
    assert client.delete(f"/api/routes/{code}/steps/{steps[1]['id']}", headers=h).status_code == 200
    assert len(client.get(f"/api/routes/{code}").json()["steps"]) == 2


def test_bad_and_unknown_codes(client):
    assert client.get("/api/routes/abc").status_code == 404
    assert client.get("/api/routes/12345").status_code == 404
    assert client.get("/api/routes/999999").status_code == 404


def test_expired_code(client):
    code, _ = make_route(client)
    p = client.store.root / "routes" / f"{code}.json"
    data = json.loads(p.read_text())
    data["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    p.write_text(json.dumps(data))
    assert client.get(f"/api/routes/{code}").status_code == 410


def test_ask_uses_gps_and_falls_back_when_ai_down(client, monkeypatch):
    code, _ = make_route(client)

    async def broken_chat(*a, **k):
        raise ai.AIError("Groq down")

    monkeypatch.setattr(ai, "_chat", broken_chat)
    # Rider standing at step 1 -> next is step 2, read straight from the recorded route
    r = client.post("/api/ask", data={"code": code, "question": "ab kidhar?", "lat": 19.07600, "lng": 72.87770}).json()
    assert r["source"] == "fallback"
    assert r["step"] == 2
    assert r["position"]["next_step"] == 2
    assert r["audio_b64"]  # voice still returned


def test_ask_by_voice(client, monkeypatch):
    code, _ = make_route(client)

    async def fake_chat(system, user, temperature=0.2):
        assert "Maximal" in user
        return {"speak": "सीधे आगे जाइए, Navrang Hotel दिखेगा।", "display": "Seedhe aage jaiye", "step": 2}

    monkeypatch.setattr(ai, "_chat", fake_chat)
    r = client.post("/api/ask", data={"code": code, "want_audio": "0"},
                    files={"audio": ("q.webm", b"x" * 2000, "audio/webm")}).json()
    assert r["question"] == "main Maximal pe hoon"
    assert r["source"] == "ai" and r["step"] == 2
    assert r["audio_b64"] is None


def test_ask_rejects_short_audio_and_empty_question(client):
    code, _ = make_route(client)
    assert client.post("/api/ask", data={"code": code}, files={"audio": ("q.webm", b"x" * 10, "audio/webm")}).status_code == 422
    assert client.post("/api/ask", data={"code": code, "question": ""}).status_code == 422


def test_roman_reply_triggers_retry_then_fallback(client, monkeypatch):
    """BUG-003: a Roman-script 'speak' must not be sent to the Hindi voice."""
    code, _ = make_route(client)
    calls = []

    async def roman_chat(system, user, temperature=0.2):
        calls.append(1)
        return {"speak": "Navrang Hotel ke aage jaiye।", "display": "x", "step": 2}

    monkeypatch.setattr(ai, "_chat", roman_chat)
    r = client.post("/api/ask", data={"code": code, "question": "kidhar?", "want_audio": "0"}).json()
    assert len(calls) == 2            # retried once
    assert r["source"] == "fallback"  # then used the recorded Devanagari step


def test_step_audio(client):
    code, _ = make_route(client)
    sid = client.get(f"/api/routes/{code}").json()["steps"][0]["id"]
    a = client.get(f"/api/routes/{code}/steps/{sid}/audio")
    assert a.status_code == 200 and a.headers["content-type"] == "audio/mpeg"


def test_transcribe_for_review_needs_token(client):
    """BUG-014: customer sees the transcript and can fix names before saving."""
    r = client.post("/api/routes", json={}).json()
    audio = {"audio": ("n.webm", b"x" * 2000, "audio/webm")}
    assert client.post(f"/api/routes/{r['code']}/transcribe", files=audio).status_code == 403
    ok = client.post(f"/api/routes/{r['code']}/transcribe", files=audio, headers={"x-edit-token": r["edit_token"]})
    assert ok.status_code == 200 and ok.json()["text"] == "main Maximal pe hoon"


def test_edit_step_text_recleans(client):
    code, h = make_route(client, finish=False)
    sid = client.get(f"/api/routes/{code}").json()["steps"][0]["id"]
    st = client.patch(f"/api/routes/{code}/steps/{sid}", json={"text": "Riddhi Siddhi Tower se andar aa jao"}, headers=h).json()
    assert st["raw_text"] == "Riddhi Siddhi Tower se andar aa jao"
    assert st["instruction_display"] == "Riddhi Siddhi Tower se andar aa jao"   # re-cleaned by (fake) AI
    assert "स्टेप 1" in st["instruction_hi"]
    assert client.patch(f"/api/routes/{code}/steps/{sid}", json={"text": "x"}).status_code == 403
