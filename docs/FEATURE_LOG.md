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

---

# GharKidhar upgrade (2026-11-30)

Same app, same providers (Scribe, Whisper, Groq `gpt-oss-120b`, ElevenLabs flash, Supabase), no new Python packages. New code lives in `app/lang.py`, `app/phrases.py`, `app/rider_rules.py`, `app/resolver.py`, `app/drafting.py`, `app/interpret.py`, `app/gk_api.py`, `app/demo_data.py` and `static/gk/`. Verification details are in [VERIFICATION.md](VERIFICATION.md).

## F-20 · Route as landmarks + confirmed segments
- **Why:** The old GPS-step route lost the East Gate part and couldn't say "start at Amul". Riders describe what they **see**, so the route has to be keyed by landmarks.
- **Level:** Working.
  - A landmark has a name, aliases, a distinguishing feature and a side.
  - A segment has a start, a move, an optional facing, the next landmark or home, the customer's exact words, and an optional "alternate for" link.
  - Places with the same name get separate IDs.
  - Gaps are computed and shown as questions.
- **Efficiency:** Groq extraction takes 1.2–4.3 s per recording. The checks run in under 1 ms.

## F-21 · Draft → check → correct → publish
- **Why:** The owner must hear what riders will hear and fix one detail without re-recording.
- **Level:** Working.
  - Spoken or typed corrections become **pending** in their own row.
  - Publishing is blocked until each pending change is confirmed or discarded.
  - Publishing creates a new revision; riders keep the old one until then.
  - Version numbers stop two tabs overwriting each other.
  - "Answer this gap" works by voice or by typing.
  - Manual step entry works with no AI at all.
- **Efficiency:** Number and left/right fixes use rules (instant). Other fixes use Groq (≈1 s). Publish includes the Marathi/English translation (≈2–4 s).

## F-22 · Rider meaning (Groq) with a negation guard (rules)
- **Why:** Paraphrases, Marathi and mixed scripts need a language model. A dropped or ignored "nahi" must never send someone the wrong way.
- **Level:** Working, 19/19 live audio cases.
  - The model's landmark IDs are checked against this order's route.
  - If the model and the rules disagree about a negated place, the rider is asked which one.
  - If several shops share a name, the rider must say the distinguishing feature.
  - The offline rules cover the whole rider table with no network.
- **Efficiency:** Groq takes 0.4–2.1 s. The rules take under 1 ms.

## F-23 · Deterministic next step (`resolver.py`)
- **Why:** Spec: the model proposes, code decides. Never invent a link, cross the tracks, or reverse left and right.
- **Level:** Working.
  - Actions: instruct, clarify, offer choices (after 2 unclear answers), handoff offer, ack, repeat, arrived.
  - Blocked roads use the customer's alternate only from the rider's confirmed position.
  - Facing is always said before left/right.

## F-24 · Turn IDs, interruption, retries
- **Why:** A correction must never be talked over by an older reply.
- **Level:** Working, checked in the browser.
  - Each turn carries a browser-made `turn_id` and an increasing `seq`.
  - A resent turn returns the stored answer.
  - A late reply from an older turn is ignored by the server and dropped by the page.
  - A mic tap stops playback immediately.
  - The session is saved on the server, so a refresh restores the last step or the open question.
- **Not verified:** offline/reconnect on a real phone.

## F-25 · Voice in four ways of speaking
- **Why:** Mumbai riders speak Hindi, Marathi, English and Hinglish.
- **Level:**
  - Speech-to-text gets the rider's chosen language (Whisper `hi`/`mr`/`en`, Scribe `hin`/`mar`/`eng`), once per turn.
  - Replies use the chosen language; changing it re-says the current step.
  - Marathi is spoken through flash v2.5 in Hindi mode, which doesn't support `mr` (checked by transcribing the audio back).
  - Templates for questions and handoffs are written by hand in all three languages.
- **Efficiency:** Speech ≈ 0.3–0.5 s, cached on disk.

## F-26 · Demo host + embedded customer and rider views
- **Why:** Shows the product as a component a host app embeds. A judge can try both roles without installing anything.
- **Level:** Working.
  - `/` is the fictional host (Dabba Express). It hands out credentials in the URL `#`, scoped to one address or one order.
  - The views are `/embed/customer` and `/embed/rider`.
  - Desktop shows both side by side; phones get a role switch.
  - "Reset demo" restores the starting state.

## F-27 · Route sketch
- **Why:** A rider outside a station needs a picture of the detour.
- **Level:**
  - **Railway route:** sides, double rails, flyover, a "You" marker and the active segment, all drawn from the same state as the spoken step.
  - **Any other route:** a list drawn only from confirmed segments.
  - A text version is provided for screen readers.

## F-28 · Signals for a future pilot
- `GET /api/gk/orders/{id}/metrics`: completed guidance, handoffs with reason, turns, interruptions, guidance time.
- These are signals only. The 30% call-reduction figure is a **target**, not a result.

## F-29 · Live check script
- `scripts/live_check.py` speaks every case with ElevenLabs, optionally adds noise, sends it through the real pipeline, and writes `docs/live_results.md`.
- It respects the free Groq tier with a `--pause` between calls.
- Result: **19/19** decisions correct; median server time 1.70 s.

### F-27 update (2026-11-30): map-style route card
- **Why:** The user wanted the sketch to look like a delivery-app map (a dark card with a dashed route and a rider dot) and to roughly match reality at the key points. They asked for no real map tiles.
- **Level:** Working (`drawSketch()` in `static/gk/rider.html`, drawn as SVG with no map service).
  - Faint street grid.
  - Thick railway band through the bridge point.
  - Dashed lime route from the rider's confirmed place to Home, with the part already passed dimmed.
  - Closed lane in amber with a "closed" label.
  - Rider dot with a ring and Home as a white dot.
  - "~N min · D m" chip (straight-line distance × 1.25, at about 200 m/min on a bike).
- **Key-point positions:**
  - Landmarks, segment `via_point`s and the home position are optional fields.
  - Demo addresses suggest real-street positions around a Mumbai station (`suggest_positions()`, marked `pin_source: suggested`).
  - Routes without positions get an automatic layout and a "layout only" note.
  - The track crossing is drawn as a straight line through the bridge point.
- **Display only:** the map never decides anything. Directions still come from the confirmed steps.
- **Not built:** the customer placing pins themselves (needs a real map to place them on).

## F-30 · Visual redesign: light logistics-app style (2026-11-30)
- **Why:** The user asked for the look of a logistics / package-tracking mobile app concept on Dribbble (Ronas IT): pale grey canvas, white rounded cards, near-black primary actions, one warm orange accent, Inter type, status tags, a floating dark bottom bar.
- **Level:** Done for all three views. Restyled only; no behaviour changed.
  - **Design tokens** (`static/gk/gk.css`): canvas `#F2F2F5`, cards `#FFF` with radius 22, ink `#17171A`, accent orange `#E0862F`. Tags are dark (step), orange (question), green (saved/arrived) and red (contact). Dark mode is kept.
  - **Rider:**
    - header with avatar, order and language switch;
    - the current step in its own card with a tag;
    - map card in the reference's light style: white streets, grey rail band, solid black route ahead, dashed grey route behind, ring dot for the rider, orange rounded-square Home pin, white ETA chip;
    - progress row "First place —●— Home" with an orange knob;
    - "Earlier turns" as a history list with status tags;
    - floating dark voice bar (Repeat · white mic pill · Type). The mic pill turns orange while listening.
  - **Customer:**
    - avatar header with status tags;
    - the question in a card with a full-width dark record button;
    - route timeline in a card;
    - a **proposed change as a solid orange card** with a white "Confirm …" button;
    - dark "Save for riders".
  - **Host:** white top bar, segmented controls, and on desktop the rider pane inside a phone-style frame.
- **Checked:** 390×844 light and dark, 1440×900.

## F-31 · Hosting on Vercel + demo passcode (2026-11-30)
- **Why:** The user wants their friend to try the app from a link, using the user's API keys.
- **Level:**
  - `api/index.py` + `vercel.json` (everything goes to the FastAPI app, max 60 s per request) + `.vercelignore`.
  - Serverless mode (detected through `VERCEL`):
    - writes only to `/tmp`;
    - turns the in-memory document cache off (`GK_DOC_CACHE`), because several copies of the app run at once (BUG-020 note);
    - limits recordings to 4 MB (Vercel's request limit is 4.5 MB).
  - `DEMO_PASSCODE`: a gate page sets an httpOnly cookie, and without it pages redirect and the API returns 401. This stops strangers spending the Groq and ElevenLabs credits.
- **Efficiency:** about 1 s slower per turn on Vercel, because reads go to Supabase every time.

## F-32 · Docker submission setup (2026-11-30)
- **Why:** The hackathon requires `docker compose up` to start the app on a port, with no keys and no `.env` file.
- **Level:**
  - `Dockerfile` (python:3.12-slim, uvicorn on port 3000).
  - `docker-compose.yml` maps `3000:3000`. Keys are optional and come from the environment or a `.env` file.
  - Data goes in a named volume.
  - `.dockerignore` keeps `.env.local` and other secrets out of the image.
- **Checked:** built and run with no keys. The main screen loads at :3000.
  - Rider turns work through the offline rules.
  - The customer adds steps by typing, then publishes.
  - Missing keys show "ELEVENLABS_API_KEY / GROQ_API_KEY is not set", and the record buttons are disabled.

---

# Round 2 (finals, 13 Dec 2026)

Plan with pros, cons and abuse cases for every feature: `round2/PLAN.md` (local only). Each feature below was reviewed by a separate read-only reviewer before it was kept.

## F-33 · A private demo for every visitor (2026-12-11)
- **Why:** In Round 1 every visitor shared the same two orders, so one judge's test could overwrite another's route mid-demo.
- **Level:**
  - The first visit sets an httpOnly cookie (`gk_sb`) and copies the demo orders into a private set with random IDs.
  - Tokens from one private demo never open another's addresses, orders, photos or questions.
  - "Reset my demo" resets only your own copy.
  - The presenter opens a fixed stage demo at `/#stage` with `DEMO_ADMIN_CODE`. It never expires and has its own budget reserve.
  - Copies idle for `SANDBOX_IDLE_HOURS` are removed; copies nobody used, after `SANDBOX_UNUSED_MINUTES`.
  - When the caps are full, the stalest unused copy is removed first (same visitor first). If none qualifies, the visitor gets a clear "every demo slot is in use" message (429) instead of breaking someone else's.
- **Abuse handled:** a script opening thousands of demos (caps + unused eviction), guessing IDs (random 64-bit IDs + tokens), one visitor wiping another (reset is scoped).

## F-34 · Rate limits and a daily budget split per visitor (2026-12-11)
- **Why:** A public link with paid voice and AI behind it can be drained by one person or a script.
- **Level:**
  - Limits per minute at three levels: per order or address token, per visitor, and a looser per-IP ceiling. A wrong token can't use up the real rider's allowance, because the token hash is part of the key.
  - Client IP comes only from the socket, unless `TRUSTED_PROXY_HEADER` names a tunnel header. Spoofed `X-Forwarded-For` is ignored.
  - Daily caps: Groq tokens, ElevenLabs characters, speech-to-text seconds. The stage demo keeps `BUDGET_STAGE_RESERVE` (40%); one visitor's demo can use at most `BUDGET_SANDBOX_SHARE` (15%).
  - Speech-to-text is billed by the larger of the claimed length and the file size, so a false short length doesn't help.
  - Spoken replies are capped at 600 characters.
  - When a cap is hit the app switches to the offline rules, on-screen text or typing, and says so. It never stops working.
  - Host status line shows the budget left.

## F-35 · Hands-free mode for riders (2026-12-11)
- **Why:** A rider on a bike can't keep tapping the screen.
- **Level:**
  - "Hands-free" switch above the mic. First use shows a short explanation (once).
  - The app learns the background noise level, starts a take when someone speaks, and sends after 0.9 s of silence. A short pre-roll keeps the first word.
  - Speaking clearly louder than the reply stops the reply and records the correction (barge-in).
  - Short bumps (under 0.4 s) are ignored. Speech with no pause for 15 s is treated as noise; two of those turn hands-free off.
  - Turns itself off after 2 min with no speech, when the tab is hidden, on arrival, if the mic is lost, or after 3 turns in a row that went nowhere. The mic is always released when it's off.
- **Abuse handled:** a noisy street can't burn credits in a loop (noise runs, useless-turn counter, rate limits, budget).

## F-36 · "Every call teaches the route" (2026-12-11)
- **Why:** The customer's first recording never covers every way riders come.
- **Level:**
  - When a rider names a place that isn't in the route ("Big Bazaar ke paas hoon"), the rider gets a clear question with the route's own landmarks, and the customer gets a question in a "Riders asked you" inbox.
  - The customer answers by voice or typing. The answer goes through the normal drafting path and becomes a **draft** step tagged "New · from a rider's question". Riders only get it after the customer checks it and taps Save.
  - The rider's words are shown to the customer as a quote, escaped, and are never sent to the AI or turned into a step.
  - Repeat questions about the same place merge; open questions are capped and expire.
  - Handoffs also leave a question for the customer.

## F-37 · Landmark photos (2026-12-11)
- **Why:** "Amul" is easier to find when you've seen the shop.
- **Level:**
  - Customer adds a photo to any landmark. The browser shrinks it to 1280 px JPEG before upload.
  - The server accepts only JPEG, removes all metadata (including GPS) anywhere in the file, rejects broken or huge images, and caps photos per address.
  - The rider sees the photo of the next landmark ("Ye dhoondhiye"), and on choice buttons, only once the customer has saved.
  - Photos are private files served only through the address owner's or the assigned rider's link. Deleting directions deletes the photos.

## F-38 · Live rider status for the customer (2026-12-11)
- **Why:** Removes the reverse "bhaiya kahan ho?" call.
- **Level:** The customer sees "Rider is at Apollo Medical · Next: Shiv Mandir", updated every 6 s. Landmark-level only: no GPS, no transcript. Shows "Arrived" for 5 min after arrival, then hides. Hidden once the rider ends guidance.

## F-39 · Captions, "Try saying" chips, rider polish (2026-12-11)
- **Captions:** the instruction lights up word by word as it's spoken (off with Reduce Motion).
- **Chips:** tested sentences built from this order's own landmarks, so they work on any route.
- **Rider screen:** "2 steps left", an arrived screen with a check, vibration on Android when listening starts and when a step is confirmed, mic pulse while listening, 64 px choice buttons, Marathi for every mic error.
- **Customer screen:** sticky "Save for riders" bar, a "1 rider question" badge in the header.

## F-40 · A host app that looks real (2026-12-11)
- **Why:** Makes "a delivery platform puts this inside its own app" obvious.
- **Level:**
  - Fictional "Dabba Express" host with an order picker, two phone frames side by side (role switch on narrow screens), and an order timeline driven by the live status.
  - "This demo, so far": door reached without a call, median time to the door, corrections handled, questions answered, top handoff reason.
  - "Try to break it" steps, first-run guide (once), QR code to open the rider view on a phone, with a warning if the link isn't HTTPS.
  - Status line: voice in, AI + rules, voice out, budget left.

## F-41 · Preflight check (2026-12-11)
- **Why:** Find a dead key or a slow network before going on stage, not during.
- **Level:** `scripts/preflight.py [tunnel-url]` prints OK / WARN / FAIL for the keys, the Groq models, the ElevenLabs voice and characters left, the app, one real rider turn (correct step, voice, time), the budget and the phone link. It never prints a key.

## F-42 · Finals polish: a food-delivery look instead of a generic one (2026-12-11)
- **Why:** The first Round 2 pages looked like a generic AI template. The demo should feel like a feature inside an app riders and customers already use.
- **What it borrows, and why:**
  - **Swiggy / Zomato:** chunky display headings (Bricolage Grotesque), small-caps section labels, dashed dividers, an order tracker on the host, a sticky bottom action bar, a green "live" banner, a compact "cart bar" for Discard / Save.
  - **Instagram:** a row of round "story" rings for the places on this order. The rider's confirmed place has the gradient ring ("Aap yahan"); places already passed get a grey "seen" ring with a green tick; tapping a ring sends "I'm at X". Customers add a landmark photo through the same ring with a "+".
  - **X:** earlier turns as a thread with a connector line and quiet icon actions (Listen, Edit, Delete).
- **Design system:** `gk.css` rewritten with tokens for brand, green, warning, text and paper colours, light and dark mode, Plus Jakarta Sans for text and Mukta for Devanagari. Brand orange `#D2450B` keeps 4.5:1 contrast with white text.
- **Host:** "dabba" brand bar with an order picker, one health pill, an orange order card with a tracker that follows the rider's live status.
- **Checked:** 360, 390 and 1440 px, light and dark, long Marathi step, mic blocked, tapping a place, the "teesra nahi, chautha ghar" change card. No console errors.

## F-43 · Steps riders are never told (2026-12-12)
- **Why:** The AI can't invent a direction, but a customer can save an unsafe one in their own words ("patri cross karke aao"), and it would be read to every rider. The original brief says never suggest crossing railway tracks.
- **What:** `app/safety.py` checks every step, clause by clause, in Hindi, Marathi and English for: crossing or walking on railway tracks (unless the step uses a bridge, foot over-bridge, subway or skywalk), climbing or jumping a wall or fence, and riding the wrong way. Telling riders *not* to ("patri cross mat karo") is fine.
- **Where it applies:** the customer sees the step struck through with a red explanation in English and Hinglish; "Looks right" is hidden; Save for riders is refused (409). The resolver never speaks such a step or uses it as a closed road's alternate, even from an older saved route. It is left out of the rider's screen and the offline pack.
- **Why word lists, not a model:** the same sentence always gets the same answer, and tests prove it (12 unsafe and 11 safe sentences, both demo routes clean).

## F-44 · The rider's access ends at delivery (2026-12-12)
- **Why:** A customer's home directions shouldn't stay on a rider's phone after the order.
- **What:** orders have a status. When the platform marks one delivered, or gives it to another rider, the old rider link gets "410 Gone" with the reason on every call (order, turn, photos, voice, offline pack). The rider page checks every 20 s, then shows "Directions closed" and wipes the route, pack and voice from memory. A new rider gets a new link and a fresh session. The customer sees "Delivered · the rider's access has ended".
- **Demo:** host buttons "Mark delivered", "Give to another rider", "New delivery here", for the visitor's own sandbox only (cookie + same-site check). Demo reset brings the orders back.

## F-45 · "This shop has closed" reports (2026-12-12)
- **Why:** Landmarks change: Amul shuts, a sign comes down. A rider is the first to notice.
- **What:** "Amul band ho gaya", "Amul ab nahi raha", "अमूल बंद झालं", "Amul has closed down" are read as *gone*, which differs from "Amul dikh nahi raha" (can't see it) and "Flyover band hai" (closed road). The rider is asked what else they can see, and the customer gets one question: "A rider said Amul has closed. Is it still there?" with **Still there** / **It has closed** / **Not sure**.
- **Nothing changes on a rider's word.** Only the customer's **It has closed** marks the place; riders are then never sent from or to it, and are told why. **It's back** undoes it.

## F-46 · Night-time closings (2026-12-12)
- **Why:** Mumbai lanes and society gates shut at night. Directions that work at noon fail at 11:30 pm.
- **What:** a step can carry "closed 11 pm – 6 am" (Mumbai time). At those hours the rider gets the customer's other way, with the reason ("Is samay Market gali wala raasta band rehta hai (raat 11 baje se subah 6 baje tak). Customer ka doosra raasta: …"), or an honest "closed now" and the customer if there is no other way.
- **Setting it:** the customer taps **Closed at night?** on a step, or says it while recording. Times from a recording are kept only if the customer actually said those hours ("raat 11 baje", "ग्यारह बजे"); otherwise they're dropped with a note.
- **Demo:** GK-2077's Market gali is closed 11 pm – 6 am. The host's **Pretend it's 11:30 pm** sets a per-visitor demo clock; the rider screen shows "Demo time: 11:30 pm", so nobody is misled.

## F-47 · Works with no signal at the station (2026-12-12)
- **Why:** Station subways and foot over-bridges often have no signal, exactly where riders get lost.
- **What:** while there is signal, the rider's phone fetches this order's saved steps (in the rider's language) and their voice clips. With no signal, tapping a place picks the step on the phone the same way the server would (`pickOfflineStep` in `gk.js`, tested against the same cases), including the night-time detour and closed roads the rider reported. Two shops with the same name get "which one? / call the customer", never a guess. The mic says "No signal: tap your place". When the signal returns, the app asks what the rider sees now instead of repeating old advice.
- **Cost:** step voices are cached by their words on the server, so a step is paid for once per route and language, not once per trip.

## F-48 · "Why this reply?" (2026-12-12)
- **Why:** Judges and support teams need to see that the AI only interprets and code decides. A black box asks for trust; this shows its working.
- **What:** every rider reply carries `why`: **Heard** (the words), **Understood** (chips for the saved places it matched: at, not, going to, passed, closed road, shop closed; built only from validated landmark ids, so a made-up place never appears as a match), **By** (built-in rules / Groq checked by rules / tapped), and **Decided** (the rule in one sentence, e.g. "There are 2 places called Apollo Medical; this one was picked by 'School ke bagal wala'. Then it gave the customer's saved step Apollo Medical → Shiv Mandir.").
- **Where:** under each reply in the rider's **Earlier turns**, and a live card on the host page (from the rider frame, same-origin and same-frame only, plus `GET /api/gk/demo/last-turn` for the visitor's own demo). Server time is split into hearing / understanding + deciding / voice.

## F-49 · Trust line for riders (2026-12-12)
- **Why:** A rider weighs advice by where it came from. "Customer's own directions · 4 riders reached · 3 days ago" is the cue a rider needs, and it's honest.
- **What:** `trust.published_at` and `trust.reached` (riders who said they arrived while this exact version was live, across the address's last 20 orders). Re-publishing resets the count. Hindi, Marathi and English.

## F-50 · Cost per rider question (2026-12-12)
- **Why:** "What does it cost per delivery?" is the first business question.
- **What:** spend is metered per demo and per side (customer setup vs rider questions) and shown in rupees at list prices in "This demo, so far". Prices are in `app/config.py`, checked 12 Dec 2026, using the higher figure where sources disagreed. See `docs/COSTS.md`.

## F-51 · Wrong-direction test set (2026-12-12)
- **Why:** The claim that matters is "it would rather ask than guess". That needs a number.
- **What:** `tests/eval/rider_set.json`, 216 rider sentences across both demo routes: locations, negations, destinations ("Amul jaana hai", "Amul ki taraf ja raha hoon"), passed places, closed roads and shops, night hours, duplicates, unknown places, repeats, arrivals, Marathi glued suffixes ("अमूलसमोर"), typos and probes. Each says which step is right, or that no step may be given. A wrong step is a failure; a question counts separately.
- **Result:** built-in rules 216 right, 0 wrong, 0 asked (`tests/test_eval_set.py` keeps it at 0 wrong). Groq + rules on 40 sentences: 39 right, 1 wrong, which found BUG-050 (fixed, re-checked 6 of 6). `scripts/eval_turns.py --llm N` runs a paced Groq sample under a token cap and writes `docs/eval_results.md`.

## F-52 · Platform docs (2026-12-12)
- `docs/INTEGRATION.md`: the four calls a delivery app needs (attach directions to an address, assign a rider, end access, events), marking which are demo-only today.
- `docs/COSTS.md`: prices used, sources, and what's not measured.
- Customer privacy line: "Your recording is turned into text and isn't kept; only the text is saved. Only the rider on your order gets these directions, and only until it's delivered."

## F-53 · Turn arrows on the rider's step (2026-12-12)
- **Why:** Readable in half a second on a phone mount, and for riders who read slowly.
- **What:** above the instruction, pills like "↱ Right", "↶ Ulta mudo", in the rider's language. Read only from the words of the customer's saved step (`turnArrows` in `gk.js`), in the order they're said, at most three. Never shown for a "don't" ("left mat mudna", "don't turn left", "left ला वळू नका"), a place that will be on one side ("Shiv Mandir left mein aayega", "will be on your left"), or English "right" meaning "exactly" ("right in front", "that's right"). Nothing is shown when the step has no direction word. 33 test sentences, including every demo step in all three languages.

## F-54 · Slower when asked twice; slow-network hint (2026-12-12)
- **Phir se, twice:** the second "Phir se" (button or spoken) for the same step plays at 0.85× speed; the captions follow the slower timing. Costs nothing: the same audio, played slower on the phone.
- **Slow network:** if a reply takes over 4 s, the rider sees "Network slow hai. Jawab aa raha hai — upar apni jagah tap karke bhi bata sakte hain." It disappears when the reply arrives, and only shows for the turn still being waited for.

## F-55 · Customer: coverage line and the last few metres (2026-12-12)
- **Coverage:** one line above the route: "Riders can be guided from East Gate, West Gate, Amul. Not yet: Bus Depot → Amul."
- **Gate to door:** if no step to Home says which tower, wing, floor, flat or house, the Home row asks "Gate ke andar? Tower, wing, floor or flat number — riders call most about the last few metres." **Add it to the last step** opens that step's edit box with "Gate ke andar: " ready to type; the usual propose → confirm → save flow follows, so nothing reaches riders unchecked.

## F-56 · Consent and "Delete my directions" (2026-12-12)
- **Why:** India's DPDP Act asks for clear consent and a way to erase personal data. Directions to someone's door are personal data.
- **Consent:** above "Save for riders": "Only the rider on your order sees these, until it's delivered. Delete any time." Each save records which notice was shown and when (`consent: {notice, at}`); the line is shown until the first save.
- **Delete:** "Delete saved directions" now removes the saved and draft directions, the photos, the rider questions in the inbox (they quote the old places), and the voice clips made from this address's steps. Clips that are also in the shared sample routes stay, so one judge's delete never removes another's. The rider who had the page open gets "no directions, talk to the customer", the offline pack is empty, the riders' sessions for that address are dropped (no old step, transcript or "why" note is shown again), and the customer's "Rider is at…" card stops naming places from the deleted directions.
- **Tests:** `tests/test_privacy.py` (8).

## F-57 · Less clutter on all three screens (2026-12-13, branch `ui-cleanup`)
- **Why:** The screens showed every control and explanation at once. A judge or rider should see the task first and find the rest one tap away.
- **Rider:** the current step stays the largest thing. The place rings became wrapping place chips below the step card ("Aap kahan ho? Jagah chuniye"); the "Pakka:" row, header avatar and the trip strip under the map are hidden; the trust line sits at the foot of the step card; "Try saying" shows one example at the start and only the correction and "phir se" later, and nothing after a plain step; the hands-free row is slimmer.
- **Customer:** each step is a plain dot on the line (or the customer's photo, tap to change it) instead of a camera badge. Step actions are Listen · Edit · Looks right · **More** (Add photo, Closed at night?, Remove photo, Delete step) in a small dropdown that closes after use, on an outside tap or on Escape. Shorter privacy line and route note; the coverage line is plain text; the fix box is one row with a mic icon (full "Listening" label while recording). "Updated 376 s ago" now reads "6 min ago".
- **Host:** one status pill ("Voice + AI on", or only what's off, or a low budget) with the details on hover and for screen readers. "Try to break it", the delivery-app buttons and the demo numbers are one card with three tabs (Try to break it · Platform · Numbers), arrow keys move between tabs.
- **Not "AI-generated" looking:** checked against published lists of AI-slop UI tells (generic trendy fonts, letter-spaced capitals, brand-coloured glow shadows, decorative pulsing, bounce easing, gradient rings, letter avatars, pills everywhere, boxes inside boxes, big-number stat tiles, several primary buttons on one screen) and removed each one we had:
  - **Type:** Anek Latin + Anek Devanagari (Ek Type), one family designed for both scripts, replacing Plus Jakarta Sans + Bricolage Grotesque + Mukta. Hindi and English lines now look like one voice; top weight 700.
  - **Labels** in sentence case ("Aap kahan ho? Jagah chuniye", "Heard", "Delivering to"), no letter-spaced capitals.
  - **No glow, no decorative motion:** the orange shadows on the mic, record button and change card are gone; the mic and record button show a steady outline while listening (the level bar moves with the real input); the live card's pulsing ring is gone; the arrived tick fades in without a bounce. Cards are flat with a hairline border; only floating bars, menus and toasts have shadows.
  - **Fewer pills:** the customer's live card says "Rider on the way · Order GK-2077" as plain text; the address card has no letter avatar; "Answer by voice" and the fix mic are secondary buttons, so Save stays the one orange action.
  - **Host:** the order card is white with the status as a title (no orange block); "Why this reply?" is three rows with dividers instead of three grey boxes; Numbers are bill-style rows (label left, value right) instead of big-number tiles; "Try to break it" uses plain numbers.
- **Unchanged:** every action, id and API call; 369 tests pass, plus the arrow, hands-free and offline tests. Checked at 390 px and 1440 px, light and dark.

## F-58 · Second design review: top 5 (2026-12-13, branch `ui-cleanup`)
An independent agent reviewed the de-cluttered screens from 31 screenshots and ranked five things that would still hurt in front of a judge. All five are done.
- **Rider waiting for directions:** an order with no saved directions (GK-1042 at the start) now shows a calm card, "Customer ke directions abhi nahi aaye. Save hote hi yahan dikh jaayenge.", with a quiet "Customer se baat" button, in place of an orange "Madad" alert. Mic, Hands-free and Phir se are off until there's a route. When the customer saves, the screen asks "Aapko abhi kya dikh raha hai?" within 20 s and the mic comes back.
- **Projectors and laptops:** the side column (order tracker, "Why this reply?", demo tools) now stays from 1000 px wide (phones shrink to 330 px) instead of disappearing below 1240 px. On short screens like 1280×720 the tracker is compact and the column fades at the bottom to show it scrolls.
- **Fewer dots and louder bits:** a dot only on the live "Live for riders" tag; "Mark delivered" is a quiet button; the phone captions lose their coloured dots and say "Customer app · GharKidhar"; shorter notes (Numbers tab, the QR warning no longer names a script).
- **"Why this reply?" before the first turn:** the three rows (Heard, Understood, Decided) show grey hints of what will appear, instead of a paragraph.
- **Customer step rows:** night closing is one line with a clock icon; an alternate step's heading is one line; "→ next place" never breaks; the coverage line only appears when something's missing; the saved view has two equal buttons, Edit directions and **Record again** (was "Record from scratch").
- **Map:** the note is readable (13 px, secondary grey) and shorter, "Sketch of the customer's places, not to scale."; the ETA chip follows dark mode; labels get a wider halo.
- **Phone header (host):** no stray divider, and no "Rider on phone" QR button on a phone.
- **Checked:** 390 px light and dark, 1100×760, 1280×720, 1440; 369 tests, arrows 73, hands-free and offline tests pass.

## F-59 · Host renamed "Beige"; no "demo" on the order or either app (2026-12-13, branch `ui-cleanup`)
- **Host brand:** the fictional restaurant/delivery app is now **Beige** (logo wordmark "beige", page title "Beige · GharKidhar", tracker "Beige kitchen"). Was "Dabba Express".
- **No "demo" labels for judges:** the sample customers are "Meera" and "Farhan" (were "Meera (demo)", "Farhan (demo)"), the rider "Rider"; the customer's sample-script box says "Sample words to try"; the rider's pretend-clock chip says "Samay / वेळ / Time: 11:30 pm". The host's own demo tools (Reset my demo, the Platform tab, the QR dialog) still say demo, because they are.
- **Status pill:** hidden while voice in, AI and voice out all work. It appears only when something is off or the day's budget is under 25%, so the presenter still gets a warning.
- **Existing private demos keep the old names** until "Reset my demo"; new visitors get the new ones.

## F-60 · Runs on a second laptop straight from GitHub (2026-12-13)
- **Why:** the user wanted to start the project on another laptop by giving another Claude one link.
- **What:** the repo was made **private**, and `.env.local` (Groq, ElevenLabs, stage code) is committed at the user's explicit request, after a warning that anyone with repo access can read the keys and that they stay in git history. README has "Run it on a new laptop": clone, venv, pip install, run, preflight.
- **Guard:** the public Vercel preview builds from this repo, so `app/config.py` no longer reads key files when `VERCEL` or `AWS_LAMBDA_FUNCTION_NAME` is set (`.vercelignore` already skipped the file; this is a second lock). New `tests/test_config_keys.py`.

## F-61 · Ordering site and delivery partner app (2026-12-13, branch `order-app`)
- **Why:** the user wanted the product shown the way a real food-delivery app would carry it: the customer meets the directions step while placing an order, and the rider's app only gains an "ask the way" option.
- **Customer, `/` (`static/gk/shop.html`):** "Beige" ordering site. Home (saved-address picker, search, categories, filters, six restaurants) → menu (veg marks, ADD/stepper, cart bar) → checkout (1 address, 2 **Directions to your door**, 3 items; bill; pay on delivery) → Place order → tracking (status, rider, live directions panel, QR and link to the rider app). Works as a desktop site and as a phone layout. Food pictures are drawn in SVG; nothing is downloaded.
- **Directions at checkout:** step 2 embeds the existing customer page (`/embed/customer?in=checkout`, a new chrome-less mode in `customer.html`) and sizes the frame to its content. Once saved, later orders show "Saved for Home · View or edit" and never ask again; the tracking page keeps the panel open for rider questions.
- **Rider, `/partner#oid=…&t=…` (`static/gk/partner.html`):** "Beige Partner" delivery app, phone-shaped: order card (picked up from → deliver to, amount to collect), the saved landmarks, **Ask the way** (opens the existing rider assistant `/embed/rider` full-screen, mic allowed) and **Mark as delivered**.
- **Server:** `POST /api/gk/demo/orders/{display_id}/place` (restaurant, items, total; same-site + visitor cookie; markup stripped; re-ordering after a delivery or a started trip rotates the rider token so the last trip's link is dead) and `POST /api/gk/orders/{oid}/delivered` (rider token; closes the rider's access). Orders carry `restaurant`, `total`, `placed_at`, `rider_name`; the QR opens `/partner`.
- **Names:** Meera Kulkarni, Farhan Shaikh, rider Ravi Pawar, restaurants Saffron Table, Dakshin Tiffin House, Nawab's Dum Biryani, Chowpatty Chaat Co., Wok & Steam, Kulfi Katta. No "demo" wording on either app (a test checks both pages).
- **Presenter page moved:** the side-by-side view with "Why this reply?" and the stage tools is now at `/host` (`/host#stage`).
- **Reviewed:** gk-reviewer found 1 blocker and 7 majors; all fixed (BUG-064). The same pass fixed three issues from the user's own test (BUG-061 to BUG-063).
- **Checked:** 382 tests pass (10 new in `tests/test_order_app.py`). In the browser at 1280×800 and 375×812: order → type directions → save → place → tracking → rider app → ask (tap Amul gives the "teesra ghar" step) → delivered (rider link then returns 410) → second order reuses the saved directions with no prompt. **Not checked:** real phones, recording by voice inside the checkout frame, Safari.

