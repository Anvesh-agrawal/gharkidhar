"""Abuse and cost guardrails (Round 2, F-33).

1. Rate limits per client IP and per scoped resource (one order / one address),
   checked in a middleware before any paid API is called.
2. A daily spend budget for the paid services (Groq tokens, ElevenLabs speech
   characters, seconds of audio transcribed). When a budget is used up the app
   does NOT fail: rider turns fall back to the offline rules, replies become text
   only, and recording falls back to typing. /capabilities reports it.

Both live in memory: the demo runs as ONE server process on the laptop. The
budget is also written to a small file so a restart doesn't reset the day.
"""
import contextvars
import hashlib
import ipaddress
import json
import re
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Optional

from . import config


# ------------------------------------------------------------------ client identity

def _valid_ip(v: str) -> str:
    try:
        ip = ipaddress.ip_address(v.strip())
    except ValueError:
        return ""
    return "" if ip.is_loopback or ip.is_unspecified else str(ip)


def client_ip(request) -> str:
    """The caller's IP. A header naming another IP is believed only when a proxy we
    control is known to SET it (overwriting whatever the client sent):
    - Vercel: x-real-ip.
    - The HTTPS tunnel on this laptop: only the header named in TRUSTED_PROXY_HEADER
      (e.g. cf-connecting-ip for cloudflared). The default tunnel (localhost.run)
      sets none, so every tunnel visitor is "local" and is told apart by their own
      demo cookie or link instead (see check_request).
    Anything else could be typed by the caller to dodge the limits."""
    host = request.client.host if request.client else ""
    try:
        loop = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loop = host in ("", "testclient", "testserver")
    if config.SERVERLESS:
        h = _valid_ip(request.headers.get("x-real-ip", "")) or \
            _valid_ip((request.headers.get("x-forwarded-for", "").split(",") or [""])[0])
        if h:
            return h
    elif loop and config.TRUSTED_PROXY_HEADER:
        h = _valid_ip((request.headers.get(config.TRUSTED_PROXY_HEADER, "").split(",") or [""])[-1])
        if h:
            return h
    return host or "unknown"


def tag(value: str) -> str:
    """A short, one-way label for a cookie or token, so limiter keys never hold secrets."""
    return hashlib.sha256(value.encode("utf-8", "ignore")).hexdigest()[:16] if value else ""


def is_local(ip: str) -> bool:
    """Loopback with no forwarded address: the laptop itself, or a tunnel that
    doesn't say who is behind it. Per-IP caps are skipped for these (they would lump
    every judge together); per-resource and global caps still apply."""
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return ip in ("unknown", "testclient", "testserver")


# ------------------------------------------------------------------ known credentials
# Tags of demo cookies and links that really exist (filled in when a sandbox is made
# or a credential is checked by an endpoint). Requests with anything else share ONE
# separate "anon" allowance, so junk with made-up tokens can only crowd out other junk,
# never a judge's real demo (security review, findings 1-2).
_known: dict[str, float] = {}
_known_lock = threading.Lock()


def remember(*tags: str) -> None:
    now = time.monotonic()
    with _known_lock:
        for t in tags:
            if t:
                _known[t] = now
        if len(_known) > 50000:                         # forget the oldest half
            for k, _ in sorted(_known.items(), key=lambda kv: kv[1])[:25000]:
                del _known[k]


def is_known(t: str) -> bool:
    return bool(t) and t in _known


def forget_all() -> None:
    with _known_lock:
        _known.clear()


# ------------------------------------------------------------------ rate limits

class Limiter:
    def __init__(self):
        self.hits: dict[str, deque] = {}
        self.lock = threading.Lock()

    def reset(self):
        with self.lock:
            self.hits.clear()

    def check(self, key: str, limit: int, window: float = 60.0) -> float:
        """Records one hit. Returns 0 if allowed, else seconds until a slot frees."""
        now = time.monotonic()
        with self.lock:
            q = self.hits.setdefault(key, deque())
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return max(0.5, q[0] + window - now)
            q.append(now)
            if len(self.hits) > 20000:   # forget idle clients
                for k in [k for k, v in self.hits.items() if not v or v[-1] < now - window]:
                    del self.hits[k]
            return 0.0


limiter = Limiter()

# (method, path regex, bucket, per-resource limit/min, per-IP limit/min). The
# "resource" is the matched path itself (one order, one address).
RULES = [
    ("POST", r"^/api/gk/orders/[^/]+/turn$", "turn", 20, 40),
    ("POST", r"^/api/gk/addresses/[^/]+/transcribe$", "stt", 8, 16),
    ("POST", r"^/api/gk/addresses/[^/]+/(draft|draft/correct|publish)$", "draft", 6, 12),
    ("POST", r"^/api/gk/addresses/[^/]+/inbox/[^/]+/answer$", "draft", 6, 12),
    ("POST", r"^/api/gk/addresses/[^/]+/photos/[^/]+$", "photo", 12, 24),
    ("GET", r"^/api/gk/(addresses|orders)/[^/]+/audio$", "speech", 30, 60),
    ("GET", r"^/api/gk/orders/[^/]+/steps/[^/]+/audio$", "speech", 12, 60),
    ("GET", r"^/api/gk/orders/[^/]+/pack$", "poll", 12, 60),
    ("GET", r"^/api/gk/orders/[^/]+/status$", "poll", 30, 60),   # a plain read; the page checks every 6 s while waiting
    ("POST", r"^/api/gk/addresses/[^/]+/draft/segments/[^/]+/hours$", "edit", 20, 60),
    ("POST", r"^/api/gk/addresses/[^/]+/landmarks/[^/]+/gone$", "edit", 20, 60),
    ("POST", r"^/api/gk/demo/orders/[^/]+$", "demoact", 0, 20),
    ("POST", r"^/api/gk/demo/orders/[^/]+/place$", "demoact", 0, 20),
    ("POST", r"^/api/gk/orders/[^/]+/delivered$", "handoff", 6, 12),
    ("POST", r"^/api/gk/demo/clock$", "demoact", 0, 20),
    ("GET", r"^/api/gk/addresses/[^/]+/live$", "poll", 60, 120),
    ("POST", r"^/api/gk/orders/[^/]+/interrupt$", "interrupt", 20, 40),
    ("POST", r"^/api/gk/orders/[^/]+/handoff$", "handoff", 6, 12),
    ("GET", r"^/api/gk/demo$", "demo", 0, 30),
    ("POST", r"^/api/gk/demo/(reset|stage)$", "reset", 0, 6),
    ("GET", r"^/api/gk/demo/qr$", "qr", 0, 20),
    ("GET", r"^/api/gk/demo/last-turn$", "poll", 0, 120),
    # the first prototype (/classic) spends the same keys
    ("POST", r"^/api/ask$", "turn", 0, 20),
    ("POST", r"^/api/routes$", "classic", 0, 10),
    ("POST", r"^/api/routes/[^/]+/(steps|transcribe)$", "stt", 0, 10),
    ("GET", r"^/api/routes/[^/]+/steps/[^/]+/audio$", "speech", 0, 30),
]
_RULES = [(m, re.compile(p), b, per_res, per_ip) for m, p, b, per_res, per_ip in RULES]
GLOBAL_PER_IP = 300   # any /api call
# Anonymous calls through the tunnel (no real demo cookie or link yet) share one
# allowance per bucket. New demos are made at most this often for ALL tunnel visitors.
ANON_LOCAL = {"demo": 20}
# Hashes (tag()) of the stage demo's cookie and links. The presenter's laptop and the
# stage phone skip the SHARED ceilings, so a "try to break it" script coming through
# the same tunnel can't make the stage demo fail. Their own limits still apply.
stage_tags: set = set()


def check_request(method: str, path: str, ip: str, client: str = "", token: str = "", known: bool = True) -> Optional[float]:
    """None if allowed, else seconds to wait.
    - per resource: one order/address, counted separately for each credential sent,
      so a caller without the right token can't use up the real rider's turns;
    - per client: the visitor's demo cookie or link (`client`), else their IP. Judges
      behind one venue Wi-Fi, or all coming through the laptop's tunnel, each get
      their own allowance;
    - per IP (or all "local" tunnel traffic together): a looser ceiling on top, so
      inventing new cookies doesn't buy unlimited calls.
    known=False (no real cookie or link): one shared "anon" allowance, kept apart from
    real demos' ceilings, so a flood of made-up tokens can't lock judges out."""
    if not config.RATE_LIMITS:
        return None
    local = is_local(ip)
    stage = bool(client and client in stage_tags) or bool(token and token in stage_tags)
    ns = ""
    if not known and not stage:
        client, token, ns = "", "anon", "anon|"
    if not local and not stage and (w := limiter.check(f"all|{ns}{ip}", GLOBAL_PER_IP)):
        return w
    if local and (w := limiter.check(f"all|c|{client}" if client else f"all|{ns}local", GLOBAL_PER_IP if client else GLOBAL_PER_IP * 8)):
        return w
    for m, rx, bucket, per_res, per_ip in _RULES:
        if m == method and rx.match(path):
            if per_res and (w := limiter.check(f"{bucket}|{path}|{token}", per_res)):
                return w
            if not per_ip:
                return None
            if stage:                            # its own allowance only, no shared ceiling
                return (limiter.check(f"{bucket}|c|{client}", per_ip) if client else None) or None
            ceiling = f"{bucket}|{ns}local" if local else f"{bucket}|{ns}ip|{ip}"
            if client:
                if w := limiter.check(f"{bucket}|c|{client}", per_ip):
                    return w
                # Through the tunnel every visitor has the same address, so a shared
                # ceiling there lets one visitor with a few real demos block everyone
                # (review 2, finding 2). A real demo keeps only its own allowance; cost
                # is still bounded by the per-demo and per-visitor budget shares.
                return None if local else (limiter.check(ceiling, per_ip * 5) or None)
            return limiter.check(ceiling, ANON_LOCAL.get(bucket, per_ip * 4) if local else per_ip) or None
    return None


# ------------------------------------------------------------------ daily budget

# Who is spending: set once a request's credential is checked (gk_api._owner/_rider).
# (sandbox id, is_stage). Requests outside any sandbox share the "" payer.
payer: contextvars.ContextVar = contextvars.ContextVar("gk_payer", default=("", False))
# The caller's real IP when we know it (not "local"): new demos are free to make, so a
# visitor's spend is ALSO capped across all their demos (security review, finding 4).
payer_ip: contextvars.ContextVar = contextvars.ContextVar("gk_payer_ip", default="")
stage_ids: set = set()
# Which side of a demo spent it ("customer" or "rider"), for the host's cost-per-question
# figure. Set with the payer when a credential is checked.
side: contextvars.ContextVar = contextvars.ContextVar("gk_side", default="")


def set_payer(sandbox: str, who: str = "") -> None:
    payer.set((sandbox or "", bool(sandbox) and sandbox in stage_ids))
    side.set(who)


class Budget:
    """A daily cap on paid services, split so nobody can drain it for everyone:
    - the stage demo may use the whole budget; everyone else together only
      (1 - BUDGET_STAGE_RESERVE) of it, so the presenter keeps voice on stage;
    - each judge's private demo may use at most BUDGET_SANDBOX_SHARE of it.
    When a share is used up, that demo falls back to rules / text / typing."""
    KINDS = ("groq_tokens", "tts_chars", "stt_seconds")

    def __init__(self):
        self.lock = threading.Lock()
        self.day = ""
        self.used = {k: 0.0 for k in self.KINDS}
        self.public = {k: 0.0 for k in self.KINDS}    # spent by everyone but the stage demo
        self.by: dict[str, dict] = {}                  # per sandbox (memory only)
        self.by_ip: dict[str, dict] = {}               # per real visitor IP (memory only)
        self.spend: dict[tuple, dict] = {}             # (sandbox, side) -> units, for the cost figure (memory only)
        self._saved = 0.0

    def limits(self) -> dict:
        return {"groq_tokens": config.DAILY_GROQ_TOKENS, "tts_chars": config.DAILY_TTS_CHARS,
                "stt_seconds": config.DAILY_STT_SECONDS}

    def _file(self):
        return config.CACHE_DIR / f"budget-{self.day}.json"

    def _roll(self):
        day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        if day != self.day:
            self.day = day
            self.used = {k: 0.0 for k in self.KINDS}
            self.public = {k: 0.0 for k in self.KINDS}
            self.by = {}
            self.by_ip = {}
            try:
                saved = json.loads(self._file().read_text())
                self.used.update({k: float(saved.get(k, 0)) for k in self.KINDS})
                self.public.update({k: float((saved.get("public") or {}).get(k, 0)) for k in self.KINDS})
            except Exception:
                pass

    def _room(self, kind: str, who: tuple) -> float:
        """How much of `kind` this payer may still spend today (inf = no limit)."""
        lim = self.limits()[kind]
        if lim <= 0:
            return float("inf")
        left = lim - self.used[kind]
        sb, stage = who
        if not stage:
            left = min(left, lim * (1 - config.BUDGET_STAGE_RESERVE) - self.public[kind])
            left = min(left, lim * config.BUDGET_SANDBOX_SHARE - self.by.get(sb, {}).get(kind, 0.0))
            ip = payer_ip.get()
            if ip:
                # x4: every judge on the venue Wi-Fi shares one public address.
                left = min(left, lim * config.BUDGET_SANDBOX_SHARE * 4 - self.by_ip.get(ip, {}).get(kind, 0.0))
        return left

    def allow(self, kind: str) -> bool:
        with self.lock:
            self._roll()
            return self._room(kind, payer.get()) > 0

    def add(self, kind: str, n: float) -> None:
        if not n:
            return
        sb, stage = payer.get()
        with self.lock:
            self._roll()
            self.used[kind] += float(n)
            sp = self.spend.setdefault((sb, side.get()), {k: 0.0 for k in self.KINDS})
            sp[kind] += float(n)
            if len(self.spend) > 5000:
                self.spend.pop(next(iter(self.spend)))
            if not stage:
                self.public[kind] += float(n)
                d = self.by.setdefault(sb, {k: 0.0 for k in self.KINDS})
                d[kind] += float(n)
                if len(self.by) > 5000:
                    self.by.pop(next(iter(self.by)))
                ip = payer_ip.get()
                if ip:
                    d = self.by_ip.setdefault(ip, {k: 0.0 for k in self.KINDS})
                    d[kind] += float(n)
                    if len(self.by_ip) > 5000:
                        self.by_ip.pop(next(iter(self.by_ip)))
            if time.monotonic() - self._saved > 5:
                self._saved = time.monotonic()
                try:
                    config.CACHE_DIR.mkdir(parents=True, exist_ok=True)
                    self._file().write_text(json.dumps(self.used | {"public": self.public}))
                except Exception:
                    pass

    def forget_spend(self, sandbox: str) -> None:
        """A demo reset starts the cost figure again (its daily caps are NOT reset)."""
        with self.lock:
            for k in [k for k in self.spend if k[0] == sandbox]:
                self.spend.pop(k, None)

    def reset(self):
        """Tests only: a clean meter for today, without reloading today's saved file."""
        with self.lock:
            self.day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            self.used = {k: 0.0 for k in self.KINDS}
            self.public = {k: 0.0 for k in self.KINDS}
            self.by = {}
            self.by_ip = {}
            self.spend = {}

    def status(self) -> dict:
        """For the caller's own demo: what is left for THEM today."""
        who = payer.get()
        with self.lock:
            self._roll()
            lims = self.limits()
            out = {}
            for k in self.KINDS:
                room = self._room(k, who)
                share = lims[k] if who[1] else lims[k] * config.BUDGET_SANDBOX_SHARE
                out[k] = {"used": round(self.used[k]), "limit": round(share) if lims[k] > 0 else 0,
                          "left": None if lims[k] <= 0 else max(0, round(room))}
            return out


budget = Budget()
