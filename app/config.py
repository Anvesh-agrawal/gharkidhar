"""Loads settings from .env.local / .env.

Accepts both the original NEXT_PUBLIC_* names (from the first .env template)
and plain names, so nobody has to rename their keys.
"""
import os
import re
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
# The keys file is committed to the (private) repo so a second laptop works after a
# clone. The hosted Vercel preview is public and must stay keyless, so it never reads
# key files, even if one were uploaded; it only uses the variables set in Vercel.
if not (os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME")):
    load_dotenv(ROOT / ".env.local")
    load_dotenv(ROOT / ".env")


def _get(*names: str, default: str = "") -> str:
    for n in names:
        v = os.getenv(n)
        if v not in (None, ""):
            return v.strip()
    return default


def _base_url(url: str) -> str:
    """Strip any path (e.g. '/rest/v1/') the user pasted after the project URL.
    BUG-001: the dashboard's REST URL was pasted, which broke every Supabase call."""
    m = re.match(r"(https?://[^/]+)", url or "")
    return m.group(1) if m else ""


# --- Groq (AI + speech-to-text) ---
GROQ_API_KEY = _get("GROQ_API_KEY")
GROQ_CHAT_MODEL = _get("GROQ_CHAT_MODEL", default="openai/gpt-oss-120b")
GROQ_STT_MODEL = _get("GROQ_STT_MODEL", default="whisper-large-v3")

# --- ElevenLabs (voice) ---
ELEVENLABS_API_KEY = _get("ELEVENLABS_API_KEY")
ELEVENLABS_VOICE_ID = _get("ELEVENLABS_VOICE_ID")
# Default voice that free accounts can use via the API (BUG-002)
ELEVENLABS_FALLBACK_VOICE_ID = _get("ELEVENLABS_FALLBACK_VOICE_ID", default="JBFqnCBsd6RMkjVDRZzb")
ELEVENLABS_TTS_MODEL = _get("ELEVENLABS_TTS_MODEL", default="eleven_flash_v2_5")
ELEVENLABS_STT_MODEL = _get("ELEVENLABS_STT_MODEL", default="scribe_v1")
# GharKidhar rider turns: interpret with Groq ("groq") or the offline rules only ("rules")
RIDER_INTERPRETER = _get("RIDER_INTERPRETER", default="groq").lower()

# Speech-to-text for CUSTOMER steps (saved forever, names must be right):
# "elevenlabs" = Scribe, best on landmark names (BUG-014). "groq" = Whisper, free.
STT_PROVIDER = _get("STT_PROVIDER", default="elevenlabs").lower()
# Speech-to-text for RIDER questions (speed matters more, the AI matches names anyway)
ASK_STT_PROVIDER = _get("ASK_STT_PROVIDER", default="groq").lower()
# "elevenlabs" or "browser" (browser = phone's built-in voice, costs nothing)
TTS_PROVIDER = _get("TTS_PROVIDER", default="elevenlabs").lower()

# --- Supabase (storage) ---
SUPABASE_URL = _base_url(_get("SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_URL"))
SUPABASE_SERVICE_KEY = _get("SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_SECRET_KEY")
SUPABASE_PHOTO_BUCKET = _get("SUPABASE_PHOTO_BUCKET", default="route-photos")
SUPABASE_DATA_BUCKET = _get("SUPABASE_DATA_BUCKET", default="route-data")

# "supabase" or "local" (local = files in ./data, works offline / for tests)
STORAGE_BACKEND = _get("STORAGE_BACKEND", default="supabase" if SUPABASE_URL and SUPABASE_SERVICE_KEY else "local").lower()
# Serverless hosts (Vercel) have a read-only disk except /tmp, and run several
# copies of the app at once.
SERVERLESS = bool(os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"))
_WRITABLE = Path("/tmp") if SERVERLESS else ROOT
LOCAL_DATA_DIR = Path(_get("LOCAL_DATA_DIR", default=str(_WRITABLE / "data")))

# --- App ---
# Leave empty to build share links from whatever address the app was opened on.
APP_URL = _get("APP_URL").rstrip("/")
ROUTE_CODE_EXPIRY_HOURS = int(_get("ROUTE_CODE_EXPIRY_HOURS", default="24"))
ENABLE_FAKE_GPS = _get("ENABLE_FAKE_GPS", "NEXT_PUBLIC_ENABLE_FAKE_GPS", default="true").lower() == "true"
CACHE_DIR = Path(_get("CACHE_DIR", default=str(_WRITABLE / ".cache")))
# In-memory document cache (BUG-020). Only safe with ONE server process, so it is
# off by default on serverless hosts, where copies can't see each other's memory.
GK_DOC_CACHE = _get("GK_DOC_CACHE", default="off" if SERVERLESS else "on").lower() == "on"
# Optional: require this passcode before anyone can use the hosted demo (protects
# your Groq / ElevenLabs credits). Empty = open.
DEMO_PASSCODE = _get("DEMO_PASSCODE")

# --- Round 2: judge sandboxes, limits, budget (see docs/FEATURE_LOG.md F-33, F-34) ---
# Presenter code: opens the fixed "stage" demo that never expires (POST /api/gk/demo/stage).
DEMO_ADMIN_CODE = _get("DEMO_ADMIN_CODE")
SANDBOX_IDLE_HOURS = float(_get("SANDBOX_IDLE_HOURS", default="6"))
SANDBOX_MAX_TOTAL = int(_get("SANDBOX_MAX_TOTAL", default="500"))
SANDBOX_MAX_PER_IP = int(_get("SANDBOX_MAX_PER_IP", default="30"))
RATE_LIMITS = _get("RATE_LIMITS", default="on").lower() != "off"
# Daily spend caps (0 = no cap). When one is used up, that service switches off for
# the rest of the day (UTC) and the app falls back to rules / text / typing.
DAILY_GROQ_TOKENS = int(_get("DAILY_GROQ_TOKENS", default="400000"))
DAILY_TTS_CHARS = int(_get("DAILY_TTS_CHARS", default="15000"))
DAILY_STT_SECONDS = int(_get("DAILY_STT_SECONDS", default="3600"))

# List prices in US dollars, for the host's cost figure only (nothing is charged by the
# app). Checked 12 Dec 2026; where sources disagreed the HIGHER figure is used, and every
# Groq token is priced as an output token. See docs/COSTS.md.
PRICE_GROQ_PER_M_TOKENS = float(_get("PRICE_GROQ_PER_M_TOKENS", default="0.71"))
PRICE_TTS_PER_1K_CHARS = float(_get("PRICE_TTS_PER_1K_CHARS", default="0.05"))
PRICE_STT_PER_HOUR = {"elevenlabs": float(_get("PRICE_SCRIBE_PER_HOUR", default="0.22")),
                      "groq": float(_get("PRICE_WHISPER_PER_HOUR", default="0.111"))}
USD_INR = float(_get("USD_INR", default="96"))
PRICES_CHECKED = "12 Dec 2026"

# Round 2 review: which proxy header names the real client IP when the app sits
# behind a tunnel on this laptop. Empty = trust none (localhost.run sets none).
# Set "cf-connecting-ip" when using a Cloudflare tunnel.
TRUSTED_PROXY_HEADER = os.getenv("TRUSTED_PROXY_HEADER", "").strip().lower()
# Daily budget split: share kept for the stage demo, and the most one judge's
# private demo may use.
BUDGET_STAGE_RESERVE = min(0.9, max(0.0, float(os.getenv("BUDGET_STAGE_RESERVE", "0.4"))))
BUDGET_SANDBOX_SHARE = min(1.0, max(0.01, float(os.getenv("BUDGET_SANDBOX_SHARE", "0.15"))))
# Never-used demos (opened by a script, or a visitor who left at once) are removed
# after this many minutes instead of SANDBOX_IDLE_HOURS.
SANDBOX_UNUSED_MINUTES = int(os.getenv("SANDBOX_UNUSED_MINUTES", "20"))
# The first prototype (/classic, /record, /r/<code>, /api/routes, /api/ask, /media) has
# far fewer guardrails than GharKidhar: off unless asked for (security review, finding 5).
CLASSIC_ENABLED = os.getenv("CLASSIC_ENABLED", "0").strip().lower() in ("1", "true", "on", "yes")
# FastAPI's /docs, /redoc and /openapi.json list every endpoint: off unless asked for.
API_DOCS = os.getenv("API_DOCS", "0").strip().lower() in ("1", "true", "on", "yes")
