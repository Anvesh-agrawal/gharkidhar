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
| East Gate (s1) | ✅ |
| ack (same s1) | ✅ |
| repeat (same s1) | ✅ |
| **"East Gate nahi, Amul ke saamne hoon" → s3** | ✅ |
| arrived (guidance ends; order not marked delivered) | ✅ |
| already at Amul → s3 | ✅ |
| "Amul jaana hai" → question, position unchanged | ✅ |
| "Amul dikh nahi raha" → question | ✅ |
| "Station ke paas hoon" → East Gate or Amul? | ✅ |
| paraphrase "woh Amul wali dukaan ke bilkul saamne" → s3 | ✅ |
| **Marathi** "मी अमूलच्या समोर उभा आहे" → s3 | ✅ |
| **English** "I'm standing at the East Gate" → s1 | ✅ |
| "Flyover band hai" → handoff offer (no alternate saved) | ✅ |
| **noisy** correction (3 dB SNR, rumble + hiss) → s3 | ✅ |
| GK-2077: two Apollo Medicals → which one? | ✅ |
| GK-2077: "School ke bagal wala" → s4 | ✅ |
| GK-2077: bus depot → s1 | ✅ |
| GK-2077: "Market gali band hai" → customer's alternate s5 | ✅ |
| GK-2077: "Amul ke saamne" (the other order's landmark) → question, not order A's route | ✅ |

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

Run in the Claude desktop browser (Chromium), light theme.

| Viewport | Scenario | Result |
|---|---|---|
| 360×800 | Empty customer view | Question + one record button. OK |
| 360×800 | Corrected draft awaiting approval | Old wording struck, new wording, "Confirm chautha ghar", the customer's words inline. OK |
| 390×844 | Rider start | Question in largest type; mic reachable without scrolling. OK |
| 390×844 | Rider at East Gate | Flyover highlighted, "You" at East Gate. OK |
| 360×800 | Amul correction | Instruction, "Pakka: Amul" and sketch agree; East Gate highlight cleared. OK |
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
