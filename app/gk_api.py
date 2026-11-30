"""GharKidhar API: address owners save directions; the assigned rider uses them.

Scopes (checked on every call, including audio):
- x-owner-token  -> one address (draft, corrections, publish, read-back audio)
- x-rider-token  -> one order -> the PUBLISHED route of that order's address only

Storage: one JSON document per address and per order (same Supabase bucket as
the original prototype, under gk/). The rider session lives inside the order
document so a refresh restores it.
"""
import asyncio
import base64
import copy
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import ai, config, demo_data, drafting, interpret, phrases, voice
from .resolver import lm_by_id, new_session, resolve
from .lang import DEVANAGARI

router = APIRouter(prefix="/api/gk")
_get_store: Callable = lambda: None
_locks: dict[str, asyncio.Lock] = {}
STATUS = {"language_model": "", "transcription": "", "speech": ""}  # last error per capability
MAX_AUDIO = 4 * 1024 * 1024   # Vercel's request limit is 4.5 MB
MAX_TURNS_KEPT = 30


def init(get_store: Callable):
    global _get_store
    _get_store = get_store


def store():
    return _get_store()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _lock(key: str) -> asyncio.Lock:
    return _locks.setdefault(key, asyncio.Lock())


# ------------------------------------------------------------------ loading + scope

# Write-through cache: this single server process is the only writer, so reads can
# come from memory and only writes go to Supabase (~0.4 s each). Restart = cold cache.
_cache: dict[str, dict] = {}


async def get_doc(path: str) -> Optional[dict]:
    if not config.GK_DOC_CACHE:
        return await store().get_doc(path)
    if path not in _cache:
        doc = await store().get_doc(path)
        if doc is None:
            return None
        _cache[path] = doc
    return copy.deepcopy(_cache[path])


async def save_doc(path: str, doc: dict) -> None:
    await store().save_doc(path, doc)
    if config.GK_DOC_CACHE:
        _cache[path] = copy.deepcopy(doc)


async def _address(aid: str) -> dict:
    doc = await get_doc(f"gk/addresses/{aid}") if aid.replace("-", "").isalnum() else None
    if not doc:
        raise HTTPException(404, "Address not found")
    return doc


async def _order(oid: str) -> dict:
    doc = await get_doc(f"gk/orders/{oid}") if oid.replace("-", "").isalnum() else None
    if not doc:
        raise HTTPException(404, "Order not found")
    return doc


def _owner(addr: dict, request: Request):
    t = request.headers.get("x-owner-token") or ""
    if not t or not secrets.compare_digest(t, addr.get("owner_token", "")):
        raise HTTPException(403, "This link can't edit this address")


def _rider(order: dict, request: Request):
    t = request.headers.get("x-rider-token") or ""
    if not t or not secrets.compare_digest(t, order.get("rider_token", "")):
        raise HTTPException(403, "This rider isn't assigned to this order")


def _check_version(addr: dict, version: Optional[int]):
    d = addr.get("draft")
    if d is not None and version is not None and version != d.get("version"):
        raise HTTPException(409, "These directions changed in another tab. Reload to see the latest.")


# ------------------------------------------------------------------ views

def _sides(route: dict) -> dict:
    """East/West for the railway sketch: from what the customer said (side, or the
    word East/West in a sign name), then carried along confirmed segments that
    don't cross over."""
    side = {}
    for lm in route.get("landmarks", []):
        n = lm.get("name", "").lower() + " " + " ".join(lm.get("aliases", [])).lower()
        s = lm.get("side") or ("east" if ("east" in n or "पूर्व" in n or "ईस्ट" in n) else
                               "west" if ("west" in n or "पश्चिम" in n or "वेस्ट" in n) else "")
        if s:
            side[lm["id"]] = s
    for _ in range(4):
        for seg in route.get("segments", []):
            a, b = seg.get("from"), seg.get("to")
            if a in side and b not in side and b != "home" and not seg.get("via"):
                side[b] = side[a]
    return side


def route_order(route: dict) -> list[str]:
    segs = [s for s in route.get("segments", []) if not s.get("alternate_for")]
    roots = [s["from"] for s in segs if not any(x["to"] == s["from"] for x in segs)]
    order, seen = [], set()
    for r in roots + [s["from"] for s in segs]:
        cur = r
        while cur and cur != "home" and cur not in seen:
            seen.add(cur); order.append(cur)
            nxt = next((s["to"] for s in segs if s["from"] == cur), None)
            cur = nxt
    for lm in route.get("landmarks", []):
        if lm["id"] not in seen and not lm.get("off_route"):
            order.append(lm["id"])
    return order


def sketch(route: dict) -> dict:
    side = _sides(route)
    cross = next((s for s in route.get("segments", []) if side.get(s.get("from")) == "east"
                  and side.get(s.get("to")) == "west"), None)
    if cross:
        return {"type": "railway", "crossing": cross["id"], "via": cross.get("via") or "",
                "east": [i for i, v in side.items() if v == "east"], "west": [i for i, v in side.items() if v == "west"],
                "order": route_order(route)}
    return {"type": "strip", "order": route_order(route)}


def rider_route_view(route: Optional[dict]) -> Optional[dict]:
    if not route:
        return None
    return {"rev": route.get("rev"), "landmarks": route.get("landmarks", []), "segments": route.get("segments", []),
            "destination": route.get("destination", {}), "sketch": sketch(route), "published_at": route.get("published_at")}


def session_view(s: Optional[dict]) -> Optional[dict]:
    if not s:
        return None
    return {k: s.get(k) for k in ("id", "rev", "lang", "position", "active_segment", "blocked", "pending",
                                  "last_seq", "last_result", "ended", "ended_reason", "started_at")} | {
        "turns": [{k: t.get(k) for k in ("turn_id", "at", "transcript", "action", "display", "segment_id")}
                  for t in s.get("turns", [])[-12:]]}


def address_view(addr: dict) -> dict:
    out = {k: addr.get(k) for k in ("id", "label", "customer_name", "address_text", "partner", "rev", "updated_at", "demo")}
    out["demo_script"] = addr.get("demo_script") if addr.get("demo") else ""
    out["published"] = addr.get("published")
    out["draft"] = addr.get("draft")
    if out["draft"]:
        for g in out["draft"].get("gaps", []):
            g.setdefault("question", drafting.gap_question(out["draft"], g))
    return out


def capabilities() -> dict:
    st = store()
    return {
        "storage": {"ready": st is not None, "backend": getattr(st, "name", "?")},
        "language_model": {"ready": bool(config.GROQ_API_KEY) and config.RIDER_INTERPRETER == "groq",
                           "provider": "Groq", "model": config.GROQ_CHAT_MODEL, "last_error": STATUS["language_model"],
                           "fallback": "offline rules (rider) / manual step entry (customer)"},
        "transcription": {"ready": bool(config.ELEVENLABS_API_KEY if config.STT_PROVIDER == "elevenlabs" else config.GROQ_API_KEY),
                          "customer": f"{config.STT_PROVIDER}:{config.ELEVENLABS_STT_MODEL if config.STT_PROVIDER == 'elevenlabs' else config.GROQ_STT_MODEL}",
                          "rider": f"{config.ASK_STT_PROVIDER}:{config.GROQ_STT_MODEL if config.ASK_STT_PROVIDER == 'groq' else config.ELEVENLABS_STT_MODEL}",
                          "rider_ready": bool(config.GROQ_API_KEY if config.ASK_STT_PROVIDER == "groq" else config.ELEVENLABS_API_KEY),
                          "last_error": STATUS["transcription"]},
        "speech": {"ready": bool(config.ELEVENLABS_API_KEY) and config.TTS_PROVIDER == "elevenlabs",
                   "provider": "ElevenLabs", "model": config.ELEVENLABS_TTS_MODEL, "last_error": STATUS["speech"]},
    }


# ------------------------------------------------------------------ demo host

async def seed(reset: bool = False) -> None:
    now = _now()
    for aid in demo_data.ADDRESSES:
        if reset or not await get_doc(f"gk/addresses/{aid}"):
            old = await get_doc(f"gk/addresses/{aid}")
            doc = demo_data.build_address(aid, now)
            if old:  # keep links that are already open in other tabs working
                doc["owner_token"] = old["owner_token"]
            await save_doc(f"gk/addresses/{aid}", doc)
    for oid in demo_data.ORDERS:
        if reset or not await get_doc(f"gk/orders/{oid}"):
            old = await get_doc(f"gk/orders/{oid}")
            doc = demo_data.build_order(oid, now)
            if old:
                doc["rider_token"] = old["rider_token"]
            await save_doc(f"gk/orders/{oid}", doc)


@router.get("/demo")
async def demo_session():
    """The fictional host app's backend: issues one owner credential per address and
    one rider credential per order. A real host would do this server-to-server."""
    await seed()
    orders = []
    for oid in demo_data.ORDERS:
        o = await get_doc(f"gk/orders/{oid}")
        a = await get_doc(f"gk/addresses/{o['address_id']}")
        orders.append({"order_id": oid, "items": o["items"], "address_id": a["id"], "address_text": a["address_text"],
                       "customer_name": a["customer_name"], "owner_token": a["owner_token"], "rider_token": o["rider_token"],
                       "has_route": bool(a.get("published"))})
    return {"host": demo_data.HOST, "orders": orders}


@router.post("/demo/reset")
async def demo_reset():
    _cache.clear()
    await seed(reset=True)
    return await demo_session()


@router.get("/capabilities")
async def get_capabilities():
    return capabilities()


# ------------------------------------------------------------------ audio checks

_MAGIC = [(b"\x1a\x45\xdf\xa3", "audio/webm"), (b"OggS", "audio/ogg"), (b"RIFF", "audio/wav"), (b"ID3", "audio/mpeg"),
          (b"\xff\xfb", "audio/mpeg"), (b"\xff\xf3", "audio/mpeg"), (b"\xff\xf2", "audio/mpeg")]


def sniff_audio(data: bytes) -> Optional[str]:
    """Real file type from the first bytes (not the browser's label)."""
    for magic, t in _MAGIC:
        if data.startswith(magic):
            return t
    if len(data) > 12 and data[4:8] == b"ftyp":
        return "audio/mp4"
    return None


async def _read_audio(audio: UploadFile, duration_ms: Optional[int]) -> tuple[bytes, str]:
    data = await audio.read()
    if len(data) > MAX_AUDIO:
        raise HTTPException(413, "Recording too long — keep it under 30 seconds.")
    if len(data) < 800:
        raise HTTPException(422, "Recording was empty. Tap the mic and speak, then tap again.")
    kind = sniff_audio(data)
    if not kind:
        raise HTTPException(415, "This browser's audio format isn't supported. Please type instead.")
    if duration_ms is not None and (duration_ms < 300 or duration_ms > 60000):
        raise HTTPException(422, "Recording was too short or too long.")
    return data, kind


# ------------------------------------------------------------------ customer: address + draft

@router.get("/addresses/{aid}")
async def get_address(aid: str, request: Request):
    addr = await _address(aid)
    _owner(addr, request)
    return address_view(addr) | {"capabilities": capabilities()}


@router.post("/addresses/{aid}/transcribe")
async def customer_transcribe(aid: str, request: Request, audio: UploadFile = File(...),
                              lang: str = Form("hi"), duration_ms: Optional[int] = Form(None)):
    addr = await _address(aid)
    _owner(addr, request)
    data, kind = await _read_audio(audio, duration_ms)
    t0 = time.perf_counter()
    try:
        text = await voice.transcribe(data, kind, config.STT_PROVIDER, lang=lang, fallback=False)
        STATUS["transcription"] = ""
    except voice.VoiceError as e:
        STATUS["transcription"] = str(e)[:120]
        raise HTTPException(502, "Couldn't turn the recording into text. Try again or type the directions.")
    return {"text": text, "ms": round((time.perf_counter() - t0) * 1000), "provider": config.STT_PROVIDER}


class DraftIn(BaseModel):
    text: str = Field(..., min_length=3, max_length=2000)
    gap_id: Optional[str] = None
    version: Optional[int] = None


def suggest_positions(addr: dict, route: dict) -> dict:
    """Approximate positions for the rider's map card (display only — never used to
    decide anything). Demo addresses carry a small list of known spots; the home
    position defaults to the address pin."""
    places = {k.lower(): v for k, v in (addr.get("places") or {}).items()}
    for lm in route.get("landmarks", []):
        if lm.get("lat") is None:
            key = lm.get("name", "").lower().strip()
            hit = places.get(key) or next((v for k, v in places.items() if k in key or key in k), None)
            if hit:
                lm["lat"], lm["lng"], lm["pin_source"] = hit[0], hit[1], "suggested"
    vias = {k.lower(): v for k, v in (addr.get("via_places") or {}).items()}
    for seg in route.get("segments", []):
        if seg.get("via") and not seg.get("via_point"):
            hit = next((v for k, v in vias.items() if k in seg["via"].lower()), None)
            if hit:
                seg["via_point"] = list(hit)
    dest = route.setdefault("destination", {})
    if dest.get("lat") is None and addr.get("pin"):
        dest["lat"], dest["lng"] = addr["pin"][0], addr["pin"][1]
    return route


def _new_draft(addr: dict, route: dict, transcript: str, issues: list[str], engine: str) -> dict:
    prev = addr.get("draft") or {}
    return {"version": prev.get("version", 0) + 1, "base_rev": addr.get("rev", 0), "transcript": transcript,
            "landmarks": route.get("landmarks", []), "segments": route.get("segments", []),
            "destination": route.get("destination", {}), "gaps": route.get("gaps", []),
            "pending": [], "issues": issues, "engine": engine, "updated_at": _now()}


@router.post("/addresses/{aid}/draft")
async def make_draft(aid: str, body: DraftIn, request: Request):
    """New draft from the customer's words, or (gap_id) the answer to one gap question."""
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        _check_version(addr, body.version if body.gap_id else None)
        base, gap = None, None
        if body.gap_id:
            d = addr.get("draft")
            gap = next((g for g in (d or {}).get("gaps", []) if g["id"] == body.gap_id), None)
            if not gap:
                raise HTTPException(404, "That question was already answered")
            base = {k: d[k] for k in ("landmarks", "segments", "destination")}
        t0 = time.perf_counter()
        try:
            route, issues = await drafting.extract(body.text, base, gap)
            STATUS["language_model"] = ""
        except ai.AIError as e:
            STATUS["language_model"] = str(e)[:120]
            msg = ("Automatic reading is off: GROQ_API_KEY is not set. Add the steps by typing them below."
                   if not config.GROQ_API_KEY else
                   "Couldn't read the directions automatically right now. Add the steps by typing them below.")
            return {"ok": False, "manual": True, "error": msg,
                    "address": address_view(addr)}
        route = suggest_positions(addr, route)
        if body.gap_id:
            d = addr["draft"]
            new_ids = [s["id"] for s in route["segments"] if s["id"] not in {x["id"] for x in d["segments"]}]
            d.update({"landmarks": route["landmarks"], "segments": route["segments"], "gaps": route["gaps"],
                      "destination": route.get("destination") or d.get("destination", {}),
                      "version": d["version"] + 1, "updated_at": _now(),
                      "transcript": (d.get("transcript", "") + "\n" + body.text).strip()})
            d["issues"] = issues + ([] if new_ids else ["That answer didn't add a step. Try saying it from the first place to the next."])
        else:
            addr["draft"] = _new_draft(addr, route, body.text, issues, "groq")
        addr["updated_at"] = _now()
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "ms": round((time.perf_counter() - t0) * 1000), "address": address_view(addr)}


class ManualSeg(BaseModel):
    from_name: str = Field(..., min_length=1, max_length=60)
    to_name: str = Field(..., min_length=1, max_length=60)
    text: str = Field(..., min_length=2, max_length=300)
    facing: str = Field("", max_length=150)
    version: Optional[int] = None


@router.post("/addresses/{aid}/draft/segments")
async def add_segment(aid: str, body: ManualSeg, request: Request):
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        _check_version(addr, body.version)
        d = addr.get("draft") or _new_draft(addr, {}, "", [], "manual")
        route = suggest_positions(addr, drafting.add_manual_segment(d, body.from_name, body.to_name, body.text, body.facing))
        d.update({k: route[k] for k in ("landmarks", "segments", "gaps", "destination")})
        d["version"] += 1; d["updated_at"] = _now()
        addr["draft"] = d
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "address": address_view(addr)}


class CorrectIn(BaseModel):
    text: str = Field(..., min_length=2, max_length=300)
    version: Optional[int] = None


@router.post("/addresses/{aid}/draft/correct")
async def correct_draft(aid: str, body: CorrectIn, request: Request):
    """Spoken correction, e.g. 'Teesra nahi, chautha ghar'. Becomes a PENDING change
    shown in its row; nothing changes until the customer confirms it."""
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        _check_version(addr, body.version)
        d = addr.get("draft")
        if not d:
            raise HTTPException(409, "Tap 'Edit directions' first")
        try:
            p, engine = await drafting.correct(d, body.text)
        except ai.AIError as e:
            STATUS["language_model"] = str(e)[:120]
            p, engine = None, "rules"
        if not p:
            return {"ok": False, "error": "Couldn't tell which step to change. Tap ✏️ on that step and type the fix.",
                    "address": address_view(addr)}
        d["pending"] = [x for x in d.get("pending", []) if x["id"] != p["id"]] + [p | {"engine": engine}]
        d["version"] += 1; d["updated_at"] = _now()
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "pending": p, "address": address_view(addr)}


class SegEdit(BaseModel):
    text_hi_latn: str = Field(..., min_length=2, max_length=300)
    field: str = "text"
    version: Optional[int] = None


@router.patch("/addresses/{aid}/draft/segments/{sid}")
async def edit_segment(aid: str, sid: str, body: SegEdit, request: Request):
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        _check_version(addr, body.version)
        d = addr.get("draft") or {}
        seg = next((s for s in d.get("segments", []) if s["id"] == sid), None)
        if not seg:
            raise HTTPException(404, "Step not found")
        field = "facing" if body.field == "facing" else "text"
        before = seg.get(field) or {"hi_latn": "", "hi": ""}
        t = body.text_hi_latn.strip()
        p = {"id": f"p-{sid}-{field}", "segment_id": sid, "field": field, "before": before,
             "after": {"hi_latn": t, "hi": t}, "phrase": t[:40], "utterance": t, "engine": "typed"}
        d["pending"] = [x for x in d.get("pending", []) if x["id"] != p["id"]] + [p]
        d["version"] += 1; d["updated_at"] = _now()
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "pending": p, "address": address_view(addr)}


class PendingAct(BaseModel):
    action: str  # confirm | discard
    version: Optional[int] = None


@router.post("/addresses/{aid}/draft/pending/{pid}")
async def act_pending(aid: str, pid: str, body: PendingAct, request: Request):
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        _check_version(addr, body.version)
        d = addr.get("draft") or {}
        p = next((x for x in d.get("pending", []) if x["id"] == pid), None)
        if not p:
            raise HTTPException(404, "That change was already handled")
        if body.action == "confirm":
            seg = next(s for s in d["segments"] if s["id"] == p["segment_id"])
            seg[p["field"]] = {"hi_latn": p["after"]["hi_latn"], "hi": p["after"]["hi"]}
            seg["confirmed"], seg["check"] = True, ""
            seg.setdefault("edits", []).append({"before": p["before"].get("hi_latn"), "after": p["after"]["hi_latn"],
                                                "said": p.get("utterance"), "at": _now()})
        d["pending"] = [x for x in d["pending"] if x["id"] != pid]
        d["version"] += 1; d["updated_at"] = _now()
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "address": address_view(addr)}


class SegOk(BaseModel):
    version: Optional[int] = None


@router.post("/addresses/{aid}/draft/segments/{sid}/ok")
async def segment_ok(aid: str, sid: str, body: SegOk, request: Request):
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        _check_version(addr, body.version)
        seg = next((s for s in (addr.get("draft") or {}).get("segments", []) if s["id"] == sid), None)
        if not seg:
            raise HTTPException(404, "Step not found")
        seg["confirmed"], seg["check"] = True, ""
        addr["draft"]["version"] += 1
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "address": address_view(addr)}


@router.delete("/addresses/{aid}/draft/segments/{sid}")
async def delete_segment(aid: str, sid: str, request: Request, version: Optional[int] = None):
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        _check_version(addr, version)
        d = addr.get("draft") or {}
        before = len(d.get("segments", []))
        d["segments"] = [s for s in d.get("segments", []) if s["id"] != sid and s.get("alternate_for") != sid]
        if len(d["segments"]) == before:
            raise HTTPException(404, "Step not found")
        d["pending"] = [p for p in d.get("pending", []) if p["segment_id"] != sid]
        d["gaps"] = drafting.compute_gaps(d)
        d["version"] += 1
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "address": address_view(addr)}


class Ver(BaseModel):
    version: Optional[int] = None


@router.post("/addresses/{aid}/publish")
async def publish(aid: str, body: Ver, request: Request):
    """Save for riders. Allowed with gaps (a partial route is still useful), but not
    with an unconfirmed correction or a step flagged for checking."""
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        _check_version(addr, body.version)
        d = addr.get("draft")
        if not d or not d.get("segments"):
            raise HTTPException(422, "Add at least one step first")
        if d.get("pending"):
            raise HTTPException(409, "Confirm or discard the highlighted change first")
        if any(not s.get("confirmed", True) for s in d["segments"]):
            raise HTTPException(409, "Check the highlighted step first")
        route = {k: copy.deepcopy(d[k]) for k in ("landmarks", "segments", "destination", "gaps")}
        route, issues = await drafting.translate(route)
        rev = addr.get("rev", 0) + 1
        route.update({"rev": rev, "published_at": _now(), "translation_issues": issues})
        addr["rev"], addr["published"], addr["draft"] = rev, route, None
        addr.setdefault("history", []).append({"rev": rev, "published_at": route["published_at"]})
        addr["updated_at"] = _now()
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "address": address_view(addr), "translation_issues": issues}


@router.post("/addresses/{aid}/edit")
async def edit_published(aid: str, request: Request):
    """Start a draft from the published route. Riders keep the published version
    until the owner publishes again."""
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        if not addr.get("draft"):
            pub = addr.get("published") or {"landmarks": [], "segments": [], "destination": {}, "gaps": []}
            addr["draft"] = _new_draft(addr, copy.deepcopy(pub), "", [], "copy")
            await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "address": address_view(addr)}


@router.delete("/addresses/{aid}/draft")
async def discard_draft(aid: str, request: Request):
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        addr["draft"] = None
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "address": address_view(addr)}


@router.delete("/addresses/{aid}/directions")
async def delete_directions(aid: str, request: Request):
    """Owner deletes the saved directions (draft + published). Order records stay."""
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        addr["draft"], addr["published"] = None, None
        addr["history"].append({"rev": None, "deleted_at": _now()})
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "address": address_view(addr)}


@router.get("/addresses/{aid}/audio")
async def owner_audio(aid: str, request: Request, which: str = "draft", sid: str = "", pid: str = "", lang: str = "hi"):
    """Read-back audio for the owner: a draft step, a pending correction, or a
    published step. Scoped to this address."""
    addr = await _address(aid)
    _owner(addr, request)
    text = ""
    if which == "pending":
        p = next((x for x in (addr.get("draft") or {}).get("pending", []) if x["id"] == pid), None)
        if p:
            seg = next(s for s in addr["draft"]["segments"] if s["id"] == p["segment_id"])
            parts = [p["after"]["hi"]] if p["field"] == "facing" else [(seg.get("facing") or {}).get("hi", ""), p["after"]["hi"]]
            text = " ".join(x for x in parts if x)
    else:
        route = addr.get("published") if which == "published" else addr.get("draft")
        seg = next((s for s in (route or {}).get("segments", []) if s["id"] == sid), None)
        if seg:
            text = " ".join(x for x in [(seg.get("facing") or {}).get("hi", ""), seg["text"]["hi"]] if x)
    if not text:
        raise HTTPException(404, "Nothing to read")
    mp3 = await voice.speak(text, "hi")
    if not mp3:
        STATUS["speech"] = "ElevenLabs unavailable"
        return Response(status_code=204)
    return Response(mp3, media_type="audio/mpeg")


# ------------------------------------------------------------------ rider

@router.get("/orders/{oid}")
async def get_order(oid: str, request: Request):
    order = await _order(oid)
    _rider(order, request)
    addr = await _address(order["address_id"])
    return {"order": {k: order[k] for k in ("id", "items", "partner")},
            "address": {k: addr.get(k) for k in ("label", "address_text", "customer_name")},
            "route": rider_route_view(addr.get("published")),
            "session": session_view(order.get("session")),
            "strings": phrases.client_strings(), "capabilities": capabilities()}


class SessionIn(BaseModel):
    lang: str = "hi"
    restart: bool = False


@router.post("/orders/{oid}/session")
async def open_session(oid: str, body: SessionIn, request: Request):
    async with _lock(oid):
        order = await _order(oid)
        _rider(order, request)
        addr = await _address(order["address_id"])
        rev = (addr.get("published") or {}).get("rev", 0)
        s = order.get("session")
        if body.restart or not s or s.get("ended"):
            s = new_session(rev, body.lang, _now(), uuid.uuid4().hex[:10])
            order["metrics"]["sessions"] += 1
        else:
            s["lang"] = body.lang if body.lang in phrases.LANGS else s["lang"]
        order["session"] = s
        await save_doc(f"gk/orders/{oid}", order)
    return {"session": session_view(s)}


def _choice_interp(choice: str, route: dict) -> dict:
    lms = lm_by_id(route or {})
    if choice in lms:
        return {"intent": "location", "at": [[choice]], "denied": [], "going_to": [], "passed": [], "blocked": None,
                "unknown_places": [], "fragments": [], "source": "tap"}
    return {"intent": "unclear", "at": [], "denied": [], "going_to": [], "passed": [], "blocked": None,
            "unknown_places": [], "fragments": [], "source": "tap"}


async def _none_audio():
    return None, True


async def _audio_b64(text: str, lang: str) -> tuple[Optional[str], bool]:
    if not text:
        return None, True
    mp3 = await voice.speak(text, lang)
    if mp3 is None:
        STATUS["speech"] = "ElevenLabs unavailable or not configured"
        return None, False
    STATUS["speech"] = ""
    return base64.b64encode(mp3).decode(), True


@router.post("/orders/{oid}/turn")
async def rider_turn(
    oid: str, request: Request,
    turn_id: str = Form(..., min_length=6, max_length=64),
    seq: int = Form(...),
    text: Optional[str] = Form(None),
    choice: Optional[str] = Form(None),
    lang: Optional[str] = Form(None),
    want_audio: str = Form("1"),
    duration_ms: Optional[int] = Form(None),
    audio: Optional[UploadFile] = File(None),
):
    """One rider turn. `turn_id` is generated by the client: resubmitting the same
    turn (network retry) returns the stored result without a second turn. `seq`
    only goes up: a late request from an older turn is answered 'stale' and
    changes nothing."""
    t0 = time.perf_counter()
    order = await _order(oid)
    _rider(order, request)
    s0 = order.get("session") or {}
    done = next((t for t in s0.get("turns", []) if t["turn_id"] == turn_id), None)
    if done:
        r = dict(done["result"])
        r["audio_b64"], r["tts_ok"] = await _audio_b64(r.get("speak", ""), r.get("lang", "hi")) if want_audio != "0" else (None, True)
        return r | {"replayed": True}
    if s0 and seq <= s0.get("last_seq", 0):
        return {"action": "stale", "turn_id": turn_id, "seq": seq, "speak": "", "display": ""}

    transcript, stt_ms = (text or "").strip()[:300], 0
    if audio is not None and audio.filename:
        data, kind = await _read_audio(audio, duration_ms)
        ts = time.perf_counter()
        try:
            transcript = await voice.transcribe(data, kind, config.ASK_STT_PROVIDER, lang=lang or s0.get("lang", "hi"),
                                                fallback=False)
            STATUS["transcription"] = ""
        except voice.VoiceError as e:
            STATUS["transcription"] = str(e)[:120]
            sl = lang or s0.get("lang", "hi")
            msg = {"hi": ("आवाज़ समझ नहीं आई। फिर से बोलिए या टाइप कीजिए।", "Awaaz samajh nahi aayi. Phir se boliye ya type kijiye."),
                   "mr": ("आवाज समजला नाही. पुन्हा बोला किंवा टाइप करा.",) * 2,
                   "en": ("I couldn't hear that. Say it again or type it.",) * 2}[sl if sl in phrases.LANGS else "hi"]
            return {"action": "stt_failed", "turn_id": turn_id, "seq": seq, "speak": msg[0], "display": msg[1],
                    "offer_typing": True, "reason": "transcription_failed", "lang": sl, "audio_b64": None}
        stt_ms = round((time.perf_counter() - ts) * 1000)
    if not transcript and not choice:
        raise HTTPException(422, "Say or type what you can see")

    async with _lock(oid):
        order = await _order(oid)
        addr = await _address(order["address_id"])
        route = addr.get("published")
        s = order.get("session")
        if not s:
            s = new_session((route or {}).get("rev", 0), lang or "hi", _now(), uuid.uuid4().hex[:10])
            order["metrics"]["sessions"] += 1
        done = next((t for t in s.get("turns", []) if t["turn_id"] == turn_id), None)
        if done:
            return dict(done["result"]) | {"replayed": True, "audio_b64": None}
        if seq <= s.get("last_seq", 0):
            return {"action": "stale", "turn_id": turn_id, "seq": seq, "speak": "", "display": ""}
        if lang in phrases.LANGS:
            s["lang"] = lang
        if s.get("ended"):
            s.update({"ended": False, "ended_reason": None})
        ti = time.perf_counter()
        engine, note, it = "", "", None
        if route and s.get("rev") != route.get("rev"):
            # Customer published new directions mid-trip: re-establish location first.
            s.update({"rev": route["rev"], "position": None, "active_segment": None, "blocked": [],
                      "pending": {"kind": "locate", "options": [], "attempts": 0}})
            sp, dp = phrases.say("rev_changed", s["lang"])
            result = {"action": "clarify", "speak": sp, "display": dp, "lang": s["lang"], "segment_id": None,
                      "landmark_ids": [], "options": [], "reason": "route_updated", "offer_handoff": False,
                      "offer_typing": False, "question_kind": "locate"}
        else:
            if choice:
                it, engine = _choice_interp(choice, route), "tap"
            else:
                it, engine, note = await interpret.interpret(transcript, route or {}, s,
                                                             use_llm=config.RIDER_INTERPRETER == "groq" and bool(route))
                STATUS["language_model"] = note if engine == "rules" and note != "language model off" else ""
            result, s = resolve(route, s, it, transcript)
        interp_ms = round((time.perf_counter() - ti) * 1000)
        result.update({"turn_id": turn_id, "seq": seq, "transcript": transcript or choice, "engine": engine,
                       "interpretation": {k: (it or {}).get(k) for k in ("intent", "at", "denied", "going_to", "passed",
                                                                         "blocked", "unknown_places", "fragments", "conflict", "source")},
                       "position": s.get("position"), "active_segment": s.get("active_segment"),
                       "blocked": s.get("blocked", []),
                       "route_rev": (route or {}).get("rev")})
        s["last_seq"] = seq
        if result["action"] not in ("ack", "repeat"):
            s["last_result"] = {k: v for k, v in result.items() if k != "interpretation"}
        s.setdefault("turns", []).append({"turn_id": turn_id, "seq": seq, "at": _now(), "transcript": transcript or choice,
                                          "action": result["action"], "display": result["display"],
                                          "segment_id": result.get("segment_id"), "result": result})
        s["turns"] = s["turns"][-MAX_TURNS_KEPT:]
        m = order["metrics"]
        m["turns"] += 1
        if result["action"] == "arrived":
            m["completed"] += 1
            try:
                m["guidance_ms"].append(int((datetime.now(timezone.utc) - datetime.fromisoformat(s["started_at"])).total_seconds() * 1000))
            except Exception:
                pass
        order["session"] = s
        tt = time.perf_counter()
        # Save the turn and make the speech at the same time (both ~0.3-0.5 s).
        saved, (audio_b64, tts_ok) = await asyncio.gather(
            save_doc(f"gk/orders/{oid}", order),
            _audio_b64(result["speak"], result["lang"]) if want_audio != "0" else _none_audio())
    t_end = time.perf_counter()
    result.update({"audio_b64": audio_b64, "tts_ok": tts_ok,
                   "timing_ms": {"stt": stt_ms, "interpret_and_decide": interp_ms, "tts": round((t_end - tt) * 1000),
                                 "server_total": round((t_end - t0) * 1000)}})
    return result


class TurnRef(BaseModel):
    turn_id: str = ""
    reason: str = ""


@router.post("/orders/{oid}/interrupt")
async def interrupt(oid: str, body: TurnRef, request: Request):
    """The client already stopped playback locally; this only counts it."""
    async with _lock(oid):
        order = await _order(oid)
        _rider(order, request)
        order["metrics"]["interruptions"] += 1
        await save_doc(f"gk/orders/{oid}", order)
    return {"ok": True}


@router.post("/orders/{oid}/handoff")
async def handoff(oid: str, body: TurnRef, request: Request):
    async with _lock(oid):
        order = await _order(oid)
        _rider(order, request)
        order["metrics"]["handoffs"].append({"reason": body.reason[:60] or "rider_request", "at": _now(),
                                             "position": (order.get("session") or {}).get("position")})
        await save_doc(f"gk/orders/{oid}", order)
    return {"ok": True, "host_action": "open_customer_contact", "reason": body.reason or "rider_request",
            "message": f"{order['partner']} would open its call / chat with the customer here. "
                       "No call was placed — this demo has no calling integration."}


@router.post("/orders/{oid}/end")
async def end_guidance(oid: str, request: Request):
    """Ends guidance only. It does NOT mark the order delivered."""
    async with _lock(oid):
        order = await _order(oid)
        _rider(order, request)
        s = order.get("session")
        if s:
            s.update({"ended": True, "ended_reason": "rider_ended", "pending": None})
        await save_doc(f"gk/orders/{oid}", order)
    return {"ok": True, "session": session_view(s)}


@router.get("/orders/{oid}/audio")
async def rider_audio(oid: str, request: Request, turn_id: str):
    """Replay the audio of an earlier turn of THIS order."""
    order = await _order(oid)
    _rider(order, request)
    t = next((x for x in (order.get("session") or {}).get("turns", []) if x["turn_id"] == turn_id), None)
    if not t:
        raise HTTPException(404, "No such turn")
    mp3 = await voice.speak(t["result"].get("speak", ""), t["result"].get("lang", "hi"))
    if not mp3:
        return Response(status_code=204)
    return Response(mp3, media_type="audio/mpeg")


@router.get("/orders/{oid}/metrics")
async def metrics(oid: str, request: Request):
    order = await _order(oid)
    _rider(order, request)
    return order["metrics"]
