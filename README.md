# Gharkidr · Ghar Kidhar?

Voice-first directions for the last 200 metres to an Indian home, in Hindi.

1. **The customer** walks from the main road to their door once, recording each turn by voice (plus a photo and GPS).
2. They get a **6-digit code** and share it with the delivery rider.
3. **The rider** opens the code and asks "Main Maximal ke paas hoon, ab kidhar?" Gharkidr answers in spoken Hindi.

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env.local      # then fill in your keys
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open http://localhost:8000. API docs are at http://localhost:8000/docs.

**On a phone:** GPS and mic need `https://`. Run the phone-test script. It opens a free HTTPS tunnel and prints a link and QR code to scan:

```bash
.venv/bin/pip install -r requirements-dev.txt   # once, for the QR code
./scripts/phone_test.sh
```

The link is public while it runs, and it changes every time. Press Ctrl+C when you're done. Without HTTPS the app switches to demo GPS (tap the map to move).

## Test it

```bash
.venv/bin/python -m pytest -q     # 21 offline tests, no keys or credits needed
```

## How it's built

| Part | File | Uses |
|---|---|---|
| API + pages | `app/main.py` | FastAPI |
| Settings | `app/config.py` | `.env.local` |
| Storage | `app/storage.py` | Supabase Storage (falls back to `./data`) |
| AI | `app/ai.py` | Groq `openai/gpt-oss-120b` |
| Voice | `app/voice.py` | Groq Whisper (speech to text), ElevenLabs (text to speech) |
| Position on route | `app/geo.py` | Plain Python math |
| Pages | `static/*.html` | Plain HTML/JS, Leaflet + OpenStreetMap |

## Logbooks
- [docs/FEATURE_LOG.md](docs/FEATURE_LOG.md): what each feature does, how far it's built, and how fast it is
- [docs/BUG_LOG.md](docs/BUG_LOG.md): every bug found and how it was fixed. **Read this before changing related code.**
