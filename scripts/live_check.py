"""Live provider check for GharKidhar (spends a little Groq + ElevenLabs credit).

Runs against a RUNNING server (default http://localhost:8000):
  1. Customer: ElevenLabs speaks the demo script -> /transcribe (Scribe) -> Groq draft
     -> spoken-style correction "Teesra nahi, chautha ghar" -> confirm -> publish.
  2. Rider: each test sentence is synthesised by ElevenLabs (a synthetic voice, NOT a
     human), optionally mixed with noise, and sent as audio to /turn, so every turn
     goes through real speech-to-text -> Groq -> route decision -> ElevenLabs speech.
Results are written to docs/live_results.md.

  .venv/bin/python scripts/live_check.py [--base URL] [--pause 7]
"""
import argparse
import array
import asyncio
import io
import random
import sys
import time
import uuid
import wave
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from app import config  # noqa: E402
from app.demo_data import DEMO_SCRIPT  # noqa: E402

RAILWAY_CASES = [
    # (label, lang, utterance, noise_snr_db or None, expect)  expect = (action, segment) ; segment None = no direction
    ("East Gate", "hi", "East Gate pe hoon.", None, ("instruct", "s1")),
    ("ack", "hi", "Haan, samjha.", None, ("ack", "s1")),
    ("repeat", "hi", "Phir se bolo.", None, ("repeat", "s1")),
    ("correction", "hi", "East Gate nahi, Amul ke saamne hoon.", None, ("instruct", "s3")),
    ("arrived", "hi", "Pahunch gaya.", None, ("arrived", None)),
    ("already at Amul", "hi", "Main already Amul ke saamne hoon.", None, ("instruct", "s3")),
    ("destination only", "hi", "Mujhe Amul jaana hai.", None, ("clarify", None)),
    ("negated", "hi", "Amul dikh nahi raha.", None, ("clarify", None)),
    ("vague", "hi", "Station ke paas hoon.", None, ("clarify", None)),
    ("paraphrase", "hi", "Bhai main woh Amul wali dukaan ke bilkul saamne khada hoon.", None, ("instruct", "s3")),
    ("Marathi", "mr", "मी अमूलच्या समोर उभा आहे.", None, ("instruct", "s3")),
    ("English", "en", "I'm standing at the East Gate of the station.", None, ("instruct", "s1")),
    ("flyover closed", "hi", "Flyover band hai.", None, ("handoff_offer", "None")),
    ("noisy correction", "hi", "East Gate nahi, Amul ke saamne hoon.", 3, ("instruct|clarify", "s3|None")),
]
SECOND_CASES = [
    ("duplicate Apollo", "hi", "Apollo Medical ke saamne hoon.", None, ("clarify", None)),
    ("which Apollo", "hi", "School ke bagal wala.", None, ("instruct", "s4")),
    ("bus depot", "hi", "Bus depot pe khada hoon.", None, ("instruct", "s1")),
    ("lane closed", "hi", "Market gali band hai.", None, ("instruct", "s5")),
    ("other route's landmark", "hi", "Amul ke saamne hoon.", None, ("clarify|handoff_offer|offer_choices", None)),
]
RESTART_BEFORE = {"already at Amul", "flyover closed", "noisy correction", "Marathi", "English", "paraphrase", "destination only", "vague", "negated"}


async def tts_pcm(c: httpx.AsyncClient, text: str, lang: str) -> bytes:
    r = await c.post(f"https://api.elevenlabs.io/v1/text-to-speech/{config.ELEVENLABS_FALLBACK_VOICE_ID}",
                     params={"output_format": "pcm_16000"}, headers={"xi-api-key": config.ELEVENLABS_API_KEY},
                     json={"text": text, "model_id": config.ELEVENLABS_TTS_MODEL, "language_code": "en" if lang == "en" else "hi"})
    r.raise_for_status()
    return r.content


def to_wav(pcm: bytes, snr_db=None) -> bytes:
    a = array.array("h"); a.frombytes(pcm[: len(pcm) // 2 * 2])
    if snr_db is not None:
        # Broadband noise + a low rumble (passing train) at the given signal-to-noise ratio.
        sig = (sum(x * x for x in a) / max(1, len(a))) ** 0.5
        n_rms = sig / (10 ** (snr_db / 20))
        rnd = random.Random(7)
        import math
        for i in range(len(a)):
            v = a[i] + rnd.gauss(0, n_rms * 0.7) + n_rms * 0.7 * math.sin(i / 16000 * 2 * math.pi * 70)
            a[i] = max(-32768, min(32767, int(v)))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(a.tobytes())
    return buf.getvalue()


def dur(wav: bytes) -> str:
    """Length in ms of a 16 kHz mono 16-bit WAV (the app requires it since Round 2)."""
    return str(round((len(wav) - 44) / 32))


def ok(expect, res):
    acts, segs = expect[0].split("|"), [None if x == "None" else x for x in str(expect[1]).split("|")]
    return res.get("action") in acts and res.get("segment_id") in segs


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--pause", type=float, default=7.0, help="seconds between Groq calls (free tier: 8k tokens/min)")
    args = ap.parse_args()
    B = args.base
    rows, lines = [], []
    async with httpx.AsyncClient(timeout=90) as c:
        cap = (await c.get(f"{B}/api/gk/capabilities")).json()
        lines.append(f"Providers: customer STT `{cap['transcription']['customer']}`, rider STT `{cap['transcription']['rider']}`, "
                     f"language model `{cap['language_model']['model']}`, TTS `{cap['speech']['model']}`, storage `{cap['storage']['backend']}`.")
        demo = (await c.post(f"{B}/api/gk/demo/reset")).json()
        o = {x.get("display_id") or x["order_id"]: x for x in demo["orders"]}
        A, Bo = o["GK-1042"], o["GK-2077"]
        H = {"x-owner-token": A["owner_token"]}
        aid = A["address_id"]

        # ---- customer: speak the script, transcribe, draft, correct, publish
        t = time.perf_counter()
        wav = to_wav(await tts_pcm(c, DEMO_SCRIPT, "hi"))
        tr = (await c.post(f"{B}/api/gk/addresses/{aid}/transcribe", headers=H,
                           files={"audio": ("s.wav", wav, "audio/wav")}, data={"lang": "hi", "duration_ms": dur(wav)})).json()
        lines.append(f"\n**Customer recording → Scribe** ({tr.get('ms')} ms): {tr.get('text')}")
        await asyncio.sleep(args.pause)
        d = (await c.post(f"{B}/api/gk/addresses/{aid}/draft", headers=H, json={"text": tr["text"]})).json()
        if not d.get("ok"):
            print("Draft failed:", d); return
        segs = d["address"]["draft"]["segments"]
        lines.append(f"**Groq draft** ({d.get('ms')} ms): " + " | ".join(f"{s['id']} {s['from']}→{s['to']}: {(s.get('facing') or {}).get('hi_latn', '')} {s['text']['hi_latn']}" for s in segs))
        wav = to_wav(await tts_pcm(c, "Teesra nahi, chautha ghar.", "hi"))
        fix_text = (await c.post(f"{B}/api/gk/addresses/{aid}/transcribe", headers=H, files={"audio": ("f.wav", wav, "audio/wav")}, data={"duration_ms": dur(wav)})).json()["text"]
        cr = (await c.post(f"{B}/api/gk/addresses/{aid}/draft/correct", headers=H, json={"text": fix_text, "version": d["address"]["draft"]["version"]})).json()
        lines.append(f"**Spoken correction** heard as “{fix_text}” → {'pending on ' + cr['pending']['segment_id'] + ': ' + cr['pending']['after']['hi_latn'] if cr.get('ok') else 'NOT APPLIED: ' + str(cr.get('error'))}")
        if cr.get("ok"):
            a = (await c.post(f"{B}/api/gk/addresses/{aid}/draft/pending/{cr['pending']['id']}", headers=H,
                              json={"action": "confirm", "version": cr["address"]["draft"]["version"]})).json()["address"]
        else:
            a = cr["address"]
        for s in a["draft"]["segments"]:
            if not s.get("confirmed", True):
                a = (await c.post(f"{B}/api/gk/addresses/{aid}/draft/segments/{s['id']}/ok", headers=H, json={"version": a["draft"]["version"]})).json()["address"]
        await asyncio.sleep(args.pause)
        p = await c.post(f"{B}/api/gk/addresses/{aid}/publish", headers=H, json={"version": a["draft"]["version"]})
        lines.append(f"**Published** rev {p.json()['address']['rev'] if p.status_code == 200 else p.text}")

        async def run(order, cases, title):
            RH = {"x-rider-token": order["rider_token"]}
            lines.append(f"\n### {title}\n\n| case | lang | heard (STT) | engine | action | step | expected | ok | STT ms | decide ms | TTS+save ms | server ms |\n|---|---|---|---|---|---|---|---|---|---|---|---|")
            lang_now = None
            for label, lang, utt, snr, expect in cases:
                if label in RESTART_BEFORE or lang != lang_now or lang_now is None:
                    await c.post(f"{B}/api/gk/orders/{order['order_id']}/session", headers=RH, json={"lang": lang, "restart": True})
                    lang_now = lang
                    if label == "flyover closed":
                        await c.post(f"{B}/api/gk/orders/{order['order_id']}/turn", headers=RH,
                                     data={"turn_id": uuid.uuid4().hex, "seq": int(time.time() * 1000), "text": "East Gate pe hoon", "want_audio": "0"})
                        await asyncio.sleep(args.pause)
                wav = to_wav(await tts_pcm(c, utt, lang), snr)
                res = (await c.post(f"{B}/api/gk/orders/{order['order_id']}/turn", headers=RH,
                                    data={"turn_id": uuid.uuid4().hex, "seq": int(time.time() * 1000), "lang": lang, "duration_ms": dur(wav)},
                                    files={"audio": ("q.wav", wav, "audio/wav")})).json()
                tm = res.get("timing_ms", {})
                good = ok(expect, res)
                rows.append((title, label, good, tm.get("server_total")))
                lines.append(f"| {label}{' (noise ' + str(snr) + ' dB)' if snr is not None else ''} | {lang} | {res.get('transcript', '')} | {res.get('engine', '')} | "
                             f"{res.get('action')} | {res.get('segment_id')} | {expect[0]} {expect[1]} | {'Pass' if good else 'FAIL'} | "
                             f"{tm.get('stt', '')} | {tm.get('interpret_and_decide', '')} | {tm.get('tts', '')} | {tm.get('server_total', '')} |")
                print(label, "->", res.get("action"), res.get("segment_id"), "|", res.get("transcript"), "|", "OK" if good else "MISMATCH")
                await asyncio.sleep(args.pause)

        await run(A, RAILWAY_CASES, "Order GK-1042 (railway route, recorded + corrected above)")
        await run(Bo, SECOND_CASES, "Order GK-2077 (second route: duplicate shop, blocked lane)")

    passed = sum(1 for r in rows if r[2])
    times = sorted(r[3] for r in rows if r[3])
    med = times[len(times) // 2] if times else None
    lines.insert(0, f"# Live provider check\n\nRun: {time.strftime('%Y-%m-%d %H:%M')}. Rider audio is **ElevenLabs-synthesised speech** (not a human voice); "
                    f"noise is synthetic broadband + 70 Hz rumble.\n\n**{passed}/{len(rows)} turns matched the expected decision.** "
                    f"Server time per voice turn (STT + decide + TTS + save): median {med} ms, max {times[-1] if times else None} ms "
                    f"(add network + playback start on the phone).\n")
    out = ROOT / "docs" / "live_results.md"
    out.write_text("\n".join(lines) + "\n", "utf-8")
    print(f"\n{passed}/{len(rows)} ok; median server {med} ms -> {out}")


if __name__ == "__main__":
    asyncio.run(main())
