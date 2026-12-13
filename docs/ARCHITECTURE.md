# GharKidhar: architecture and technical reference

This document describes how the system is built: the product model, the server, the voice and understanding pipeline, the front end, the sample data, the tests, the rules the code must never break, and the known limits. File and function names refer to this repository.

## 1. The product

### The problem
In Indian cities the map pin gets riders near the house but not to the door. The demo story: a customer lives **west** of a Mumbai suburban railway station, but the pin sends riders to the **east** side. Every rider calls, and the customer explains the same detour every time ("take the Station Road flyover to the west side, Amul is outside West Gate, face Amul, third house in the left lane").

Zomato has offered voice notes at checkout since 2020. The difference:

| A voice note | GharKidhar |
|---|---|
| One fixed recording | Answers from where the rider is **now** |
| The customer's language only | The rider's language |
| Can't handle a correction | Handles corrections, closed lanes, two shops with the same name |
| Never improves | Improves with every delivery: rider questions become new steps the customer confirms |

### The two roles
- **Customer (address owner):** records directions once ("Riders usually call you from where? What do you tell them?").
  1. GharKidhar drafts landmark steps and reads them back.
  2. The customer fixes details by voice ("teesra nahi, chautha ghar") or by typing.
  3. The customer confirms each step and taps **Save for riders**.
  - Directions belong to the **address**, not the order.
- **Rider (assigned to one order):** says what they see. They get:
  - one confirmed step, which says which way to face before saying "left";
  - one discriminating question ("East Gate ka board hai ya Amul ki dukaan?");
  - or a handoff ("Contact customer", labelled demo; no real calling).
  - Rider access ends at delivery or reassignment.

### The key demo moment (from the original spec)
1. The rider says "East Gate pe hoon" and hears the flyover step.
2. Halfway through playback they say "East Gate nahi, Amul ke saamne hoon".
3. The old audio stops at once, and the step from Amul plays (with the corrected "chautha ghar").
4. If two shops match, it asks which one. It must also work when the speaker paraphrases, speaks Marathi, or records a completely different route.

### How the app treats what riders say

| Rider says | App does |
|---|---|
| "Amul ke saamne hoon" | At Amul: give the step from Amul |
| "Amul jaana hai" | Amul is where they're going: ask what they see now |
| "Amul dikh nahi raha" | Denied: keep the last confirmed position, ask |
| "Station ke paas hoon" | Vague: ask one question using saved landmarks |
| "Haan samjha" / "Phir se bolo" | Acknowledge, or repeat the same step. Advance only on a new location. |
| "Flyover band hai" | That segment is blocked: give the customer's alternate, or offer a handoff |
| "Pahunch gaya" | Arrived: guidance ends (the order is not marked delivered) |
| "Amul band ho gaya" | Shop closed: ask what else they see, and ask the customer "Is Amul still there?" |

---

## 2. Architecture

```
Customer view (iframe)                         Rider view (iframe or phone)
  record ─► POST /addresses/{aid}/transcribe     speak/type/tap ─► POST /orders/{oid}/turn
            (ElevenLabs Scribe)                     1. turn_id / seq checks (replay, stale) — before paying for STT
  draft  ─► POST …/draft  (Groq extract +          2. STT (Groq Whisper) outside the order lock
            drafting.py validation)                3. interpret: rider_rules (always) + Groq (validate ids) → merge()
  fix    ─► POST …/draft/correct (rules, else      4. resolver.resolve(): plain code picks ONE confirmed step /
            Groq) → pending change → confirm          question / choices / handoff
  save   ─► POST …/publish (safety gate,           5. explain() → "why"; save order ∥ TTS (ElevenLabs, cached)
            translate hi→mr/en, rev+1)             6. reply: display text, spoken text, audio_b64, why, timing_ms
                    │                                              ▲
                    └──── published route (address doc) ──────────┘
Host page ("Beige"): order tracker, "Why this reply?", demo stats & cost, platform actions
(delivered / reassign / new delivery), demo clock, stage code, QR for the rider's phone.
```

**Files:**

| Area | Files |
|---|---|
| Server entry and middleware | `app/main.py` |
| GharKidhar API (all `/api/gk/*`) | `app/gk_api.py` (1,949 lines, the heart) |
| Settings | `app/config.py` |
| Storage | `app/storage.py` |
| Limits and budget | `app/guard.py` |
| Speech in and out | `app/voice.py` |
| Groq client | `app/ai.py` |
| Customer drafting and corrections | `app/drafting.py` |
| Rider meaning | `app/interpret.py` (Groq + merge), `app/rider_rules.py` (rules) |
| Decision | `app/resolver.py` |
| Explanations | `app/explain.py` |
| Safety, hours, photos | `app/safety.py`, `app/hours.py`, `app/photos.py` |
| Language helpers and fixed sentences | `app/lang.py`, `app/phrases.py` |
| Sample orders | `app/demo_data.py` |
| Old prototype only | `app/geo.py`, parts of `app/ai.py`, `static/index.html`, `record.html`, `ride.html`, `common.js`, `app.css` |
| Pages | `static/gk/host.html`, `customer.html`, `rider.html` + shared `gk.js`, `gk.css` |
| Vercel entry | `api/index.py` (re-exports the app), `vercel.json` |

---

## 3. Backend in detail

### 3.1 Startup and middleware (`app/main.py`)
- **Startup:**
  - `make_store()` chooses Supabase if `SUPABASE_URL` and the service key are set, else local.
  - The `lifespan` hook calls `store.setup()`. If that throws, it **silently falls back to `LocalStore(./data)`**.
  - Then `gk_api.load_stage()` runs.
- **Middleware**, outermost first:
  1. **BodyLimit:** 413 on large bodies. `/turn` 600 kB; transcribe, inbox, correct and photos 1.7 MB; classic routes 9 MB; everything else 64 kB.
  2. **fresh_pages:** `Cache-Control: no-store` on the API and `no-cache` on pages and static files (BUG-034), plus `nosniff` and `no-referrer`. There is no CSP or HSTS.
  3. **classic_switch:** returns 404 for the Round 1 prototype paths (`/classic`, `/record`, `/r/`, `/api/routes`, `/api/ask`, `/media/`, `/api/config`) unless `CLASSIC_ENABLED=1`. The `/docs` API docs are off unless `API_DOCS=1`.
  4. **passcode_gate:** only when `DEMO_PASSCODE` is set.
     - `gk_pass` cookie, 30 days;
     - the API returns 401, pages send you to `/gate`;
     - wrong guesses are limited to 10 per minute per IP (30 for local or tunnel traffic).
  5. **rate_limit:** on `/api/*`; see section 3.5.
- **Pages:**
  - `/` → `static/gk/host.html`;
  - `/embed/customer` and `/embed/rider` serve the views;
  - `/api/health` is open.
- **Credentials:** always in the URL **fragment** (`#aid=…&t=<owner_token>`, `#oid=…&t=<rider_token>`), so they never reach server logs. Pages send them as the `x-owner-token` / `x-rider-token` headers.

### 3.2 Config (`app/config.py`)
- Loads `.env.local`, then `.env`, except on Vercel / AWS Lambda, where it reads only real environment variables (a key file must never reach a hosted preview). The old `NEXT_PUBLIC_*` names still work.
- **Models:**
  - `GROQ_CHAT_MODEL=openai/gpt-oss-120b` (reasoning_effort low);
  - `GROQ_STT_MODEL=whisper-large-v3`;
  - `ELEVENLABS_TTS_MODEL=eleven_flash_v2_5`;
  - `ELEVENLABS_STT_MODEL=scribe_v1`.
- **Providers:**
  - `STT_PROVIDER=elevenlabs` (customer);
  - `ASK_STT_PROVIDER=groq` (rider);
  - `TTS_PROVIDER=elevenlabs` (`browser` = no paid voice);
  - `RIDER_INTERPRETER=groq|rules`.
- **Storage:** `STORAGE_BACKEND` defaults to supabase when keys exist, else local.
  - `SERVERLESS` (Vercel or Lambda) moves data and cache to `/tmp` and turns off the doc cache.
- **Access:**
  - `DEMO_PASSCODE` (gate);
  - `DEMO_ADMIN_CODE` (stage);
  - `APP_URL` (base for QR codes and links).
- **Sandboxes:** `SANDBOX_IDLE_HOURS` 6, `SANDBOX_UNUSED_MINUTES` 20, `SANDBOX_MAX_TOTAL` 500, `SANDBOX_MAX_PER_IP` 30.
- **Limits:**
  - `RATE_LIMITS` on;
  - daily caps;
  - `BUDGET_STAGE_RESERVE` 0.4 and `BUDGET_SANDBOX_SHARE` 0.15;
  - `TRUSTED_PROXY_HEADER` (e.g. `cf-connecting-ip` behind Cloudflare).
- **Prices, for the cost display only:**
  - `PRICE_GROQ_PER_M_TOKENS` 0.71;
  - `PRICE_TTS_PER_1K_CHARS` 0.05;
  - Scribe 0.22/h, Whisper 0.111/h;
  - `USD_INR` 96;
  - `PRICES_CHECKED` "12 Dec 2026".
  - Method and sources are in `docs/COSTS.md`.

### 3.3 Storage (`app/storage.py`, cache in `gk_api.py`)
- Each document is one JSON object: `LocalStore` writes `data/{path}.json`, `SupabaseStore` uses the `route-data` bucket. Private blobs (photos) go to `blobs/`.
- **Paths:**
  - `gk/addresses/{aid}`, `gk/orders/{oid}`;
  - `gk/sandboxes/{sbid}` plus `gk/sandboxes/_index`;
  - photos at `gk/{aid}/{16hex}.jpg`.
- **Cache and locks:** `get_doc`/`save_doc` keep a write-through in-process cache (deep copies), which is why **editing `data/*.json` by hand has no effect until a restart**. `_lock(key)` is a per-id `asyncio.Lock`. Both live in memory, so the app assumes **one process**.
- **On disk:**
  - `.cache/budget-YYYY-MM-DD.json`: daily totals;
  - `.cache/tts/<sha256(voice|model|lang|text)[:24]>.mp3`: the voice cache, shared across sandboxes.

### 3.4 Data model (real field names)
- **Address:**
  - identity and owner: `id, base ("addr-a"), sandbox, order_ids[], owner_token`;
  - versions: `rev, published, draft, history[]`;
  - customer side: `inbox[], photo_keys[], consent{notice:"privacy-v1 (12 Dec 2026)", at}, label, customer_name, address_text, partner, demo, demo_script`;
  - map hints: `pin, places{name:[lat,lng]}, via_places`;
  - timestamps: `updated_at, _saved_at`.
- **Draft:** `version, base_rev, transcript, landmarks, segments, destination, gaps, pending[], issues[], engine (groq|manual|copy|answer)`.
  - A pending change is `{id:"p-{sid}-{field}", segment_id, field (text|facing), before, after{hi_latn,hi}, phrase, utterance, engine}`.
- **Published route:** `landmarks, segments, destination, gaps, rev, published_at, translation_issues`.
- **Landmark:** `id (l1…), name, aliases[], feature (e.g. "School ke bagal wala"), side (east|west|""), lat, lng, pin_source, off_route`, optional `photo{key,w,h,at}`, `gone_at`.
- **Segment:**
  - `id (s1…), from (landmark id), to (landmark id | "home"), via, via_point, source (the customer's raw words)`;
  - `alternate_for (segment id)`;
  - `facing{hi_latn,hi,mr,en}|None` and `text{hi_latn,hi,mr,en}`;
  - `confirmed, check`;
  - optional: `closed{from,to}`, `edits[{field,before,after,said,at}]`, `from_question`.
- **Gap:** `{id:"g-{lid}"|"g-{lid}-home", from, to}`. A gap is a missing stretch, shown as a "Missing step" row.
- **Inbox question:** `id, key, kind (… | landmark_gone), order_id, lid, lm_name, place, quote (the rider's words, always escaped), question{en,hi_latn}, count, status (open|answered|dismissed|expired), new_segments, resolution`.
- **Order:**
  - `id, display_id (GK-1042), sandbox, address_id, items, rider_name, partner`;
  - `rider_token, session, status (active|delivered), delivered_at, old_riders[{tag,why,at}]`;
  - `metrics{sessions, completed, turns, interruptions, handoffs[], guidance_ms[], arrived_sessions[], arrivals[]}`. `arrived_sessions` drives "arrivals without a call".
- **Rider session:** `id, rev, lang, position, active_segment, blocked[], pending{kind (locate|dup|…), options, attempts}, last_seq, last_result, turns[] (last 30), ended, ended_reason, gone[]`.
- **Sandbox:** `{id (32 hex), created_at, stage, addresses{"addr-a":…}, orders{"GK-1042":…}, clock}`.

### 3.5 Sandboxes, credentials, stage, limits (`gk_api.py`, `guard.py`)
- **Private demo per visitor:** `GET /api/gk/demo` creates or reuses a sandbox, identified by the `gk_sb` cookie (httpOnly, SameSite=Lax). It holds its own copies of both orders.
  - Caps: 500 in total and 30 per IP. **The per-IP cap doesn't apply to local or tunnel traffic**: through `localhost.run` every visitor looks local. Idle sandboxes are swept after 6 h; unused ones after 20 min. **Sweeps only run when a new sandbox is created.**
- **Credentials:**
  - `owner_token` per address; `rider_token` per order;
  - compared in constant time;
  - a delivered or reassigned rider gets **410**, with the reason.
- **Stage mode:** `POST /demo/stage {code}` checks the code against `DEMO_ADMIN_CODE`. It's a fixed sandbox that is never swept, has a 30-day cookie and skips the shared limits.
- **Demo clock:** `POST /demo/clock {time:"23:30"|null}` makes night closings showable. The rider screen then says "Demo time" so it's honest.
- **Reset:** `POST /demo/reset` rebuilds both orders but **keeps the tokens**, so open phones keep working. It also clears the photos, clock and cost figure.
- **Platform actions:** `POST /demo/orders/{display_id}` with `{action: delivered|reassign|reopen}`. The four state-changing demo calls also require a same-site request (`Sec-Fetch-Site`, or Origin matching Host).
- **Rate limits** (`guard.py` `RULES`): an in-memory 60 s window, per resource and per client.
  - Per resource: turn 20/min, transcribe 8, draft, correct, publish and inbox-answer 6 each, and so on.
  - A global 300/min per IP.
  - Unknown credentials share one "anon" bucket.
- **Daily budget** (`Budget`): Groq tokens, TTS characters, STT seconds.
  - The stage demo can use the full cap.
  - Everyone else is held to the smallest of:
    - the cap minus what's used;
    - 60% of the cap minus all public spend;
    - 15% of the cap per sandbox;
    - 60% per IP (again, not for local or tunnel traffic).
  - **Over budget degrades, never errors:**
    - Groq → the rules interpreter, and the customer types steps;
    - STT → `stt_failed` plus typing;
    - TTS → text only (`tts_ok:false`).
  - When Groq is off or used up, the host's health pill says "Rules only" (it's hidden below 1000 px), and the rider view's status tooltip says "rules only". There's no footer.

### 3.6 Endpoints (prefix `/api/gk`)
- **Demo host** (cookie):
  - `GET /demo`;
  - `POST /demo/reset`, `/demo/orders/{display_id}`, `/demo/clock`, `/demo/stage`;
  - `GET /demo/metrics` (stats + cost in ₹);
  - `GET /demo/last-turn?order=` ("Why this reply?");
  - `GET /demo/qr?order=` (SVG; header `X-Rider-Url-Https`);
  - `GET /capabilities` (open).
- **Customer** (`x-owner-token`), under `/addresses/{aid}`:
  - `GET` (view);
  - `POST transcribe`; `POST draft` (also takes `gap_id` answers); `POST draft/segments` (typed step);
  - `POST draft/correct` → pending; `PATCH draft/segments/{sid}` → pending;
  - `POST draft/pending/{pid}` (confirm or discard);
  - `POST draft/segments/{sid}/ok` (409 if unsafe); `DELETE draft/segments/{sid}`;
  - `POST publish`;
  - `POST edit` (copy published → draft); `DELETE draft`;
  - `DELETE directions` (delete everything; see below);
  - `GET audio?which=draft|published|pending` (read-back);
  - `POST inbox/{qid}/answer` (the customer's answer → draft step; **rider words never go to the model**);
  - `POST inbox/{qid}` (dismiss | done | still_there | gone);
  - `POST landmarks/{lid}/gone`;
  - `POST draft/segments/{sid}/hours` (night closing);
  - `GET live` ("Rider is at Amul · Next: …", landmark names only, **never GPS**; only if the session rev = the published rev);
  - `POST|DELETE|GET photos/{lid}` (max 12; the browser re-encodes the photo, and the server strips any EXIF/GPS that's left).
- **Publish gate:**
  - refused while there's no step, a pending change, an unconfirmed step or an unsafe step;
  - translates hi → mr/en (section 4.3), then `safety.drop_unsafe_translations`;
  - bumps `rev`, records consent, clears the draft, garbage-collects photos.
- **Delete directions:**
  - clears the draft, published route, inbox and photos;
  - sets `session=None` on every order for that address;
  - calls `voice.forget()` on that address's cached clips (keeping lines shared with the sample routes).
- **Rider** (`x-rider-token`; 410 after delivery or reassignment), under `/orders/{oid}`:
  - `GET` (route view, `route_key`, trust line, demo clock, session, strings);
  - `POST session {lang, restart}`;
  - **`POST turn`** (section 4.6);
  - `POST interrupt` (counts only);
  - `POST handoff` (logs, asks the customer, fake `host_action`);
  - `POST end` (ends guidance; doesn't deliver);
  - `GET audio?turn_id=`;
  - `GET status` (polled about every 20 s);
  - `GET pack?lang=` (offline pack of safe confirmed steps);
  - `GET steps/{sid}/audio` (prefetch);
  - `GET photos/{lid}`;
  - `GET metrics`.

### 3.7 Supporting modules
- **`safety.py`:** word lists in Hindi, Marathi and English, checked clause by clause. It flags:
  - `railway`: crossing or walking on tracks, unless a bridge, foot over-bridge or subway is clearly the way across, or the step says not to;
  - `climb`: walls or fences; stairs are fine;
  - `wrong_way`.
  - Enforced in the customer view, "looks right", publish, and the resolver's `unusable()`, so unsafe steps are never shown, spoken, packed or voiced.
- **`hours.py`:** closing windows that can cross midnight, in Mumbai time. `now_minutes(override)` uses the demo clock. `said_in` keeps hours only if the customer actually said those times. Tests pin "now" to noon.
- **`explain.py`:** `explain()` → `{heard, by, understood:[chips], decided, rule}`, built only from validated ids and the resolver's reason. Free text appears only if the rider actually said it (`_said`).
- **`photos.py`:** `clean_jpeg` keeps only the image data, drops EXIF/GPS, XMP, ICC and comments, and rejects non-JPEG files, multi-frame files, sizes outside 64–2048 px and files over 1.5 MB.
- **`geo.py`:** GPS maths for the old prototype only. **GharKidhar never uses rider GPS.**

---

## 4. Voice and understanding pipeline in detail

### 4.1 Speech-to-text (`voice.transcribe`)
- **Who uses what:**
  - customers: ElevenLabs Scribe, which is better on names;
  - riders: Groq Whisper, which is faster.
- **Settings:**
  - language codes: Scribe 3-letter (`hin`/`mar`/`eng`), Whisper 2-letter; `temperature=0`;
  - **no Whisper prompt**: landmark hints made it merge words (BUG-014), so names are matched after transcription.
- **Fallback (`on_error`):** the other provider is tried only if the first never answered (network, 401/402/403, 429, 5xx). Timeouts, empty transcripts and 400/413/422 are not retried.
- **Audio checks:**
  - the format is sniffed from the file's first bytes (BUG-004);
  - rider: 20 s and 400 KB; customer: 60 s and 1.5 MB;
  - under 800 bytes gives 422, an unknown format 415.
- **Billing:** charged up front, then corrected from the provider's own duration. Refunded if no provider took the audio.
- **On failure:**
  - customer: 502, and typing opens;
  - rider: HTTP 200 with `action:"stt_failed"` and `offer_typing`; no turn is recorded. Three failures in a row switch hands-free off.

### 4.2 Text-to-speech (`voice.speak`)
- `eleven_flash_v2_5`, `mp3_44100_64`, 15 s timeout, maximum 600 characters.
- The configured voice is tried first, then the fallback voice. A 402 or 404 blocks that voice for the life of the process (BUG-002).
- **Marathi is spoken with the `hi` language code**, because Flash v2.5 rejects `mr`; Marathi Devanagari read as `hi` comes out correctly.
- **Cache:** keyed by voice, model, language and text. A cache hit costs nothing.
- **On failure:** the reply is text only, and the rider sees "Couldn't play the voice. Read the step above." There's no browser speech fallback in the GharKidhar pages.

### 4.3 Customer drafting (`drafting.py`, `ai._chat`)
- **Extract:** `extract()` sends the transcript to Groq (temperature 0, 2,500 tokens, 40 s, JSON).
  - Prompt rule: use **only what was said**.
  - Output:
    - `landmarks[] {key, name, aliases, feature, side, not_on_route}`;
    - `segments[] {from, to|HOME, via, facing_hi_latn, facing_hi, text_hi_latn, text_hi, source (verbatim excerpt), closed_from, closed_to}`;
    - `destination`, `stuck_points`.
  - Roads and bridges go in `via`, not landmarks. Places with the same name get a `feature` to tell them apart.
- **Validation** (`merge_extraction`):
  - **Landmarks:** a name the customer didn't say is dropped ("Ignored X: you didn't say it"). A segment's start landmark must be named in its own words.
  - **Source and grounding:** a `source` that doesn't match the transcript marks the step unconfirmed. `grounded()` requires left/right and ordinals to match the source.
  - **Script:** if the Devanagari disagrees with the Roman text, the Roman text is spoken instead.
  - **Hours:** kept only if said.
  - **Alternates and ids:** two segments with the same start and end but a different `via` become an **alternate**. The server assigns its own ids.
- **Facing:** an orientation phrase ("Amul ki taraf muh karke khade ho") is stored separately (`split_facing`). The rider always hears **facing first, then the move, then "tell me when you reach X"**, so "left" never comes before the rider knows which way to face.
- **Gaps:** `compute_gaps` finds missing stretches, and `gap_question` asks how to get from A to B. A partial route **can** be published, and the gap is shown where it occurs.
- **Corrections** (`correct()`):
  1. **Rules first:** "teesra **nahi**, chautha ghar" swaps the ordinal only if **exactly one** step contains the old one, keeping the -a/-i/-e endings in both scripts. Otherwise it tries a left/right swap under the same one-hit rule.
  2. **Groq if the rules don't match:** every new word must come from the old text or the spoken fix.
  - Either way the result is a **pending** change with before and after, shown as an orange diff card. Nothing changes until the customer confirms.
- **Translation at publish** (`translate()`): Hindi → Marathi and English, two attempts. Each must pass `same_meaning`: the same directions, ordinals and capitalised names. Otherwise that language is left out and riders hear the Hindi wording (BUG-022).
- **No Groq key:** the draft returns `manual:true` and the customer types steps (From / To / facing / what to do). Rule-based corrections still work.

### 4.4 Rider meaning (`interpret.py`, `rider_rules.py`)
- **The rules interpreter** (`interpret_rules`) **always runs**.
  1. **Clauses:** split on punctuation and on lekin/magar/but/पण; "can't" is expanded to "can not".
  2. **`find_mentions`:**
     - matches landmark names by spelling skeleton (`lang.skeleton`: "Amul", "amool" and "अमूल" all match), longest name first;
     - strips **Marathi endings glued to names** ("अमूलसमोर" = in front of Amul; -हून/-वरून/-पासून = from, which marks an origin; -कडे = towards);
     - one distinctive word of a multi-word name counts ("Mandir");
     - a generic word that fits several places ("gate") becomes a fragment.
  3. **Per clause, in order:**
     - **gone** shop or sign: "Amul band ho gaya" (but "flyover band hai" is a closed road);
     - **closed way** (`_closed`): "band nahi hai" and "not closed" mean open; "can't go" doesn't make it open;
     - **negation**: the place nearest before "nahi", else the first after it;
     - **each place**: going there (DEST/GOING/TOWARD/Marathi -ायचं words), here (`BE`/`LOCATION` words, and only if `_here_next_to` **and** `_says_here` both hold), seen from far away (`FAR`), or an origin.
  4. **Origin:** "X se aaya" means passed X.
     - "West Gate se Amul dikh raha hai" means **at** West Gate, looking at Amul, so both places stay and the app asks.
     - "Amul se West Gate tak aaya" means passed Amul.
  - **Intent priority:** blocked > location > destination > gone > not_seen > passed > fragment > arrived > repeat > ack > no > vague.
- **Groq** (`interpret()`, temperature 0, 400 tokens, **8 s timeout**) gets:
  - the order's landmarks (id, name, aliases, feature) and segments (from/to names, via);
  - the last confirmed position;
  - the open question.
  - An `AIError` (no key, budget used, timeout, HTTP error) falls back to the rules. A malformed reply raises a different error and gives a 500 (section 9).
- **`validate()`:** **every landmark and segment id the model returns is filtered to this order's ids.** Free text survives only in three places: `unknown_places` (40 characters each), `blocked.mention` (60) and fragment text; these can be spoken back (section 9). **The model can only point at existing ids; it can never create a step.**
- **`merge()`:** the model wins by default, except:
  - the rules win when the model says unclear or vague and the rules found anything definite (a place, arrived, ack, repeat…);
  - the rules win on "gone" when an exact gone phrase matched;
  - **blocked = the union of both** (BUG-050: missing a closure sends a rider into a closed lane; a false one only costs a detour);
  - **negation clash** (the model places the rider at a place the rules saw negated) → `conflict`, and the resolver asks;
  - places with the same name: the model's group is widened to all of them, and the resolver asks using the feature.

### 4.5 The decision (`resolver.py`), with no model involved
Order of checks in `_resolve`:
1. No published route → `handoff_offer` (no_route).
2. A rider-named blocked segment → `blocked`.
3. A conflict → ask.
4. **Answer to an open "which one?" question:** "School wala" is matched by `feature` (`_feature_match`, Marathi-glued too). A "wala" about a *different* place ("mandir wala") asks again.
5. `arrived` → the session ends.
6. `repeat` → the same result; a different language gets the same step re-rendered. **If that step has since closed, been confirmed gone or been blocked (`gone_stale`), it answers afresh from the rider's position instead** (BUG-056).
7. `ack` → stays put (with the same re-check); a question with one option jumps to it.
8. `no` → ask.
9. `blocked`:
   - start from the named place, or use the customer's **alternate** (same start, `alternate_for` the blocked step or the same end, and usable);
   - otherwise → handoff.
10. A shop reported gone, with no place named → ask `gone_noted`.
11. Location:
    - groups of different places → ask `conflict`;
    - one group of several different places → feature match, or ask `which_of`;
    - same names → feature match, or "which one?" (`which_dup`), or a handoff when the customer gave no way to tell them apart (`dup_no_feature`);
    - a single place → `at()`.
12. Fragments, destinations, not-seen, passed, unknown places and vague answers → a question. **Position never moves on these.**

- **`at(lid)`:** a landmark the customer confirmed as gone → other starts or a handoff. Otherwise `outgoing()` picks a **confirmed** step **leaving** that place: the primary, else the alternate. It skips:
  - blocked steps;
  - unusable steps (unsafe, or to or from a gone place);
  - steps closed now (night closings; using the alternate adds "this way is closed at this hour").
- **No usable step:**
  - `closed_now_none` or `blocked_none`;
  - `gap_before` ("I have directions from Amul…") or `gap_after`.
- **Never** reverse a segment or swap left and right. **Never** guess the side of the tracks from the pin. Start options are the first route root plus the start of the final stretch home (e.g. East Gate and Amul).
- **Questions** (`ask()`): asking the same kind again bumps `attempts`. From attempt 1, typing is offered. **From attempt 2, `offer_choices`:** all places, typing and contact the customer.
- **Actions:** `instruct`, `clarify`, `offer_choices`, `handoff_offer`, `arrived`, `ack`, `repeat` (plus `stale`, `stt_failed`).
  - **Each instruct carries a `segment_id`, so tests check the decision, not the wording.**

### 4.6 The turn endpoint (`POST /orders/{oid}/turn`)
- **Inputs:** form fields `turn_id` (a UUID from the browser), `seq` (increasing, the phone's ms clock), `text | choice | audio`, `rev`, `lang`, `want_audio`, `duration_ms`.
- **Before paying for STT:**
  - a `turn_id` seen before → the stored answer (`replayed:true`);
  - `seq` ≤ `last_seq` → `stale`.
- **STT runs outside the order lock.**
- **Inside the lock:**
  - re-check scope;
  - **if the customer saved a new version** while the rider had a position (or a tap came from an old screen) → reset and ask (`rev_changed` / route_updated);
  - tap → `_choice_interp`, else `interpret`;
  - then `resolve` → `explain` (`why`) → `timing_ms {stt, interpret_and_decide, tts, server_total}`;
  - **save the order and make the speech in parallel** (`asyncio.gather`).
- **After the lock:** questions to the customer for `ASK_REASONS` (an unknown place, a missing step, a blocked way with no alternate or an unknown blocked way, same-name places with nothing to tell them apart) and for up to two gone landmarks.
- **Reply language:** Hindi is **spoken in Devanagari but shown in Roman Hinglish** (BUG-003). Marathi and English use the translation, else fall back to the Hindi wording. Fixed sentences come from `phrases.py`.
- **Interruption:** the client stops playback and moves to a new `turn_id`. A late reply fails `isCurrent` and is **dropped, never played**. `POST /interrupt` only counts it.
- **Retries:** the client retries once on a network error with the **same** `turn_id`.

### 4.7 `lang.py`, `phrases.py`
- **`lang.py`:**
  - `skeleton` (spelling-tolerant key), `translit` (rough Devanagari → Roman);
  - direction and ordinal words in all three languages. Careful: Hindi "daayen" = **right** but Marathi "daavi" = **left**.
  - `signature` / `same_meaning` / `overlap`.
- **`phrases.py`:**
  - `LANGS = ("hi","mr","en")`; Hinglish isn't a separate code, it's the Hindi display text;
  - `P` holds every fixed sentence as (spoken, display) pairs;
  - `say()` joins options; `client_strings()` feeds the browser.

---

## 5. Frontend in detail (`static/gk/`)

The pages are plain HTML with inline scripts, plus shared `gk.js` and `gk.css`. There's no build step and no npm. Fonts: **Anek Latin** + **Anek Devanagari** (Ek Type; one family drawn for both scripts, weights 400–700) from Google Fonts, since F-57. Style rules (F-57): sentence-case labels, one orange action per area, flat cards with a hairline border, shadows only on floating things, no glow, gradients or decorative motion.

### 5.1 `host.html`: "Beige", a fictional delivery app
- **Top bar:**
  - order picker (GK-1042 / GK-2077);
  - Customer/Rider switch (phone only);
  - a status pill **only when something is off** ("Rules only", "Voice in off"…) or "Budget N% left" under 25%; nothing shows while everything works. The full detail is in its tooltip and screen-reader text;
  - "Stage demo" tag;
  - How to try, **Rider on phone** (QR), **Reset my demo**.
- **Body:** a side column plus two 390 px phone frames (iframes `#fCustomer`, `#fRider`, `allow="microphone; autoplay"`).
- **Side column:**
  1. **Order tracker:** placed → picked up → on the way → "Last 200 m · GharKidhar" → delivered.
  2. **Why this reply?** Heard / Understood (chips) / Decided, plus timing. Before the first turn the three rows show grey hints of what will appear (`.why3.empty`). It updates from the rider iframe's `postMessage` (`gk-turn`, origin checked) or by polling `/demo/last-turn` for a rider on a real phone.
  3. **One card with three tabs** (ARIA tabs, arrow keys move between them):
     - **Try to break it:** prompt lists per order (`#trySteps`);
     - **Platform:** Mark delivered / Give to another rider / New delivery / **Pretend it's 11:30 pm** (`#deliverBtn`, `#reassignBtn`, `#reopenBtn`, `#nightBtn`);
     - **Numbers:** arrivals without a call, median guidance time, interruptions, questions answered, ₹ per rider question, ₹ one-time per address (`#stats`).
- **Responsive:**
  - ≥1240 px: side column plus both phones (390 px);
  - 1000–1239 px: side column plus both phones at 330 px;
  - 880–999 px: phones only;
  - short screens (≤860 px tall, e.g. a 1280×720 projector): the tracker drops its done-step sub-lines and the order line, and the side column fades at the bottom to show it scrolls;
  - <880 px: one frame chosen by the switch.
  - Stats don't poll when the side column is hidden.
- `/#stage` → prompt for the presenter code. The QR SVG is parsed as XML, never as HTML. A guide dialog shows on the first visit.

### 5.2 `customer.html`: editing directions saved to an address
- **Header:** "Directions for riders", status tag (`Live for riders · vN` / `Draft · not saved` / `No directions yet`) and a rider-questions badge.
- **Live rider strip:** polled every 6 s: finding the way / at X · Next Y / at your door / Delivered ("access has ended"). Landmark names only.
- **Inbox "Riders asked you"** (the learning loop, "every call teaches the route"):
  - each row shows the question and the rider's quote, escaped;
  - the customer can **Answer by voice**, **Type**, or mark it **Not useful**;
  - an answer becomes a **draft** step tagged "New · from a rider's question", and nothing reaches riders until Save;
  - closed-shop questions offer Still there / It has closed / Not sure, plus "It's back".
- **Empty state:**
  - a big **Record directions** button with a live level meter, auto-stopping at 58 s;
  - a privacy line, **Type instead**, and "Sample words" in the demo.
- **Words box:** the editable transcript, then **Turn into steps**.
- **Review**, with rows in route order and "Your words for this step" alongside on wide screens. Each landmark row has:
  - a plain dot on the route line, or the customer's own photo as a small round thumbnail (tap to change it; the canvas re-encode strips EXIF);
  - the facing line, the move, and unconfirmed or **unsafe** (red, struck through) warnings;
  - a night-closing tag;
  - the **proposed change card** (orange diff, **Confirm chautha ghar** / Listen / Keep the old wording);
  - actions: Listen, Edit, Looks right, and a **More** dropdown (`details.more`) with Add/Change photo (first step of a place), **Closed at night?** (default 23:00–06:00), Remove photo, Delete step. It closes after use, on an outside tap or Escape. The saved view shows Listen (and Add photo where there's none).
- **Missing-step row:** the gap question, Answer by voice / Type it.
- **"Gate ke andar?" nudge:** shown when no final step mentions the door, so riders get tower, wing and flat.
- **Coverage line:** only when something's missing: "Not yet: X → Home." (or "No place riders can start from yet.").
- **Fix bar:** "Something wrong? Just say it": one row with the text box, Apply and a mic icon (**Say a fix**; the full "Listening" label shows while recording).
- **Sticky publish bar:**
  - blockers (pending change, unsafe step, unchecked step; "N missing steps — you can still save");
  - **consent line**, until the first save;
  - Discard / **Save for riders**.
- **Published:** Edit directions / Record again (two equal buttons), **Delete saved directions** centred below.
- **Night closing:** one line with a clock icon: "**Closed 11 pm – 6 am.** Riders get your other way then." An alternate step's heading is one line: "Other way: X (if the Y way is closed)".
- **Tags:** plain text on a tint; only the live tag ("Live for riders") has a dot.
- Every change sends `version`, and a 409 reloads.

### 5.3 `rider.html`: readable in one glance outside a station
- **Header:** order, customer name · items, **हिं / मरा / EN** switch, demo-time chip. The trust line ("Customer ki apni batayi directions · saved 5 min ago · reached the door N×") sits at the foot of the step card.
- **Places tray:**
  - wrapping place chips under the step card ("Aap kahan ho? Jagah chuniye"): the current place is filled dark, passed places are dashed with a tick, and a place with the customer's photo shows it as the chip icon;
  - **tapping a chip = "I'm here"**;
  - same names merged, closed places hidden.
- **Instruction card:**
  - the step in the largest type, with Hindi Devanagari underneath ("Pakka:" confirmed row, header avatar and the trip strip under the map are hidden since F-57);
  - **turn arrows** (section 5.4);
  - option buttons (with photos), recovery buttons, a handoff box;
  - the customer's landmark photo;
  - **"Try saying" chips** built from this order's landmarks.
  - The kind tag ("Agla step") is hidden for a plain question.
- **No directions yet** (GK-1042 at the start): a calm card, "Customer ke directions abhi nahi aaye. Save hote hi yahan dikh jaayenge." (`waitDir`), with a quiet "Customer se baat" button. Mic, Hands-free and Phir se are disabled until a route exists (`syncVoice()`), and the page checks `/status` every 6 s while waiting (20 s after 5 min, and always 20 s once there's a route). In the demo page a save is instant: the customer frame posts `gk-saved` to the host when what riders get changes (`riderKey`: saved version + closed places), and the host posts `gk-check` to the rider frame, which runs its normal status check (same-origin and frame checks; the message carries no data). The `/status` limit is 30 a minute per order.
- **Map card:** a drawn SVG, 360×232, with **no map tiles**.
  - **Layout:** places at approximate real positions when known, else an automatic layout. Railway routes put east/west places on either side of a rail band that is crossed only at the flyover.
  - **Route styling:** ahead = solid, passed = dimmed dashes, blocked = red "closed".
  - **Markers:** Home pin, "You" dot, and an **ETA chip** ("~1 min · 50 m", or "N steps to Home").
  - An "Approximate" / "Layout only" note and a text version for screen readers.
  - **It's display only and never decides anything.**
- **Earlier turns:** an X-style thread with a "Why this reply?" panel on each turn.
- **Bottom bar, within thumb reach:** Hands-free switch, **Repeat / Mic / Type**.
- **Mic states:** idle / listening / thinking / speaking / armed / voice, driven only by real events. Tap-to-talk auto-sends after 15 s (the server cap is 20 s).
- **Captions:** words light up roughly in time with the audio. Off with Reduce Motion.
- **Hands-free:** a one-time explanation dialog. It switches itself off when idle, noisy, hidden, arrived, on mic loss, after a 429, after 3 speech-to-text failures in a row, or when ended. (The "3 unclear turns" rule in the code never fires; see section 9.)
- **Offline:**
  - the step pack and step audio are prefetched while there's signal;
  - with no signal, tapping a place picks the step on the phone (`pickOfflineStep`), including the night detour, and asks "which one?" for duplicates;
  - when the signal returns, it asks "Abhi aapko kya dikh raha hai?" instead of replaying old advice.
- **Small touches:**
  - "Network slow hai…" after 4 s of waiting;
  - the second **Repeat** on the same step plays at 0.85× speed;
  - **Repeat** replays the saved audio on the phone, unless the step on screen has closed for the night or left the route (`stepStale`); then it sends the rider's latest place as a tap, so the server picks the step again from there (or the phone does, offline). Switching language does the same when the phone is ahead of the server (after an offline tap);
  - arrival: a tick and "Mark it delivered in your app".
- **Closed screen:** on any 410 (delivered or reassigned), it wipes the route, pack, audio, session, name and address.
- **Polling:**
  - `/status` every 20 s; a changed `route_key` → `refreshRoute`;
  - if the customer deleted their directions, the open screen clears its old step, history, arrow and "Phir se" audio.

### 5.4 `gk.js` (shared globals; **also loaded by the Node tests**)
- **Helpers:**
  - `$`, `esc` (all server and rider text goes through it), `ICON`, `toast`;
  - `hashchange → reload` (BUG-025);
  - `scope()` parses the fragment;
  - `api()` (timeouts, error mapping);
  - one shared `AudioContext` (iOS, BUG-008).
- **`Recorder`:** echo cancellation and noise suppression on; a new MediaRecorder per take; 32 kbit/s; `release()` turns the mic fully off.
- **`HandsFree`:**
  - **Listening:** pre-roll recording; an adaptive noise floor; a trigger of 250 ms above max(0.02, 3× floor).
  - **Barge-in while a reply plays:** 350 ms above max(0.1, 6× floor).
  - **Sending:** after 900 ms of quiet. Bumps under 400 ms are ignored.
  - **Stopping:** steady hum = noise; two noise runs = off.
- **`Player`:** `unlock()` must be called inside the tap (iOS). `play(bytes, turnId, isCurrent, rate)` drops audio from superseded turns.
- **`turnArrows(text)`:** arrows **fail closed**. Show none if anywhere in the step there is:
  - a negation;
  - either/or or condition words (agar / warna / ya / or / if / otherwise);
  - time words (raat / din / night);
  - "face X first" wording;
  - side wording ("on your left", haath, rakh);
  - turn-back wording (peeche mud / wapas aa / come back / reverse).
  - **All or nothing:** a direction without its own turn verb → none; more than 3 → none.
  - `rider.html` adds a further gate: arrows only for a known segment **without** a `facing` field.
- **`pickOfflineStep(pack, lids, nowMin, blocked)`:** mirrors the server's `outgoing()`; returns `step | ambiguous | closed | none`.

### 5.5 Design system (`gk.css`)
- **Colours:**
  - background `--paper #F6F5F2`, text `--ink #1B1C1F`;
  - **one action colour: `--brand #D2450B`** (chilli orange);
  - `--ok #0B7A50`, `--bad #C8322B`, `--warn #B7791F`.
  - Dark mode follows the system unless forced. Text contrast is 4.5:1 or better.
- **Components:**
  - `.card`;
  - `.btn` (dark / accent / ok / secondary / quiet; 52 px, small 44 px);
  - `.tag`, `.notice`, `.ring` (round photo frame; solid brand colour since F-57), `dialog`, `.toast`, `.sr-only`.
- Reduced motion kills all animation. `.hidden` uses `display:none !important`.

---

## 6. The two sample orders (`app/demo_data.py`)

All names and addresses are fictional.

**GK-1042 → addr-a, "Meera", Saraswati Nagar West: the railway story.**
- Starts **empty**: the customer records it live from `DEMO_SCRIPT`:
  > "Station ke East Gate pe ho toh Station Road flyover se west side aao. West Gate ke bahar Amul hai. Amul ki taraf muh karke khade ho, toh left wali gali mein teesra ghar mera hai."
- The expected extraction (`RAILWAY_ROUTE`, used by tests):
  - landmarks: l1 East Gate (east), l2 West Gate (west), l3 Amul ("West Gate ke bahar");
  - s1 l1→l2 via Station Road flyover;
  - s2 l2→l3;
  - s3 l3→home, facing "Amul ki taraf muh karke", "left wali gali teesra ghar". The demo then corrects it to **chautha**.

**GK-2077 → addr-b, "Farhan", Shanti Niwas: already published (rev 1).**
- Landmarks:
  - l1 Kalyani Pada Bus Depot;
  - l2 Apollo Medical ("Bus Depot ke saamne wala");
  - l3 Shiv Mandir;
  - l4 Apollo Medical ("School ke bagal wala"). **There are two Apollo Medicals.**
- Segments:
  - s1 l1→l3 via Market gali, **closed 23:00–06:00**;
  - s5 l1→l3 via the service road behind the Depot, **`alternate_for: s1`** (used when Market gali is blocked or closed at night);
  - s2 l2→l3 ("road cross mat karo");
  - s4 l4→l3 ("ulta mud ke 50 kadam");
  - s3 l3→home, facing "peeth karke", second floor, room 12.
- Used for: "which Apollo?" → "School wala", a blocked lane → the alternate, night closing, the offline pack, "Shiv Mandir band ho gaya", and "Big Bazaar ke paas hoon" (unknown place → a question for the customer).

**Each order's route stays separate.** Tests check that a rider never gets the other order's landmarks.

---

## 7. Tests, the wrong-direction set, scripts

- **`tests/conftest.py`:** pins "now" to noon, so night closings don't flip results.
- **The `c` fixture in `test_gk_api.py`:**
  - local store in tmp, `CACHE_DIR` redirected to tmp (**tests must never write the real budget or voice cache**);
  - guard reset;
  - **the LLM forced off**, STT, TTS, extract and translate faked.

| File | Tests | Covers |
|---|---|---|
| `test_gk_api.py` | 32 | Customer → rider end to end, corrections, stale/retry, scopes, passcode |
| `test_round2.py` | 62 | Sandboxes, rate limits, budget, QR, inbox, photos, stage |
| `test_b_features.py` | 197 (incl. parametrised) | STT fallback/refund, B1 unsafe steps, B2 410s, B3 closed shop, B4 night hours, B5 pack |
| `test_explain.py` | 18 | "Why this reply?", trust line, cost |
| `test_privacy.py` | 10 | Consent, delete removes everything (incl. voices and sessions), the rider never receives the customer's own words |
| `test_gk_units.py` | 12 | The model may propose, never decide |
| `test_eval_set.py` | 2 | Set shape; rules give 0 wrong and ≥95% right (its docstring still says 142; the set has 216) |
| `test_api.py`, `test_geo.py`, `test_ai_text.py` | 16, 9, 9 | Round 1 prototype |
| `test_handsfree_js.py`, `test_offline_js.py` | 1 each | Run the Node tests (skipped without `node`) |

- **Total: 369 passed** on 13 Dec.
- **`tests/js/arrows_test.js` (73 cases) is NOT run by pytest.** Run it with `node`.
- **`tests/eval/rider_set.json`: 216 rider sentences.**
  - Format: `{id, route: rail|second, say, expect, before?, now?, note?}`; `expect` is a segment id, `no_step`, `arrived`, `repeat` or `ack`.
  - Coverage: Hindi, Marathi, English, Devanagari, typos, negations, destinations, closures, "from X I see Y", tricks.
  - **Scoring** (`tests/eval/scoring.py`):
    - **wrong** = a step given when none is allowed, or the wrong step;
    - **asked** = a question when a step was possible (safe but slower);
    - **right** = everything else.
  - Results are in `docs/eval_results.md`.
- **Scripts:**
  - `eval_turns.py`: free by default; `--llm N` spends Groq, paced.
  - `live_check.py`: **paid**, needs a running server. Uses ElevenLabs-synthesised speech for the customer recording, a correction, publish and 19 rider audio turns, then writes `docs/live_results.md`.
  - `preflight.py [url]`: a few small paid calls. Checks keys, `DEMO_ADMIN_CODE`, the models, the voice, one real GK-2077 turn (expects s3 + audio, under 2.5 s), budget over 25%, and the tunnel. Prints OK/WARN/FAIL and never prints a key.
  - `phone_test.sh`: starts the server if needed and opens an HTTPS tunnel. It uses `cloudflared` if installed (not installed now), else `localhost.run`. Prints a **public** link plus a QR. Anyone with the link can use the demo while it runs.

---

## 8. Invariants: never break these

1. **Every direction a rider hears is a customer-confirmed, safe, not-closed, not-gone, forward segment of THAT order's published route.** That includes repeats ("phir se", "haan samjha", the Repeat button), which re-check the step (BUG-056). No model output, rider words or question becomes a step without the customer's draft → confirm → publish.
2. **Model ids are validated** against this order. Unknown ids are dropped, and the model's free text is never used as a direction.
3. **Negation and conflicts ask instead of guessing.** Blocked closures are the union of the model and the rules.
4. **Never reverse a route** or swap left and right. **Never infer the side of the tracks from the pin.** Never suggest crossing tracks (`safety.py` blocks it at save and at reply).
5. **Facing comes first**, then the move.
6. **Scope everywhere:** an owner token covers one address, a rider token one order, a sandbox cookie one sandbox. That includes the audio, photo, status and live endpoints.
7. **Turn IDs:** a retried turn isn't processed twice; an older `seq` changes nothing; the client never plays a superseded reply; the old audio stops at once on interrupt.
8. **Privacy:**
   - the customer sees landmark names only, never rider GPS;
   - rider words reach the customer only as escaped quotes and never reach the model in inbox answers;
   - the customer's own words (`source`, spoken corrections in `edits`, review notes in `check`, `from_question`) never reach the rider (`CUSTOMER_ONLY` in `gk_api.py`);
   - recordings aren't stored;
   - photos lose their EXIF;
   - access ends at delivery or reassignment;
   - delete removes everything, including sessions and cached voices.
9. **Wrong-direction set: 0 wrong** with the rules (`test_eval_set.py`). Add every new failing sentence to `rider_set.json`.
10. **Keys stay on the server.** The client never sees them.

---

## 9. Known limits and weak spots

**Found during a documentation fact-check (13 Dec).** Two were fixed the same morning (BUG-056): a repeat replaying a step that had closed or gone, and customer-only fields reaching the rider's browser. **Still open:**
- **Hands-free's "3 unclear turns → off" never fires.** `rider.html` counts replies with `reason === "unclear"`, and the server never sends that reason (it sends `repeated_unclear` and others). Only 3 speech-to-text failures in a row switch it off.
- **Possible 500s:**
  - A malformed Groq reply (bad JSON, or no `choices`) raises a non-`AIError` exception. Draft, correct, interpret, translation at publish and inbox answers don't catch it, so they give a 500 instead of the fallback (`ai.py` `_chat`).
  - `act_pending` and `owner_audio` use a bare `next()` that raises if the segment is gone.
- **Model words can be spoken.** A model-supplied unknown place name or blocked mention can be spoken back (after `_echo` cleaning to 40 letters) without checking that the rider said it. `explain` does check this; the spoken reply doesn't.
- **Reset forgets revoked riders.** It rebuilds orders without `old_riders`, so revoked tokens then get 403 instead of 410. Reset doesn't call `voice.forget` for the customer's recorded route.

**Known and accepted:**
- **One process only:** the doc cache, locks, rate limits, budget shares and stage tags live in memory. Don't run several workers. On Vercel each instance has its own `/tmp`.
- **Startup storage fallback is silent:** check `/api/health`.
- **The passcode gate breaks the rider QR on a phone.** The `#oid=&t=` fragment is lost after the gate redirect, so the phone must enter the passcode, then scan again. Irrelevant now: Vercel has no passcode.
- **Customer language:**
  - the customer page always sends `lang=hi`, so Scribe gets Hindi even for a Marathi or English speaker;
  - read-back is always Hindi;
  - typed steps store `hi = hi_latn` (Roman).
- **Marathi:** spoken with the Hindi voice code, with no Roman-Marathi display.
- **Rider strings:** a key missing in `mr` or `en` shows "undefined". Map labels and the Why panel are English only.
- **The rules interpreter is word lists.** It's tuned to fail safe: ask rather than guess. Expect new phrasings to need new words; add them with tests.
- **Route walking exists three times** in the UI: `customer.order()`, `rider.placeChain()`, `drawSketch.chainFrom`. `pickOfflineStep` must stay in step with `resolver.outgoing`.
- **gk.js runs in Node.** New top-level `document`, `localStorage` or `matchMedia` use breaks the JS tests.
- **Client timeouts are tied to server caps:** turn 25 s; tap auto-send 15 s vs 20 s; customer 58 s vs 60 s.
- **Not done:** a real calling integration (handoff is labelled demo), bike vs on-foot routes, more languages. See `docs/ROADMAP.md`.

---

## 10. Glossary (words riders and customers use)

| Word | Meaning |
|---|---|
| ghar kidhar? | where's the house? |
| saamne / समोर (Marathi) | in front of / opposite |
| paas / जवळ (Marathi) | near |
| nahi / नाही | not (a negation: the place is denied) |
| jaana hai / जायचंय | want to go (a destination, not here) |
| dikh raha / dikh nahi raha | can see / can't see |
| se / -हून / -वरून / -पासून | from (an origin) |
| -कडे | towards |
| band | closed ("Flyover band hai" = road closed; "Amul band ho gaya" = shop closed for good) |
| gali | lane |
| pahunch gaya | arrived |
| phir se bolo | say it again |
| haan, samjha | yes, understood (ack) |
| teesra / chautha ghar | third / fourth house |
| wala / wali | "the one with…" ("School wala" = the Apollo next to the school) |
| muh karke / peeth karke | facing / with your back to |
| ulta mud / wapas | turn back / come back |
| seedha | straight |
| patri | railway track (crossing it is never allowed) |
| pul / FOB | bridge / foot over-bridge |
| raat / din | night / day |

