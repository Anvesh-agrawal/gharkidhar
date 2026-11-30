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
