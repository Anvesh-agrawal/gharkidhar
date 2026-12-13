# Bug Logbook

Every bug found while building or testing: what happened, why, how it was fixed,
and what to watch for next time. The code has `BUG-00X` comments at each fix.

**Before changing related code, read the matching entry so the same bug doesn't come back.**

| ID | Area | Severity | Status |
|---|---|---|---|
| BUG-001 | Supabase URL had `/rest/v1/` on the end | High | ✅ Fixed |
| BUG-002 | ElevenLabs voice blocked on free plan | High | ✅ Fixed |
| BUG-003 | AI replied in Roman script instead of Devanagari | High | ✅ Fixed |
| BUG-004 | Recorded audio format differs per browser | Medium | ✅ Handled, ⚠️ not tested on phone |
| BUG-005 | AI changed "saamne" (opposite) to "aage" (ahead) | High | ✅ Fixed |
| BUG-006 | Share link pointed to port 3000 | Medium | ✅ Fixed |
| BUG-007 | Phones block GPS and mic on plain http:// | Medium | ✅ Handled (demo GPS) |
| BUG-008 | iPhone blocks audio that plays after a network call | Medium | ✅ Handled, ⚠️ not tested on iPhone |
| BUG-009 | Rider demo position started near the destination | Low | ✅ Fixed |
| BUG-010 | App preview launcher hung with `--reload` | Low | ✅ Worked around |
| BUG-011 | Python edit script silently didn't apply | Low | ✅ Fixed |
| BUG-012 | Share link was `http://` when opened through the HTTPS tunnel | High | ✅ Fixed |
| BUG-013 | Opening `static/index.html` directly showed an unstyled page | Low | ✅ Fixed |
| BUG-014 | Speech-to-text misheard a landmark name ("Riddhi Siddhi" → "दिसिद्धि") | High | ✅ Fixed (review + edit + Scribe) |
| BUG-015 | Good Hinglish cleanup was thrown away; raw text saved instead | High | ✅ Fixed |
| BUG-016 | Phone-test script never printed the link; tunnel gave 502 after restarts | Medium | ✅ Fixed / worked around |
| BUG-017 | After switching to demo GPS, the AI repeated the old answer's distance | High | ✅ Fixed |
| BUG-018 | AI told riders to go the opposite direction | **Critical** | ✅ Fixed |

---

### BUG-001 · Supabase URL had `/rest/v1/` on the end
- **Symptom:** Every Supabase call returned `PGRST125 Invalid path specified in request URL`.
- **Cause:** The URL in `.env.local` was copied from the dashboard's REST section (`https://xxx.supabase.co/rest/v1/`) instead of the plain project URL.
- **Fix:** `app/config.py` `_base_url()` keeps only `https://xxx.supabase.co`, so either form works.
- **Next time:** Don't remove `_base_url()`. If Supabase errors return, check the URL first.

### BUG-002 · ElevenLabs voice blocked on free plan
- **Symptom:** Text-to-speech returned `402 paid_plan_required: Free users cannot use library voices via the API`.
- **Cause:** The chosen voice came from the Voice Library. Free accounts can only use default voices through the API.
- **Fix:** `app/voice.py` tries your voice, and on 402/404 remembers it's blocked and uses `ELEVENLABS_FALLBACK_VOICE_ID` (default: George, `JBFqnCBsd6RMkjVDRZzb`). Default voices that worked: George, Adam (`pNInz6obpgDQGcFmaJgB`), Matilda (`XrExE9yKIg1WjnnlVkGX`), Jessica (`cgSgspJ2msm6clMCkdW9`). Rachel (`21m00Tcm…`) is blocked; Sarah (`EXAVITQu…`) doesn't exist.
- **Also:** The ElevenLabs key is restricted (no `user_read` / `voices_read`), so the app can't list voices or check credits. Text-to-speech and speech-to-text still work.
- **Next time:** If you upgrade ElevenLabs, your own voice is used automatically. Nothing to change.

### BUG-003 · AI replied in Roman script instead of Devanagari
- **Symptom:** `speak` came back as "Navrang Hotel ke aage…" (Roman), so the Hindi voice would read it badly. Most answers ended up using the fallback.
- **Cause 1:** The prompt asked for Devanagari, but the route given to the model was all Roman, so it copied that style.
- **Cause 2 (hidden):** The check looked for *any* character in the Devanagari Unicode block. The danda "।" is in that block, so a Roman sentence ending in "।" passed.
- **Cause 3 (BUG-003b):** Half-Roman, half-Devanagari answers ("lift se teesri मंज़िल") also passed.
- **Fix:** (a) The route context now includes both Devanagari and Hinglish for every step. (b) A worked example was added to the prompt. (c) `is_devanagari()` counts only Devanagari **letters** and requires at least 30% of the letters to be Devanagari, which allows English landmark names. (d) A failure triggers one retry, then the fallback.
- **Result:** 4/4 Devanagari on all 3 Groq models (was about 1/4).
- **Next time:** If you change the prompt or model, rerun `tests/test_api.py::test_roman_reply_triggers_retry_then_fallback` and do a live spot check.

### BUG-004 · Recorded audio format differs per browser
- **Symptom (expected):** Chrome records `audio/webm;codecs=opus`, Safari/iPhone record `audio/mp4`. Whisper decodes based on the file extension.
- **Fix:** The browser picks the first supported format (`Recorder` in `common.js`). The server names the upload with the matching extension (`_filename()` in `voice.py`).
- **Not yet verified:** Only MP3 was tested live (no `ffmpeg` on this machine to convert test files). **Test on a real Android and iPhone.**

### BUG-005 · AI changed "saamne" (opposite) to "aage" (ahead)
- **Symptom:** "uske bilkul saamne Amul ki dukaan" became "Navrang Hotel के आगे Amul", which would send a rider the wrong way.
- **Fix:** The cleanup prompt now lists spatial words that must never be swapped (saamne / aage / peeche / bagal / left / right). The rider prompt repeats the rule.
- **Next time:** Any prompt edit must keep this rule. Spot-check with a "saamne" note.

### BUG-006 · Share link pointed to port 3000
- **Cause:** `NEXT_PUBLIC_APP_URL=http://localhost:3000` was left over from the Next.js template.
- **Fix:** The share link is built from the address the page was actually opened on. Set `APP_URL` only to force a specific domain, such as a deployed URL.

### BUG-007 · Phones block GPS and mic on plain http://
- **Cause:** Browsers allow location and microphone only on `https://` or `localhost`. Opening `http://192.168.x.x:8000` on a phone won't get GPS or mic.
- **Fix:** The app detects this and switches to demo GPS with a message.
- **Next time:** To test on a phone, use HTTPS: `ngrok http 8000` or deploy.

### BUG-008 · iPhone blocks audio that plays after a network call
- **Cause:** iOS Safari only allows `audio.play()` directly inside a tap. The reply audio arrives after an `await fetch(...)`, which is too late.
- **Fix:** Every tap calls `unlockAudio()`, which creates/resumes one `AudioContext`. Replies then play through that context, which stays allowed. If anything fails, the phone's built-in Hindi voice is used.
- **Not yet verified on a real iPhone.**

### BUG-009 · Rider demo position started near the destination
- **Symptom:** On the rider page, demo GPS placed the rider at a fixed Mumbai point, which happened to be next to the house.
- **Fix:** `Locator.demoStart` is set to about 50 m before step 1 on the rider page.

### BUG-010 · App preview launcher hung with `--reload`
- **Symptom:** Starting through the desktop app's preview stayed on "starting" forever with no logs. The same command from a terminal worked.
- **Cause:** Probably the app's launcher waiting on a macOS permission prompt, or `--reload` watching the large `.venv` folder.
- **Workaround:** Run the server from a terminal (see README). `.claude/launch.json` has a `gharkidr-attach` entry that points the preview at the running server.

### BUG-011 · Python edit script silently didn't apply
- **Symptom:** `NameError: is_devanagari is not defined` on the first live test after a fix.
- **Cause:** A find-and-replace searched for `ऀ` escape text, but the file contained the actual Devanagari characters, so it matched nothing and gave no error.
- **Next time:** After a scripted edit, grep for the new name before running.

### BUG-012 · Share link was `http://` when opened through the HTTPS tunnel
- **Symptom:** Through `https://….lhr.life`, the share link came out as `http://….lhr.life/r/<code>`. A rider tapping it on WhatsApp would open the http version, where **the phone blocks mic and GPS** (BUG-007).
- **Cause:** The tunnel handles HTTPS itself and forwards plain http to the server **without** an `X-Forwarded-Proto` header, so the server thinks it was reached over http. Starting uvicorn with `--proxy-headers` didn't help, because the header simply isn't sent.
- **Fix:** `_public_base()` in `app/main.py` uses `X-Forwarded-Proto` if present. Otherwise `localhost` and home-network IPs (192.168.x, 10.x, 172.16–31.x) get `http://`, and any public domain gets `https://`.
- **Test:** `test_share_link_https_for_public_hosts`.
- **Next time:** If you deploy behind a proxy that does send `X-Forwarded-Proto`, it's respected automatically. Setting `APP_URL` overrides everything.

### BUG-013 · Opening `static/index.html` directly showed an unstyled page
- **Symptom:** Double-clicking the HTML file opened `file:///…/static/index.html` in Safari: plain black-and-white text, no design, and buttons that don't work.
- **Cause:** The pages are served by the Python server. They load `/static/app.css`, `/static/common.js` and call `/api/...`. From `file://` those paths point at the computer's root folder, so nothing loads.
- **Fix:** Each page now starts with a one-line script that redirects `file://` opens to `http://localhost:8000/…`. The server still has to be running.
- **Next time:** Always open the app at `http://localhost:8000` (or the https tunnel link), never the HTML file. If the page is unstyled, check the address bar first.

### BUG-014 · Speech-to-text misheard a landmark name
- **Symptom (real phone test):** The customer said "Riddhi Siddhi Tower se andar aa jao". The saved step said "**दिसिद्धि** टावर से अंदर आ जाओ", "dissiddhi tower". The same sentence typed with Wispr Flow was perfect.
- **Investigation:** On clean audio, **every** engine (Whisper v3, Whisper turbo, Scribe) got "रिद्धि सिद्धि" right. So the problem was the recording itself. The first sound "**Ri**" was missing, which fits the **start of the recording being cut off**: a phone's mic takes about 0.3–1 s to switch on after the tap, and people start speaking immediately. Scribe also spelled names better than Whisper (गणेश / लक्ष्मी versus गनेश / लक्समी).
- **Fixes:**
  1. **Review before saving:** after recording, the transcript goes into the text box (new `POST /api/routes/{code}/transcribe`). The customer checks or fixes names, then saves. Only the text is saved, never unchecked audio. This is the same experience as Wispr Flow or keyboard voice typing.
  2. **Warm mic:** `Recorder({keepWarm: true})` keeps the mic open between recordings, and "🔴 Ab boliye" only shows once the recorder is really capturing.
  3. **Scribe for customer steps** (`STT_PROVIDER=elevenlabs`), since they're saved permanently and names matter. **Whisper for rider questions** (`ASK_STT_PROVIDER=groq`), which is faster and free, and the AI matches names anyway. Each falls back to the other.
  4. Removed the Whisper hint prompt. It sometimes merged words ("रिद्धिसिद्धि").
  5. **✏️ Edit** on saved steps (`PATCH` with `text` re-runs the AI cleanup).
- **Next time:** Never save audio straight to a step without showing the text. The first time you tap the mic, the phone asks for permission, so wait for "Ab boliye" before speaking.

### BUG-015 · Good Hinglish cleanup was thrown away; raw text saved instead
- **Symptom:** A step saved as "Riddhi Siddhi Tower से अंदर आ जाओ। अंदर आके right लो।", identical to the input, with Hinglish the same as Hindi and no landmark. The AI cleanup had silently fallen back.
- **Cause:** (1) The Hindi-script check counted **letters**. Long English names ("Riddhi Siddhi Tower", "main gate", "right") hold most of the letters, so real Mumbai Hinglish like "Riddhi Siddhi Tower **के** main gate **से अंदर आओ, फिर** right **लो**" failed. (2) After two failed checks, the app saved the **raw** text and discarded the AI's good version.
- **Fix:** `is_devanagari()` now counts **words** (at least 35% must be Hindi script). The step cleanup keeps the AI's best version if both tries fail the check, and only uses raw text if the AI returned nothing. `tests/test_ai_text.py` holds 9 real sentences, both good and bad.
- **Next time:** If you tune the threshold, run `tests/test_ai_text.py`. Every sentence there came from real testing.

### BUG-016 · Phone-test script never printed the link; tunnel gave 502 after restarts
- **Symptom 1:** The link pattern `https://[a-z0-9]+\.lhr\.life` didn't match `https://a4829f3a775134.app.lhr.life` (the address has an extra `.app.` part), so `scripts/phone_test.sh` would never show the link.
- **Fix 1:** The pattern is now `https://[a-z0-9.-]+\.lhr\.life`.
- **Symptom 2:** After restarting the Python server, the old tunnel sometimes answered **502** until the tunnel itself was restarted, which gives a **new address**.
- **Workaround:** If the phone link shows an error, restart `./scripts/phone_test.sh` and scan the new QR code.

### BUG-017 · After switching to demo GPS, the AI repeated the old answer's distance
- **Symptom (user test, route 227241):** In demo mode with the dot west of step 1, the answer was "Piche 159 meter paschim ki or jayein", the answer for the user's *real* location. It looked like demo GPS was ignored.
- **Investigation:** Captured the actual request. The demo position **was** sent correctly (`lng 72.85100`, 300 m west). The AI ignored it and copied the distance from its previous reply in the conversation history ("158 m" became "150 m").
- **Causes:** (1) In the prompt, the position came *before* the conversation history, so the old answer sat closer to the question. (2) Switching GPS mode left the old answer on screen and in the history.
- **Fix:** The prompt order is now route, then old conversation (labelled "old, rider may have moved"), then **CURRENT RIDER POSITION (live, newest)**, then the question, plus a rule never to copy distances or directions from earlier replies. Switching GPS mode now clears the history and the answer card. Distances are rounded (10 m, or 50 m beyond 300 m).

### BUG-018 · AI told riders to go the opposite direction
- **Symptom:** Found while fixing BUG-017. A rider 160 m **east** of step 1 was told "Poorab ki or" (go **east**), and a rider 300 m west was told "go west", both away from the route. In 3 runs, every answer had the wrong direction.
- **Cause:** The position text said "Next step… about 300 m to the east". The model read "to the east" as where the rider *is*, not where to go.
- **Fix:** `Position.describe()` now states the action: "To reach step 1, the rider must **TRAVEL EAST** (पूर्व दिशा में जाना है) for about 300 m." Result: **9/9 correct** (3 sides × 3 runs, including one run with a misleading old answer in history).
- **Test:** `tests/test_geo.py::test_description_says_which_way_to_travel`.
- **Next time:** Any text that tells the AI about directions must say which way to **move**, never "X is to the east". After prompt changes, rerun the 3-sided live check (rider east, west and north of the step).

---

## GharKidhar upgrade (2026-11-30)

### BUG-019 · Old prototype: one recording collapsed into one step; the East Gate part was lost
- **Symptom (trace of the original app):** The 3-part demo script was saved as **one** step that started at West Gate. "East Gate pe ho toh flyover se west side aao" disappeared. The rider's reply was written freely by the model and left out which way to face.
- **Fix:** New route model with landmarks, directed segments (start, move, next landmark) and the customer's source words. The model only proposes; `drafting.merge_extraction` checks every piece against the transcript. Rider replies are chosen by code (`resolver.py`) from confirmed segments.
- **Next time:** Never let the model write a direction the rider hears. It may only say which saved step applies.

### BUG-020 · Each rider turn spent about 2 s on Supabase round trips
- **Symptom:** A typed turn took 2.9 s server-side. Language model 0.7 s, speech 0.3 s, and the rest was 4 Supabase calls.
- **Fix:** Write-through in-memory cache in `gk_api.get_doc/save_doc` (this one process is the only writer). The save and the speech now run at the same time. Typed turn: **1.0 s** to first audio.
- **Next time:** Running more than one server process needs shared storage, or the cache serves stale documents.

### BUG-021 · A handoff reply put the blocked segment in `segment_id`
- **Symptom:** In the live check, "Flyover band hai" correctly offered a handoff, but `segment_id` was `s1`. That field means "direction the rider was given".
- **Fix:** The blocked segment is now `blocked_segment_id`. `segment_id` only ever means an approved direction.

### BUG-022 · English translation reversed a step ("Come from the west side of the flyover")
- **Symptom:** "Station Road flyover से west side आओ" was translated as "Come from the west side of Station Road flyover". The check passed because the direction (W) and the names were all present.
- **Fix:** The translation prompt now has worked examples ("X se Y aao" means *take* X *to* Y). Result: "Take the Station Road flyover to the west side."
- **Next time:** `same_meaning()` checks facts (left/right, compass, numbers, names), not grammar. Read the English and Marathi of new routes. Consider showing the translations to the owner.

### BUG-023 · Groq repeated the facing phrase inside the step text
- **Symptom (live, Scribe Devanagari transcript):** The step read "Amul ki taraf munh karke khade ho Amul ki taraf munh karke khade ho to left wali gali…", so the rider would hear it twice.
- **Fix:** `_strip_facing()` removes a facing phrase from the text when it matches the saved facing. Test: `test_repeated_facing_phrase_is_said_once`.

### BUG-024 · Run-on sentences and wrong "confirmed" place on the rider screen
- **Symptom:** "…west side aao West Gate pahunch kar batana". The "Pakka: …" line showed the *previous* place.
- **Fix:** `resolver._end()` closes each sentence with "." or "।". The rider page now updates the position **before** drawing the step, so the screen, sketch and voice agree.

### BUG-025 · Switching order in the host left the old order on screen
- **Symptom:** The host changed the iframe from `/embed/rider#oid=GK-1042…` to `#oid=GK-2077…`, but the view still showed GK-1042. A change that only touches the `#` part of the URL doesn't reload the page.
- **Fix:** `gk.js` reloads on `hashchange`. Found during the visual review when GK-2077's rider saw order A's route; the server-side scope was correct.
- **Next time:** Anything that puts credentials in the URL `#` must reload when it changes.

### BUG-026 · Layout defects found in the screenshot review
- **Sketch:**
  - The flyover label sat on the rails. Fixed with a halo behind the text.
  - Long names were cut off ("Station East G…"). They now wrap onto two lines.
  - The landmark strip joined every place with a line, implying routes the customer never described (Shiv Mandir → Apollo Medical). Now only confirmed segments are drawn: one main path plus "other places" that join it.
- **Phone layout:**
  - The rider mic bar fell below the fold inside the host. The host is now a fixed-height column and its bar is compact on phones.
  - The "Send" button text broke across two lines.
  - The mic-denied message replaced the step's label. It now appears under the step.

### BUG-027 · Map card labels were invisible
- **Symptom:** The map card's labels were dark on dark.
- **Cause:** The page CSS `svg text { fill: var(--ink) }` beats an SVG `fill="…"` attribute.
- **Fix:** Map labels use inline `style="fill:…"`.
- **Next time:** For SVG colours that must win over page CSS, use `style`, not attributes.

### BUG-028 · Map route looked like it walked across the railway tracks
- **Symptom:** The right-angle path from East Gate to the bridge point crossed the rail band below the bridge.
- **Fix:** The crossing segment is drawn as straight lines through the bridge point, so the line meets the rails only at the bridge.
- **Next time:** Any decoration of a route near tracks must cross only at the saved crossing.

### BUG-029 · Map labels overlapped, and the alternate lane sat on top of the closed one
- **Fix:**
  - Each label takes the first free spot (above, below, right, left) that misses the other labels, the dots and the ETA chip.
  - The layout may stretch up to 3× to fill the card.
  - Side places sit up-left of where they join the route.
  - An alternate way is drawn round the other side of the block.

### BUG-030 · "Yahan do East Gate hain… Station ke ya Station ke?"
- **Symptom (live, after redesign check):** "Station ke paas hoon" gave a question about two East Gates, with two identical buttons.
- **Cause:**
  1. Groq returned both East Gate **and** West Gate as candidates for "station". The resolver assumed several candidates always meant two shops with the same name.
  2. Extraction had given both gates the meaningless feature "Station ke".
- **Fix:**
  - Candidates with different names now get a "which one: East Gate or West Gate?" question.
  - Features made only of generic or filler words are dropped when the route is drafted.
  - Tests: `test_candidates_with_different_names_get_which_one_question` and `test_generic_feature_is_dropped`.

### BUG-031 · Map label placed on top of the Home pin
- **Cause:** Each label also collided with its own dot, so every candidate spot failed and it fell back to the first one.
- **Fix:** A label may touch its own dot; it may not touch other dots, labels or the chip.

---

# Round 2

### BUG-032 · Every file in `data/` was reachable over HTTP
- **Symptom:** `/media` served the whole local data folder, including other orders' route files.
- **Fix:** Only `/media/photos` is mounted, and landmark photos are now private files served through scoped endpoints.
- **Next time:** Mount only folders that are meant to be public.

### BUG-033 · A denied place was used to pick between two shops
- **Symptom (browser):** "Kalyani Pada Bus Depot nahi, Apollo Medical ke saamne hoon" picked the Apollo described as "Bus Depot ke saamne wala", using the words the rider had just denied.
- **Fix:** Feature matching skips clauses with a "nahi / not" word and ignores the names and aliases of denied landmarks. Test: `test_feature_is_never_matched_on_a_denied_place`.

### BUG-034 · Old JavaScript kept running after an update
- **Symptom:** After the update the rider page said "HandsFree is not defined", because the browser reused the old `gk.js`.
- **Fix:** Pages and `/static` now send `Cache-Control: no-cache`, the API sends `no-store`.

### BUG-035 · Reviewer findings on the Round 2 backend (all fixed)
- Any visitor could fake their IP with `X-Forwarded-For` → only the socket IP is trusted, unless `TRUSTED_PROXY_HEADER` is set.
- Speech-to-text budget trusted the length the browser claimed → billed by the larger of claim and file size; recordings without a length are refused.
- One visitor could drain the whole day's budget → per-visitor shares and a stage reserve.
- The JPEG cleaner missed metadata between scans and after the image → full-file walk; everything after the end marker is cut.
- Full demo caps blocked everyone → unused copies are evicted first.
- A slow customer question could hold the order lock → the question is sent after the lock is released.
- A wrong token could use up the real rider's limits → the token hash is part of the limit key.
- The customer inbox showed internal order IDs → removed.
- A far-future turn number could block every later turn → refused.
- Two first requests at once could create two private demos → creation is locked.
- A non-ASCII presenter code crashed the comparison → compared as bytes.
- The photo cap counted deleted photos → leftovers are cleaned before counting.
- The cookie lacked `Secure` behind an HTTPS tunnel → set when the request is HTTPS or matches `APP_URL`.

### BUG-036 · Hands-free got stuck on "listening" after a bump
- **Symptom (browser, simulated mic):** a short bump while a reply was loading set the mic to "listening" until the next sound.
- **Fix:** After a bump or a noise run, hands-free returns to the right state (waiting for the reply, speaking, or listening). Trigger thresholds raised slightly (250 ms, 350 ms during a reply).

### BUG-037 · "3/4" step counter was misleading
- **Symptom:** On routes where several starting points meet, "step 3 of 4" could count steps the rider never takes.
- **Fix:** Shows steps left from the rider's step to the door ("2 step baaki", "Aakhri step").

### BUG-038 · Second review: hands-free and frontend (all fixed)
- **Hands-free stuck on "thinking":** tapping the mic (or Repeat) while a reply was on its way dropped the reply, and hands-free waited for it forever with the mic on → a dropped turn releases the wait; Repeat is ignored while a step is on its way; a reply that never comes back stops being awaited after 30 s; 2-min idle auto-off also applies while waiting.
- **Correction while the reply was still loading** played the old step over the rider → speaking while a reply is on its way now counts as barge-in.
- **A steady hum was sent once the noise floor caught up** → treated as noise when the level never dropped.
- **Switching hands-free off during the mic permission prompt didn't stick** → a generation counter cancels the pending start.
- **Two quick Repeats could play two sounds** → only the latest play() can start.
- **Tap-to-talk had no limit** and kept recording in a background tab → sends at 15 s; a hidden tab discards and frees the mic.
- **Changed or removed photos stayed cached 5 min** → photos are sent with `no-store`.
- **Tunnel floods could block the stage demo** → the stage demo's cookie and links skip the shared ceilings (own limits still apply); local traffic gets a per-visitor cap; preflight warns when a tunnel can't tell visitors apart.
- **`/handoff` and `/interrupt` had no limits, and the handoff log grew without end** → limited per order; logs capped.
- **Host polls waited on edit locks** (the sandbox check took every document's lock) → existing documents are checked without locks.
- **Screen readers announced the live card every 6 s** → only when the place changes. A poll no longer wipes a half-typed answer. Photo blob URLs are freed. Tap targets ≥ 44 px. Mic labels fit at 360 px.
- **Tests:** 5 new server tests and a Node test of the hands-free state machine (9 cases), run from pytest.

### BUG-039 · Third review: a horn could lose the rider's answer (fixed)
- **Symptom (reviewer simulation):** after the BUG-038 fix, any sound of 250 ms or more while a reply was on its way dropped that reply, even a horn that was never sent.
- **Fix:** while the rider is talking, an arriving reply is **held**. If the sound was a bump or noise, the held reply is shown and played. It is dropped only when a new utterance is actually sent.
- **Also:**
  - The "steady hum" check averages the whole quiet window, not one sample, so quiet riders on a noisy street aren't thrown away.
  - The first 0.6 s after switching on only learns the room's noise.
  - A good utterance resets the noise count.
  - A chip or typed turn during a tap-to-talk recording frees the mic.
  - The first live status is announced to screen readers.
  - Switching hands-free off while the rider talks (tab hidden, mic lost) shows the held reply instead of losing it.
  - All 18 mic labels (6 states × 3 languages) were measured to fit at 360 px.
- **Tests:** the hands-free Node test now has 13 cases, including "a horn while a reply is on its way keeps that reply".

### BUG-040 · Security review: ten ways to lock out judges or spend the budget (all fixed)
Found by a read-only security review that wrote a test for each attack (11 of its 14 tests now fail, i.e. the attack is blocked; the other 3 were measurements and now show no effect).
- **Junk requests filled the shared rate limits** (blocker). Made-up rider/owner tokens or cookies counted against the same per-minute ceilings as real demos, so a script through the tunnel could 429 every judge; the passcode check ran after the limiter. → The passcode check runs first. Only cookies and links that belong to a real demo get their own allowance; anything else shares one separate "anonymous" allowance. A request carrying a made-up token counts as anonymous even with a real cookie.
- **A new random token per request skipped the per-visitor cap**, allowing unlimited guessing of the first prototype's 6-digit route codes. → Same fix, and the first prototype is now off (below).
- **A flood of new demos evicted judges' demos.** → A demo younger than `SANDBOX_UNUSED_MINUTES` is never evicted; a full server answers 429 instead.
- **Speech-to-text billed a 1.5 MB junk file as 262 s**, and new demos were free, so one visitor could drain the public pool. → Upload caps lowered (rider 400 kB, customer 1 MB); billing is capped at the clip's time limit, corrected to the provider's own measured length, refunded when no provider took the audio; and each real visitor IP also has its own budget share across all their demos.
- **The first prototype was live with weak checks** (no auth on `/api/routes`, ElevenLabs reading any text, a 1.8M-character `/api/ask` prompt, photos keeping GPS). → `/classic`, `/record`, `/r/…`, `/api/routes`, `/api/ask`, `/api/config`, `/media` and `/docs` are off unless `CLASSIC_ENABLED=1` / `API_DOCS=1`.
- **No request size limit** (60 MB JSON was read in full). → A body-size limit refuses oversized requests before reading them: 64 kB for JSON, about 1.2 MB for audio routes, 1.7 MB for photos.
- **The rider `choice` field was unbounded** (one request grew the order file to 61 MB). → Only a short option id is accepted; anything else is ignored.
- **A turn number far in the future silenced the rider for a day.** → Clamped to 5 minutes ahead; a "stale" reply now says where the server is, and the rider page catches up and resends once.
- **Repeating "pahunch gaya" inflated "reached the door".** → Counted once per rider session.
- **Smaller ones:** provider error text (which can include account details) was shown in `/capabilities` → only a short label; `POST /gate` had no limit → 10 tries a minute; another website could reset a visitor's demo through their cookie → reset and stage need a same-site request; the voice could be made to read back 60 characters of the rider's own text → echoed words are letters and digits only, 40 characters.
- **Tests:** 12 new tests in `tests/test_round2.py`; 133 pass.
- **Still open:** behind the default tunnel every visitor has the same address, so a determined attacker who creates many real demos can still crowd the shared ceiling for new visitors. Use a Cloudflare tunnel with `TRUSTED_PROXY_HEADER=cf-connecting-ip` for per-visitor limits; the stage demo is never affected.

### BUG-041 · Redesign review fixes
- **Map was dark on a light page:** the map's colours were picked once at load → picked on every draw and redrawn when the system theme changes.
- **Map labels overlapped at 360 px** ("Kalyani Pada Bus Depot" over "Apollo Medical (Bus)") → more candidate spots; a plain place name with no free spot is left out (it's still in the tray), You / Home / closed always shown.
- **"Order GK-2077" wrapped mid-number at 360 px** → kept on one line; the avatar hides below 380 px.
- **Passed places were a solid green disc** → grey "seen" ring with a green tick.
- **No gap between the address card and the next card** (a hidden helper sat between them) → gap applies to any later card.
- **Customer save bar took three rows on a phone** → one row (Discard, Save) under its note.
- **Host side cards clipped, host bar wrapped onto two lines at 1440 px** → fixed (no shrinking; the budget chip hides below 1600 px).

### BUG-042 · "स्कूल वाला" didn't pick the School Apollo (fixed)
- **Symptom (live check, real Groq Whisper):** "Apollo Medical ke paas hoon, school wala" was heard as "Apollo Medical के पास हूँ, स्कूल वाला" and got "which Apollo?" instead of the School Apollo's step.
- **Cause:** the spelling-tolerant word key turned English "school" into `scl` but Devanagari स्कूल into `skl`, so they never met. Same for "medical"/मेडिकल and "centre"/सेंटर (hidden until now by hand-written aliases).
- **Fix:** in English spellings, "sch" at the start sounds like "sk", and "c" sounds like "s" before e/i/y and "k" otherwise ("ch" unchanged).
- **Also:** iPhone clips are about 4× bigger per second than our recorder's, so short iPhone turns were over-charged against the daily speech-to-text budget → billing uses the provider's own measured length when it gives one.
- **Test:** `test_devanagari_feature_picks_the_right_duplicate_shop`.

### BUG-043 · Second review of the finals polish (all fixed but one note)
The read-only reviewer re-checked BUG-040 to BUG-042 and the redesign: verdict "fix first", 10 findings, 6 reproduced with its own tests. Now 4 of those 6 tests fail (problem gone); the other 2 are explained below.
- **Wrong passcode guesses through the shared tunnel could lock the gate for everyone.** → The right passcode always gets in; only wrong guesses are limited (30 a minute through the tunnel, 10 per real address). Use a long random passcode.
- **A few real demos through the tunnel could fill the shared ceiling and block every judge's turns.** → Through the tunnel a real demo keeps only its own allowance (cost is still bounded per demo and per visitor). New demos through the tunnel: at most 20 a minute.
- **ElevenLabs Scribe could under-bill:** its last word's end time was used as the clip length, so a 60 s clip with one early word was billed 0.7 s. → Scribe timings can only raise the bill; only Whisper's real file length can lower it.
- **The stage demo's cookie wasn't recognised after a server restart.** → Registered as known at start-up.
- **A "stale" reply from inside the order lock didn't say where to resume**, so the rider page couldn't catch up. → It does now.
- **The same-site check could refuse everyone if a tunnel rewrites the Host header.** → The browser's Sec-Fetch-Site decides; Origin is compared with Host or X-Forwarded-Host only when it is missing.
- **Customer recordings had no 60 s stop** and a Safari minute is close to the old 1 MB cap. → Stops itself at 58 s; cap 1.5 MB. Rider turns: request limit lowered to 600 kB.
- **Map: the "You" label had no priority**, so it could be drawn over another label. → You, then Home, get the first free spots.
- **Contrast below 4.5:1:** white on the dark-mode orange (3.2:1) and green (2.6:1), the "Unsaved changes" and orange tags, muted map labels. → Separate fill and text shades; all now 4.6:1 to 6.6:1.
- **Host bar took 4 rows at 360 px; some tap targets were 28–38 px.** → Two rows; all host controls 44 px; landmark names on the customer page have a 44 px tap area.
- **Also found while checking:** after switching to Marathi and refreshing, the rider's current step came back in Hindi → the re-said step is kept in the new language.
- **Phone script:** binds the server to this laptop only (reachable through the tunnel, not the venue Wi-Fi) and uses cloudflared automatically if installed (then limits are per visitor).
- **Not fixed (by design):** (1) through localhost.run every visitor has the same address, so a script with no cookie can still slow new visitors joining (20 new demos a minute); existing judges and the stage demo are unaffected. Fix on the day: install cloudflared. (2) An oversized upload sent without a length header is refused with 400 instead of 413 (still refused).
- **Tests:** 140 pass (7 new).
- **Re-check by the reviewer: "ship".** Follow-ups done: Replay after a refresh plays the step in the newly chosen language; one venue Wi-Fi address may use 4 demo shares of the budget (judges share one public address); README and `.env.example` ask for a long random passcode (a right guess always passes, so the limit can't protect a short one); the presenter's "Stage demo" tag has readable contrast in dark mode. Still open: on localhost.run a script can slow new visitors joining (install cloudflared for the finals).

### BUG-044 · Found while recording the demo video (fixed 12 Dec 2026)
- **A rider screen opened before the customer's first save gets "route updated" instead of the step.** The rider session remembers the route version it started with (none). After the customer saves, the rider's first turn ("East Gate pe hoon") is answered with "Customer ne raasta update kiya hai. Abhi aapko kya dikh raha hai?" and only the second turn gets the step. This is the live-demo order (rider view open beside the customer's while they record). Cause: `rider_turn` in `app/gk_api.py` treats any version change as mid-trip, even when the rider had no position yet. Suggested fix: re-ask only if the rider already had a position or step under the old version; otherwise adopt the new version and answer normally. Workaround: reload the rider view (or restart its session) after saving.
- **The customer's spoken answer to a rider's question sometimes adds no step.** "Big Bazaar se seedha aao, signal ke baad right lo, Shiv Mandir dikhega" (voice) worked in 2 of 3 recordings; once the app said "That answer didn't add a step". The drafting model's output varies between runs. Workaround on stage: tap Answer by voice again, or type the answer.
- **One ElevenLabs transcription returned an error (502)** for a 9 s customer recording; the same audio type worked on retry. The app showed "Couldn't turn the recording into text … You can type instead", as designed.
- **Fixes (12 Dec 2026):**
  - *Route updated on the first turn:* `rider_turn` now re-asks only when the rider had a place or step on the old version. A rider who opened the screen before the first save gets the step straight away. Tests: `test_rider_screen_opened_before_the_first_save_gets_the_step_not_route_updated`, and the mid-trip case still asks again.
  - *Answer added no step:* drafting runs at temperature 0, is told which saved landmarks the answer can end at (the customer's own names only, never the rider's words), and retries once with a firmer instruction if no step came out. Tests: one retry, stops after two tries, the hint never holds rider words. Not re-measured live.
  - *Scribe 502:* `voice.transcribe(fallback="on_error")` tries the other provider once, only after a network error, 429 or 5xx. Not after a timeout (it may still be running and billed), an empty transcript or a 4xx. Nothing is charged if no provider took the audio. Used for customer recordings and rider turns. Tests use a fake HTTP transport.

### BUG-045 · "I can't see Amul" placed the rider AT Amul (fixed 12 Dec 2026)
- **Found by:** checking closed-shop sentences against the rules for B3.
- **What happened:** the word splitter turns "can't" into "can" + "t", so the "not" disappeared and the rules read "I can see Amul" (a location). With the language model off (rules only), the rider would have been given the step from Amul.
- **Fix:** `expand_negation` in `app/rider_rules.py` rewrites can't / don't / isn't / won't / couldn't … to "… not" before matching, in the rules and in the resolver's clause check. Tests: `test_english_cant_is_a_negation_not_a_location`, `test_cant_see_amul_never_starts_the_amul_step`.

### BUG-046 · Found while building B1–B5 (fixed 12 Dec 2026)
- **The first version of the answer hint sent the rider's place name to the model.** It said "answering a question about “Big Bazaar”". That breaks the rule that a rider's words never reach the model (a rider could say a place name written as an instruction). Caught by the existing test `test_rider_words_never_become_a_step`; the hint now lists only the customer's saved landmark names, and the test also checks the hint.
- **"Is samay Market gali band rehta hai"** mixed genders (gali is feminine). The night-time phrases now say "Market gali wala raasta band rehta hai" / "Market gali चा रस्ता" / "The Market gali way", which is correct for any road name.
- **Offline: "2 step baaki" stayed on screen** after an offline tap that couldn't pick a step (two Apollo Medicals). The count is now recomputed for every offline answer.
- **Closed screen header said "Loading order…"** when a delivered order's link was opened fresh. It now says "GharKidhar", and the closing message is in the rider's language.

### BUG-047 · Reviewer's check of B1–B5 (fixed 12 Dec 2026)
The read-only reviewer said "fix first" with six major problems, each reproduced against the offline app. All fixed, each with a test in `tests/test_b_features.py` ("second review of B1–B5").
- **A delivery during transcription still gave directions.** The rider's link was checked before the 1–2 s of speech-to-text, not after. A turn finishing after "Mark delivered" got a step, and after a reassign it wrote into the new rider's session. Now checked again once the turn has the order lock.
- **A tap from an older screen used the new route.** After the customer re-records, place ids start again at l1, so "l1" can be a different place. Taps now carry the version they were shown; an older one re-asks where the rider is. The rider page notices a new version or a newly closed place (`route_key` in the 20 s status check) and reloads its places, map and offline pack.
- **"Shiv Mandir band ho gaya main Bus Depot pe hoon"** (no comma, as speech-to-text writes it) marked both places closed and lost the rider's position. Only the place just before the "closed" words counts now; the rider gets the Bus Depot step.
- **"Shiv Mandir ke paas raasta band hai"** (a closed road) was read as a closed shop and overrode the model's correct "blocked". Now a bare "band" with a road word is a closed road, and the rules only override the model for exact phrases like "band ho gaya".
- **An unsafe step stayed blocked after the customer fixed it**, because their original recording was still checked. Once they confirm an edit, the edited words are what count. A machine translation that reads as unsafe is dropped (riders hear the customer's wording) instead of hiding the step.
- **The safety check missed and over-flagged:** it missed "Patri cross karke aao na", "Pul se utar ke patri pe chal ke aao", "Patri ke saath saath chalo" and "…nahi to lamba ghoomna", and blocked "seedhi chadh ke", "Train se utar ke track 2", "wrong side parking". A "not" or a bridge word now only counts right next to the risky words.
- **Smaller ones:**
  - the night clock and delivery buttons used up Reset's rate limit (they now have their own);
  - the closed rider screen kept the customer's name and address;
  - "raat 11 baje ke baad" lost its closing time (the default 6 am end is allowed, and "11" must match the am/pm said);
  - the sketch data still carried an unsafe step's words;
  - a timed-out transcription was refunded though the provider may bill it;
  - an ElevenLabs key or credit error didn't try Groq;
  - a reassigned stage link lost the stage rate-limit exemption;
  - two shops with one name shared a single question;
  - "doesn't exist" never matched.

### BUG-048 · Reviewer's re-check of BUG-047 (fixed 12 Dec 2026)
- **Blocker: a bridge mentioned anywhere near the tracks made a crossing look safe.** "pul ke baad patri cross karo", "after the bridge cross the tracks" and "patri pe chalo pul tak" passed. A bridge, subway or foot over-bridge now only counts when it is the way across ("pul se", "via / take / use the bridge", "पुलावरून"), not "ke baad / ke paas / tak / after / near", and not "pul se utar ke" (getting off it).
- **"Raasta / gali / flyover band ho gaya"** was still read as a closed shop. A road word, or a road a step uses, right before the closed words now means a closed road.
- **Wrong side:** "wrong side aana padega", "wrong side le lo" and "ride on the wrong side" were missed. "Wrong side" now counts when it's how to move, but not where the rider may be ("galat side pe ho toh flyover se aao") or about parking.
- **Closing times:** the am/pm word must match the hour it was said with. "shaam 6" can't be saved as 6 am, and "subah" elsewhere in the sentence no longer excuses a wrong "raat 11". "raat 12 baje ke baad" keeps its default 6 am end.
- **Smaller ones:**
  - "wall pe seedhi laga ke chadh jao" (a ladder) is now caught;
  - a facing-only edit no longer stops the check on the recording;
  - repeated taps from an old screen no longer forget closed places the rider reported.
- **Third look (12 Dec 2026):** the reviewer tried 47 new phrasings. 9 unsafe ones still passed ("over bridge ke baad", "pul se pehle", "subway se mat aao track cross karo", "pul se jaane ki zarurat nahi patri cross karo"), and 11 safe ones were blocked ("patri cross karne ke liye pul se jao", "pul le lo"). It also found that "Bus Depot band ho gaya" now read as a closed road, because "depot" is in a step's road name. The fixes:
  - a bridge counts only when it's clearly the way across ("pul se / le lo / chadh ke", "via / take / use the bridge", "पुलावरून"), and never when "pehle / baad / paas / side / taraf / mat / utar" follows it;
  - a "don't" only counts right at the crossing verb;
  - the place's own name is ignored when looking for a road word;
  - "raat 12" means midnight;
  - the end hour can't borrow the start's "raat".
  All 47 phrasings are now tests. The rule errs towards flagging; the red note tells the customer how to say it instead.
- **Tests:** 329 pass.

### BUG-049 · The wrong-direction set found rider sentences that got a step they shouldn't (fixed 12 Dec 2026)
- **Destinations read as locations:** "Amul kidhar hai?", "I need to go to Amul", "Amul ja raha hoon", "Amul ki taraf ja raha hoon" and "West Gate ki taraf ja raha hoon" gave the step *from* Amul / West Gate. The rider isn't there yet. Now a question word, "go", a going verb or "taraf / towards" before any "hoon / am / आहे" makes the place a destination, and the rider is asked what they see.
- **"East Gate se aa raha hoon"** (coming from East Gate) was read as "at East Gate". It's now "passed East Gate".
- **"Amul ke paas hoon, ab kidhar jaun"** was read as a destination because of "kidhar". A location said first ("hoon") now wins.
- **Duplicate answers:** while "which Apollo?" was pending, "Depot wala" and "Bus depot ke saamne wala" matched the Bus Depot itself and gave the depot's step. A "... wala" answer to a pending which-one question now picks the shop.
- **Marathi glued suffixes:** "अमूलसमोर आहे" didn't match Amul. Devanagari words now also match without a trailing समोर / जवळ / कडे / पाशी / ला / त / वर / मध्ये / च्या.
- **Repeats:** "Ek baar aur bolo", "phir bolo", "dubara" weren't heard as "say it again".
- **"Market gali band hai, Bus Depot pe hoon"** asked a question instead of giving the customer's alternate from the depot.
- **Tests:** all 142 sentences are a test (0 wrong with the rules).

### BUG-050 · A closed lane was lost when Groq and the rules were combined (fixed 12 Dec 2026)
- **Found by:** the Groq run of the wrong-direction set (`docs/eval_results.md`), 1 wrong of 40.
- **What happened:** "मार्केट गली बंद है, बस डिपो पे हूँ" (Market gali is closed, I'm at the bus depot). The rules heard both parts; the model heard only "at Bus Depot". The merge took the model's answer and dropped the closed lane, and the resolver only looks at closed ways when the intent is "blocked". The rider was told to go through Market gali.
- **Fix:** the merge keeps every closed way either side heard and treats the turn as "closed way"; the resolver, too, turns any report that names a known closed step into "closed way" before deciding. A false "closed" costs the customer's other way or a call; a missed one sends a rider into a closed lane.
- **Found with it:** "Market gali band **nahi** hai" (it's open), "बंद नहीं है", "isn't closed" and "not blocked" were read as closed. A "not" within two words of the closed word now means open.
- **Tests:** 5 new tests; 4 new sentences in the set (146). Re-checked with Groq: 6 of 6 right.

### BUG-051 · Reviewer, essential tier (fixed 12 Dec 2026)
- **Blocker: "I am going to Amul" gave the step from Amul.** An "am" before "going" was read as "I am here". "am" / "I'm" right before going, heading, trying, on (my way), looking now doesn't count; "find", "looking", "heading", "trying", "way" mean a destination. "I am near Amul, where do I go" still starts from Amul.
- **Blocker: a "wala" answer beat a place the rider named.** While "which Apollo?" was pending, "Shiv Mandir pe hoon, school wali gali mein" gave the School Apollo's step though the rider was at Shiv Mandir. A "wala" answer now wins only if every place in the sentence is one of the options or the place an option's description names ("Bus depot ke saamne wala").
- **Marathi "from":** "मी अमूलहून आलो" (I came from Amul) was read as "at Amul". The -हून / -वरून / -कडून / -पासून endings now mark where the rider came from.
- **Cost figure:** a demo reset now starts it again; voices made ahead for offline use count as one-time setup, not per question; the setup line is hidden when it's ₹0. `docs/COSTS.md` now says Whisper's 10-second minimum can make the real bill higher.
- **"Why this reply?":** words written by the model (a place not on the route, what was closed) appear only if the rider actually said them; otherwise "a place not on this route".
- **Trust line:** one rider counts once per order (a restarted session or a second "pahunch gaya" isn't another trip); order reads run together.
- **Turn arrows (before they were shown):** "day" and "right in front" no longer draw a right arrow.
- **Tests:** 11 new sentences in the set (157, all right with the rules), 3 new API tests, 33 arrow sentences.

### BUG-052 · Reviewer, round 2 (fixed 12 Dec 2026)
- **Blocker: "closed, can't go" read as open.** Without the AI, "Depot pe hoon, market gali closed can't go" sent the rider down the closed lane: any "not" within two words cancelled "closed", including the one from "can't". Now only a "not" attached to the word counts ("band nahi hai", "बंद नाही", "not closed", "isn't blocked"); "band hai nahi ja sakte" and "closed, can't go" stay closed.
- **Blocker: an arrow could point the way a step says not to go.** "Don't take the left, go straight", "डावीकडे नाही, उजवीकडे वळा", "Left ki jagah right lo" showed a left arrow. Arrows now fail closed: any not / avoid / instead word in the step shows no arrows at all.
- **Arrow before "face Amul".** A step that starts with which way to face ("Amul ki taraf muh karke… left") showed a left arrow before the rider had turned. No arrows on any step with face-this-way wording, in the field or in the text.
- **A place asked for was read as "here".** "I am at the station looking for Amul", "main yahan hoon, Amul kidhar hai", "Amul kaise pahunchu", "take me to Amul", "Amul pe pahunchna hai" gave the step from Amul. A place now counts as where the rider is only with a "here" word right next to it ("Amul ke paas / pe / saamne", "at / near Amul", "अमूलजवळ", "Amul dikh raha hai"); otherwise a where/going word makes it the destination, and the app asks what they see.
- **Smaller:** "अमूलहून डावीकडे वळलो" (turned left from Amul) now counts as past Amul and asks; "Amul ke paas hoon to ab kidhar jaun" gives the step again ("to" = so); a "wala" about a road ("depot ke peeche wali service road") no longer picks the Apollo in front of the depot, while "डेपोसमोरचा" now does; the door nudge works when the only step home is an alternate and doesn't write "?. Gate ke andar".
- **Found while testing the delete:** the customer's card kept saying "Rider is at Amul" after the directions were deleted, and after a new save it could name a place from the old version (ids like l1 are reused). It now names places only from the version the rider was guided by.
- **Tests:** 18 new sentences in the set (175, all right with the rules), 16 arrow cases, 6 privacy tests.

### BUG-053 · Reviewer, round 3 (fixed 12 Dec 2026)
- **Blocker: a place the rider was going to was read as "here".** BUG-052's fix counted a place as "here" when a here-word sat next to it and an "I am" was anywhere in the sentence: "mujhe Amul ke paas jaana hai, main station pe hoon", "Amul ke paas kaise jaun main naya hoon", "Amul ke saamne wala ghar dhundh raha hoon", "अमूलसमोर पोहोचायचं आहे" all gave the step from Amul. Now the "I am / I can see" must belong to that place's own phrase, before any where/going word of it. Marathi "-आयचं" verbs (पोहोचायचं, यायचं, जायचंय) and "tak", "door hai", "will be", "aao" mean not there yet.
- **Blocker: arrows could still clash with the words.** "Bayen haath pe Amul, daayein mudo" showed left then right; "Keep Amul on your left and go straight" showed left. Arrows now need a turn verb right next to the direction ("right lo", "बाएं मुड़ो", "उजवीकडे वळा", "turn left", "take the first right"), and a step with a side ("haath", "on your left", "side", "rakh") or a turn back ("peeche mud", "palat") shows none. Some steps lose an arrow they used to have; none gains a wrong one.
- **Major: deleting directions left the old step in the rider's session.** The rider page restored the last reply on reload, and the host's "Why this reply?" still showed it. Deleting now drops the sessions of that address's orders.
- **Smaller:** "mandir wala" while asking which Apollo now asks again instead of starting from the mandir; deleting one judge's copy keeps the shared sample "Listen" clips; a file error while deleting voice clips is logged instead of failing after the directions are already gone.
- **Tests:** 15 new sentences (190, all right with the rules), 9 arrow cases (58), 2 privacy tests (8).

### BUG-054 · Reviewer, round 4 (fixed 12 Dec 2026)
- **Blocker: an "I am" before the place still won over a going word after it.** "main khada hoon Amul ke paas jaana hai", "मी उभा आहे अमूलजवळ जायचंय", "I am stuck Amul ke paas kaise jaun" gave the step from Amul. An "I am" before a place now counts only in the tight English form "I am at / near X", or when the place's own phrase has no going word.
- **Blocker: Marathi "towards".** "मी अमूलकडे येतोय / निघालोय" (coming / set off towards Amul) gave the step from Amul. A place glued to -कडे is where the rider is heading.
- **Blocker: arrows on come-back steps.** "Wapas aake left lo", "come back and turn left", "Reverse and take right" showed a bare arrow. These now show none.
- **Major: arrows could leave out a turn.** "Pehle right lo phir left" showed only Right. Arrows are now all or nothing: if any direction has no turn verb of its own, or there are more than three, none is shown.
- **Rider screen after delete:** an open screen kept the old step and "Phir se" replayed it until reload. On its next check it now clears the step, history and audio and shows "no directions".
- **Older wrong steps also fixed:** "Amul ke paas pahunchne wala hoon", "Amul aane wala hai", "Amul ab aayega", "I am almost at Amul", "Amul dikh raha hai door se", "Amul ka rasta batao" now ask instead of giving the step from Amul.
- **Tests:** 15 new sentences (205, all right with the rules), 8 arrow cases (66).

### BUG-055 · Reviewer, round 5 (fixed 12 Dec 2026)
- **Blocker: "from X I can see Y" started from Y.** "West Gate se Amul dikh raha hai", "वेस्ट गेटवरून अमूल दिसतंय", "Bus Depot se Shiv Mandir dikh raha hai" gave the step from the place the rider was only looking at (BUG-052 had made every "from" place count as passed). A "from" place is now passed only when a came/left word follows it in its own phrase, or nothing else is named or seen; otherwise both places stay and the app asks. "nazar aa raha" counts as seeing, not coming.
- **Blocker: either/or steps drawn as a sequence.** "Raat ko left lo, din mein right lo", "warna right lo", "otherwise take left", "left ya right" showed two arrows in a row. Any condition, choice or time-of-day word now means no arrows. Found while fixing: "या" matched inside "जवळच्या" and hid the U-turn arrow on the demo's Marathi step; Devanagari words now need a real word start.
- **Round 6 found one older gap:** "Amul se West Gate tak aaya", "अमूलहून वेस्ट गेटकडे आलो", "Shiv Mandir se Bus Depot ki taraf aa gaya" gave the step from the place the rider came from. With a came word and no other place the rider is at, the "from" place is now behind them and the app asks.
- **Tests:** 11 new sentences (216, all right with the rules), 7 arrow cases (73).

### BUG-056 · Found while writing the handoff file (fixed 13 Dec 2026)
- **"Phir se bolo" replayed a step that had since closed.** A rider given the Market gali step at 10:58 pm who said "phir se bolo" at 11:01 pm heard Market gali again, though it closes at 11 pm. "Haan samjha" did the same, and so did a repeat after the customer confirmed a shop on that step is gone. **Cause:** the repeat and ack branches replayed the last result without the closed/gone checks that a new location gets. **Fix:** `resolver.py` re-checks the step (`gone_stale`: unusable, closed now, or blocked this trip) and, if it no longer applies, answers afresh from the rider's position, giving the night detour with its reason, or a question. The rider page's **Repeat** button, which replays the saved audio on the phone, now asks the server again (or picks the step offline) when the step on screen has closed or left the route. **Watch:** any new "replay" path must re-check the step too.
- **Customer-only fields reached the rider's browser.** `rider_route_view` removed the customer's raw words (`source`) but still sent `edits` (with the customer's spoken correction, e.g. "Teesra nahi, chautha ghar"), `check` (review notes) and `from_question`. They were never shown, but they were sent. **Fix:** `CUSTOMER_ONLY` fields are stripped. **Watch:** new segment fields that hold the customer's words must be added to `CUSTOMER_ONLY`.
- **Reviewer follow-up (same morning):** the first version of the Repeat fix asked the server for "repeat", but after an offline tap the server still had the rider at the older place (Apollo), so it could replay that step. **Fix:** a stale Repeat now sends the rider's latest place as a tap (`choice` + route version): no AI call, an old-version tap is caught, and with no signal the phone picks the step. `stepStale` also treats a step from an older route version as stale. Checked in the browser: online at Apollo (s2), offline tap at Bus Depot (s1) at 10:58 pm, clock to 11:01 pm, Repeat sent Bus Depot and got the night detour (s5); a second Repeat played it on the phone with no request.
- **Second reviewer follow-up:** the same old-place problem through the language buttons. After an offline tap at Bus Depot, switching to Marathi replaced the phone's session with the server's (still at Apollo) and re-said the Apollo step. **Fix:** the language switch remembers the phone's place first and, when the phone is ahead of the server (an offline result or a stale step), re-asks from that place as a tap. A stale Repeat and this re-ask are labelled with the Repeat button's words ("Phir se" / "पुन्हा" / "Repeat") in the history, not a landmark id. Checked in the browser: offline tap at Bus Depot, then Marathi gave s1 in Marathi; new server test `test_a_tap_on_the_riders_place_after_11_pm_gives_the_detour`.
- **Tests:** 7 new (`test_b_features.py`, `test_privacy.py`); the 6 written first all fail on the previous code and pass now. Browser, keyless test server: GK-2077 Bus Depot at noon gave s1; with the demo clock moved to 11:30 pm and no reload, **Repeat** gave the night detour (s5) with its reason.

### BUG-057 · Test meter reload made one test fail on slow runs (fixed 13 Dec 2026)
- **Symptom:** `test_stt_billing_is_capped_and_refunded_when_no_provider_answers` failed now and then with `assert 23 == 3` (2 of 3 full runs while the machine was busy, then 12 clean runs).
- **Cause:** `guard.budget.reset()` (used only by tests) cleared the counters by forgetting the day, so the next count reloaded today's saved meter file. The meter writes that file at most every 5 s, so whether it existed depended on how slow the run was. Not an app bug: the app never calls `reset()`, and a real restart is meant to reload the file.
- **Fix:** `reset()` starts a clean meter for today without reloading the file. New test `test_budget_reset_does_not_reload_the_days_saved_file` forces the file write; it failed with the same `23 == 3` every time before the fix. 368 pass, five full runs in a row.
- **Watch:** tests that need a fresh meter should call `reset()`; don't add app code that relies on it.


### BUG-058 · Reviewer on the de-cluttered screens (fixed 13 Dec 2026, branch `ui-cleanup`)
- **Old directions:** after the places moved under the step card, the rider's slow-network hint still said to tap your place "upar / वर / at the top", and the host's guide said "Tap a place at the top". Both now say below / under the step. "Try to break it" said "Tap Mark delivered" and "Tap Pretend it's 11:30 pm", which are now on the Platform tab; the steps say so. `DEMO_SCRIPT.md` and `COSTS.md` pointed at the old "This demo, so far" card (now the Numbers tab).
- **Lost action:** a place that only had a missing step lost its Add/Remove photo buttons when the photo rings went. They're back on the gap row (and Add photo on the saved view).
- **Contrast:** "2 step baaki" and the "Try saying" label used the hint grey (about 2.7:1). Now the secondary grey (4.5:1+).
- **Tap size:** the customer's photo thumbnail gets a 44 px tap area; the Hands-free switch and the host tabs are 44 px tall.
- **Tooltip:** the fix mic's "Say a fix" tooltip no longer replaces "ELEVENLABS_API_KEY is not set" when there's no key.
- **iPhone:** a tap outside the step's More menu closes it on iOS too (caught on pointerdown, because iOS Safari sends no click for taps on plain areas).

### BUG-059 · Second design review (fixed 13 Dec 2026, branch `ui-cleanup`)
- **Rider's main sentence had far too much space between lines.** Each word sits in its own `<span class="w">` (for spoken-word highlighting), and gk.css gives every `:lang(hi)` element a line height of 1.6. The spans inherited that, so a 33 px sentence got 53 px lines instead of 47. Fix: `.big .w { line-height: inherit }`, Hinglish (Latin letters) at 1.26, Devanagari at 1.42 (`.big.dv`, set when the text contains Devanagari).
- **The first rider screen judges saw looked like an error.** GK-1042 starts with no saved directions, and the rider view showed an orange "Madad" tag, a bold three-line warning and an orange call button, with the mic still on (a recording could only get the same answer back). Now a calm waiting card, voice controls off until a route exists.
- **Demo tools vanished on projectors.** Below 1240 px wide the side column was hidden; at 1280×720 the tools card was below the fold with nothing showing it scrolls. Now kept from 1000 px, compact on short screens, with a fade.
- **Mic label cut to "Jagah bol…"** with the rider phone at 330 px: the bottom bar shrinks its side buttons and mic text below 340 px.
- **Watch:** anything that sets the rider's `route` must call `syncVoice()` (show(), caps() and refreshRoute() already do), or the mic stays off.
- **Reviewer on this round (fixed the same morning):**
  - **Hands-free could stay on with the mic disabled.** The new "no directions" check asked `hf.enabled`, which doesn't exist (`on` / `enabling` do), so if the customer deleted directions mid-trip hands-free kept listening (and paying for speech-to-text) with no way to switch it off. It now stops hands-free, or discards an open tap-to-talk recording.
  - **Dead mic at the demo's 1:00 step.** The rider page only learned of the first save from its 20 s check, so the mic stayed grey for up to 20 s. Now it checks every 6 s while waiting (the status check allows 12 a minute per order), and in the demo page the customer frame tells the host, which tells the rider frame to check at once. The message carries nothing the rider uses.
  - **After delete-then-save, the first tap failed silently.** Deleting set the rider's session to `null`, and the next turn threw at `sess.position`. The session now stays; only its place, step and blocked list are cleared.
  - **Smaller:** the waiting card cleared the old "N step baaki", "Try saying" chips and arrows; a server "no route" reply reloads the directions at once; the "Live for riders" dot class no longer clashes with the customer's live status card; long next-place names may wrap (only the arrow stays with the name).
- **Reviewer, second pass:** the save nudge could be refused by the status limit (12 a minute per order; the 6 s wait-poll used 10 and every customer action sent a nudge). Now the customer frame nudges only when what riders get changes (a new saved version, a delete, a place marked closed or back), the status read allows 30 a minute (new test `test_rider_status_check_allows_a_6_second_poll_plus_save_nudges`), and the 6 s poll drops to 20 s after 5 minutes of waiting. A delete also drops the old conversation kept for language switches (`lastTurns`) and any reply still on its way; coming back online with no directions shows the waiting card, not "what do you see?" under a disabled mic.

### BUG-060 · "Reset my demo" left both phones blank (fixed 13 Dec 2026)
- **Symptom:** after Reset my demo the customer and rider frames stayed empty (`about:blank`) until the page was reloaded. Found while checking the Beige rename on port 8000; it came in with the Round 2 reset (commit 97982f5).
- **Cause:** the reset cleared each iframe's `src` and then set the new address. Clearing `src` sends the frame to about:blank, and the new address, which differed from the old one only after the `#`, was lost.
- **Fix:** no clearing. Each reset adds `?r=N` to both frames' addresses (and the "Open in new tab" links), so the browser does a full load. Checked: two resets in a row, then an order switch, all load.

## BUG-061 · Typing bar covered a landmark button when voice was off (2026-12-13, user test)
- **Symptom:** at 360 px with voice input off, the automatically opened typing pill floated over the page and covered the middle of the "Bus Depot" button. Tapping a landmark is itself the fallback, so the fallback was blocked.
- **Cause:** `.typebox` was `position: fixed` above the bottom bar, over the content, and was auto-opened and focused.
- **Fix (`static/gk/rider.html`):** the typing row now lives inside the bottom bar (opaque, never over content). With voice off (`body.novoice`) the bar is `[Repeat] [type here] [Send]`: the mic, the Type button and the hands-free row are hidden, the field is not auto-focused (no keyboard over the buttons), and the page's bottom padding matches the shorter bar.
- **Checked:** keyless server, 360×740: all three landmark buttons on GK-2077 are the top element at their centre (`elementFromPoint`). **Watch:** anything else that becomes `position: fixed` above the bar.

## BUG-062 · A Hindi step on a Marathi/English screen looked like a mistake (2026-12-13, user test)
- **Symptom:** with Marathi chosen, the step was in Hindi and the follow-up ("…ला पोहोचल्यावर सांगा") in Marathi, with nothing saying why.
- **Cause:** by design a step with no saved wording in the rider's language is shown in the customer's own words (never re-worded on the spot: invariant), but the screen didn't say so.
- **Fix (`static/gk/rider.html`):** `show()` checks whether the step's `text` (and `facing`) has the rider's language; if not, a line under the step says "ही पायरी ग्राहकाच्या स्वतःच्या शब्दांत (हिंदी) आहे…" / "This step is in the customer's own words (Hindi). No English version is saved." and the step is tagged `lang="hi"` for screen readers. Works for restored and offline steps too (it is decided on the phone from the route).
- **Checked:** keyless server, typed steps (Hindi only): note shows in Marathi and English, hidden in Hindi.

## BUG-063 · With drafting off, the customer typed the directions twice; key names on screen (2026-12-13, user test)
- **Symptom:** "Type instead" opened a free-text box; after "Turn into steps" failed, blank step fields opened and everything had to be typed again. Notices named `ELEVENLABS_API_KEY` / `GROQ_API_KEY`.
- **Fix (`static/gk/customer.html`, `app/gk_api.py`):** `draftReady` comes from capabilities. When it is false the link reads "Add steps by typing" and opens the step fields directly, with one sentence explaining why; after each step the form reopens from the place the last step ended at, until a step reaches home. If drafting fails mid-way, the typed words stay on screen ("Your words") and the first sentence is pre-filled. No key names in any customer text or tooltip, or in the server's draft error (`/api/health` and the host's status pill still say which part is off).
- **Checked:** keyless server: Type → fields open, two steps added in a chain, saved, "Live for riders · v1"; page text has no `API_KEY`/Groq/ElevenLabs. Test `test_no_key_names_reach_the_customers_screen`.

## BUG-064 · Review fixes on the ordering app before first commit (2026-12-13)
- Rider app listed landmarks joined with arrows and "Door": that drew a path nobody confirmed (blocker). Now "Places you can start from", no arrows, closed/off-route places left out.
- A re-order kept the old rider link alive if that rider had only opened the order. Any earlier placed order now rotates the token (test `test_a_reorder_always_gets_a_fresh_rider_link`).
- "Back" from Ask the way left the assistant (and a hands-free mic) running behind the order screen: the frame is now unloaded (`about:blank`).
- Presenter login rewrote the URL to `/` (the shop) instead of `/host`; README said `/#stage`.
- Tracking could redraw over another page if the user left mid-poll; it now re-checks after the fetch and only writes when something changed. The whole page is no longer an `aria-live` region.
- Address menu opened off-screen when scrolled (now inside the sticky header). Quantity buttons are 44 px tall. A retried "delivered" (410) shows Delivered.

## BUG-065 · Earlier visitors saw placeholder names on the new ordering site (2026-12-13)
- **Symptom:** on the live link, a browser that had opened the app before F-61 showed "Meera", rider "Rider", and two saved addresses both called "Home".
- **Cause:** each visitor's private copy is built once; the new names in `demo_data.py` only reached new visitors.
- **Fix (`app/gk_api.py`, `_demo_payload`):** an old copy is upgraded once when it is read (rider name, restaurant fields, customer name, address label). Saved directions, tokens and questions are untouched. Test `test_older_visitor_copies_get_the_proper_names`.

