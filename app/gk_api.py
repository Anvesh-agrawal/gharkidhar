"""GharKidhar API: address owners save directions; the assigned rider uses them.

Scopes (checked on every call, including audio):
- x-owner-token  -> one address (draft, corrections, publish, read-back audio)
- x-rider-token  -> one order -> the PUBLISHED route of that order's address only

Storage: one JSON document per address and per order (same Supabase bucket as
the original prototype, under gk/). The rider session lives inside the order
document so a refresh restores it.
"""
import logging
import asyncio
import base64
import copy
import re
import secrets
import time
import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from . import ai, config, demo_data, drafting, explain, guard, hours, interpret, phrases, photos, safety, voice
from .resolver import closed_now, instruction, lm_by_id, new_session, outgoing, resolve, unusable
from .lang import DEVANAGARI

log = logging.getLogger("gharkidr")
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
    doc["_saved_at"] = _now()
    await store().save_doc(path, doc)
    if config.GK_DOC_CACHE:
        _cache[path] = copy.deepcopy(doc)


async def delete_doc(path: str) -> None:
    _cache.pop(path, None)
    await store().delete_doc(path)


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


def _same(a: str, b: str) -> bool:
    return bool(a) and secrets.compare_digest(a.encode("utf-8", "ignore"), (b or "").encode("utf-8", "ignore"))


def _owner(addr: dict, request: Request):
    if not _same(request.headers.get("x-owner-token") or "", addr.get("owner_token", "")):
        raise HTTPException(403, "This link can't edit this address")
    guard.remember(guard.tag(addr["owner_token"]))
    guard.set_payer(addr.get("sandbox", ""), "customer")     # paid calls in this request are billed to this demo


ENDED_MSG = {"delivered": "This order was delivered. Its directions are closed to protect the customer's home.",
             "reassigned": "This order was given to another rider. Its directions are closed on this phone."}


def _rider(order: dict, request: Request):
    """The assigned rider, while the order is active (B2). After delivery, or after the
    order is given to someone else, the old link gets 410 with the reason: a customer's
    home directions don't stay on a rider's phone."""
    tok = request.headers.get("x-rider-token") or ""
    if not _same(tok, order.get("rider_token", "")):
        old = next((x for x in order.get("old_riders", []) if tok and secrets.compare_digest(x["tag"], guard.tag(tok))), None)
        if old:
            raise HTTPException(410, ENDED_MSG.get(old["why"], ENDED_MSG["delivered"]))
        raise HTTPException(403, "This rider isn't assigned to this order")
    if order.get("status") == "delivered":
        raise HTTPException(410, ENDED_MSG["delivered"])
    guard.remember(guard.tag(order["rider_token"]))
    guard.set_payer(order.get("sandbox", ""), "rider")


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


def _public_landmarks(lms: list) -> list:
    """Landmarks without photo storage keys (only whether a photo exists)."""
    out = []
    for lm in lms or []:
        x = {k: v for k, v in lm.items() if k != "photo"}
        x["has_photo"] = bool(lm.get("photo"))
        out.append(x)
    return out


CUSTOMER_ONLY = {"source", "edits", "check", "from_question"}


def rider_route_view(route: Optional[dict]) -> Optional[dict]:
    """What the rider's screen may show. Unsafe steps and steps through a place the
    customer confirmed is gone are left out (they are never spoken either), and the
    customer's raw words ("source") stay on the customer's side."""
    if not route:
        return None
    never = unusable(route)
    # The customer's own words stay on the customer's side: the raw recording text, their
    # spoken corrections (edits[].said), review notes and which rider question a step came
    # from (fact-check, 13 Dec: these were sent to the rider's browser, though not shown).
    segs = [{k: v for k, v in x.items() if k not in CUSTOMER_ONLY} for x in route.get("segments", []) if x["id"] not in never]
    route = dict(route, segments=[x for x in route.get("segments", []) if x["id"] not in never])   # the sketch too
    return {"rev": route.get("rev"), "landmarks": _public_landmarks(route.get("landmarks", [])), "segments": segs,
            "destination": route.get("destination", {}), "sketch": sketch(route), "published_at": route.get("published_at")}


def session_view(s: Optional[dict]) -> Optional[dict]:
    if not s:
        return None
    return {k: s.get(k) for k in ("id", "rev", "lang", "position", "active_segment", "blocked", "pending",
                                  "last_seq", "last_result", "ended", "ended_reason", "started_at")} | {
        "turns": [{k: t.get(k) for k in ("turn_id", "at", "transcript", "action", "display", "segment_id")}
                  | {"why": (t.get("result") or {}).get("why")} for t in s.get("turns", [])[-12:]]}


# The notice the customer agrees to by saving (shown above "Save for riders"). Its id is
# stored with the time on every save, so it's clear which wording they saw.
CONSENT_NOTICE = "privacy-v1 (12 Dec 2026)"


def address_view(addr: dict) -> dict:
    out = {k: addr.get(k) for k in ("id", "label", "customer_name", "address_text", "partner", "rev", "updated_at", "demo",
                                    "consent")}
    out["demo_script"] = addr.get("demo_script") if addr.get("demo") else ""
    out["published"] = copy.deepcopy(addr.get("published"))
    out["draft"] = copy.deepcopy(addr.get("draft"))
    for r in (out["published"], out["draft"]):
        if r:
            r["landmarks"] = _public_landmarks(r.get("landmarks", []))
    if out["draft"]:
        for g in out["draft"].get("gaps", []):
            g.setdefault("question", drafting.gap_question(out["draft"], g))
    for r in (out["published"], out["draft"]):
        for seg in (r or {}).get("segments", []):
            seg["unsafe"] = safety.segment_unsafe(seg)          # computed every time: no edit path can skip it
            seg["closed_label"] = hours.label(seg.get("closed"))
    _expire_questions(addr)
    out["inbox"] = [{k: v for k, v in q.items() if k not in ("order_id", "key")}   # no internal order ids
                    for q in [q for q in addr.get("inbox", []) if q["status"] == "open"] +
                    [q for q in addr.get("inbox", []) if q["status"] == "answered"][-3:]]
    out["photo_count"] = len(addr.get("photo_keys", []))
    out["has_orders"] = bool(addr.get("order_ids"))
    return out


def _public_error(e: str) -> str:
    """What visitors may see of the last provider error (the full text, which can hold
    account ids or quota details, goes to the server log only)."""
    if not e:
        return ""
    low = e.lower()
    if "budget" in low:
        return "daily budget used"
    if "429" in low or "rate" in low:
        return "provider is rate-limiting"
    if "401" in low or "403" in low or "key" in low:
        return "provider rejected the key"
    if "network" in low or "timeout" in low:
        return "provider unreachable"
    return "provider error"


def capabilities() -> dict:
    st = store()
    b = guard.budget.status()
    pub = _public_error
    out_of = {k: v["left"] == 0 for k, v in b.items()}
    return {
        "budget": b | {"note": "Daily caps on paid services. When one runs out, the app switches to rules / text / typing."},
        "storage": {"ready": st is not None, "backend": getattr(st, "name", "?")},
        "language_model": {"ready": bool(config.GROQ_API_KEY) and config.RIDER_INTERPRETER == "groq" and not out_of["groq_tokens"],
                           "budget_used_up": out_of["groq_tokens"],
                           "provider": "Groq", "model": config.GROQ_CHAT_MODEL, "last_error": pub(STATUS["language_model"]),
                           "fallback": "offline rules (rider) / manual step entry (customer)"},
        "transcription": {"ready": bool(config.ELEVENLABS_API_KEY if config.STT_PROVIDER == "elevenlabs" else config.GROQ_API_KEY) and not out_of["stt_seconds"],
                          "budget_used_up": out_of["stt_seconds"],
                          "customer": f"{config.STT_PROVIDER}:{config.ELEVENLABS_STT_MODEL if config.STT_PROVIDER == 'elevenlabs' else config.GROQ_STT_MODEL}",
                          "rider": f"{config.ASK_STT_PROVIDER}:{config.GROQ_STT_MODEL if config.ASK_STT_PROVIDER == 'groq' else config.ELEVENLABS_STT_MODEL}",
                          "rider_ready": bool(config.GROQ_API_KEY if config.ASK_STT_PROVIDER == "groq" else config.ELEVENLABS_API_KEY) and not out_of["stt_seconds"],
                          "last_error": pub(STATUS["transcription"])},
        "speech": {"ready": bool(config.ELEVENLABS_API_KEY) and config.TTS_PROVIDER == "elevenlabs" and not out_of["tts_chars"],
                   "budget_used_up": out_of["tts_chars"],
                   "provider": "ElevenLabs", "model": config.ELEVENLABS_TTS_MODEL, "last_error": pub(STATUS["speech"])},
    }


# ------------------------------------------------------------------ demo host: one private sandbox per visitor
# Round 2 (F-33). Every visitor (each judge's browser) gets its OWN copy of both demo
# addresses and orders, so judges can't see or wipe each other's demo. The sandbox
# id is a 128-bit secret held only in an httpOnly cookie; the address and order
# documents get their own random ids, so nothing in a URL reveals the sandbox.

SB_COOKIE = "gk_sb"
SB_INDEX = "gk/sandboxes/_index"
_sb_lock = asyncio.Lock()
_sb_swept = 0.0


def _sb_valid(sbid: str) -> bool:
    return bool(re.fullmatch(r"[0-9a-f]{32}", sbid or ""))


def _ip_key(ip: str) -> str:
    # Only a hash of the IP is stored, to count sandboxes per visitor.
    return "" if guard.is_local(ip) else uuid.uuid5(uuid.NAMESPACE_URL, "gk-ip:" + ip).hex[:16]


def _secure(request: Request) -> bool:
    """HTTPS as the visitor sees it. The laptop tunnel sends no X-Forwarded-Proto
    (BUG-012), so a request for APP_URL's own https host counts too."""
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
        return True
    app = config.APP_URL or ""
    return app.startswith("https://") and app[8:].split("/")[0].lower() == request.headers.get("host", "").lower()


async def _sb_index() -> dict:
    idx = await get_doc(SB_INDEX) or {"sandboxes": {}, "stage_id": ""}
    if idx.get("stage_id"):
        guard.stage_ids.add(idx["stage_id"])
    return idx


async def _register_stage(sb: Optional[dict]) -> None:
    """Remember the stage demo's cookie and links (hashed) for the rate limiter."""
    if not sb:
        return
    guard.stage_tags.add(guard.tag(sb["id"]))
    guard.remember(guard.tag(sb["id"]))
    for kind, key in (("addresses", "owner_token"), ("orders", "rider_token")):
        for did in sb.get(kind, {}).values():
            d = await get_doc(f"gk/{kind}/{did}")
            if d and d.get(key):
                guard.stage_tags.add(guard.tag(d[key]))
                guard.remember(guard.tag(d[key]))


async def load_stage() -> None:
    """At startup: know the stage demo before its rider's phone makes a call."""
    try:
        idx = await _sb_index()
        if idx.get("stage_id"):
            await _register_stage(await get_doc(f"gk/sandboxes/{idx['stage_id']}"))
    except Exception:
        pass


async def _seed_sandbox(sb: dict, reset: bool) -> None:
    """(Re)builds this sandbox's documents. Reset keeps the credentials so links that
    are already open (the rider's phone) keep working."""
    now = _now()
    sbid = sb["id"]
    for base_aid in demo_data.ADDRESSES:
        did = sb["addresses"][base_aid]
        if not reset and await get_doc(f"gk/addresses/{did}"):
            continue             # exists: don't wait on its lock (a Groq call may hold it)
        async with _lock(did):   # not while an edit to this address is half-way
            old = await get_doc(f"gk/addresses/{did}")
            if old and not reset:
                continue
            oids = [sb["orders"][k] for k, v in demo_data.ORDERS.items() if v["address_id"] == base_aid]
            doc = demo_data.build_address(base_aid, now, doc_id=did, sandbox=sbid, order_ids=oids)
            if old:
                doc["owner_token"] = old["owner_token"]
                await _delete_blobs(old.get("photo_keys", []))
            await save_doc(f"gk/addresses/{did}", doc)
    for base_oid, o in demo_data.ORDERS.items():
        did = sb["orders"][base_oid]
        if not reset and await get_doc(f"gk/orders/{did}"):
            continue
        async with _lock(did):
            old = await get_doc(f"gk/orders/{did}")
            if old and not reset:
                continue
            doc = demo_data.build_order(base_oid, now, doc_id=did, address_id=sb["addresses"][o["address_id"]], sandbox=sbid)
            if old:
                doc["rider_token"] = old["rider_token"]
            await save_doc(f"gk/orders/{did}", doc)


async def _delete_blobs(keys) -> None:
    for key in keys or []:
        try:
            await store().delete_blob(key)
        except Exception:
            pass


async def _delete_sandbox(sbid: str) -> None:
    sb = await get_doc(f"gk/sandboxes/{sbid}")
    if sb:
        for did in sb.get("addresses", {}).values():
            a = await get_doc(f"gk/addresses/{did}")
            await _delete_blobs((a or {}).get("photo_keys", []))
            await delete_doc(f"gk/addresses/{did}")
        for did in sb.get("orders", {}).values():
            await delete_doc(f"gk/orders/{did}")
    await delete_doc(f"gk/sandboxes/{sbid}")


async def _last_activity(sbid: str, entry: dict) -> tuple[datetime, bool]:
    """(latest activity, ever used). Activity = the host page touching the sandbox,
    or any save to its documents (a rider still using the order keeps it alive).
    "Used" = something was saved after it was built (a rider opened the order, the
    customer recorded...). A sandbox nobody used is cheap to throw away."""
    created = datetime.fromisoformat(entry.get("created"))
    times, used = [entry.get("touched") or entry.get("created")], False
    sb = await get_doc(f"gk/sandboxes/{sbid}")
    for kind in ("addresses", "orders"):
        for did in (sb or {}).get(kind, {}).values():
            d = await get_doc(f"gk/{kind}/{did}")
            if d and d.get("_saved_at"):
                times.append(d["_saved_at"])
                used = used or (datetime.fromisoformat(d["_saved_at"]) - created).total_seconds() > 30
    return max(datetime.fromisoformat(t) for t in times if t), used


async def sweep(idx: dict, force: bool = False) -> int:
    """Removes sandboxes idle for SANDBOX_IDLE_HOURS (never the stage one). Runs at
    most every 10 minutes, or when the caps are reached. Caller holds _sb_lock."""
    global _sb_swept
    if not force and time.monotonic() - _sb_swept < 600:
        return 0
    _sb_swept = time.monotonic()
    now = datetime.now(timezone.utc).timestamp()
    cutoff, unused_cutoff = now - config.SANDBOX_IDLE_HOURS * 3600, now - config.SANDBOX_UNUSED_MINUTES * 60
    gone = 0
    for sbid, e in list(idx["sandboxes"].items()):
        if e.get("stage"):
            continue
        try:
            last, used = await _last_activity(sbid, e)
            if last.timestamp() < (cutoff if used else unused_cutoff):
                await _delete_sandbox(sbid)
                del idx["sandboxes"][sbid]
                gone += 1
        except Exception:
            continue
    if gone:
        await save_doc(SB_INDEX, idx)
    return gone


async def _evict_candidate(idx: dict, ip_key: Optional[str]) -> Optional[str]:
    """The stalest never-used demo that is at least SANDBOX_UNUSED_MINUTES old. A newer
    one may be a judge still reading the guide: a flood of new demos gets 429 instead
    of deleting it (security review, finding 3)."""
    best, best_t = None, None
    young = datetime.now(timezone.utc).timestamp() - config.SANDBOX_UNUSED_MINUTES * 60
    for sbid, e in idx["sandboxes"].items():
        if e.get("stage") or (ip_key and e.get("ip") != ip_key):
            continue
        try:
            if datetime.fromisoformat(e.get("created")).timestamp() > young:
                continue
        except Exception:
            continue
        try:
            last, used = await _last_activity(sbid, e)
        except Exception:
            continue
        if not used and (best_t is None or last < best_t):
            best, best_t = sbid, last
    return best


async def _new_sandbox(ip: str, stage: bool = False) -> dict:
    async with _sb_lock:
        idx = await _sb_index()
        await sweep(idx)
        live, key = idx["sandboxes"], _ip_key(ip)
        if not stage:
            full = len(live) >= config.SANDBOX_MAX_TOTAL
            mine = key and sum(1 for e in live.values() if e.get("ip") == key) >= config.SANDBOX_MAX_PER_IP
            if full or mine:
                await sweep(idx, force=True)
                full = len(live) >= config.SANDBOX_MAX_TOTAL
                mine = key and sum(1 for e in live.values() if e.get("ip") == key) >= config.SANDBOX_MAX_PER_IP
            if full or mine:
                # Make room by dropping the stalest demo nobody ever used (same IP first).
                victim = await _evict_candidate(idx, key if mine else None)
                if victim:
                    await _delete_sandbox(victim)
                    del live[victim]
                    full = mine = False
            if full or mine:
                raise HTTPException(429, "Too many demo sessions are open right now. Try again in a few minutes.")
        now = _now()
        sb = {"id": secrets.token_hex(16), "created_at": now, "stage": stage,
              "addresses": {k: "a" + secrets.token_hex(8) for k in demo_data.ADDRESSES},
              "orders": {k: "o" + secrets.token_hex(8) for k in demo_data.ORDERS}}
        await _seed_sandbox(sb, reset=True)
        await save_doc(f"gk/sandboxes/{sb['id']}", sb)
        live[sb["id"]] = {"ip": key, "created": now, "touched": now, "stage": stage}
        if stage:
            idx["stage_id"] = sb["id"]
            guard.stage_ids.add(sb["id"])
        await save_doc(SB_INDEX, idx)
    if stage:
        await _register_stage(sb)
    return sb


async def _my_sandbox(request: Request) -> Optional[dict]:
    sbid = request.cookies.get(SB_COOKIE, "")
    if not _sb_valid(sbid):
        return None
    async with _sb_lock:                       # not while a sweep is deleting it
        if sbid not in (await _sb_index())["sandboxes"]:
            return None
        sb = await get_doc(f"gk/sandboxes/{sbid}")
        if sb:
            await _seed_sandbox(sb, reset=False)   # repairs a half-built sandbox
    if sb:
        guard.remember(guard.tag(sb["id"]))
        guard.set_payer(sb["id"])
    return sb


async def _touch(sb: dict) -> None:
    async with _sb_lock:
        idx = await _sb_index()
        e = idx["sandboxes"].get(sb["id"])
        if e and (datetime.now(timezone.utc) - datetime.fromisoformat(e.get("touched") or e["created"])).total_seconds() > 300:
            e["touched"] = _now()
            await save_doc(SB_INDEX, idx)


def _same_site(request: Request) -> None:
    """A page on another site must not be able to reset a visitor's demo (or switch it
    to the stage) through their cookie. Browsers say where a request came from."""
    # Browsers send Sec-Fetch-Site, and a tunnel can't change it; it is enough on its
    # own. Origin is compared only when it's missing (older browsers), against the
    # Host or the tunnel's X-Forwarded-Host, since some tunnels rewrite Host.
    site = request.headers.get("sec-fetch-site", "")
    if site:
        if site not in ("same-origin", "none"):
            raise HTTPException(403, "Open the demo from its own page.")
        return
    origin = request.headers.get("origin", "")
    hosts = {request.headers.get(h, "").lower() for h in ("host", "x-forwarded-host")} - {""}
    if origin and origin.split("://", 1)[-1].lower() not in hosts:
        raise HTTPException(403, "Open the demo from its own page.")


def _set_cookie(response: Response, request: Request, sbid: str, stage: bool = False) -> None:
    response.set_cookie(SB_COOKIE, sbid, max_age=(30 * 24 * 3600) if stage else int(config.SANDBOX_IDLE_HOURS * 3600) + 600,
                        httponly=True, samesite="lax", secure=_secure(request), path="/")


async def _demo_payload(sb: dict) -> dict:
    orders = []
    for base_oid in demo_data.ORDERS:
        o = await get_doc(f"gk/orders/{sb['orders'][base_oid]}")
        a = await get_doc(f"gk/addresses/{o['address_id']}")
        # Visitors who opened the app before the ordering site existed have copies with the
        # old placeholder names ("Meera", "Rider", two addresses both called "Home"). Bring
        # those up to the current names once; anything the visitor did is left alone.
        seed_o, seed_a = demo_data.ORDERS[base_oid], demo_data.ADDRESSES[demo_data.ORDERS[base_oid]["address_id"]]
        if o.get("rider_name") in (None, "", "Rider") or "restaurant" not in o:
            o["rider_name"] = seed_o["rider_name"]
            o.setdefault("restaurant", seed_o.get("restaurant", "")); o.setdefault("total", None); o.setdefault("placed_at", None)
            await save_doc(f"gk/orders/{o['id']}", o)
        if a.get("customer_name") != seed_a["customer_name"] and a.get("customer_name", "").replace(" (demo)", "") == seed_a["customer_name"].split()[0]:
            a["customer_name"], a["label"] = seed_a["customer_name"], seed_a["label"]
            await save_doc(f"gk/addresses/{a['id']}", a)
        orders.append({"order_id": o["id"], "display_id": o.get("display_id") or base_oid, "items": o["items"],
                       "restaurant": o.get("restaurant", ""), "total": o.get("total"), "placed_at": o.get("placed_at"),
                       "rider_name": o.get("rider_name", ""), "address_label": a.get("label", ""),
                       "address_id": a["id"], "address_text": a["address_text"], "customer_name": a["customer_name"],
                       "owner_token": a["owner_token"], "rider_token": o["rider_token"],
                       "has_route": bool(a.get("published")), "status": o.get("status", "active"),
                       "open_questions": sum(1 for q in a.get("inbox", []) if q.get("status") == "open")})
    guard.remember(guard.tag(sb["id"]), *[guard.tag(o[k]) for o in orders for k in ("owner_token", "rider_token")])
    return {"host": demo_data.HOST, "orders": orders, "stage": bool(sb.get("stage")), "clock": sb.get("clock"),
            "expires_after_idle_hours": None if sb.get("stage") else config.SANDBOX_IDLE_HOURS}


@router.get("/demo")
async def demo_session(request: Request, response: Response):
    """The fictional host app's backend: issues one owner credential per address and
    one rider credential per order, for THIS visitor's sandbox only. A real host
    would do this server-to-server."""
    sb = await _my_sandbox(request)
    if sb:
        await _touch(sb)
    else:
        sb = await _new_sandbox(guard.client_ip(request))
    _set_cookie(response, request, sb["id"], sb.get("stage", False))
    return await _demo_payload(sb)


@router.post("/demo/reset")
async def demo_reset(request: Request, response: Response):
    """Resets ONLY the caller's own sandbox (needs its cookie)."""
    _same_site(request)
    sb = await _my_sandbox(request)
    if not sb:
        sb = await _new_sandbox(guard.client_ip(request))
    else:
        await _seed_sandbox(sb, reset=True)
        guard.budget.forget_spend(sb["id"])     # the cost figure starts again with the questions
        if sb.get("clock"):
            async with _sb_lock:
                sb = await get_doc(f"gk/sandboxes/{sb['id']}") or sb
                sb["clock"] = None
                await save_doc(f"gk/sandboxes/{sb['id']}", sb)
    _set_cookie(response, request, sb["id"], sb.get("stage", False))
    return await _demo_payload(sb)


class OrderAct(BaseModel):
    action: str = Field(..., pattern="^(delivered|reassign|reopen)$")


@router.post("/demo/orders/{display_id}")
async def demo_order_action(display_id: str, body: OrderAct, request: Request, response: Response):
    """What the delivery platform's backend does to an order (B2), for THIS visitor's
    sandbox only. delivered: the rider's link stops working. reassign: a new rider gets
    a new link, the old one stops. reopen: a new delivery to the same address (new link)."""
    _same_site(request)
    sb = await _my_sandbox(request)
    if not sb or display_id not in sb.get("orders", {}):
        raise HTTPException(404, "No such order in your demo")
    oid = sb["orders"][display_id]
    async with _lock(oid):
        order = await _order(oid)
        if body.action == "delivered":
            if order.get("status") != "delivered":
                order.update({"status": "delivered", "delivered_at": _now()})
                if order.get("session"):
                    order["session"].update({"ended": True, "ended_reason": "delivered", "pending": None})
        else:
            why = "reassigned" if body.action == "reassign" else "delivered"
            order.setdefault("old_riders", []).append({"tag": guard.tag(order["rider_token"]), "why": why, "at": _now()})
            order["old_riders"] = order["old_riders"][-10:]
            order.update({"rider_token": secrets.token_urlsafe(24), "status": "active", "delivered_at": None, "session": None})
            if sb.get("stage"):
                guard.stage_tags.add(guard.tag(order["rider_token"]))
        await save_doc(f"gk/orders/{oid}", order)
    _set_cookie(response, request, sb["id"], sb.get("stage", False))
    return await _demo_payload(sb)


class PlaceIn(BaseModel):
    restaurant: str = Field(..., min_length=1, max_length=60)
    items: str = Field(..., min_length=1, max_length=200)
    total: int = Field(..., ge=0, le=200000)


def _plain(s: str) -> str:
    """One line of ordinary text: what a cart sends for a restaurant name or an item list."""
    return re.sub(r"[\x00-\x1f<>]", " ", s).strip()


@router.post("/demo/orders/{display_id}/place")
async def demo_order_place(display_id: str, body: PlaceIn, request: Request, response: Response):
    """The ordering site's "Place order": a new delivery to this address, for THIS visitor
    only. The address keeps its saved directions; the order gets what was bought and,
    if an earlier delivery used the rider link, a fresh link (same rule as reopen)."""
    _same_site(request)
    sb = await _my_sandbox(request)
    if not sb or display_id not in sb.get("orders", {}):
        raise HTTPException(404, "No such order")
    restaurant, items = _plain(body.restaurant), _plain(body.items)
    if not restaurant or not items:
        raise HTTPException(422, "Nothing to order")
    oid = sb["orders"][display_id]
    async with _lock(oid):
        order = await _order(oid)
        # Any earlier order on this address had its own rider link: a new order never
        # reuses it, even if that rider only opened the order and asked nothing (review, 13 Dec).
        if order.get("status") == "delivered" or order.get("session") or order.get("placed_at"):
            order.setdefault("old_riders", []).append({"tag": guard.tag(order["rider_token"]), "why": "delivered", "at": _now()})
            order["old_riders"] = order["old_riders"][-10:]
            order.update({"rider_token": secrets.token_urlsafe(24), "session": None})
            if sb.get("stage"):
                guard.stage_tags.add(guard.tag(order["rider_token"]))
        order.update({"status": "active", "delivered_at": None, "restaurant": restaurant, "items": items,
                      "total": body.total, "placed_at": _now()})
        await save_doc(f"gk/orders/{oid}", order)
    _set_cookie(response, request, sb["id"], sb.get("stage", False))
    return await _demo_payload(sb)


class ClockIn(BaseModel):
    time: Optional[str] = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")


@router.post("/demo/clock")
async def demo_clock(body: ClockIn, request: Request, response: Response):
    """B4 on stage at noon: pretend it's 11:30 pm in THIS visitor's demo (null = real time).
    The rider screen shows the pretend time, so nobody is misled."""
    _same_site(request)
    sb = await _my_sandbox(request)
    if not sb:
        raise HTTPException(404, "Open the demo first")
    async with _sb_lock:
        sb = await get_doc(f"gk/sandboxes/{sb['id']}") or sb
        sb["clock"] = body.time
        await save_doc(f"gk/sandboxes/{sb['id']}", sb)
    _set_cookie(response, request, sb["id"], sb.get("stage", False))
    return await _demo_payload(sb)


class StageIn(BaseModel):
    code: str = Field(..., min_length=1, max_length=200)


@router.post("/demo/stage")
async def demo_stage(body: StageIn, request: Request, response: Response):
    """Presenter only: switches this browser to the fixed stage sandbox, which never
    expires. Needs DEMO_ADMIN_CODE; off when that isn't set."""
    _same_site(request)
    if not config.DEMO_ADMIN_CODE or not _same(body.code.strip(), config.DEMO_ADMIN_CODE):
        raise HTTPException(403, "That presenter code isn't right.")
    idx = await _sb_index()
    sb = await get_doc(f"gk/sandboxes/{idx.get('stage_id')}") if _sb_valid(idx.get("stage_id", "")) else None
    if not sb:
        sb = await _new_sandbox(guard.client_ip(request), stage=True)
    _set_cookie(response, request, sb["id"], stage=True)
    return await _demo_payload(sb)


@router.get("/demo/metrics")
async def demo_metrics(request: Request):
    """Totals for the caller's own sandbox only (no transcripts, tokens or addresses)."""
    sb = await _my_sandbox(request)
    if not sb:
        raise HTTPException(404, "Open the demo first")
    tot = {"sessions": 0, "arrived": 0, "arrived_without_call": 0, "handoffs": 0, "turns": 0, "interruptions": 0,
           "handoff_reasons": {}, "questions_open": 0, "questions_answered": 0}
    g: list[int] = []
    for did in sb["orders"].values():
        m = (await get_doc(f"gk/orders/{did}") or {}).get("metrics") or {}
        for k in ("sessions", "turns", "interruptions"):
            tot[k] += m.get(k, 0)
        tot["arrived"] += m.get("completed", 0)
        called = {h.get("session") for h in m.get("handoffs", [])}
        tot["arrived_without_call"] += sum(1 for x in m.get("arrived_sessions", []) if x not in called)
        tot["handoffs"] += len(m.get("handoffs", []))
        g += m.get("guidance_ms", [])
        for h in m.get("handoffs", []):
            r = h.get("reason") or "rider_request"
            tot["handoff_reasons"][r] = tot["handoff_reasons"].get(r, 0) + 1
    for did in sb["addresses"].values():
        a = await get_doc(f"gk/addresses/{did}") or {}
        tot["questions_open"] += sum(1 for q in a.get("inbox", []) if q.get("status") == "open")
        tot["questions_answered"] += sum(1 for q in a.get("inbox", []) if q.get("status") == "answered")
    g.sort()
    tot["median_guidance_s"] = round(g[len(g) // 2] / 1000) if g else None
    rider = _cost_inr(guard.budget.spend.get((sb["id"], "rider")), "rider")
    cust = (_cost_inr(guard.budget.spend.get((sb["id"], "customer")), "customer")
            + _cost_inr(guard.budget.spend.get((sb["id"], "setup")), "customer"))
    tot["cost"] = {"rider_inr": round(rider, 4), "customer_inr": round(cust, 4),
                   "per_question_inr": round(rider / tot["turns"], 4) if tot["turns"] else None,
                   "prices_checked": config.PRICES_CHECKED, "usd_inr": config.USD_INR}
    return tot


def _cost_inr(units: Optional[dict], side: str) -> float:
    """What this demo's paid calls would cost at list prices (config.PRICE_*), in rupees.
    Cached voice replies cost nothing, so repeat trips get cheaper."""
    u = units or {}
    stt = config.PRICE_STT_PER_HOUR.get(config.ASK_STT_PROVIDER if side == "rider" else config.STT_PROVIDER, 0.22)
    usd = (u.get("groq_tokens", 0) * config.PRICE_GROQ_PER_M_TOKENS / 1e6
           + u.get("tts_chars", 0) * config.PRICE_TTS_PER_1K_CHARS / 1e3
           + u.get("stt_seconds", 0) * stt / 3600)
    return usd * config.USD_INR


@router.get("/demo/last-turn")
async def demo_last_turn(request: Request, order: str):
    """The latest rider turn of one order in the caller's OWN sandbox, for the host
    page's "Why this reply?" card (a rider on a phone isn't in the page's iframe)."""
    sb = await _my_sandbox(request)
    if not sb or order not in sb["orders"]:
        raise HTTPException(404, "Open the demo first")
    o = await get_doc(f"gk/orders/{sb['orders'][order]}") or {}
    turns = (o.get("session") or {}).get("turns") or []
    if not turns:
        return {"turn": None}
    t, r = turns[-1], turns[-1].get("result") or {}
    return {"turn": {"turn_id": t.get("turn_id"), "at": t.get("at"), "action": t.get("action"), "display": t.get("display"),
                     "why": r.get("why"), "timing_ms": r.get("timing_ms")}}


@router.get("/demo/qr")
async def demo_qr(request: Request, order: str):
    """QR code (SVG) of the rider link for one order of the caller's sandbox, so the
    presenter can open the rider view on a phone. The link carries the rider's
    order-scoped credential in the #fragment, like the embedded view."""
    sb = await _my_sandbox(request)
    if not sb or order not in sb["orders"]:
        raise HTTPException(404, "Open the demo first")
    o = await get_doc(f"gk/orders/{sb['orders'][order]}")
    base = config.APP_URL or _public_base(request)
    url = f"{base}/partner#oid={o['id']}&t={o['rider_token']}"
    import io
    import qrcode
    import qrcode.image.svg
    img = qrcode.make(url, image_factory=qrcode.image.svg.SvgPathImage, box_size=10, border=2)
    buf = io.BytesIO(); img.save(buf)
    # A phone needs https for the mic: tell the host page when this link won't do.
    return Response(buf.getvalue(), media_type="image/svg+xml",
                    headers={"Cache-Control": "no-store", "X-Rider-Url-Https": "1" if base.startswith("https://") else "0"})


def _public_base(request: Request) -> str:
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    proto = request.headers.get("x-forwarded-proto")
    if not proto:
        proto = "http" if re.match(r"^(localhost|127\.|0\.0\.0\.0|10\.|192\.168\.|\[::1\]|testserver)", host) else "https"
    return f"{proto}://{host}"


@router.get("/capabilities")
async def get_capabilities(request: Request):
    await _my_sandbox(request)          # budget shown = what's left for THIS demo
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


# Our recorder asks for 32 kbit/s (4 kB/s); Safari may use up to ~128 kbit/s. Anything
# bigger than that for the time limit is refused before it reaches a paid service.
RIDER_MAX_MS, RIDER_MAX_BYTES = 20000, 400 * 1024        # one short observation (~80 kB normally)
CUSTOMER_MAX_MS, CUSTOMER_MAX_BYTES = 60000, 1536 * 1024  # a minute: ~240 kB at 32 kbit/s, ~960 kB from Safari


async def _read_audio(audio: UploadFile, duration_ms: Optional[int], max_ms: int = CUSTOMER_MAX_MS,
                      max_bytes: int = CUSTOMER_MAX_BYTES) -> tuple[bytes, str]:
    data = await audio.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(413, f"Recording too long. Keep it under {max_ms // 1000} seconds.")
    if len(data) < 800:
        raise HTTPException(422, "Recording was empty. Tap the mic and speak, then tap again.")
    kind = sniff_audio(data)
    if not kind:
        raise HTTPException(415, "This browser's audio format isn't supported. Please type instead.")
    if duration_ms is None or duration_ms < 300 or duration_ms > max_ms:
        raise HTTPException(422, f"Recording was too short or too long (keep it under {max_ms // 1000} seconds).")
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
        text = await voice.transcribe(data, kind, config.STT_PROVIDER, lang=lang, fallback="on_error", duration_ms=duration_ms,
                                      max_s=CUSTOMER_MAX_MS / 1000)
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
            # No key names on the customer's screen (user test, 13 Dec); /api/health says which part is off.
            msg = "We can't turn directions into steps automatically right now. Add them one step at a time below."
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
            return {"ok": False, "error": "Couldn't tell which step to change. Tap Edit on that step and type the fix.",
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
            seg.setdefault("edits", []).append({"field": p["field"], "before": p["before"].get("hi_latn"), "after": p["after"]["hi_latn"],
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
        bad = safety.segment_unsafe(seg)
        if bad:
            raise HTTPException(409, f"This step can't be saved as it is. {bad['en']}")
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
        bad = next((safety.segment_unsafe(s) for s in d["segments"] if safety.segment_unsafe(s)), None)
        if bad:
            raise HTTPException(409, f"Change the highlighted step first. {bad['en']}")
        route = {k: copy.deepcopy(d[k]) for k in ("landmarks", "segments", "destination", "gaps")}
        route, issues = await drafting.translate(route)
        issues += safety.drop_unsafe_translations(route)   # a bad translation is dropped, never the step
        rev = addr.get("rev", 0) + 1
        route.update({"rev": rev, "published_at": _now(), "translation_issues": issues})
        addr["rev"], addr["published"], addr["draft"] = rev, route, None
        addr.setdefault("history", []).append({"rev": rev, "published_at": route["published_at"]})
        addr["consent"] = {"notice": CONSENT_NOTICE, "at": route["published_at"]}
        addr["updated_at"] = _now()
        gone = _gc_photos(addr)
        await save_doc(f"gk/addresses/{aid}", addr)
    await _delete_blobs(gone)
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
        gone = _gc_photos(addr)
        await save_doc(f"gk/addresses/{aid}", addr)
    await _delete_blobs(gone)
    return {"ok": True, "address": address_view(addr)}


@router.delete("/addresses/{aid}/directions")
async def delete_directions(aid: str, request: Request):
    """Owner deletes the saved directions (draft + published). Order records stay."""
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        voices = _spoken_texts(addr)
        addr["draft"], addr["published"] = None, None
        addr["history"].append({"rev": None, "deleted_at": _now()})
        addr["inbox"] = []                 # rider questions quote the old directions' places
        gone = addr.get("photo_keys", [])
        addr["photo_keys"] = []
        await save_doc(f"gk/addresses/{aid}", addr)
    # The riders' sessions held the old steps (last reply, turn history, "why" notes): drop
    # them, so an open rider screen starts fresh and nothing from the deleted directions is
    # shown again (reviewer, round 3). Taken after the address lock, never inside it.
    for oid in addr.get("order_ids", []):
        async with _lock(oid):
            o = await get_doc(f"gk/orders/{oid}")
            if o and o.get("session"):
                o["session"] = None
                await save_doc(f"gk/orders/{oid}", o)
    await _delete_blobs(gone)     # photos go with the directions
    try:
        voice.forget(voices)      # and so do the voice clips made from them
    except OSError as e:          # the directions are already gone; a stuck file is only logged
        log.warning("voice clips not deleted: %s", type(e).__name__)
    return {"ok": True, "address": address_view(addr)}


def _spoken_texts(addr: dict) -> list[tuple[str, str]]:
    """Every (text, language) this address's steps were spoken as: the rider's step in
    each language and the customer's read-back. Lines that are also in the shared sample
    routes stay, so deleting one judge's copy never removes another judge's voices."""
    out = set()
    for route in (addr.get("published"), addr.get("draft")):
        for seg in (route or {}).get("segments", []):
            for lang in ("hi", "mr", "en"):
                try:
                    out.add((instruction(route, seg, lang)[0], lang))
                except Exception:   # noqa: BLE001  a half-edited draft step: skip it
                    pass
            out.add((" ".join(x for x in [(seg.get("facing") or {}).get("hi", ""), (seg.get("text") or {}).get("hi", "")] if x), "hi"))
    shared = set()
    for route in (demo_data.RAILWAY_ROUTE, demo_data.SECOND_ROUTE):
        for seg in route["segments"]:
            for lang in ("hi", "mr", "en"):
                shared.add((instruction(route, seg, lang)[0], lang))
            shared.add((" ".join(x for x in [(seg.get("facing") or {}).get("hi", ""), (seg.get("text") or {}).get("hi", "")] if x), "hi"))
    return sorted(t for t in out - shared if t[0])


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


# ------------------------------------------------------------------ learning loop: rider questions -> customer (F-35)
# When a rider gets stuck (a place that isn't in the directions, a missing or blocked
# step), the customer is asked once, in their own inbox. SAFETY: the rider's words are
# only ever SHOWN to the customer (escaped, as a quote). They never go to the language
# model and never become a step. Only the customer's own answer is read, and it goes
# through the normal draft -> check -> confirm -> save flow.

ASK_REASONS = {"unknown_place", "missing_segment", "segment_blocked_no_alternate", "segment_blocked_unknown",
               "duplicate_landmark_no_feature"}
Q_OPEN_PER_ORDER, Q_PER_ADDRESS_PER_DAY, Q_EXPIRE_HOURS = 3, 10, 24


def _expire_questions(addr: dict) -> None:
    now = datetime.now(timezone.utc)
    for q in addr.get("inbox", []):
        if q["status"] == "open" and (now - datetime.fromisoformat(q["asked_at"])).total_seconds() > Q_EXPIRE_HOURS * 3600:
            q["status"] = "expired"
    addr["inbox"] = [q for q in addr.get("inbox", []) if q["status"] != "expired"][-30:]


def _question_text(kind: str, place: str, at_name: str, route: Optional[dict]) -> dict:
    """Wording is written by the app, never by the rider or the model."""
    if kind == "unknown_place" and place:
        return {"en": f"A rider was near “{place}”, which isn't in your directions. How do riders get from there to your route?",
                "hi_latn": f"Rider “{place}” ke paas tha, jo aapke raaste mein nahi hai. Wahan se kaise aayein?"}
    if kind == "missing_segment" and at_name:
        return {"en": f"A rider reached {at_name}, but your directions don't say how to go on from there.",
                "hi_latn": f"Rider {at_name} pahunch gaya, par wahan se aage ka raasta nahi bataya hai."}
    if kind in ("segment_blocked_no_alternate", "segment_blocked_unknown"):
        w = f" near {at_name}" if at_name else ""
        return {"en": f"A rider found the way blocked{w}. Is there another way you'd suggest?",
                "hi_latn": f"Rider ko raasta band mila{(' ' + at_name + ' ke paas') if at_name else ''}. Koi doosra raasta hai?"}
    if kind == "duplicate_landmark_no_feature" and at_name:
        return {"en": f"There are two places called {at_name}. How can a rider tell which one is on your way?",
                "hi_latn": f"{at_name} naam ki do jagah hain. Rider kaise pehchaane kaunsi aapke raaste wali hai?"}
    if kind == "landmark_gone" and place:
        return {"en": f"A rider said “{place}” has closed or isn't there any more. Is it still there?",
                "hi_latn": f"Rider ne bataya ki “{place}” band ho gaya hai ya ab wahan nahi hai. Kya woh abhi bhi hai?"}
    if kind == "no_route":
        return {"en": "A rider needed directions, but none are saved yet. Record how to reach your door.",
                "hi_latn": "Rider ko raasta chahiye tha, par abhi koi directions save nahi hain."}
    w = f" at {at_name}" if at_name else ""
    return {"en": f"A rider asked for help{w}. What should riders be told here?",
            "hi_latn": f"Rider ne madad maangi{(' ' + at_name + ' par') if at_name else ''}. Yahan rider ko kya batayein?"}


async def _ask_customer(order: dict, kind: str, quote: str, position: Optional[str], place: str,
                        route: Optional[dict], lid: str = "") -> Optional[dict]:
    """Adds (or merges) one question in the address owner's inbox. Caps: 3 open per
    order, 10 a day per address, merged duplicates, expire after 24 h."""
    aid = order["address_id"]
    async with _lock(aid):
        addr = await get_doc(f"gk/addresses/{aid}")
        if not addr:
            return None
        _expire_questions(addr)
        inbox = addr.setdefault("inbox", [])
        lms = lm_by_id(route or {})
        at_name = lms.get(position, {}).get("name", "") if position else ""
        place = place.strip()[:40]
        key = f"{kind}|{lid}" if lid else f"{kind}|{place.lower() or position or ''}"   # twins: one question each
        now = _now()
        q = next((x for x in inbox if x["status"] == "open" and x["key"] == key), None)
        if q:
            q.update({"count": q["count"] + 1, "asked_at": now, "quote": quote.strip()[:160]})
        else:
            today = now[:10]
            if sum(1 for x in inbox if x["status"] == "open" and x["order_id"] == order["id"]) >= Q_OPEN_PER_ORDER:
                return None
            if sum(1 for x in inbox if x["first_asked_at"][:10] == today) >= Q_PER_ADDRESS_PER_DAY:
                return None
            q = {"id": "q" + secrets.token_hex(5), "key": key, "kind": kind, "order_id": order["id"], "lid": lid,
                 "lm_name": lms.get(lid, {}).get("name", "") if lid else "",
                 "order": order.get("display_id") or order["id"], "place": place, "at": at_name,
                 "quote": quote.strip()[:160], "question": _question_text(kind, place, at_name, route),
                 "first_asked_at": now, "asked_at": now, "count": 1, "status": "open"}
            inbox.append(q)
        await save_doc(f"gk/addresses/{aid}", addr)
        return q


class AnswerIn(BaseModel):
    text: str = Field(..., min_length=3, max_length=1000)
    version: Optional[int] = None


@router.post("/addresses/{aid}/inbox/{qid}/answer")
async def answer_question(aid: str, qid: str, body: AnswerIn, request: Request):
    """The customer answers a rider's question in their own words. The answer becomes
    a DRAFT (riders keep the saved version until the customer confirms and saves)."""
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        _expire_questions(addr)
        q = next((x for x in addr.get("inbox", []) if x["id"] == qid and x["status"] == "open"), None)
        if not q:
            raise HTTPException(404, "That question was already answered or has expired")
        _check_version(addr, body.version)
        d = addr.get("draft")
        base = ({k: copy.deepcopy(d[k]) for k in ("landmarks", "segments", "destination")} if d else
                {k: copy.deepcopy((addr.get("published") or {}).get(k) or ([] if k != "destination" else {}))
                 for k in ("landmarks", "segments", "destination")})
        before = {x["id"] for x in base["segments"]}
        hint = drafting.answer_hint(base)            # the customer's saved names only, never the rider's words
        new_ids, route, issues = [], None, []
        # Drafting varies a little between runs ("Big Bazaar se seedha aao..." added no step
        # in 1 of 3 recordings, BUG-044): one retry, told to start at the place they named.
        for attempt in range(2):
            try:
                route, issues = await drafting.extract(body.text, base, None, hint=hint + (drafting.ANSWER_RETRY if attempt else ""))
                STATUS["language_model"] = ""
            except ai.AIError as e:
                STATUS["language_model"] = str(e)[:120]
                return {"ok": False, "manual": True, "address": address_view(addr),
                        "error": "Couldn't read that automatically. Add the step by typing it below."}
            route = suggest_positions(addr, route)
            new_ids = [x["id"] for x in route["segments"] if x["id"] not in before]
            if new_ids:
                break
        if not new_ids:
            return {"ok": False, "address": address_view(addr), "issues": issues,
                    "error": "That answer didn't add a step. Say it from a place the rider can see, to the next place."}
        for x in route["segments"]:
            if x["id"] in new_ids:
                x["from_question"] = qid
        if d:
            d.update({"landmarks": route["landmarks"], "segments": route["segments"], "gaps": route["gaps"],
                      "destination": route.get("destination") or d.get("destination", {}),
                      "version": d["version"] + 1, "updated_at": _now(), "issues": issues,
                      "transcript": (d.get("transcript", "") + "\n" + body.text).strip()})
        else:
            addr["draft"] = _new_draft(addr, route, body.text, issues, "answer")
        q.update({"status": "answered", "answered_at": _now(), "new_segments": new_ids})
        addr["updated_at"] = _now()
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "new_segments": new_ids, "address": address_view(addr)}


class QuestionAct(BaseModel):
    action: str = Field(..., pattern="^(dismiss|done|still_there|gone)$")


def _set_gone(addr: dict, lid: str, name: str, gone: bool) -> int:
    """Marks the landmark (same id AND same name) closed or open again in the saved route
    and the draft. Returns how many copies changed."""
    n = 0
    for lm in _routes_with(addr, lid, name):
        if gone and not lm.get("gone_at"):
            lm["gone_at"] = _now(); n += 1
        elif not gone and lm.get("gone_at"):
            lm.pop("gone_at"); n += 1
    return n


@router.post("/addresses/{aid}/inbox/{qid}")
async def act_question(aid: str, qid: str, body: QuestionAct, request: Request):
    """dismiss = not useful; done = the customer answered it by typing a step.
    For "a rider says X has closed" (B3): still_there, or gone = riders are no longer
    sent from or to X until the customer says it's back (or re-records around it)."""
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        q = next((x for x in addr.get("inbox", []) if x["id"] == qid and x["status"] == "open"), None)
        if not q:
            raise HTTPException(404, "That question was already handled")
        if body.action in ("still_there", "gone"):
            if q.get("kind") != "landmark_gone":
                raise HTTPException(422, "That answer is only for a place a rider said has closed")
            if body.action == "gone":
                _set_gone(addr, q.get("lid", ""), q.get("lm_name") or q.get("place", ""), True)
            q.update({"status": "answered", "answered_at": _now(), "resolution": body.action})
        else:
            q.update({"status": "answered" if body.action == "done" else "dismissed", "answered_at": _now()})
        addr["updated_at"] = _now()
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "address": address_view(addr)}


class LmState(BaseModel):
    gone: bool


@router.post("/addresses/{aid}/landmarks/{lid}/gone")
async def landmark_gone(aid: str, lid: str, body: LmState, request: Request):
    """The owner marks a place closed (riders skip it) or back open."""
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        lm = next((x for r in (addr.get("published"), addr.get("draft")) if r for x in r.get("landmarks", []) if x["id"] == lid), None)
        if not lm:
            raise HTTPException(404, "Place not found")
        _set_gone(addr, lid, lm["name"], body.gone)
        addr["updated_at"] = _now()
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "address": address_view(addr)}


class HoursIn(BaseModel):
    closed_from: Optional[str] = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    closed_to: Optional[str] = Field(None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    version: Optional[int] = None


@router.post("/addresses/{aid}/draft/segments/{sid}/hours")
async def segment_hours(aid: str, sid: str, body: HoursIn, request: Request):
    """B4: "this way is closed from 11 pm to 6 am". Both times set it; neither clears it.
    The rider gets the customer's other way at those hours (or an honest 'closed now')."""
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        _check_version(addr, body.version)
        seg = next((s for s in (addr.get("draft") or {}).get("segments", []) if s["id"] == sid), None)
        if not seg:
            raise HTTPException(404, "Step not found")
        if body.closed_from is None and body.closed_to is None:
            seg.pop("closed", None)
        else:
            c = hours.valid({"from": body.closed_from, "to": body.closed_to})
            if not c:
                raise HTTPException(422, "Give both times, and they can't be the same")
            seg["closed"] = c
        addr["draft"]["version"] += 1
        addr["draft"]["updated_at"] = _now()
        await save_doc(f"gk/addresses/{aid}", addr)
    return {"ok": True, "address": address_view(addr)}


# ------------------------------------------------------------------ live status for the customer (F-37)
LIVE_STALE_S, ARRIVED_SHOW_S = 15 * 60, 5 * 60


@router.get("/addresses/{aid}/live")
async def live_status(aid: str, request: Request):
    """Where the rider is, at LANDMARK level only (the place they confirmed), never GPS.
    Shown only while guidance is active, for a few minutes after arrival, and never
    when the last turn is over 15 minutes old."""
    addr = await _address(aid)
    _owner(addr, request)
    route = addr.get("published") or {}
    lms, segs = lm_by_id(route), {x["id"]: x for x in route.get("segments", [])}
    out = []
    now = datetime.now(timezone.utc)
    for oid in addr.get("order_ids", []):
        o = await get_doc(f"gk/orders/{oid}")
        if o and o.get("status") == "delivered":
            age = (now - datetime.fromisoformat(o.get("delivered_at") or _now())).total_seconds()
            if age <= ARRIVED_SHOW_S:
                out.append({"order": o.get("display_id") or oid, "state": "delivered", "at": None, "step": None, "step_en": None,
                            "next": None, "seconds_ago": round(age), "waiting_on": False, "access_ended": True})
            continue
        s = (o or {}).get("session")
        if not s or not s.get("turns"):
            continue
        last = s["turns"][-1]
        age = (now - datetime.fromisoformat(last["at"])).total_seconds()
        arrived = s.get("ended_reason") == "arrived"
        if age > LIVE_STALE_S or (s.get("ended") and not arrived) or (arrived and age > ARRIVED_SHOW_S):
            continue
        if not route.get("segments") and not arrived:
            continue            # directions deleted: no place names from them (optional tier)
        # Place names only from the directions the rider was guided by: a re-recording can
        # reuse ids like l1 for a different place.
        cur = s.get("rev") == route.get("rev")
        seg = segs.get(s.get("active_segment") or "") if cur else None
        out.append({"order": o.get("display_id") or oid, "state": "arrived" if arrived else "guiding",
                    "at": lms.get(s.get("position") or "", {}).get("name") if cur and s.get("position") else None,
                    "step": (seg or {}).get("text", {}).get("hi_latn") if seg else None,
                    "step_en": (seg or {}).get("text", {}).get("en") if seg else None,
                    "next": lms.get((seg or {}).get("to") or "", {}).get("name") if seg and seg.get("to") != "home" else ("Home" if seg else None),
                    "seconds_ago": round(age), "waiting_on": last.get("action") in ("clarify", "offer_choices", "handoff_offer")})
    _expire_questions(addr)
    return {"orders": out, "questions_open": sum(1 for q in addr.get("inbox", []) if q.get("status") == "open")}


# ------------------------------------------------------------------ landmark photos (F-36)
MAX_PHOTOS_PER_ADDRESS = 12


def _routes_with(addr: dict, lid: str, name: Optional[str] = None) -> list[dict]:
    """The landmark `lid` in the draft and the saved route, when it is the SAME place
    (a new recording reuses ids like l1 for different places)."""
    hits = []
    for r in (addr.get("draft"), addr.get("published")):
        lm = next((x for x in (r or {}).get("landmarks", []) if x["id"] == lid), None)
        if lm and (name is None or drafting._norm_name(lm["name"]) == drafting._norm_name(name)):
            hits.append(lm)
    return hits


def _gc_photos(addr: dict) -> list[str]:
    used = {lm["photo"]["key"] for r in (addr.get("draft"), addr.get("published")) if r
            for lm in r.get("landmarks", []) if lm.get("photo")}
    gone = [k for k in addr.get("photo_keys", []) if k not in used]
    addr["photo_keys"] = [k for k in addr.get("photo_keys", []) if k in used]
    return gone


@router.post("/addresses/{aid}/photos/{lid}")
async def upload_photo(aid: str, lid: str, request: Request, photo: UploadFile = File(...)):
    _owner(await _address(aid), request)          # before looking at the file
    data = await photo.read(photos.MAX_BYTES + 1)
    try:
        clean, w, h = photos.clean_jpeg(data)
    except photos.PhotoError as e:
        raise HTTPException(415 if "isn't a photo" in str(e) else 413 if "too large" in str(e) else 422, str(e))
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        first = (_routes_with(addr, lid) or [None])[0]
        if not first:
            raise HTTPException(404, "That place isn't in your directions")
        targets = _routes_with(addr, lid, first["name"])
        replacing = any(t.get("photo") for t in targets)
        await _delete_blobs(_gc_photos(addr))      # photos of a discarded draft don't count
        if not replacing and len(addr.get("photo_keys", [])) >= MAX_PHOTOS_PER_ADDRESS:
            raise HTTPException(409, f"You can add up to {MAX_PHOTOS_PER_ADDRESS} photos. Remove one first.")
        key = f"gk/{aid}/{secrets.token_hex(8)}.jpg"
        await store().save_blob(key, clean, "image/jpeg")
        for t in targets:
            t["photo"] = {"key": key, "w": w, "h": h, "at": _now()}
        addr.setdefault("photo_keys", []).append(key)
        gone = _gc_photos(addr)
        await save_doc(f"gk/addresses/{aid}", addr)
    await _delete_blobs(gone)
    return {"ok": True, "address": address_view(addr)}


@router.delete("/addresses/{aid}/photos/{lid}")
async def delete_photo(aid: str, lid: str, request: Request):
    async with _lock(aid):
        addr = await _address(aid)
        _owner(addr, request)
        first = (_routes_with(addr, lid) or [None])[0]
        if not first or not first.get("photo"):
            raise HTTPException(404, "No photo here")
        for t in _routes_with(addr, lid, first["name"]):
            t.pop("photo", None)
        gone = _gc_photos(addr)
        await save_doc(f"gk/addresses/{aid}", addr)
    await _delete_blobs(gone)
    return {"ok": True, "address": address_view(addr)}


async def _photo_response(lm: Optional[dict]) -> Response:
    if not lm or not lm.get("photo"):
        raise HTTPException(404, "No photo")
    data = await store().get_blob(lm["photo"]["key"])
    if not data:
        raise HTTPException(404, "No photo")
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store",   # a changed or removed photo must not linger
                                                            "X-Content-Type-Options": "nosniff"})


@router.get("/addresses/{aid}/photos/{lid}")
async def owner_photo(aid: str, lid: str, request: Request, which: str = "draft"):
    addr = await _address(aid)
    _owner(addr, request)
    r = addr.get("published") if which == "published" else (addr.get("draft") or addr.get("published"))
    return await _photo_response(next((x for x in (r or {}).get("landmarks", []) if x["id"] == lid), None))


@router.get("/orders/{oid}/photos/{lid}")
async def rider_photo(oid: str, lid: str, request: Request):
    """Only the SAVED route of this order's address (never a draft)."""
    order = await _order(oid)
    _rider(order, request)
    addr = await _address(order["address_id"])
    return await _photo_response(next((x for x in (addr.get("published") or {}).get("landmarks", []) if x["id"] == lid), None))


# ------------------------------------------------------------------ rider

@router.get("/orders/{oid}")
async def get_order(oid: str, request: Request):
    order = await _order(oid)
    _rider(order, request)
    addr = await _address(order["address_id"])
    return {"order": {k: order.get(k) for k in ("id", "items", "partner", "restaurant", "total", "rider_name")} | {"display_id": order.get("display_id") or order["id"],
                                                                         "status": order.get("status", "active")},
            "address": {k: addr.get(k) for k in ("label", "address_text", "customer_name")},
            "route": rider_route_view(addr.get("published")),
            "route_key": _route_key(addr.get("published")),
            "trust": await _trust(addr),
            "demo_clock": await _clock(order),
            "session": session_view(order.get("session")),
            "strings": phrases.client_strings(), "capabilities": capabilities()}


async def _trust(addr: dict) -> Optional[dict]:
    """For the rider's trust line: when the customer confirmed these directions, and how
    many trips reached the door with THIS version (all orders to the address). Counts
    only; no other rider's or order's details."""
    pub = addr.get("published")
    if not pub:
        return None
    oids = (addr.get("order_ids") or [])[-20:]
    docs = await asyncio.gather(*(get_doc(f"gk/orders/{oid}") for oid in oids))
    # One per rider per order: a restarted session or a second "pahunch gaya" isn't another trip.
    seen = {(oid, a.get("rider") or a.get("at")) for oid, d in zip(oids, docs)
            for a in ((d or {}).get("metrics") or {}).get("arrivals") or [] if a.get("rev") == pub.get("rev")}
    return {"published_at": pub.get("published_at"), "reached": len(seen)}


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


async def _clock(order: dict) -> Optional[str]:
    """The demo's pretend time ("23:30"), if the visitor set one for their sandbox (B4)."""
    sb = await get_doc(f"gk/sandboxes/{order['sandbox']}") if order.get("sandbox") else None
    c = (sb or {}).get("clock")
    return c if hours.parse(c) is not None else None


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
    rev: Optional[int] = Form(None),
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
    # seq is the phone's clock in ms. One far in the future would make every later turn
    # "stale" (security review, finding 8): clamp it to 5 minutes ahead of ours.
    seq = min(seq, int(time.time() * 1000) + 300_000)
    if s0 and seq <= s0.get("last_seq", 0):
        return {"action": "stale", "turn_id": turn_id, "seq": seq, "last_seq": s0.get("last_seq", 0), "speak": "", "display": ""}

    transcript, stt_ms = (text or "").strip()[:300], 0
    choice = choice if choice and re.fullmatch(r"[A-Za-z0-9_-]{1,24}", choice) else None   # an option id, never free text
    if audio is not None and audio.filename:
        data, kind = await _read_audio(audio, duration_ms, RIDER_MAX_MS, RIDER_MAX_BYTES)
        ts = time.perf_counter()
        try:
            transcript = await voice.transcribe(data, kind, config.ASK_STT_PROVIDER, lang=lang or s0.get("lang", "hi"),
                                                fallback="on_error", duration_ms=duration_ms, max_s=RIDER_MAX_MS / 1000)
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
        _rider(order, request)        # delivered or given to another rider while this turn was being transcribed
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
            return {"action": "stale", "turn_id": turn_id, "seq": seq, "last_seq": s.get("last_seq", 0), "speak": "", "display": ""}
        if lang in phrases.LANGS:
            s["lang"] = lang
        if s.get("ended"):
            s.update({"ended": False, "ended_reason": None})
        ti = time.perf_counter()
        engine, note, it = "", "", None
        now_min = hours.now_minutes(await _clock(order))
        rev_moved = bool(route) and s.get("rev") != route.get("rev")
        # A place TAPPED on a screen showing an older version: ids can mean other places
        # after a re-recording, so the tap is not applied (reviewer finding 2).
        stale_tap = bool(choice and route and rev is not None and rev != route.get("rev"))
        if rev_moved:
            s["gone"] = []      # closed places reported on the old version (not on every old-screen tap)
        if rev_moved and not stale_tap and not (s.get("position") or s.get("active_segment")):
            # BUG-044: the rider screen was opened before the customer's (first) save. The
            # rider had no place on the old version, so nothing they were told is stale:
            # take the new version and answer this turn normally.
            s.update({"rev": route["rev"], "blocked": [], "pending": {"kind": "locate", "options": [], "attempts": 0}})
            rev_moved = False
        if rev_moved or stale_tap:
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
            result, s = resolve(route, s, it, transcript, now_min=now_min)
        interp_ms = round((time.perf_counter() - ti) * 1000)
        result.update({"turn_id": turn_id, "seq": seq, "transcript": transcript or choice, "engine": engine,
                       "interpretation": {k: (it or {}).get(k) for k in ("intent", "at", "denied", "going_to", "passed",
                                                                         "blocked", "unknown_places", "fragments", "conflict",
                                                                         "gone", "source")},
                       "position": s.get("position"), "active_segment": s.get("active_segment"),
                       "blocked": s.get("blocked", []),
                       "route_rev": (route or {}).get("rev")})
        result["why"] = explain.explain(result, it, route, transcript or choice or "", engine)
        result["timing_ms"] = {"stt": stt_ms, "interpret_and_decide": interp_ms}
        s["last_seq"] = seq
        prev = s.get("last_result") or {}
        if result["action"] not in ("ack", "repeat"):
            s["last_result"] = {k: v for k, v in result.items() if k != "interpretation"}
        elif result["action"] == "repeat" and prev.get("speak") and result.get("lang") != prev.get("lang"):
            # The same step re-said in a newly chosen language: keep it as the step to show
            # after a refresh, in that language (it kept the old language before).
            s["last_result"] = prev | {k: result[k] for k in ("speak", "display", "lang", "turn_id") if k in result}
        s.setdefault("turns", []).append({"turn_id": turn_id, "seq": seq, "at": _now(), "transcript": transcript or choice,
                                          "action": result["action"], "display": result["display"],
                                          "segment_id": result.get("segment_id"), "result": result})
        s["turns"] = s["turns"][-MAX_TURNS_KEPT:]
        m = order["metrics"]
        m["turns"] += 1
        if result["action"] == "arrived" and s.get("id") not in m.setdefault("arrived_sessions", []):
            m["completed"] += 1                        # once per rider session (finding 9)
            m["arrived_sessions"].append(s.get("id"))
            m["arrivals"] = (m.get("arrivals") or [])[-49:] + [{"rev": (route or {}).get("rev"), "at": _now(),
                                                                "rider": guard.tag(order["rider_token"])[:16]}]
            m["arrived_sessions"] = m["arrived_sessions"][-50:]
            try:
                m["guidance_ms"].append(int((datetime.now(timezone.utc) - datetime.fromisoformat(s["started_at"])).total_seconds() * 1000))
                m["guidance_ms"] = m["guidance_ms"][-50:]
            except Exception:
                pass
        order["session"] = s
        ask = (result.get("reason") in ASK_REASONS and route is not None) or result.get("reason") == "no_route"
        tt = time.perf_counter()
        # Save the turn and make the speech at the same time (both ~0.3-0.5 s).
        saved, (audio_b64, tts_ok) = await asyncio.gather(
            save_doc(f"gk/orders/{oid}", order),
            _audio_b64(result["speak"], result["lang"]) if want_audio != "0" else _none_audio())
    if ask:   # outside the order lock: the address lock may be held by a slow draft
        await _ask_customer(order, result["reason"], transcript or choice or "", s.get("position"),
                            result.get("unknown_place") or "", route)
    for lid in (result.get("gone_ids") or [])[:2]:
        # B3: "Amul band ho gaya" -> the customer is asked; once per place per trip. Two
        # places with one name get separate questions, told apart by the customer's feature.
        lms = lm_by_id(route or {})
        lm = lms.get(lid, {})
        twin = any(x["id"] != lid and x.get("name", "").lower() == lm.get("name", "").lower() for x in lms.values())
        label = f"{lm.get('name', '')} ({lm['feature']})" if twin and lm.get("feature") else lm.get("name", "")
        await _ask_customer(order, "landmark_gone", transcript or "", s.get("position"), label, route, lid=lid)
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
        s = order.get("session") or {}
        order["metrics"]["handoffs"].append({"reason": body.reason[:60] or "rider_request", "at": _now(),
                                             "position": s.get("position"), "session": s.get("id")})
        order["metrics"]["handoffs"] = order["metrics"]["handoffs"][-100:]   # the order file can't grow without end
        await save_doc(f"gk/orders/{oid}", order)
    last = (s.get("turns") or [{}])[-1]
    addr = await _address(order["address_id"])
    await _ask_customer(order, "rider_request", last.get("transcript") or "", s.get("position"),
                        (last.get("result") or {}).get("unknown_place") or "", addr.get("published"))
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


@router.post("/orders/{oid}/delivered")
async def rider_delivered(oid: str, request: Request):
    """The rider's app marks the order delivered. From then on this rider link is closed
    (B2): the customer's directions don't stay on the rider's phone."""
    async with _lock(oid):
        order = await _order(oid)
        _rider(order, request)
        if order.get("status") != "delivered":
            order.update({"status": "delivered", "delivered_at": _now()})
            if order.get("session"):
                order["session"].update({"ended": True, "ended_reason": "delivered", "pending": None})
            await save_doc(f"gk/orders/{oid}", order)
    return {"ok": True, "status": "delivered"}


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


@router.get("/orders/{oid}/status")
async def order_status(oid: str, request: Request):
    """Polled by the rider page (every ~20 s): 410 once the order is delivered or given
    to another rider, so the directions close on this phone even if nobody taps."""
    order = await _order(oid)
    _rider(order, request)
    return {"status": order.get("status", "active"), "clock": await _clock(order),
            "route_key": _route_key((await _address(order["address_id"])).get("published"))}


def _route_key(route: Optional[dict]) -> str:
    """Changes when the customer saves a new version or marks a place closed/back, so the
    rider page reloads its route and offline pack (reviewer finding 2)."""
    if not route:
        return ""
    gone = ",".join(sorted(lm["id"] for lm in route.get("landmarks", []) if lm.get("gone_at")))
    return f"{route.get('rev')}|{gone}"


# ------------------------------------------------------------------ offline at the station (B5)

@router.get("/orders/{oid}/pack")
async def offline_pack(oid: str, request: Request, lang: str = "hi"):
    """Everything the rider's phone needs to keep guiding with no signal: each saved step's
    words in the rider's language (the same words the resolver would say), where it starts
    and ends, its other way and night closing. Taps on a place then work offline; speech
    needs the network. Only safe, confirmed steps of THIS order's saved route."""
    order = await _order(oid)
    _rider(order, request)
    lang = lang if lang in phrases.LANGS else "hi"
    route = (await _address(order["address_id"])).get("published")
    if not route:
        return {"rev": None, "route_key": "", "lang": lang, "steps": [], "landmarks": [], "clock": await _clock(order)}
    never = unusable(route)
    steps = []
    for seg in route.get("segments", []):
        if not seg.get("confirmed", True) or seg["id"] in never:
            continue
        sp, dp = instruction(route, seg, lang)
        steps.append({"id": seg["id"], "from": seg["from"], "to": seg["to"], "alternate_for": seg.get("alternate_for"), "via": seg.get("via") or "",
                      "closed": hours.valid(seg.get("closed")), "speak": sp, "display": dp})
    lms = [{"id": lm["id"], "name": lm["name"]} for lm in route.get("landmarks", []) if not lm.get("gone_at")]
    return {"rev": route.get("rev"), "route_key": _route_key(route), "lang": lang, "steps": steps, "landmarks": lms,
            "clock": await _clock(order)}


@router.get("/orders/{oid}/steps/{sid}/audio")
async def offline_step_audio(oid: str, sid: str, request: Request, lang: str = "hi"):
    """The voice for one saved step, fetched ahead of time while there is signal. Voices are
    cached by their words, so a step is paid for once per route, not once per trip."""
    order = await _order(oid)
    _rider(order, request)
    lang = lang if lang in phrases.LANGS else "hi"
    route = (await _address(order["address_id"])).get("published") or {}
    seg = next((x for x in route.get("segments", []) if x["id"] == sid), None)
    if not seg or not seg.get("confirmed", True) or sid in unusable(route):
        raise HTTPException(404, "No such step")
    guard.side.set("setup")       # made once per route and language, not per question (cost figure)
    mp3 = await voice.speak(instruction(route, seg, lang)[0], lang)
    if not mp3:
        return Response(status_code=204)
    return Response(mp3, media_type="audio/mpeg", headers={"Cache-Control": "private, max-age=3600"})


@router.get("/orders/{oid}/metrics")
async def metrics(oid: str, request: Request):
    order = await _order(oid)
    _rider(order, request)
    return order["metrics"]
