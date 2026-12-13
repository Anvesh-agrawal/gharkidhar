"""Gharkidr API + pages.

Run:  .venv/bin/uvicorn app.main:app --reload --port 8000
"""
import asyncio
import base64
import hashlib
import html
import json
import logging
import random
import re
import secrets
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import ai, config, geo, gk_api, guard, voice
from .storage import LocalStore, StorageError, make_store

log = logging.getLogger("gharkidr")
logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

STATIC = config.ROOT / "static"
MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_AUDIO_BYTES = 10 * 1024 * 1024

store = make_store()
_locks: dict[str, asyncio.Lock] = {}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global store
    try:
        await store.setup()
        log.info("Storage ready: %s", store.name)
    except Exception as e:  # never let a storage hiccup stop the demo
        log.warning("Storage '%s' unavailable (%s) — falling back to local files in ./data", store.name, e)
        store = LocalStore(config.LOCAL_DATA_DIR)
    await gk_api.load_stage()
    yield


app = FastAPI(title="GharKidhar", lifespan=lifespan,
              docs_url="/docs" if config.API_DOCS else None, redoc_url="/redoc" if config.API_DOCS else None,
              openapi_url="/openapi.json" if config.API_DOCS else None)
gk_api.init(lambda: store)
app.include_router(gk_api.router)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


# ------------------------------------------------------------------ demo passcode
# Hosted demos run on your Groq / ElevenLabs credits. With DEMO_PASSCODE set, only
# people you give the passcode to can use the app.

def _pass_token() -> str:
    return hashlib.sha256(f"gharkidhar:{config.DEMO_PASSCODE}".encode()).hexdigest()


_OPEN = ("/gate", "/api/health", "/static/gk/gk.css", "/favicon.ico")


async def passcode_gate(request: Request, call_next):
    path = request.url.path
    if not config.DEMO_PASSCODE or path in _OPEN:
        return await call_next(request)
    if secrets.compare_digest(request.cookies.get("gk_pass", ""), _pass_token()):
        return await call_next(request)
    if path.startswith(("/api/", "/media/", "/docs", "/openapi")):
        return JSONResponse({"detail": "Passcode needed. Open the home page first."}, status_code=401)
    return RedirectResponse("/gate", status_code=303)


def _gate_page(error: str = "") -> HTMLResponse:
    err = f'<p class="notice" role="alert">{html.escape(error)}</p>' if error else ""
    return HTMLResponse(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>GharKidhar demo</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600;700&display=swap">
<link rel="stylesheet" href="/static/gk/gk.css"></head>
<body><main class="wrap" style="max-width:420px;padding-top:12vh">
<form class="card" method="post" action="/gate">
<h1 style="font-size:22px;margin:0 0 6px">GharKidhar demo</h1>
<p class="muted" style="margin:0 0 16px">Enter the passcode you were given.</p>{err}
<label for="p" class="sr-only">Passcode</label>
<input type="text" id="p" name="passcode" autocomplete="off" autocapitalize="off" required autofocus>
<button class="btn block" type="submit" style="margin-top:12px">Open demo</button>
</form></main></body></html>""")


@app.get("/gate", include_in_schema=False)
async def gate_form():
    return _gate_page()


@app.post("/gate", include_in_schema=False)
async def gate_submit(request: Request, passcode: str = Form("")):
    if not config.DEMO_PASSCODE:
        return RedirectResponse("/", status_code=303)
    if not secrets.compare_digest(passcode.strip().encode(), config.DEMO_PASSCODE.encode()):
        # Only WRONG guesses are counted, so a flood of guesses through the shared
        # tunnel can't keep out a judge who has the passcode (review 2, finding 1).
        # This limit keeps floods off the page; it does NOT protect a short passcode
        # (a right guess always passes). Use a long random one.
        ip = guard.client_ip(request)
        if config.RATE_LIMITS and guard.limiter.check(f"gate|{ip}", 30 if guard.is_local(ip) else 10):
            return _too_many(30)
        return _gate_page("That passcode isn't right.")
    r = RedirectResponse("/", status_code=303)
    r.set_cookie("gk_pass", _pass_token(), max_age=30 * 24 * 3600, httponly=True, samesite="lax",
                 secure=request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https")
    return r


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    """Per-IP and per-order/address limits on everything that can spend Groq or
    ElevenLabs credits (F-34). Checked before the request body is even read."""
    path = request.url.path
    if path.startswith("/api/"):
        cred = request.headers.get("x-rider-token") or request.headers.get("x-owner-token") or ""
        sb = request.cookies.get("gk_sb", "")
        sb = sb if len(sb) == 32 and all(ch in "0123456789abcdef" for ch in sb) else ""
        sb_t, cred_t = guard.tag(sb), guard.tag(cred)
        # Only cookies and links that belong to a real demo get their own allowance, and a
        # request is "known" only if every credential it carries is real: a made-up token
        # sent with a real cookie counts as anonymous too (findings 1-2).
        known_sb, known_cred = guard.is_known(sb_t), guard.is_known(cred_t)
        ip = guard.client_ip(request)
        guard.payer_ip.set("" if guard.is_local(ip) else ip)
        wait = guard.check_request(request.method, path, ip,
                                   client=(sb_t if known_sb else "") or cred_t, token=cred_t,
                                   known=known_cred if cred else known_sb)
        if wait:
            return _too_many(wait)
    return await call_next(request)


def _too_many(wait: float) -> JSONResponse:
    return JSONResponse({"detail": "Too many requests. Wait a few seconds and try again.",
                         "retry_after": round(wait)}, status_code=429,
                        headers={"Retry-After": str(max(1, round(wait)))})


app.middleware("http")(passcode_gate)


# The first prototype is off unless CLASSIC_ENABLED (finding 5).
_CLASSIC = ("/classic", "/record", "/r/", "/api/routes", "/api/ask", "/media/", "/api/config")


@app.middleware("http")
async def classic_switch(request: Request, call_next):
    if not config.CLASSIC_ENABLED and request.url.path.startswith(_CLASSIC):
        return JSONResponse({"detail": "Not found"}, status_code=404)
    return await call_next(request)


# ------------------------------------------------------------------ request size (finding 6)
# Bodies are refused when they're bigger than the route could ever need, before they
# are read into memory. Uploads are capped again, exactly, by the endpoints.
def _body_limit(path: str) -> int:
    if path.endswith("/turn"):
        return 600_000            # one short rider clip (gk_api.RIDER_MAX_BYTES) + form fields
    if path.endswith("/transcribe") or "/inbox/" in path or path.endswith("/draft/correct"):
        return 1_700_000          # one customer recording (gk_api.CUSTOMER_MAX_BYTES) + form fields
    if "/photos/" in path:
        return 1_700_000          # one photo (photos.MAX_BYTES) + form overhead
    if path.startswith("/api/routes"):
        return 9_000_000          # classic prototype photos (only when CLASSIC_ENABLED)
    return 64_000                 # JSON and small forms


class _TooBig(Exception):
    pass


class BodyLimit:
    def __init__(self, app_):
        self.app = app_

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        limit = _body_limit(scope["path"])
        cl = dict(scope.get("headers") or []).get(b"content-length")
        if cl is not None:
            try:
                too_big = int(cl) > limit
            except ValueError:
                too_big = True
            if too_big:
                return await self._refuse(send)
        seen = 0
        started = False

        async def counted():
            nonlocal seen
            msg = await receive()
            if msg.get("type") == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    raise _TooBig()
            return msg

        async def watch(msg):
            nonlocal started
            if msg.get("type") == "http.response.start":
                started = True
            await send(msg)

        try:
            await self.app(scope, counted, watch)
        except _TooBig:
            if not started:
                await self._refuse(send)

    @staticmethod
    async def _refuse(send):
        body = b'{"detail":"Request too large."}'
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


@app.middleware("http")
async def fresh_pages(request: Request, call_next):
    """Pages and their scripts are re-checked on every load (cheap: ETag/304), so a
    phone that opened the demo yesterday never runs yesterday's JavaScript. API
    responses carry tokens and private photos: never cached or stored."""
    resp = await call_next(request)
    path = request.url.path
    if path.startswith("/api/"):
        resp.headers.setdefault("Cache-Control", "no-store")
    elif path.startswith("/static/") or not path.startswith("/media/"):
        resp.headers.setdefault("Cache-Control", "no-cache")
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    return resp


app.add_middleware(BodyLimit)


# Only the classic app's public photos are served as files. (BUG-032: this used to
# serve the WHOLE data folder, including the documents that hold every access token.)
(config.LOCAL_DATA_DIR / "photos").mkdir(parents=True, exist_ok=True)
app.mount("/media/photos", StaticFiles(directory=config.LOCAL_DATA_DIR / "photos"), name="media")


# ------------------------------------------------------------------ helpers

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _lock(code: str) -> asyncio.Lock:
    return _locks.setdefault(code, asyncio.Lock())


def public_view(route: dict, request: Optional[Request] = None) -> dict:
    """What anyone with the code may see — never the edit token."""
    r = {k: v for k, v in route.items() if k != "edit_token"}
    # BUG-006: share link pointed at :3000 (old Next.js setting). Use the address the
    # customer actually opened the app on, unless APP_URL is set explicitly.
    base = config.APP_URL or (_public_base(request) if request else "")
    r["share_url"] = f"{base}/r/{route['code']}"
    return r


_LOCAL_HOST = re.compile(r"^(localhost|127\.|0\.0\.0\.0|10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|\[::1\]|testserver)")


def _public_base(request: Request) -> str:
    """BUG-012: HTTPS tunnels (localhost.run, ngrok) end TLS and forward plain http
    without X-Forwarded-Proto, so request.base_url says http://. A phone opening an
    http:// link loses mic + GPS. Public hosts always get https://."""
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    proto = request.headers.get("x-forwarded-proto")
    if not proto:
        proto = "http" if _LOCAL_HOST.match(host) else "https"
    return f"{proto}://{host}"


async def load_route(code: str) -> dict:
    if not code.isdigit() or len(code) != 6:
        raise HTTPException(404, "Code 6 digit ka hona chahiye / Code must be 6 digits")
    try:
        route = await store.get_route(code)
    except StorageError as e:
        raise HTTPException(503, f"Storage error: {e}")
    if not route:
        raise HTTPException(404, "Yeh code nahi mila / Code not found")
    if datetime.fromisoformat(route["expires_at"]) < _now():
        raise HTTPException(410, "Yeh code expire ho gaya / This code has expired")
    return route


def check_token(route: dict, token: Optional[str]):
    if not token or not secrets.compare_digest(token, route.get("edit_token", "")):
        raise HTTPException(403, "Not allowed to edit this route")


async def new_code() -> str:
    for _ in range(20):
        code = str(random.SystemRandom().randint(100000, 999999))
        if not await store.get_route(code):
            return code
    raise HTTPException(500, "Could not generate a unique code")


def _float(v: Optional[str]) -> Optional[float]:
    try:
        return float(v) if v not in (None, "", "null", "undefined") else None
    except ValueError:
        return None


# ------------------------------------------------------------------ pages

@app.get("/", include_in_schema=False)
async def page_home():
    # The customer's food-ordering site (fictional "Beige"); directions are part of checkout.
    return FileResponse(STATIC / "gk" / "shop.html")


@app.get("/partner", include_in_schema=False)
async def page_partner():
    # The rider's delivery app; "Ask the way" opens the GharKidhar rider view for that order.
    return FileResponse(STATIC / "gk" / "partner.html")


@app.get("/host", include_in_schema=False)
async def page_host():
    # Presenter page: customer and rider views side by side, "Why this reply?", stage tools.
    return FileResponse(STATIC / "gk" / "host.html")


@app.get("/embed/customer", include_in_schema=False)
async def page_embed_customer():
    return FileResponse(STATIC / "gk" / "customer.html")


@app.get("/embed/rider", include_in_schema=False)
async def page_embed_rider():
    return FileResponse(STATIC / "gk" / "rider.html")


@app.get("/classic", include_in_schema=False)
async def page_classic():
    # The first prototype (GPS steps + 6-digit code) is still available here.
    return FileResponse(STATIC / "index.html")


@app.get("/record", include_in_schema=False)
async def page_record():
    return FileResponse(STATIC / "record.html")


@app.get("/r/{code}", include_in_schema=False)
async def page_ride(code: str):
    return FileResponse(STATIC / "ride.html")


@app.get("/api/config")
async def get_config():
    return {"fake_gps": config.ENABLE_FAKE_GPS, "tts": config.TTS_PROVIDER, "storage": store.name}


@app.get("/api/health")
async def health():
    return {"ok": True, "storage": store.name, "model": config.GROQ_CHAT_MODEL, "stt": config.STT_PROVIDER}


# ------------------------------------------------------------------ routes API

class NewRoute(BaseModel):
    customer_name: str = Field("", max_length=80)
    destination_note: str = Field("", max_length=300)


@app.post("/api/routes")
async def create_route(body: NewRoute, request: Request):
    code = await new_code()
    now = _now()
    route = {
        "id": str(uuid.uuid4()),
        "code": code,
        "edit_token": secrets.token_urlsafe(24),
        "customer_name": body.customer_name.strip(),
        "destination_note": body.destination_note.strip(),
        "steps": [],
        "finished": False,
        "created_at": now.isoformat(),
        "expires_at": (now + timedelta(hours=config.ROUTE_CODE_EXPIRY_HOURS)).isoformat(),
    }
    await store.save_route(route)
    out = public_view(route, request)
    out["edit_token"] = route["edit_token"]  # only the creator ever receives this
    return out


@app.get("/api/routes/{code}")
async def get_route(code: str, request: Request):
    return public_view(await load_route(code), request)


@app.post("/api/routes/{code}/steps")
async def add_step(
    code: str,
    request: Request,
    lat: Optional[str] = Form(None),
    lng: Optional[str] = Form(None),
    accuracy: Optional[str] = Form(None),
    text: Optional[str] = Form(None),
    audio: Optional[UploadFile] = File(None),
    photo: Optional[UploadFile] = File(None),
):
    token = request.headers.get("x-edit-token")
    t0 = time.perf_counter()
    # Check permission BEFORE spending speech/AI credits
    check_token(await load_route(code), token)
    raw = (text or "").strip()
    transcript = None
    if audio is not None and audio.filename:
        data = await audio.read()
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Audio too long")
        try:
            transcript = await voice.transcribe(data, audio.content_type)
        except voice.VoiceError as e:
            raise HTTPException(422, str(e))
        raw = f"{raw} {transcript}".strip() if raw else transcript
    if not raw:
        raise HTTPException(422, "Kuch boliye ya likhiye / Say or type the direction for this step")

    photo_bytes, photo_type = None, None
    if photo is not None and photo.filename:
        photo_bytes = await photo.read()
        photo_type = photo.content_type or "image/jpeg"
        if not photo_type.startswith("image/"):
            raise HTTPException(415, "Photo must be an image")
        if len(photo_bytes) > MAX_PHOTO_BYTES:
            raise HTTPException(413, "Photo too large (max 8 MB)")

    async with _lock(code):
        route = await load_route(code)
        check_token(route, token)
        cleaned = await ai.clean_step(raw, len(route["steps"]) + 1, route["steps"])
        step_id = uuid.uuid4().hex[:10]
        photo_url = None
        if photo_bytes:
            ext = "png" if "png" in photo_type else "jpg"
            try:
                photo_url = await store.upload_photo(f"{code}/{step_id}.{ext}", photo_bytes, photo_type)
            except StorageError as e:
                log.warning("photo upload failed: %s", e)
        step = {
            "id": step_id,
            "lat": _float(lat),
            "lng": _float(lng),
            "accuracy_m": _float(accuracy),
            "raw_text": raw,
            "transcript": transcript,
            "photo_url": photo_url,
            "created_at": _now().isoformat(),
            **cleaned,
        }
        route["steps"].append(step)
        await store.save_route(route)
    log.info("step added to %s in %.2fs", code, time.perf_counter() - t0)
    return step


class StepEdit(BaseModel):
    # `text`: the corrected direction in the customer's own words -> re-cleaned by the AI
    text: Optional[str] = Field(None, max_length=600)
    instruction_hi: Optional[str] = None
    instruction_display: Optional[str] = None


@app.patch("/api/routes/{code}/steps/{step_id}")
async def edit_step(code: str, step_id: str, body: StepEdit, request: Request):
    async with _lock(code):
        route = await load_route(code)
        check_token(route, request.headers.get("x-edit-token"))
        for i, s in enumerate(route["steps"]):
            if s["id"] == step_id:
                if body.text is not None and body.text.strip():
                    s["raw_text"] = body.text.strip()
                    s.update(await ai.clean_step(s["raw_text"], i + 1, route["steps"][:i]))
                if body.instruction_hi is not None:
                    s["instruction_hi"] = body.instruction_hi.strip()
                if body.instruction_display is not None:
                    s["instruction_display"] = body.instruction_display.strip()
                s["edited_at"] = _now().isoformat()
                await store.save_route(route)
                return s
    raise HTTPException(404, "Step not found")


@app.post("/api/routes/{code}/transcribe")
async def transcribe_for_review(code: str, request: Request, audio: UploadFile = File(...)):
    """BUG-014: speech-to-text can mishear landmark names. The customer sees this
    text in the box and can fix it BEFORE the step is saved."""
    check_token(await load_route(code), request.headers.get("x-edit-token"))
    data = await audio.read()
    if len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(413, "Audio too long")
    t0 = time.perf_counter()
    try:
        text = await voice.transcribe(data, audio.content_type)
    except voice.VoiceError as e:
        raise HTTPException(422, str(e))
    return {"text": text, "ms": round((time.perf_counter() - t0) * 1000)}


@app.delete("/api/routes/{code}/steps/{step_id}")
async def delete_step(code: str, step_id: str, request: Request):
    async with _lock(code):
        route = await load_route(code)
        check_token(route, request.headers.get("x-edit-token"))
        before = len(route["steps"])
        route["steps"] = [s for s in route["steps"] if s["id"] != step_id]
        if len(route["steps"]) == before:
            raise HTTPException(404, "Step not found")
        await store.save_route(route)
    return {"ok": True}


class Finish(BaseModel):
    destination_note: Optional[str] = Field(None, max_length=300)


@app.post("/api/routes/{code}/finish")
async def finish_route(code: str, body: Finish, request: Request):
    async with _lock(code):
        route = await load_route(code)
        check_token(route, request.headers.get("x-edit-token"))
        if not route["steps"]:
            raise HTTPException(422, "Add at least one step first")
        if body.destination_note is not None:
            route["destination_note"] = body.destination_note.strip()
        route["finished"] = True
        route["expires_at"] = (_now() + timedelta(hours=config.ROUTE_CODE_EXPIRY_HOURS)).isoformat()
        await store.save_route(route)
    return public_view(route, request)


@app.get("/api/routes/{code}/steps/{step_id}/audio")
async def step_audio(code: str, step_id: str):
    route = await load_route(code)
    step = next((s for s in route["steps"] if s["id"] == step_id), None)
    if not step:
        raise HTTPException(404, "Step not found")
    mp3 = await voice.speak(step.get("instruction_hi") or step.get("raw_text", ""))
    if mp3 is None:
        return Response(status_code=204)  # browser falls back to its own voice
    return Response(mp3, media_type="audio/mpeg", headers={"Cache-Control": "public, max-age=86400"})


# ------------------------------------------------------------------ rider Q&A

@app.post("/api/ask")
async def ask(
    code: str = Form(...),
    question: Optional[str] = Form(None),
    lat: Optional[str] = Form(None),
    lng: Optional[str] = Form(None),
    history: Optional[str] = Form(None),
    want_audio: Optional[str] = Form("1"),
    audio: Optional[UploadFile] = File(None),
):
    t0 = time.perf_counter()
    route = await load_route(code)
    q = (question or "").strip()
    if audio is not None and audio.filename:
        data = await audio.read()
        if len(data) > MAX_AUDIO_BYTES:
            raise HTTPException(413, "Audio too long")
        try:
            q = await voice.transcribe(data, audio.content_type, config.ASK_STT_PROVIDER)
        except voice.VoiceError as e:
            raise HTTPException(422, str(e))
    if not q:
        raise HTTPException(422, "Sawaal samajh nahi aaya, phir se boliye / Didn't catch that, please ask again")
    t_stt = time.perf_counter()

    la, ln = _float(lat), _float(lng)
    pos = geo.locate(la, ln, route["steps"]) if la is not None and ln is not None else None
    try:
        hist = json.loads(history) if history else None
        hist = hist if isinstance(hist, list) else None
    except json.JSONDecodeError:
        hist = None

    reply = await ai.answer(route, q, pos, hist)
    t_ai = time.perf_counter()

    audio_b64 = None
    if want_audio != "0":
        mp3 = await voice.speak(reply["speak"])
        if mp3:
            audio_b64 = base64.b64encode(mp3).decode()
    t_end = time.perf_counter()

    return {
        "question": q,
        **reply,
        "position": pos.__dict__ if pos else None,
        "audio_b64": audio_b64,
        "timing_ms": {"stt": round((t_stt - t0) * 1000), "ai": round((t_ai - t_stt) * 1000),
                      "tts": round((t_end - t_ai) * 1000), "total": round((t_end - t0) * 1000)},
    }


@app.exception_handler(StorageError)
async def storage_error_handler(_req, exc: StorageError):
    return JSONResponse(status_code=503, content={"detail": f"Storage error: {exc}"})
