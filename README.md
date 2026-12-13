# GharKidhar · Ghar kidhar?

Directions for the last stretch to an Indian home, by voice, in Hindi, Marathi, English or Hinglish. Built as a component a delivery app could embed.

- **Customer (address owner):** explains the detour once ("East Gate pe ho toh Station Road flyover se west side aao…"). GharKidhar turns it into steps, reads them back, takes spoken corrections ("Teesra nahi, chautha ghar"), and saves only after confirmation.
- **Rider (assigned order):** says what they can see ("East Gate nahi, Amul ke saamne hoon"). Each reply is one confirmed step, one short question, or an offer to contact the customer.

The language model only says what a person **meant**. Each direction a rider hears is a step the customer confirmed for **that** order.

## Run it on a new laptop (keys included)

This repo is **private** and includes a working `.env.local` (Groq, ElevenLabs and the stage code), so a fresh clone runs with voice and AI on. Never make the repo public while that file is in it. The hosted Vercel preview never reads it (see `app/config.py`).

Needs Python 3.11+ (built on 3.13), git, and GitHub access to this repo (`gh auth login` as the repo owner or a collaborator).

```bash
gh repo clone Anvesh-agrawal/gharkidr && cd gharkidr
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Then open **http://localhost:8000** and check everything with `.venv/bin/python scripts/preflight.py` (all OK; it never prints a key). For the mic on a phone you need HTTPS: `./scripts/phone_test.sh` prints a public link and QR code. Handing this to another Claude? Tell it to read `HANDOFF.md` first.

## The three pages
- `/` : **Beige**, the customer's ordering site. Pick a restaurant, add dishes, and at checkout say (or type) the way to your door once. It is saved to the address and reused on every later order.
- `/partner#oid=…&t=…` : **Beige Partner**, the rider's app for one order. Open it from the QR code or the "Open rider app" button on the order-tracking page. "Ask the way" answers with the customer's saved directions.
- `/host` : the presenter's side-by-side view of both roles, with "Why this reply?" and the stage tools (`/host#stage`).

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env.local        # only if .env.local is missing; fill in the keys below
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open **http://localhost:8000**. This is a fictional host app ("Beige") with two demo orders.

- **Desktop:** the customer view and the rider view sit side by side.
- **Phone:** use the Customer / Rider switch.
- **Order picker:** GK-1042 starts empty, so you record it yourself. GK-2077 comes with a different saved route that has two shops called Apollo Medical and a lane with an alternate way.
- **Your own demo:** every visitor gets a private copy of the orders (a cookie), so judges testing at the same time never see each other's changes. **Reset my demo** resets only your copy.
- **Stage demo:** set `DEMO_ADMIN_CODE`, open http://localhost:8000/host#stage and enter it, to present from a fixed demo that never expires.
- **Before going on stage:** `.venv/bin/python scripts/preflight.py https://<tunnel>` checks keys, models, voice, one real rider turn and the phone link (OK / WARN / FAIL, never prints a key).

The first prototype (GPS steps and a 6-digit code, at `/classic`) and the API docs (`/docs`) are switched off because they have fewer safeguards. Turn them on for local testing with `CLASSIC_ENABLED=1` and `API_DOCS=1` in `.env.local`.

### Or with Docker (no keys needed)

```bash
docker compose up --build
```

Then open **http://localhost:3000**. Without keys:
- data is stored inside the container;
- rider sentences are read by the offline rules;
- customers add steps by typing;
- voice features say the key is not set.

To use your keys, put them in a `.env` file next to `docker-compose.yml` (copy `.env.example`).

### Keys (in `.env.local`, server only)

| Variable | Needed for | Without it |
|---|---|---|
| `GROQ_API_KEY` | Reading routes and rider sentences; Whisper speech-to-text for riders | Rider turns use the offline rules. Customers add steps by typing. Rider mic is off. |
| `ELEVENLABS_API_KEY` | Scribe speech-to-text for customers; spoken replies | Customer mic is off. Replies show as text only. |
| `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | Saved routes and sessions | Saves to `./data` on this computer. |

The rest are optional and documented in `.env.example`: models, voice, `STT_PROVIDER`, `ASK_STT_PROVIDER`, and `RIDER_INTERPRETER=groq|rules`. The app lists what is active at the bottom of each view.

**Microphone on a phone** needs `https://`. Run `./scripts/phone_test.sh`, which opens a temporary HTTPS tunnel and prints a QR code.

## Host it on Vercel

The repo deploys as-is: `vercel.json` routes every request to `api/index.py`.

1. On vercel.com, choose **Add New → Project** and import this GitHub repo. Leave the build settings as they are.
2. Under **Environment Variables**, add:
   - `GROQ_API_KEY`
   - `ELEVENLABS_API_KEY`
   - `SUPABASE_URL`
   - `SUPABASE_SERVICE_ROLE_KEY`
   - `DEMO_PASSCODE`: a long random passcode you share with testers, such as four random words (`mango-kite-river-lamp`). A short word can be guessed.
3. Deploy. Open the link, enter the passcode, and you're on the demo host.

**On Vercel, the app:**
- writes only to `/tmp`;
- turns off its in-memory document cache, because several copies run at once;
- limits recordings to 4 MB.

Each voice turn is about 1 s slower than locally, because every read goes to Supabase.

The hosted app and your local server share the same Supabase data. Click **Reset demo** if they get out of step.

## Try to confuse it

1. **Customer, order GK-1042:** tap **Record directions** and describe any route. Tap **Turn into steps**, check them, then tap **Say a fix**, for example "teesra nahi, chautha ghar", "left nahi, right". Confirm the change, then tap **Save for riders**.
2. **Rider, same order:** say a place on your route, then correct yourself in the middle of the reply. Also try: a place that isn't on your route; "X jaana hai"; "X dikh nahi raha"; "station ke paas hoon"; "phir se bolo"; "<road> band hai"; "pahunch gaya".
3. Switch the reply language (हिं / मरा / EN), refresh the page, or turn off Wi-Fi in the middle of a turn.

## Test it

```bash
.venv/bin/python -m pytest -q                 # all offline tests, no keys or credits
for f in tests/js/*.js; do node "$f"; done    # phone-side logic: offline steps, hands-free, turn arrows
.venv/bin/python scripts/eval_turns.py        # the wrong-direction set with the built-in rules (free)
.venv/bin/python scripts/eval_turns.py --llm 20 --max-tokens 25000   # a paced Groq sample (uses Groq credit)
.venv/bin/python scripts/live_check.py        # live check against the running server (uses Groq + ElevenLabs credit)
```

- **Wrong-direction set:** `tests/eval/rider_set.json`, rider sentences in Hindi, Marathi, English and mixed, each with the right step or "no step allowed". Results: [docs/eval_results.md](docs/eval_results.md).
- **Live check:** speaks every test sentence with ElevenLabs and sends it as audio through the real pipeline, then writes [docs/live_results.md](docs/live_results.md).
- What was verified and how: [docs/VERIFICATION.md](docs/VERIFICATION.md). Demo script: [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).
- For a platform: [docs/INTEGRATION.md](docs/INTEGRATION.md) (the four calls), [docs/COSTS.md](docs/COSTS.md) (cost per question), [docs/ROADMAP.md](docs/ROADMAP.md) (what's next, data and consent).

## How it works

| Step | Where | What |
|---|---|---|
| Customer speech → text | `app/voice.py` | ElevenLabs **Scribe** (`scribe_v1`), once per recording |
| Text → route draft | `app/drafting.py` | Groq `openai/gpt-oss-120b` proposes landmarks and steps. Checks drop invented names and flag any change to left/right or numbers. |
| Spoken correction | `app/drafting.py` | Exact rules for numbers and left/right, Groq for anything else. Becomes a **pending** change until confirmed. |
| Publish | `app/gk_api.py` | New revision. Marathi and English translations are checked for the same directions, numbers and names. |
| Rider speech → text | `app/voice.py` | Groq **Whisper** `whisper-large-v3`, in the rider's language, once per turn |
| Meaning | `app/interpret.py`, `app/rider_rules.py` | Groq returns intent, affirmed/denied places and landmark IDs, checked against this order. Rules double-check negation ("nahi"). |
| Decision | `app/resolver.py` | Plain code picks one confirmed step, one question, or a handoff. No model involved. |
| Reply speech | `app/voice.py` | ElevenLabs `eleven_flash_v2_5` (Hindi voice mode also reads Marathi) |
| Route card | `static/gk/rider.html` | Dark map-style card drawn as SVG (no map tiles). Key places sit at approximate real positions when known. Display only. |
| Pages | `static/gk/` | Plain HTML/JS: `host.html`, `customer.html`, `rider.html` |

**Turn IDs:** every rider turn carries a browser-made `turn_id` and an increasing `seq`.

- **Retry:** resending the same turn returns the stored answer, without creating a second turn.
- **Late reply:** a reply from an older turn is ignored by the server and is never shown or played.
- **Interrupt:** tapping the mic stops playback immediately.

**Data:** stored as JSON documents in Supabase Storage (`gk/addresses/*`, `gk/orders/*`), with the rider session inside the order so a refresh restores it.

- **Recordings:** sent to ElevenLabs (customer) or Groq (rider) and not stored by this app. Those providers keep their own copies according to their own policies.
- **Delete:** "Delete saved directions" removes the draft and published route.
- **Logs:** transcripts and addresses aren't written to the app logs.

## Logbooks
- [docs/FEATURE_LOG.md](docs/FEATURE_LOG.md): why each feature exists, how far it's built, how fast it is
- [docs/BUG_LOG.md](docs/BUG_LOG.md): every bug found while testing and its fix. **Read before changing related code.**
