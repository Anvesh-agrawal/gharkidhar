"""Pre-demo check (Round 2, P0-4). Run it twice before going on stage:

    .venv/bin/python scripts/preflight.py                      # laptop only
    .venv/bin/python scripts/preflight.py https://xyz.lhr.life # also the phone tunnel

Prints OK / WARN / FAIL per check and NEVER prints a key or token. It makes a few
small paid calls (listing models, one short reply in a throwaway demo), well
under a rupee. Exit code 1 if anything FAILs.
"""
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config  # noqa: E402  (reads .env.local; values are never printed)

BASE = "http://localhost:8000"
fails = 0


def line(status: str, what: str, note: str = "") -> None:
    global fails
    fails += status == "FAIL"
    print(f"  {status:<4}  {what}{(' — ' + note) if note else ''}")


def main() -> int:
    tunnel = (sys.argv[1] if len(sys.argv) > 1 else "").rstrip("/")
    print("GharKidhar preflight\n")

    # 1. keys present (values never shown)
    for name in ("GROQ_API_KEY", "ELEVENLABS_API_KEY"):
        line("OK" if getattr(config, name) else "FAIL", f"{name} is set",
             "" if getattr(config, name) else "the app will run in rules-only / text-only mode")
    line("OK" if config.DEMO_ADMIN_CODE else "WARN", "DEMO_ADMIN_CODE is set" if config.DEMO_ADMIN_CODE else "DEMO_ADMIN_CODE is not set",
         "" if config.DEMO_ADMIN_CODE else "no fixed stage demo; you'll present from a private demo")

    with httpx.Client(timeout=20) as c:
        # 2. Groq works, and the models we use exist
        if config.GROQ_API_KEY:
            try:
                r = c.get("https://api.groq.com/openai/v1/models", headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"})
                ids = {m["id"] for m in r.json().get("data", [])} if r.status_code == 200 else set()
                line("OK" if r.status_code == 200 else "FAIL", "Groq key works", "" if r.status_code == 200 else f"HTTP {r.status_code}")
                if ids:
                    for m in (config.GROQ_CHAT_MODEL, config.GROQ_STT_MODEL):
                        line("OK" if m in ids else "FAIL", f"Groq model available: {m}")
            except httpx.HTTPError as e:
                line("FAIL", "Groq reachable", type(e).__name__)
        # 3. ElevenLabs works, the voice exists, characters left
        if config.ELEVENLABS_API_KEY:
            h = {"xi-api-key": config.ELEVENLABS_API_KEY}
            try:
                v = config.ELEVENLABS_VOICE_ID or config.ELEVENLABS_FALLBACK_VOICE_ID
                r = c.get(f"https://api.elevenlabs.io/v1/voices/{v}", headers=h)
                if r.status_code == 401:   # a restricted key may not read voice settings; speech is tested below
                    line("WARN", "ElevenLabs voice settings not readable with this key", "spoken replies are checked below")
                else:
                    line("OK" if r.status_code == 200 else "FAIL", "ElevenLabs key works and the voice exists",
                         "" if r.status_code == 200 else f"HTTP {r.status_code}")
                r = c.get("https://api.elevenlabs.io/v1/user/subscription", headers=h)
                if r.status_code == 200:
                    j = r.json()
                    left = int(j.get("character_limit", 0)) - int(j.get("character_count", 0))
                    line("OK" if left > 5000 else "WARN", "ElevenLabs characters left this month", f"{left:,}")
            except httpx.HTTPError as e:
                line("FAIL", "ElevenLabs reachable", type(e).__name__)

        # 4. the app itself
        try:
            r = c.get(f"{BASE}/api/health")
            line("OK" if r.status_code == 200 else "FAIL", "App is running on :8000")
        except httpx.HTTPError:
            line("FAIL", "App is running on :8000", "start it: .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000")
            return 1
        r = c.get(f"{BASE}/api/gk/capabilities")
        if r.status_code != 200:
            line("FAIL", "App answers API calls", f"HTTP {r.status_code}" + (" (DEMO_PASSCODE is set: unset it for the laptop demo)" if r.status_code == 401 else ""))
            return 1
        cap = r.json()
        line("OK" if cap["language_model"]["ready"] else "WARN", "Understanding: Groq + rules",
             "" if cap["language_model"]["ready"] else "rules only")
        line("OK" if cap["transcription"]["rider_ready"] else "WARN", "Rider voice input")
        line("OK" if cap["speech"]["ready"] else "WARN", "Spoken replies")

        # 5. one real turn in a throwaway private demo: time to the first reply
        with httpx.Client(base_url=BASE, timeout=40) as d:
            dr = d.get("/api/gk/demo")
            if dr.status_code != 200:
                line("FAIL", "Open a private demo", f"HTTP {dr.status_code}" + (" (rate limited: wait a minute)" if dr.status_code == 429 else ""))
                print(f"\n{fails} check(s) failed. Fix those before the demo."); return 1
            o = next(x for x in dr.json()["orders"] if x["display_id"] == "GK-2077")
            hdr = {"x-rider-token": o["rider_token"]}
            d.post(f"/api/gk/orders/{o['order_id']}/session", json={"lang": "hi", "restart": True}, headers=hdr)
            t = time.perf_counter()
            r = d.post(f"/api/gk/orders/{o['order_id']}/turn", headers=hdr,
                       data={"turn_id": "preflight", "seq": str(int(time.time() * 1000)), "text": "Shiv Mandir ke saamne hoon",
                             "want_audio": "1"})
            ms = round((time.perf_counter() - t) * 1000)
            j = r.json() if r.status_code == 200 else {}
            ok = j.get("action") == "instruct" and j.get("segment_id") == "s3"
            line("OK" if ok else "FAIL", "A rider turn picks the right saved step", j.get("engine") or f"HTTP {r.status_code}")
            line("OK" if j.get("audio_b64") else "WARN", "The reply has voice", "" if j.get("audio_b64") else "text only")
            line("OK" if ms < 2500 else "WARN", "Server time for that turn", f"{ms} ms (typed text, so no speech-to-text)")
            b = j and d.get("/api/gk/capabilities").json().get("budget", {})
            if b:
                vals = [v["left"] / v["limit"] * 100 for v in b.values()
                        if isinstance(v, dict) and v.get("limit") and v.get("left") is not None]
                if vals:
                    line("OK" if min(vals) > 25 else "WARN", "Daily budget left (a private demo's share)", f"{min(vals):.0f}%")

        # 6. the phone link
        if tunnel:
            try:
                r = c.get(f"{tunnel}/api/health")
                line("OK" if r.status_code == 200 and tunnel.startswith("https://") else "FAIL", "Phone link (HTTPS tunnel) reaches the app")
            except httpx.HTTPError as e:
                line("FAIL", "Phone link (HTTPS tunnel) reaches the app", type(e).__name__)
            if not config.TRUSTED_PROXY_HEADER:
                line("WARN", "Tunnel visitors share one set of limits",
                     "everyone through the tunnel looks like this laptop; the stage demo is exempt. "
                     "With a Cloudflare tunnel set TRUSTED_PROXY_HEADER=cf-connecting-ip")
        else:
            line("WARN", "Phone link not checked", "pass the https tunnel URL from scripts/phone_test.sh")

    print("\nAll good." if not fails else f"\n{fails} check(s) failed. Fix those before the demo.")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
