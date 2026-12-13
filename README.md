# GharKidhar

**Voice directions for the last 200 metres to an Indian home.**
The resident explains the way to their door once. Every rider after that asks by voice, from wherever they are standing, in Hindi, Marathi, English or Hinglish, and hears only directions the resident confirmed.

Built for the Scaler x Wispr hackathon "India Runs on Voice" as a component a delivery platform can embed in its existing customer and rider apps.

---

## Contents

1. [The problem](#the-problem)
2. [The solution](#the-solution)
3. [How it differs from what exists](#how-it-differs-from-what-exists)
4. [What is in the prototype](#what-is-in-the-prototype)
5. [Quick start](#quick-start)
6. [Configuration](#configuration)
7. [Architecture](#architecture)
8. [The design rule: the model interprets, code decides](#the-design-rule-the-model-interprets-code-decides)
9. [Guardrails](#guardrails)
10. [Testing and evaluation](#testing-and-evaluation)
11. [Measured results and open questions](#measured-results-and-open-questions)
12. [Privacy and data handling](#privacy-and-data-handling)
13. [Deployment](#deployment)
14. [Repository layout](#repository-layout)
15. [Known limits](#known-limits)
16. [Roadmap](#roadmap)
17. [Documentation index](#documentation-index)

---

## The problem

In Indian cities a map pin gets a rider near the house, not to the door. The running example in this project: a home west of a Mumbai suburban railway station whose pin drops every rider on the east side. The real way is over the Station Road flyover, past the West Gate, to the Amul shop, then the third house in the lane on the left.

Three people lose time on every such order:

| Who | What goes wrong |
|---|---|
| Rider | Paid per drop, stopped at the lane, often not a speaker of the customer's language. |
| Resident | Repeats the same explanation on a phone call for every order. |
| Platform | Pays for the idle minutes at the gate, the call, the late order and the failed delivery. |

Poor addressing is estimated to cost India USD 10 to 14 billion a year, about 0.5% of GDP, and the last mile takes roughly 35% of delivery cost against 10 to 12% where addresses are structured (2018 estimate, [arXiv 1802.04625](https://arxiv.org/abs/1802.04625)). Sources and the full market reasoning are in [docs/PITCH.md](docs/PITCH.md).

## The solution

**Resident, once per address.** At checkout the app asks: "Riders usually call you from where? What do you tell them?" The resident answers naturally:

> "Station ke East Gate pe ho toh Station Road flyover se west side aao. West Gate ke bahar Amul hai. Amul ki taraf muh karke khade ho, toh left wali gali mein teesra ghar mera hai."

GharKidhar turns that into steps between landmarks, reads them back, accepts spoken corrections ("teesra nahi, chautha ghar"), and saves only what the resident confirms. The route is stored with the address and reused on every later order.

**Rider, on every order.** The rider's app gains one button, "Ask the way". The rider says what they can see and gets exactly one of three replies:

| The rider says | GharKidhar does |
|---|---|
| "Amul ke saamne hoon." | Starts from Amul and speaks the resident's confirmed step, facing first, then the turn. |
| "Amul jaana hai." | Amul is a destination, not a position. Asks what the rider can see now. |
| "Amul dikh nahi raha." | A denial. Keeps the last confirmed position and asks again. |
| "East Gate nahi, Amul ke saamne hoon." | Stops the audio that is playing and answers from Amul. |
| "Station ke paas hoon." | Too vague. Asks one question built from this order's landmarks: "East Gate ka board hai ya Amul ki dukaan?" |
| "Flyover band hai." | Marks that segment blocked for this trip. Gives the resident's alternate if one exists, otherwise offers to contact the customer. |

## How it differs from what exists

| | Phone call | Voice note at checkout | GharKidhar |
|---|---|---|---|
| Answers from where the rider is now | If the customer picks up | No | Yes |
| In the rider's language | Sometimes | No | Yes (Hindi, Marathi, English, Hinglish) |
| Survives a correction or a closed lane | Yes | No | Yes |
| Improves with every delivery | No | No | Yes (rider reports become questions the resident confirms) |

A voice note is one fixed recording. It cannot answer a rider who is standing at the other gate.

## What is in the prototype

The prototype runs inside a fictional food-delivery brand, "Beige", so both roles can be tried without installing anything.

| Page | What it is |
|---|---|
| `/` | The customer's ordering site: restaurants, menu, cart and checkout. Step 2 of checkout is "Directions to your door", saved to the address and reused on later orders. |
| `/partner#oid=...&t=...` | The rider's delivery app for one order, opened from the QR code or the "Open rider app" button on the order-tracking page. "Ask the way" opens the voice assistant. |
| `/host` | A side-by-side presenter view of both roles, with a "Why this reply?" panel that shows what was heard, what was understood and which rule decided. |

Two sample orders ship with the app. Order GK-1042 starts with no directions, so you record the route yourself. Order GK-2077 has a different saved route with two shops of the same name, a lane that closes at night and an alternate way. Every visitor gets a private copy of both orders, so people testing at the same time never see each other's changes.

Features beyond the core loop: spoken corrections shown as pending changes, missing-segment detection, landmark photos, a hands-free mode for riders, night-time closings, "this shop has closed" reports, an offline pack so tapping a landmark works with no signal, turn arrows that appear only when they cannot contradict the words, a slower repeat, consent and delete controls, and rider access that ends at delivery. Each is described in [docs/FEATURE_LOG.md](docs/FEATURE_LOG.md).

## Quick start

The app starts and shows its main screen with no API keys and no `.env` file. Without keys it runs on built-in word rules, typed input and on-screen text; voice features report that a key is not set.

### Docker

```bash
docker compose up --build
```

Open http://localhost:3000.

### Python

Requires Python 3.11 or newer.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open http://localhost:8000.

### With voice and the language model

```bash
cp .env.example .env.local
```

Fill in `GROQ_API_KEY` and `ELEVENLABS_API_KEY`, then start the server as above. Key files are git-ignored and are read only by the server; no key is ever sent to the browser.

A phone browser allows the microphone only on `https://`. `./scripts/phone_test.sh` opens a temporary HTTPS tunnel to the local server and prints a link and a QR code.

### Things to try

1. On `/`, order from any restaurant. At checkout, record or type a route, check the steps, say a correction such as "teesra nahi, chautha ghar", confirm it and save.
2. Place the order and open the rider app from the tracking page.
3. As the rider, say a place on the route, then interrupt the reply with a correction. Also try a place that is not on the route, "X jaana hai", "X dikh nahi raha", "station ke paas hoon", "phir se bolo" and "flyover band hai".
4. Switch the reply language, refresh the page, or turn off the network in the middle of a turn.

A two-minute walkthrough is in [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).

## Configuration

All variables are optional. The full list, with comments, is in [.env.example](.env.example).

| Variable | Used for | Without it |
|---|---|---|
| `GROQ_API_KEY` | Drafting a route from the resident's words; reading rider sentences; Whisper speech-to-text for riders | Rider turns use the built-in rules. Residents add steps by typing. Rider microphone is off. |
| `ELEVENLABS_API_KEY` | Scribe speech-to-text for residents; spoken replies | Resident microphone is off. Replies are shown as text. |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Optional cloud storage for routes and photos | Routes are stored as JSON files under `./data`. |
| `DEMO_PASSCODE` | Passcode gate for a hosted instance | The app is open. |
| `DEMO_ADMIN_CODE` | Presenter login for a fixed, non-expiring demo at `/host#stage` | No presenter mode. |
| `DAILY_GROQ_TOKENS`, `DAILY_TTS_CHARS`, `DAILY_STT_SECONDS` | Daily caps on paid services | Defaults in `.env.example`. |
| `TRUSTED_PROXY_HEADER` | Real client address behind a tunnel or proxy, for per-visitor limits | No forwarded header is trusted. |

Models in use: Groq `openai/gpt-oss-120b` (interpretation), Groq `whisper-large-v3` (rider speech-to-text), ElevenLabs `scribe_v1` (resident speech-to-text) and ElevenLabs `eleven_flash_v2_5` (speech).

## Architecture

```mermaid
flowchart LR
  subgraph Host["Delivery app"]
    C["Customer view: record, confirm"]
    R["Rider view: ask, listen"]
  end
  subgraph Server["GharKidhar server (FastAPI)"]
    G["Guard: scoped tokens, rate limits, daily budget"]
    D["Draft and ground"]
    K["Resident confirms, then publish"]
    S[("Route store: one confirmed graph per address")]
    I["Interpret: rules and model"]
    V["Check ids against this order"]
    X["Resolve: plain code"]
  end
  subgraph Providers["Providers"]
    P1["ElevenLabs Scribe: resident speech to text"]
    P2["Groq gpt-oss-120b: meaning only"]
    P3["Groq Whisper: rider speech to text"]
    P4["ElevenLabs Flash: text to speech"]
  end
  C --> G
  R --> G
  G --> D --> K --> S
  G --> I --> V --> X
  S --> X
  D -.-> P1
  D -.-> P2
  I -.-> P3
  I -.-> P2
  X -.-> P4
```

The top row is the resident's path, run once per address. The bottom row runs on every rider turn.

| Stage | Module | What runs | If it fails |
|---|---|---|---|
| Resident speech to text | `app/voice.py` | ElevenLabs Scribe, once per recording | Typing |
| Text to route draft | `app/drafting.py` | Groq proposes landmarks and steps at temperature 0; checks drop invented names and freeze left/right and numbers to the resident's own words | Step fields open for manual entry |
| Spoken correction | `app/drafting.py` | Exact rules for numbers and left/right, the model for anything else; shown as a pending change until confirmed | Edit the step by hand |
| Publish | `app/gk_api.py`, `app/safety.py` | New revision; Marathi and English translations must carry the same directions, numbers and names; unsafe steps are refused | The step stays in the resident's own words |
| Rider speech to text | `app/voice.py` | Groq Whisper in the rider's language, once per turn | Typing, or tapping a landmark |
| Meaning | `app/interpret.py`, `app/rider_rules.py` | Word rules always run; the model returns intent and landmark ids; the two readings are merged toward caution | Rules alone |
| Decision | `app/resolver.py` | Plain code picks one confirmed step, one question, or an offer to contact the customer | Not applicable: no network call |
| Reply speech | `app/voice.py` | ElevenLabs Flash, cached per sentence | The step is shown on screen |

A full walk through the server, the pipeline, the data model and every screen is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### One rider turn

```mermaid
flowchart LR
  A["Rider speaks"] --> B["Speech to text"] --> C["Interpret: rules and model"] --> D["Check ids: this order only"] --> E{"One clear match?"}
  E -- Yes --> F["Speak the resident's confirmed step"]
  E -- No --> Q["Ask one question"]
  Q --> A
```

Every turn carries a browser-made `turn_id` and an increasing `seq`. Resending a turn returns the stored answer. A reply to an older turn is marked stale by the server and is never shown or played. Tapping the microphone stops playback immediately.

## The design rule: the model interprets, code decides

At reply time the language model writes nothing a rider is told to do. Its only job is to turn messy speech into pointers at things the resident already confirmed.

- **Ids, not sentences.** For a rider turn the model returns an intent and landmark or segment ids. Every id is checked against the current order; unknown ids are dropped.
- **One order's world.** The model's context contains only this order's landmarks, the last confirmed position and the open question.
- **Deterministic resolution.** `app/resolver.py` contains no model call. It walks the resident's confirmed route graph and returns one step, one question or a handoff.
- **Testable decisions.** Every instruction carries the `segment_id` it came from, so tests assert the decision, not the wording.

## Guardrails

| Layer | What it does |
|---|---|
| Safety | A step that tells a rider to cross railway tracks is refused at save time and again at reply time. Routes are never reversed by swapping left and right. |
| Model fence | Model output is filtered to ids that exist in this order. A spoken prompt injection cannot author a direction, because no model text is ever spoken as one. |
| Scope | One token per address for the resident and one per order for the rider, compared in constant time. The rider's token stops working when the order is delivered or reassigned. |
| Input checks | Audio type is detected from the file's first bytes; rider clips are capped at 20 s and 400 KB, resident clips at 60 s and 1.5 MB. Photos have location metadata removed. |
| Abuse and cost | A private sandbox per visitor, per-minute rate limits per order and per client, and a daily budget in which one visitor can use at most 15%. |
| Degrade, never error | When a budget is exhausted or a provider is down, word rules replace the model, typing replaces speech and on-screen text replaces voice. |

One known gap is stated plainly: a place name the model extracted (up to 40 characters) can be echoed inside a clarifying question. It is never used as a direction.

## Testing and evaluation

```bash
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q                 # offline tests: no keys, no credits
for f in tests/js/*.js; do node "$f"; done    # browser-side logic: offline steps, hands-free, turn arrows
.venv/bin/python scripts/eval_turns.py        # wrong-direction set with the built-in rules (free)
.venv/bin/python scripts/eval_turns.py --llm 20 --max-tokens 25000   # paced sample through Groq (uses credit)
.venv/bin/python scripts/live_check.py        # real audio through the running server (uses credit)
.venv/bin/python scripts/preflight.py http://localhost:8000          # pre-demo check; never prints a key
```

- **Wrong-direction set:** `tests/eval/rider_set.json` holds 216 hand-written rider sentences in Hindi, Marathi, English and mixes, each labelled with the correct step or "no step allowed". It gates every change. Results: [docs/eval_results.md](docs/eval_results.md).
- **Live check:** speaks each test sentence with a generated voice and sends it as audio through the real pipeline. Results: [docs/live_results.md](docs/live_results.md).
- **What was verified, and how:** [docs/VERIFICATION.md](docs/VERIFICATION.md).

## Measured results and open questions

| Measure | Result |
|---|---|
| Automated tests | 383 pass |
| Wrong-direction set, built-in rules | 216 of 216 correct, 0 wrong directions |
| Wrong-direction sample through Groq | 39 of 40 correct; the miss was fixed and added to the set |
| Live audio round trips | 19 of 19 correct (generated voice, not a human) |
| End of speech to first sound | About 2 s (median 2.15 s in a recorded run; the server's share is about 1.25 s) |

Not yet measured: a human voice on real phones, street and traffic noise, and whether residents will record directions. No user interviews have been done. The 30% reduction in direction calls per 100 deliveries used in the pitch is a pilot target, not a result.

## Privacy and data handling

- **Storage:** each route is one JSON document, stored locally under `./data` or in a storage bucket. All storage goes through `app/storage.py`.
- **Recordings:** audio is sent to the speech provider and is not stored by this app. Providers keep their own copies under their own policies.
- **What the model sees:** the transcript and this order's landmark names. No customer name, address text or phone number.
- **What the rider sees:** the confirmed steps and landmark names for one order. The resident's correction words and review notes are removed before anything is sent to the rider.
- **Consent and delete:** the resident sees a notice above Save, and each save records the notice shown and the time. Delete removes saved and draft directions, photos, rider questions and cached voice clips for that address.
- **Logs:** transcripts and addresses are not written to application logs.

## Deployment

- **Docker:** `docker compose up --build` serves the app on port 3000 with a named volume for data. Pass keys through a `.env` file next to `docker-compose.yml`.
- **Vercel:** `vercel.json` routes every request to `api/index.py`. Set keys in the project's environment variables. On a serverless host the app writes only to `/tmp`, disables its in-memory cache and never reads local key files, so durable routes need the Supabase variables.
- **Laptop with a tunnel:** run the server locally and expose it with `./scripts/phone_test.sh`. Set `TRUSTED_PROXY_HEADER` to the tunnel's client-address header so limits are counted per visitor.

## Repository layout

```
app/                  FastAPI server
  main.py             App, middleware, page routes
  gk_api.py           API: sandboxes, addresses, drafts, publish, orders, rider turns
  drafting.py         Resident speech to a grounded route draft; corrections; translation checks
  interpret.py        Rider turn: model call, id validation, merge with the rules
  rider_rules.py      Offline word rules for Hindi, Marathi, English and Hinglish
  resolver.py         Deterministic step selection over the confirmed route graph
  safety.py           Track-crossing and unsafe-step checks
  guard.py            Tokens, rate limits, daily budget, sandbox limits
  voice.py            Speech-to-text and text-to-speech providers, voice cache
  explain.py          "Why this reply?" trace
  storage.py          Local JSON store and Supabase store
  demo_data.py        The two sample orders
static/gk/            Front end, plain HTML, CSS and JavaScript
  shop.html           Ordering site
  partner.html        Rider's delivery app
  customer.html       Directions editor embedded at checkout
  rider.html          Voice assistant embedded in the rider app
  host.html           Presenter view
  gk.js, gk.css       Shared logic and styles
tests/                Offline test suite, browser-logic tests and the evaluation set
scripts/              Evaluation, live check, pre-demo check, phone tunnel
docs/                 Architecture, verification, logbooks, pitch, integration, costs, roadmap
api/index.py          Serverless entry point
Dockerfile, docker-compose.yml, vercel.json
```

`static/*.html` at the top level is the first prototype (GPS steps and a share code). It is switched off by default and kept for reference; enable it locally with `CLASSIC_ENABLED=1`.

## Known limits

- Storage is JSON documents, not a database. Moving to Postgres changes `app/storage.py` only.
- Rate limits and budgets are held in memory, so the server runs as a single process.
- "Contact customer" records the request and notifies the resident inside the app; there is no calling integration.
- One route profile per address; no separate bike and on-foot routes.
- The map card is a sketch drawn from the saved landmarks, not a navigation map.

The full list is in section 9 of [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Roadmap

Server-to-server API behind platform authentication, masked calling for handoffs, separate vehicle and on-foot routes, more languages, and a review against India's Digital Personal Data Protection Act. Details: [docs/ROADMAP.md](docs/ROADMAP.md).

## Documentation index

| Document | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Product model, server, pipeline, front end, data model, invariants, known limits, glossary |
| [docs/PITCH.md](docs/PITCH.md) | Problem, users, market size, dependencies, launch plan |
| [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) | Two-minute walkthrough |
| [docs/VERIFICATION.md](docs/VERIFICATION.md) | What was tested, with which method, and what remains unverified |
| [docs/eval_results.md](docs/eval_results.md) | Wrong-direction set results |
| [docs/live_results.md](docs/live_results.md) | Live audio results with timings |
| [docs/INTEGRATION.md](docs/INTEGRATION.md) | The four calls a platform makes |
| [docs/COSTS.md](docs/COSTS.md) | Cost per rider question at current provider prices |
| [docs/ROADMAP.md](docs/ROADMAP.md) | What comes next |
| [docs/FEATURE_LOG.md](docs/FEATURE_LOG.md) | Every feature: why it exists and how far it is built |
| [docs/BUG_LOG.md](docs/BUG_LOG.md) | Every bug found in testing and its fix |
