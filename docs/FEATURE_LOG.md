# Feature Logbook

What each feature is for, how far it has been built, and how well it performs.
Update this file whenever a feature is added or changed.

**Status levels:** 🟢 Done & tested · 🟡 Works, with known limits · 🔴 Not built yet
**Last updated:** 2026-11-29 · Phases 0–3 complete

---

## Summary

| ID | Feature | Status | Tested how |
|---|---|---|---|
| F-01 | Project setup (FastAPI + plain HTML pages) | 🟢 | Server runs, all pages load |
| F-02 | Route storage on Supabase (JSON per route + photo bucket) | 🟢 | Live Supabase + offline tests |
| F-03 | 6-digit share codes, edit token, expiry | 🟢 | Offline tests (403 / 404 / 410) |
| F-04 | Customer records a step (GPS + voice/text + photo) | 🟢 | Browser test + live API |
| F-05 | AI cleans voice notes into Hindi + Hinglish steps | 🟡 | Live Groq, 8 real notes |
| F-06 | Speech-to-text in Hindi (Scribe for steps, Whisper for questions) | 🟡 | Live: 6 clips compared; real phone: names misheard once (BUG-014) |
| F-07 | Rider position on route (GPS → which step) | 🟢 | 8 unit tests |
| F-08 | Rider asks a question → AI answer | 🟢 | Live: 8 questions, all correct step |
| F-09 | Hindi voice replies (ElevenLabs) + fallbacks | 🟡 | Live; real-phone playback not tested |
| F-10 | Customer recording page | 🟢 | Browser test (mobile size) |
| F-11 | Rider guide page (map, steps, mic, quick questions) | 🟢 | Browser test (mobile size) |
| F-12 | Demo GPS mode (tap map to move) | 🟢 | Browser test |
| F-13 | Share link + WhatsApp share | 🟢 | Browser test |
| F-14 | Offline test suite | 🟢 | 33 tests pass in 0.4 s |
| F-16 | Phone testing over HTTPS (tunnel + QR) | 🟢 | Full flow through public https link |
| F-17 | Check the transcript before saving a step | 🟢 | Browser test with real Hindi audio |
| F-18 | ✏️ Edit a saved step (AI re-cleans it) | 🟢 | Browser test + offline test |
| F-19 | Warm mic (no cut-off first word) | 🟡 | Logic tested; needs real-phone check |
| F-15 | ElevenLabs voice agent (phone-call style) | 🔴 | Phase 4 |

---

## F-01 · Project setup
- **Why:** The team works in Python. FastAPI gives a fast async API with automatic docs at `/docs`.
- **Built:** `app/` (Python backend), `static/` (3 pages: plain HTML/CSS/JS, no build step), `tests/`.
- **Why plain HTML instead of React:** No build tools, which is less to break in a hackathon. The JS that remains is only for things the browser alone can do: mic, camera, GPS, map.
- **Efficiency:** Server starts in about 1 s. Pages are around 30 KB total, plus Leaflet from a CDN.

## F-02 · Route storage
- **Why:** Routes, steps and photos must survive restarts and be reachable from any phone.
- **Built:** Each route is one JSON file at `route-data/routes/<code>.json` (private bucket). Photos go to `route-photos/<code>/<step>.jpg` (public bucket). Buckets are created automatically on startup.
- **Why JSON files, not database tables:** The Supabase secret key can't create tables (no SQL access), and a route is always read and written as a whole. This needs zero setup in the Supabase dashboard.
- **Fallback:** If Supabase is unreachable at startup, the app switches to `./data/` on disk, so the demo still runs. `STORAGE_BACKEND=local` forces this.
- **Efficiency:** Read about 150 ms, write about 250 ms (Supabase Mumbai region). Each step-add does a read and a write.
- **Limits:** Two people editing the same route at the same moment could overwrite each other. A per-route lock prevents this within one server, but not across several servers. That's fine for the prototype; move to Postgres tables for production.

## F-03 · Share codes, edit token, expiry
- **Why:** The rider needs something short to type. Only the customer should be able to change their route. Old codes shouldn't expose someone's home forever.
- **Built:** A random 6-digit code (cryptographically random, checked to be unique). The secret `edit_token` is given only to the creator, kept in their browser's localStorage, and required for every change. It's never shown to riders. Codes expire after `ROUTE_CODE_EXPIRY_HOURS` (24 h), and the timer restarts when the route is finished.
- **Efficiency:** Instant.
- **Limits:** There's only one in a million chance of guessing a code, but nothing limits repeated guessing. Add rate limiting before a public launch.

## F-04 · Customer records a step
- **Why:** This is the core input. Each turn on the way home is a step with a GPS point, a spoken or typed direction, and an optional photo.
- **Built:** Tap-to-record mic (tap to start, tap to stop; more reliable on phones than press-and-hold), a text box as an alternative, and a camera photo. Photos are compressed in the browser to about 1280 px / 200 KB before upload. Steps can be listened to, deleted, or edited via the API.
- **Efficiency:** About 1.5–2.1 s per step (typed text through Groq). Voice adds about 0.2–0.7 s.

## F-05 · AI step cleanup (Groq `openai/gpt-oss-120b`)
- **Why:** People ramble ("haan toh yahan se na…"). Riders need one short, clear sentence.
- **Built:** Returns `instruction_hi` (Devanagari, for the voice), `instruction_display` (Roman Hinglish, for the screen) and `landmark`. It checks that the Hindi really is Devanagari, retries once, and falls back to the customer's own words.
- **Model choice:** Tested `gpt-oss-120b`, `gpt-oss-20b` and `qwen3.8-27b`. All reached 4/4 Devanagari with the final prompt. `gpt-oss-120b` was the most accurate and concise, at about 0.7 s.
- **Limits 🟡:** It occasionally rephrases slightly. Spatial words (saamne/aage) are now protected in the prompt (BUG-005). Customers can edit a step's text through the API, but the page has no edit button yet.

## F-06 · Speech-to-text
- **Why:** Voice-first for both customer and rider.
- **Built:** Groq `whisper-large-v3` with `language=hi` (free, saves ElevenLabs credits). Set `STT_PROVIDER=elevenlabs` to use Scribe, which keeps English words like "Amul" in Roman letters slightly better.
- **Efficiency:** About 0.2 s for typed text (skipped) and about 0.7 s for a 3-second clip.
- **Limits 🟡:** Only MP3 uploads were tested live. Chrome (webm) and iPhone (m4a) recordings use the matching file extension (BUG-004), but have **not been tested on a real phone yet**. Whisper writes landmarks in Devanagari ("नावरांग होटेल"), but the AI still matched them to "Navrang Hotel".

### F-06 update (2026-11-29): which engine where
Compared on "Riddhi Siddhi Tower…", "Shree Ganesh Apartment… Laxmi Kirana…", in 2 voices:

| Engine | Names right | Speed | Cost |
|---|---|---|---|
| Groq Whisper v3 | Riddhi Siddhi ✓, Ganesh ✗ (गनेश), Laxmi ✗ (लक्समी) | ~0.6–0.9 s | Free |
| Groq Whisper turbo | Similar to v3, slightly worse | ~0.5 s | Free |
| **ElevenLabs Scribe** | **All correct**, keeps "Tower"/"apartment" in English | ~0.6–0.8 s | ElevenLabs credits |

Decision: **Scribe for customer steps** (saved forever) and **Whisper for rider questions** (fast and free). Either falls back to the other.

## F-17 · Check the transcript before saving
- **Why:** A wrong landmark name sends the rider to the wrong place (BUG-014). The customer knows their own landmarks, so they're the best person to fix it.
- **Built:** Tap mic, speak, tap stop. The text appears **in the text box** with the hint "Check karo — naam galat ho to theek karo". The customer edits if needed, then saves. Text from Wispr Flow or keyboard dictation works the same way.
- **Efficiency:** One speech-to-text call per recording (previously the save also re-ran it), about 0.7 s.

## F-18 · Edit a saved step
- **Why:** Fix a step without deleting it and re-recording it.
- **Built:** ✏️ opens the step's original text inline. Saving re-runs the AI cleanup (Hindi + Hinglish + landmark). API: `PATCH /api/routes/{code}/steps/{id}` with `{"text": …}`.

## F-19 · Warm mic
- **Why:** The first word was cut off while the phone's mic was still switching on.
- **Built:** The mic stays open between recordings on both pages and is released when the page is hidden or closed. "Speak now" only shows once recording has really started.
- **Limit:** The phone shows its "mic in use" indicator while the page is open. Not yet checked on a real phone.

## F-07 · Rider position on route
- **Why:** "Where should I go now?" needs to know where the rider is. Doing this in code is exact and free, so the AI doesn't have to guess.
- **Built:** Finds the closest route segment and works out the next step. It detects **arrived** (within 20 m of the door), **off route** (more than 150 m from the line) and **before the start**, and gives the compass direction to the next step.
- **Efficiency:** Under 1 ms. 8 unit tests.

## F-08 · Rider Q&A
- **Why:** The heart of the app. It answers instead of the customer having to pick up the phone.
- **Built:** Sends the route (Devanagari + Hinglish), the GPS summary, the last 3 questions and answers, and the question to Groq, and gets back `speak` (Devanagari), `display` (Hinglish) and `step`. If the rider names a landmark, that overrides GPS. Unknown places get an honest "I don't know that, which of these can you see?". If the AI is down, it reads the next recorded step based on GPS.
- **Efficiency:** AI 0.35–1.2 s. Total with voice reply 1.0–2.1 s.
- **Accuracy (live test):** 8/8 questions pointed to the correct step, including "unknown place" and "arrived".

## F-09 · Hindi voice replies
- **Why:** The rider is on a bike and can't read the screen.
- **Built:** ElevenLabs `eleven_flash_v2_5` with `language_code=hi`. Audio is cached on disk, so replaying a step costs no credits. If your chosen voice is blocked on the free plan, it switches to a default voice (BUG-002). If ElevenLabs fails completely, the phone's built-in Hindi voice speaks instead. `TTS_PROVIDER=browser` saves credits during development.
- **Efficiency:** About 0.5–1.0 s per reply.
- **Limits 🟡:** iPhone audio unlocking (BUG-008) is designed in but **not tested on a real iPhone**.

## F-10 / F-11 · Pages
- **Customer** `/record`: start form, then map + mic + text + photo + step list, then a big code + link + WhatsApp. The draft survives a page refresh (localStorage).
- **Rider** `/r/<code>`: big answer card at the top, map with numbered steps, quick-question buttons, full step list with photos and 🔊, and a sticky mic + text box at the bottom.
- **Design:** Mobile-first, Hindi + English labels, dark mode supported, large tap targets.

## F-12 · Demo GPS
**How to use (rider page):** tap **Use demo GPS**. The blue dot jumps about 50 m before step 1 and the old answer clears. **Tap anywhere on the map** to move the dot, then ask a question. Tap **Use real GPS** to go back.

- **Why:** Stage demos happen indoors, and laptops have no GPS.
- **Built:** Switches on automatically when GPS is unavailable or not allowed, or with the toggle. Tapping the map moves "you". On the rider page it starts about 50 m before step 1 (BUG-009).

## F-14 · Tests
- `tests/test_geo.py`: 8 tests for position on the route.
- `tests/test_api.py`: 13 tests covering create, permissions, photos, edit/delete, bad codes, expiry, AI-down fallback, voice question, Roman-script retry and step audio.
- All offline: no keys, no credits. Run `.venv/bin/python -m pytest -q`.

## F-16 · Phone testing over HTTPS
- **Why:** Phones only allow mic and GPS on `https://` (BUG-007), and the laptop server is plain http.
- **Built:** `scripts/phone_test.sh` starts the server if needed, opens a free **localhost.run** tunnel over `ssh` (nothing to install, no account), and prints the https link plus a QR code in the terminal. Share links come out as `https://` through the tunnel (BUG-012).
- **Tested (2026-11-29):** Through the public link, a route was created, a photo step uploaded, the route finished, and typed and spoken questions answered (0.9–1.9 s). In a browser the page reported a secure context with mic and GPS available.
- **Limits:**
  - The link is **public** while the tunnel runs; anyone with it can use your API credits. Stop it after testing.
  - The free domain **changes** each time the tunnel restarts (and sometimes on its own), so the QR code has to be regenerated.
  - Tunnel speed varies. For the real demo, prefer deploying or a paid stable domain.

### Real-phone checklist (tick off on your phone)
- [ ] Android Chrome: mic records a step and the Hindi text appears (webm, BUG-004)
- [ ] iPhone Safari: mic records a step (m4a, BUG-004)
- [ ] Real GPS chip shows "GPS ±X m" when outdoors
- [ ] Photo from the phone camera uploads and shows in the step list
- [ ] Rider: answer is **heard** automatically after asking (iPhone: BUG-008)
- [ ] 🔊 on a step plays the voice
- [ ] WhatsApp share opens with the https link

---

## Not built yet / next ideas
- **Phase 4:** ElevenLabs voice agent (F-15).
- A button on the page to edit a step's text (the API exists).
- Re-recording a step's photo.
- Rate limiting on code lookups.
- Checking a real phone over HTTPS (ngrok or deploy), since GPS and mic need HTTPS on phones.
