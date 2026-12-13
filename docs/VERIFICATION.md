# What was verified, and how

Date: 2026-11-30. Each result below is tagged with how it was checked:

- **[live audio]**: real Groq and ElevenLabs calls with real audio files. The voice is ElevenLabs-synthesised, not a human.
- **[transcript]**: offline test with typed text and fake providers.
- **[browser]**: checked in a real browser, with screenshots inspected by eye.
- **[not verified]**

## 1. Trace of the original prototype (before this upgrade)

Ran the existing app and pushed one customer recording and one rider question through it **[live audio]**:

| Stage | Provider that ran | Result |
|---|---|---|
| Customer speech → text | ElevenLabs Scribe `scribe_v1` | Perfect transcript |
| Text → saved step | Groq `openai/gpt-oss-120b` | **Whole 3-part explanation collapsed into one step; the East Gate → flyover part was lost.** "Amul ki taraf muh karke" became "Amul ke saamne". |
| Rider speech → text | Groq Whisper `whisper-large-v3` | "इस्ट गेट नहीं, अमुल के सामने हूँ" (kept "nahi") |
| Answer | Groq, free-form | "Amul के सामने बाएँ मुड़िए…" — **dropped which way to face**; text written by the model, not the customer |
| Reply speech | ElevenLabs `eleven_flash_v2_5` | OK, 2.3 s server total |
| State | — | **No rider state on the server**: "Phir se bolo" in a new request had no idea what to repeat. History lived only in the browser (lost on refresh). No turn IDs, so a slow reply could talk over a newer one. |

Kept: the speech split (Scribe for customers, Whisper for riders, ElevenLabs for replies), the Groq model, Supabase Storage, FastAPI and plain HTML. Added: no new Python packages.

## 2. Providers that actually ran in the upgraded app

From `GET /api/gk/capabilities` and the live run:

| Job | Provider and model |
|---|---|
| Customer speech-to-text | `elevenlabs:scribe_v1` |
| Rider speech-to-text | `groq:whisper-large-v3` |
| Route drafting, rider meaning, translation | Groq `openai/gpt-oss-120b` (`reasoning_effort: low`) |
| Spoken replies | ElevenLabs `eleven_flash_v2_5`, voice George (the configured voice needs a paid plan: BUG-002) |
| Storage | Supabase Storage |

`eleven_flash_v2_5` rejects `language_code=mr`. Marathi Devanagari read with `hi` was transcribed back word-for-word by Scribe, so Marathi uses that.

## 3. Passed with real audio [live audio]

`scripts/live_check.py` produced [live_results.md](live_results.md).

**Customer side:**

1. ElevenLabs spoke the demo script.
2. Scribe transcribed it.
3. Groq drafted three steps: East Gate→West Gate, West Gate→Amul, and Amul→Home with the facing kept separate.
4. The spoken correction "तीसरा नहीं, चौथा घर" became a pending change on the Amul step. It was confirmed and published.

**Rider side: 19 of 19 audio turns gave the expected decision.** Each was checked by action and selected step ID:

| Case | Result |
|---|---|
| East Gate (s1) | Pass |
| ack (same s1) | Pass |
| repeat (same s1) | Pass |
| **"East Gate nahi, Amul ke saamne hoon" → s3** | Pass |
| arrived (guidance ends; order not marked delivered) | Pass |
| already at Amul → s3 | Pass |
| "Amul jaana hai" → question, position unchanged | Pass |
| "Amul dikh nahi raha" → question | Pass |
| "Station ke paas hoon" → East Gate or Amul? | Pass |
| paraphrase "woh Amul wali dukaan ke bilkul saamne" → s3 | Pass |
| **Marathi** "मी अमूलच्या समोर उभा आहे" → s3 | Pass |
| **English** "I'm standing at the East Gate" → s1 | Pass |
| "Flyover band hai" → handoff offer (no alternate saved) | Pass |
| **noisy** correction (3 dB SNR, rumble + hiss) → s3 | Pass |
| GK-2077: two Apollo Medicals → which one? | Pass |
| GK-2077: "School ke bagal wala" → s4 | Pass |
| GK-2077: bus depot → s1 | Pass |
| GK-2077: "Market gali band hai" → customer's alternate s5 | Pass |
| GK-2077: "Amul ke saamne" (the other order's landmark) → question, not order A's route | Pass |

Earlier run of the same script: 18/19. The miss was in the check, not the decision: a handoff carried the blocked segment in `segment_id`. That field now only holds directions, and the blocked segment has its own field (BUG-021).

## 4. Passed with test transcripts [transcript]

`pytest`: **77 passed**. That is 34 tests from the original prototype plus 43 new ones in `tests/test_gk_api.py` and `tests/test_gk_units.py`. They assert route **state** (position, selected segment ID, pending question), not reply wording.

- **Rider table:** every row. Also mixed scripts (Devanagari, Marathi, English, "amool"), unknown landmark, clipped "Gate" → which gate, two unresolved answers → choices + typing + contact.
- **Turn handling:**
  - a retried `turn_id` returns the stored answer, with no second turn;
  - a late older `seq` is ignored and leaves state unchanged;
  - a refresh restores the open question;
  - when a route is republished mid-trip, the rider is asked to re-establish where they are;
  - changing language re-says the same step.
- **Customer:**
  - draft → correction pending → publish blocked → confirm → publish;
  - an old version number is rejected (409);
  - a partial route publishes, and the rider hears "I only have directions from Amul…";
  - edits stay a draft while riders keep the published version.
- **Isolation:**
  - owner and rider credentials are scoped;
  - order A's rider gets 403 on order B;
  - owner audio is scoped;
  - order B's rider never receives order A's segments.
- **Safety around the model:**
  - the model dropping "nahi" leads to a question, not the flyover step;
  - an invented landmark ID is ignored;
  - a model picking one of two same-named shops is overridden;
  - a translation that swaps left/right is rejected and falls back to Hindi;
  - an extraction with an invented landmark, or left changed to right, is dropped or flagged;
  - a step's start must be named in the customer's words.
- **Audio input:**
  - empty audio → 422;
  - a non-audio file is rejected after checking the file's first bytes (415);
  - a transcription failure keeps the position and offers typing.
- **Missing keys:** capabilities report them off, and the text journey still works.

## 5. Browser checks [browser]

Run in a Chromium browser, light theme.

| Viewport | Scenario | Result |
|---|---|---|
| 360×800 | Empty customer view | Question + one record button. OK |
| 360×800 | Corrected draft awaiting approval | Old wording struck, new wording, "Confirm chautha ghar", the customer's words inline. OK |
| 390×844 | Rider start | Question in largest type; mic reachable without scrolling. OK |
| 390×844 | Rider at East Gate | Flyover highlighted, "You" at East Gate. OK |
| 360×800 | Amul correction | Instruction, "Pakka: Amul" and sketch agree; East Gate highlight cleared. OK (since F-57 the "Pakka" row is hidden; the place shows as the dark place chip and "You · Amul" on the map) |
| 360×800 | Two Apollo Medicals | Question + two choice buttons. OK |
| 390×844 | Long Marathi instruction (9 lines) | Wraps; no clipped Devanagari. OK |
| 390×844 | Mic denied, text at 130%, typing open | Message under the step, typing box focused, no horizontal scroll. OK |
| 1440×900 | Host with both views side by side | Customer source panel + rider sketch. OK |
| 390×844 | Host on phone, switch to GK-2077 + Rider | Embedded view fits the screen, mic visible. OK |
| 390×844 | Map card, railway route, rider at East Gate and then corrected to Amul | Dashed route through the bridge point; part already passed dimmed; "You" at Amul; "~1 min · 50 m". OK |
| 390×844 | Map card, GK-2077 with Market gali closed | Closed lane in amber, the customer's other way in lime, no overlapping labels. OK |
| 390×844 | Map card for a route with no positions (simulated) | Automatic layout plus a "layout only" note. OK |
| 1440×900 | Host with the map card in the rider pane | OK |

**Defects found and fixed during this review:** BUG-019 to BUG-026 in [BUG_LOG.md](BUG_LOG.md).

- Run-on sentences.
- The "confirmed" line lagging one turn.
- The flyover label over the rails.
- Long names cut off in the sketch.
- The landmark strip implying links the customer never made.
- Switching orders not reloading the embedded view.
- The mic bar below the fold in the host on a phone.
- The "Send" label breaking across two lines.

**Interrupt and late reply, in the browser:**

- **Interrupt:** while the East Gate reply was playing, `player.playing` was true. The mic tap stopped it immediately, and the next reply played the Amul step.
- **Late reply:** the East Gate request was held back by 4 s on purpose. It arrived after the correction and was dropped, so the screen and voice stayed on Amul. The server ignored it as an older turn and its saved position stayed at Amul.

## 6. Response time [live audio + browser]

| Measure | Samples | Result |
|---|---|---|
| Server time per **voice** turn (speech-to-text + meaning + decision + speech + save) | 19 | median **1.70 s**, max 2.84 s |
| End of speech → first audio, in the browser, **voice** turn (local server) | 5 | 1.07, 1.45, 1.60, 1.63, 1.69 s; median **1.60 s** |
| Submit → first audio, **typed** turn | 2 | 1.03 s each |

- **Where the time goes:**
  - Whisper ≈ 0.3 s;
  - Groq meaning ≈ 0.4–2.1 s (varies a lot on the free tier);
  - ElevenLabs ≈ 0.3–0.5 s, running at the same time as the save.
- **Before the fix:** each turn spent about 2 s on Supabase round trips. In-memory caching of documents brought that down (BUG-020).
- **On a real phone:** add mobile network time. Not measured.

## 7. Not verified

- **A human voice through a real microphone.** Every audio test used ElevenLabs-synthesised speech, and the browser pane can't press a real mic. To do: record the railway route and the "East Gate nahi…" correction yourself on a phone (needs `./scripts/phone_test.sh` for HTTPS).
- **iPhone Safari** (`audio/mp4` recordings, audio unlock) and Android Chrome on a real device.
- **Real street noise or a passing train.** Only synthetic noise at 3 dB was tested, once.
- **Language combinations:**

  | Combination | Tested by |
  |---|---|
  | Hindi | live audio + transcript |
  | Hinglish | live audio + transcript |
  | Marathi rider sentence | live audio (one sentence) |
  | English rider sentence | live audio (one sentence) |
  | Marathi customer recording | transcript-level extraction only |
  | English customer recording | not tested |
  | Human code-switching | not tested |

- **Offline / reconnect banner on a real network drop.** The code is in place but wasn't exercised. Turn retry after a network error is covered only by the server-side "same turn ID" test.
- **Groq rate limit (429) during a demo.** The rules fallback is unit-tested. In a live 429 the rider footer should read "rules only". Not observed live.
- **Translation meaning.** The check only covers left/right, compass directions, numbers and sign names. A wrong English sentence ("Come from the west side of the flyover") passed it once and was fixed with prompt examples (BUG-022). Meaning is not machine-verified.

## 8. Known limits

- **Speed cache:** the in-memory cache assumes one server process. Several processes would need a shared store, such as Supabase tables or Redis.
- **Recording length:** the server checks the file type (first bytes) and size, but takes the length from the browser. There's no ffmpeg on this machine to decode audio server-side.
- **Spoken landmark hints:** saved landmark names are **not** sent to Whisper as hints. An earlier hint prompt merged words (BUG-014). Names are matched after transcription instead.

## 9. Pilot targets (not measured)

These are goals for a future partner pilot, not results.

| Target | Signal already recorded in the prototype (`GET /api/gk/orders/{id}/metrics`) |
|---|---|
| 30% fewer direction calls per 100 deliveries | `handoffs` with reason |
| Shorter time from reaching the property to handing over the order | `guidance_ms` per completed guidance |
| — | `completed`, `turns`, `interruptions` |

---

## 10. Round 2 (finals) checks, 11 Dec 2026

**Offline tests:** `.venv/bin/python -m pytest -q` → **121 passed** (140 after the finals polish below). This includes a Node test of the hands-free state machine (13 cases, `tests/js/handsfree_test.js`), which is skipped if Node isn't installed.

**Live providers** (`scripts/live_check.py`, ElevenLabs-generated speech, not a human):
- **19/19** rider voice turns picked the expected step, with the Round 2 limits and private demos on.
- Server time per voice turn: median **1.25 s**, max 2.4 s.
- Run with `BUDGET_SANDBOX_SHARE=0.6`, so one private demo's budget share didn't switch Groq off halfway. On the day, use the stage demo, which can use the whole budget.

**Preflight** (`scripts/preflight.py`): all OK on this laptop. One WARN: the ElevenLabs key can't read voice settings, but spoken replies work.

**Browser, simulated mic** (Web Audio oscillator fed in as the microphone):
- **Hands-free:** sends after a pause; a 150 ms bump doesn't send.
- **Talking over the reply:** a correction over a playing reply stops it. A horn while a reply is loading keeps that reply.
- **Mic release:** tapping while "thinking" no longer sticks. A hidden tab frees the mic.
- **Learning loop:** "Big Bazaar ke paas hoon" asks the rider a question and puts a question in the customer's inbox. A typed answer becomes a draft step with the "New · from a rider's question" tag.
- **Photos:** a photo added to Shiv Mandir appears on the rider's next step.
- **Live card:** shows "Rider is at Apollo Medical · Next: Shiv Mandir".
- **Captions** follow the voice.
- **Arrived screen** and the "steps left" counter work in Marathi.
- **Denied mic:** shows a Marathi message and opens typing.

**Layout:**
- **Sizes:** 360 px (rider, customer), 390 px (host + QR dialog), 1440 px dark (host). No sideways scroll.
- **Mic labels:** all 18 (6 states × 3 languages) measured to fit at 360 px.

**Reviews:** three passes of an independent read-only review:
- **Backend pass:** 13 findings, all fixed (BUG-035).
- **Frontend pass:** 17 findings, all fixed (BUG-038).
- **Re-check:** 1 major and 5 minor findings, all fixed (BUG-039).
- **Final verdict:** ship.

**Not verified:**
- A real iPhone or Android with a human voice: hands-free echo, two recorders running at once, audio routing to the earpiece.
- The size of iOS mp4 recordings, which affects speech-to-text billing.
- Real street noise.
- Real screen readers.
- A Cloudflare tunnel with `TRUSTED_PROXY_HEADER=cf-connecting-ip`.

Run the phone checklist in `round2/PLAN.md` §8 twice before the demo.

### Finals polish (11 Dec 2026, later)
- **Security review:** 14 attacks written as tests by a read-only reviewer. After the fixes, 11 are blocked and the other 3 (measurements) show no effect. Details in BUG-040.
- **Offline tests:** **140 passed** after the second review (BUG-043); the hands-free Node test passes.
- **Live, real providers (generated speech, not a human):** two spoken rider turns through Groq Whisper with the new response format, and one customer clip through ElevenLabs Scribe. All three heard correctly; 9 s of audio was billed as 8 s. "Shiv Mandir ke saamne hoon" picked step s3 in about 1.3 s on the server. "Apollo Medical ke paas hoon, school wala" exposed BUG-042 (fixed, now tested offline; not re-run live).
- **Preflight:** all OK (typed turn 767 ms).
- **Layout after the redesign:** rider and customer at 360 px light and dark, long Marathi step, blocked mic (Marathi message, typing opens), tapping a place, the "chautha ghar" change card, host at 1440 px light and dark. No sideways scroll, no console errors.
- **Not verified:** the same list as above, plus the redesign on a real phone.


### Missing pieces B1–B5 and BUG-044 (12 Dec 2026)
- **Offline tests:** **220 passed** (140 before + 79 in `tests/test_b_features.py` + the offline step-choice Node test, `tests/js/offline_test.js`). The tests check the chosen step id, the 410 status and the inbox state, not just wording. Mumbai time is pinned to noon in tests (`tests/conftest.py`) so they pass at night too.
- **Browser, local server with keys (1440 px and 360 px, dark):**
  - GK-2077 at the demo's 11:30 pm: tapping Bus Depot gave the service-road step with the reason, and the rider screen showed "Demo ka samay: 11:30 pm".
  - Signal switched off in the page: the offline banner appeared; Bus Depot gave the night detour from the saved pack (5 steps, 5 voice clips fetched beforehand); Apollo Medical asked which one; the mic said "no signal". Signal back: "Network wapas aa gaya. Abhi aapko kya dikh raha hai?"
  - Mark delivered: the rider screen closed, and the customer and host showed Delivered. New delivery and Give to another rider: a new link that works, and the old link answers "given to another rider".
  - A typed "patri cross karke" step: struck through with the red explanation, no "Looks right", Save refused. The hours editor fits at 360 px.
- **Reviewer:** "fix first" with 6 major and 9 minor problems (BUG-047), all fixed. A re-check found 1 blocker and 2 major gaps in those fixes (BUG-048), also fixed. A third look with 47 new phrasings found more gaps in the railway check and one regression (also BUG-048), all fixed and now tests. **329 tests pass**, plus both Node tests. In the browser: marking Shiv Mandir closed removed it from the rider's places at the next status check, and the closed screen cleared the customer's name and address.
- **Not verified:** none of B1–B5 on a real phone; the offline mode with a real loss of signal (simulated in the page only); the answer-drafting retry with the live model (BUG-044b is tested with a stand-in); the transcription retry against a real provider outage.

### Finals prep: essential, medium and optional tiers (12 Dec 2026, evening)
- **Credits:** Groq showed about 101K tokens used today on the free tier (the app's own meter), so no more Groq calls were made for testing after the 40-sentence run and its 6-sentence re-check (about 52K tokens together, plus about 15K spent by mistake on a run that should have used the rules only). ElevenLabs couldn't be read (the key has no usage permission), so no ElevenLabs calls were made either. Every check below ran on a keyless test server or in offline tests.
- **Offline tests:** **361 passed**; Node: arrows 73 cases, offline step choice, hands-free.
- **Wrong-direction set:** built-in rules **216 of 216 right, 0 wrong, 0 asked**. Groq + rules: 40 sentences, 39 right, 1 wrong (BUG-050, fixed; 6 of 6 right on re-check). See [eval_results.md](eval_results.md).
- **Browser, keyless test server, 1440 px and 360 px:**
  - Host "Why this reply?" card: Heard, Understood, By, Decided; cost line ₹0.000 with no keys.
  - Rider, GK-2077: "Bus Depot pe hoon" showed a Right arrow; "School wala" showed U-turn. A turn held back 5.5 s showed "Network slow hai…" after 4 s, and it went away when the reply came. No sideways scroll at 360 px.
  - Rider, GK-1042: a step with "Amul ki taraf muh karke… left" showed no arrow (fixed after this check found one, BUG-052).
  - Delete with the rider screen open: on its next check the screen showed "Customer ne abhi raasta save nahi kiya hai", with no old step, history, arrow or "Phir se" audio; the host's "Why this reply?" was empty. (Since F-58 this is a calm "Customer ke directions abhi nahi aaye…" card with the mic off.)
  - Customer: coverage line ("Riders can be guided from …"; since F-58 it only shows what's missing), the "Gate ke andar?" nudge opening the last step's edit box with "Gate ke andar: " ready; consent line above Save at 360 px with Discard and Save on one row; Delete cleared directions, draft and questions.
- **Reviewer:** round 1 of this tier: blocker (BUG-051), all fixed. Round 2: 2 blockers, 2 major (BUG-052), all fixed and now tests. Round 3: 2 blockers, 1 major (BUG-053), all fixed and now tests. Round 4: 3 blockers, 1 major (BUG-054), all fixed and now tests. Round 5: 2 blockers (BUG-055), fixed and now tests. Round 6: both round-5 fixes clean; one older gap ("Amul se West Gate tak aaya"), fixed and now tests.
- **Not verified:** these changes on a real phone; with the live AI (no Groq calls were spent on them); the slow-replay at 0.85× on a phone speaker.

### Repeat re-check and rider privacy (13 Dec 2026, finals morning)
- Two gaps found while fact-checking the documentation (BUG-056): "phir se bolo" / "haan samjha" / the Repeat button could replay a step that had closed for the night or whose shop the customer confirmed gone; and the rider's browser received the customer's spoken corrections (not shown). Both fixed.
- **Offline tests:** **369 passed**, three runs in a row (8 new, including one for a test-only flake, BUG-057). Node: arrows 73, offline step choice, hands-free. Wrong-direction set, rules only: **216 of 216 right, 0 wrong**.
- **Browser, keyless test server:** GK-2077 "Bus Depot pe hoon" at noon gave s1; demo clock set to 11:30 pm without reloading the rider; **Repeat** gave s5 with "Is samay Market gali wala raasta band rehta hai…"; a second Repeat replayed s5 locally.
- **Browser, reviewer's case:** online at Apollo (s2), offline tap at Bus Depot (s1) at 10:58 pm, clock to 11:01 pm: Repeat sent Bus Depot as a tap and got s5; a second Repeat played locally with no request.
- **Browser, language switch:** online at Apollo (s2), offline tap at Bus Depot (s1), switch to Marathi: sent Bus Depot as a tap, got s1 in Marathi; history shows "पुन्हा".
- **Not verified:** on a real phone; with the live AI (no paid calls made). The language-switch fix was not sent back to the reviewer.

