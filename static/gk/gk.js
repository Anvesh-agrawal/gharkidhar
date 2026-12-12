// GharKidhar shared browser code: scoped API calls, push-to-talk recording,
// turn-tagged playback that can be stopped instantly.
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const isDeva = s => /[ऀ-ॿ]/.test(s || "");
const ICON = {
  camera: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 15.2a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4zM9 2 7.17 4H4a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V6a2 2 0 0 0-2-2h-3.17L15 2H9zm3 15a5 5 0 1 1 0-10 5 5 0 0 1 0 10z"/></svg>',
  rider: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2a7 7 0 0 0-7 7c0 5.25 7 13 7 13s7-7.75 7-13a7 7 0 0 0-7-7zm0 9.5a2.5 2.5 0 1 1 0-5 2.5 2.5 0 0 1 0 5z"/></svg>',
  mic: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 14a3 3 0 0 0 3-3V5a3 3 0 1 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z"/></svg>',
  stop: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><rect fill="currentColor" x="6" y="6" width="12" height="12" rx="2"/></svg>',
  play: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M8 5v14l11-7z"/></svg>',
  keyboard: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M20 5H4a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2zM11 8h2v2h-2zm0 3h2v2h-2zM8 8h2v2H8zm0 3h2v2H8zM5 11h2v2H5zm0-3h2v2H5zm11 8H8v-2h8zm0-3h-2v-2h2zm0-3h-2V8h2zm3 3h-2v-2h2zm0-3h-2V8h2z"/></svg>',
  phone: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.6a1 1 0 0 1-.25 1z"/></svg>',
  edit: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M3 17.25V21h3.75L17.8 9.94l-3.75-3.75zM20.7 7.04a1 1 0 0 0 0-1.41l-2.34-2.34a1 1 0 0 0-1.41 0l-1.83 1.83 3.75 3.75z"/></svg>',
  trash: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M6 19a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7H6zM19 4h-3.5l-1-1h-5l-1 1H5v2h14z"/></svg>',
  home: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z"/></svg>',
  check: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M9 16.2 4.8 12l-1.4 1.4L9 19 21 7l-1.4-1.4z"/></svg>',
  clock: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 18a8 8 0 1 1 0-16 8 8 0 0 1 0 16zm.5-13H11v6l5.25 3.15.75-1.23-4.5-2.67z"/></svg>',
  help: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M11 18h2v-2h-2zm1-16a10 10 0 1 0 0 20 10 10 0 0 0 0-20zm0 18a8 8 0 1 1 0-16 8 8 0 0 1 0 16zm0-14a4 4 0 0 0-4 4h2a2 2 0 1 1 4 0c0 2-3 1.75-3 5h2c0-2.25 3-2.5 3-5a4 4 0 0 0-4-4z"/></svg>',
};

function toast(msg, ms = 3000) {
  const t = document.createElement("div");
  t.className = "toast"; t.setAttribute("role", "status"); t.textContent = msg;
  document.body.appendChild(t); setTimeout(() => t.remove(), ms);
}

// Credentials come in the URL #fragment (never sent to the server in a request line / logs).
// Changing only the fragment doesn't reload a page, so the host switching orders would
// leave the OLD order on screen: reload whenever the scope changes.
addEventListener("hashchange", () => location.reload());
function scope() {
  const h = new URLSearchParams(location.hash.slice(1));
  return Object.fromEntries(h.entries());
}

class ApiError extends Error { constructor(msg, status, data) { super(msg); this.status = status; this.data = data; } }

async function api(path, { method = "GET", json, form, headers = {}, timeout = 30000 } = {}) {
  const opts = { method, headers: { ...headers } };
  if (json !== undefined) { opts.body = JSON.stringify(json); opts.headers["Content-Type"] = "application/json"; }
  if (form) opts.body = form;
  const ctl = new AbortController(); const tm = setTimeout(() => ctl.abort(), timeout);
  opts.signal = ctl.signal;
  let r;
  try { r = await fetch(path, opts); }
  catch (e) { throw new ApiError(e.name === "AbortError" ? "Timed out" : "Network unavailable", 0); }
  finally { clearTimeout(tm); }
  if (r.status === 204) return null;
  let data = null; try { data = await r.json(); } catch { }
  if (!r.ok) {
    const d = data && data.detail;
    throw new ApiError(typeof d === "string" ? d : Array.isArray(d) ? d.map(x => x.msg).join(", ") : `Error ${r.status}`, r.status, data);
  }
  return data;
}

// ---------------------------------------------------------------- audio context
// ONE AudioContext for playback and the mic level, created/resumed inside a tap
// (iOS, BUG-008). Several contexts per page stall on some phones.
let _actx = null;
function audioCtx() {
  if (!_actx) _actx = new (window.AudioContext || window.webkitAudioContext)();
  if (_actx.state === "suspended") _actx.resume().catch(() => { });
  return _actx;
}

// ---------------------------------------------------------------- recording
// One mic stream and one level graph per stream. Each recording ("take") has its
// own MediaRecorder and its own chunk list, so a thrown-away take can never leak
// audio into the next one (hands-free review, finding 1).
class Recorder {
  constructor() { this.stream = null; this.take = null; this.started = 0; this.onlevel = null; this.onlost = null; this.an = null; this.src = null; this._loop = false; }
  get active() { return !!this.take && this.take.rec.state === "recording"; }
  static supported() { return !!(navigator.mediaDevices?.getUserMedia && window.MediaRecorder); }
  get live() { return !!this.stream && this.stream.getAudioTracks().some(t => t.readyState === "live"); }
  async open() {
    if (!Recorder.supported()) throw Object.assign(new Error("This browser can't record audio here."), { kind: "unsupported" });
    if (this.live) return;
    try { this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); }
    catch (e) {
      const kind = e.name === "NotAllowedError" || e.name === "SecurityError" ? "denied" : e.name === "NotFoundError" ? "nomic" : "error";
      throw Object.assign(new Error(e.message), { kind });
    }
    this.stream.getAudioTracks().forEach(t => t.addEventListener("ended", () => this.onlost?.()));
    try {   // rebuilt for every new stream (finding 10)
      const ctx = audioCtx();
      try { this.src?.disconnect(); } catch { }
      this.src = ctx.createMediaStreamSource(this.stream);
      this.an = ctx.createAnalyser(); this.an.fftSize = 1024; this.src.connect(this.an);
      this.buf = new Float32Array(this.an.fftSize);
    } catch { this.an = null; }
  }
  level() {   // RMS of the real mic input, 0..1 (no simulated activity)
    if (!this.an) return 0;
    this.an.getFloatTimeDomainData(this.buf);
    let s = 0; for (const v of this.buf) s += v * v;
    return Math.sqrt(s / this.buf.length);
  }
  async newTake() {
    const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
    const mimeType = types.find(t => MediaRecorder.isTypeSupported(t));
    // 32 kbit/s is plenty for speech and keeps uploads small (the server bills
    // speech-to-text by size as well as by the length we report).
    const rec = new MediaRecorder(this.stream, Object.assign({ audioBitsPerSecond: 32000 }, mimeType ? { mimeType } : {}));
    const take = { rec, chunks: [], t0: performance.now() };
    rec.ondataavailable = e => { if (e.data.size) take.chunks.push(e.data); };
    await new Promise(res => { rec.onstart = res; rec.start(); setTimeout(res, 400); });
    take.t0 = performance.now();
    return take;
  }
  async start() {
    await this.open();
    this.discard();
    this.take = await this.newTake();
    this.started = this.take.t0;
    this._meter();
  }
  finish(take) {
    return new Promise(resolve => {
      if (!take) return resolve(null);
      const rec = take.rec;
      rec.onstop = () => {
        const type = rec.mimeType || "audio/webm";
        resolve({ blob: new Blob(take.chunks, { type }), type, ms: Math.round(performance.now() - take.t0), stoppedAt: performance.now() });
      };
      try { rec.stop(); } catch { resolve(null); }
    });
  }
  stop() { const t = this.take; this.take = null; return this.finish(t); }
  discard(t = this.take) {
    if (!t) return;
    if (t === this.take) this.take = null;
    t.rec.ondataavailable = null; t.rec.onstop = null;
    try { t.rec.stop(); } catch { }
  }
  _meter() {
    if (this._loop || !this.onlevel) return;
    this._loop = true;
    const tick = () => {
      if (!this.active) { this._loop = false; this.onlevel?.(0); return; }
      this.onlevel?.(Math.min(1, this.level() / 0.15));
      requestAnimationFrame(tick);
    };
    tick();
  }
  release() {   // mic fully off (the phone's mic indicator goes out)
    this.discard();
    try { this.stream?.getTracks().forEach(t => t.stop()); } catch { }
    try { this.src?.disconnect(); } catch { }
    this.stream = null; this.src = null; this.an = null;
  }
}

// ---------------------------------------------------------------- hands-free
// Riders are on bikes: no tapping. While on, a short "pre-roll" take is always
// recording, so the first word is never clipped; it is replaced every few seconds
// so a sent recording is never long (finding 5). Speech is detected from the real
// input level against a noise floor that keeps adapting, so steady street noise
// stops triggering (finding 2). After ~0.9 s of quiet the utterance is sent. While
// the reply plays, a louder, longer voice is needed to interrupt (the reply's own
// echo must not cut itself off), and the take that was recording keeps the
// correction's first words (finding 4). Opt-in, visible, and it switches itself
// off: 2 min without speech, tab hidden, arrival, noise.
class HandsFree {
  constructor(rec, cb) {
    this.rec = rec; this.cb = cb || {};
    this.on = false; this.state = "off"; this.floor = 0.006; this.timer = null; this.enabling = false;
    this.voiceAt = 0; this.lastLoud = 0; this.loudMs = 0; this.noisyRuns = 0; this.rotating = false; this.lastSpeech = 0;
    this.waiting = false;   // an utterance was sent and its reply hasn't arrived yet
    this.sentAt = 0; this.gen = 0;   // gen: bumped by disable(), so an enable() still awaiting the mic gives up
  }
  async enable() {
    if (this.on || this.enabling) return;          // a double tap while the permission prompt is up (finding 8)
    const gen = ++this.gen;
    this.enabling = true;
    try { await this.rec.open(); }
    finally { this.enabling = false; }
    if (gen !== this.gen) { this.rec.release(); return; }   // switched off while the permission prompt was up
    this.on = true; this.noisyRuns = 0; this.lastSpeech = performance.now(); this.voiceAt = 0; this.loudMs = 0;
    this.waiting = false; this.state = "arming";
    this.rec.discard();
    let t;
    try { t = await this.rec.newTake(); }            // armed: already recording before the rider speaks
    catch (e) { this.on = false; this.state = "off"; this.rec.release(); this.cb.onState?.(this.state); throw e; }
    if (!this.on || gen !== this.gen) { this.rec.discard(t); return; }
    this.rec.take = t;
    this.armedAt = performance.now();                // the first 0.6 s only learns the room's noise
    this.state = "armed";
    this.timer = setInterval(() => this.tick(), 50);   // not rAF: keeps running when the screen dims
    this.cb.onState?.(this.state);
  }
  disable(reason = "user") {
    if (!this.on && !this.enabling) return;
    this.gen++; this.waiting = false;
    this.on = false; clearInterval(this.timer); this.timer = null;
    this.rec.release();                             // mic and its graph off (auto-off must free the mic)
    this.state = "off"; this.voiceAt = 0;
    this.cb.onState?.(this.state);
    this.cb.onSettle?.();                           // a reply held while the rider talked is shown, not lost
    this.cb.onOff?.(reason);
  }
  setReply(playing) {      // the page tells us when a reply starts / stops playing
    if (!this.on || this.state === "voice") return;
    this.state = playing ? "speaking" : "armed";
    if (!playing) this.lastSpeech = performance.now();
    this.cb.onState?.(this.state);
  }
  replyArrived() {
    this.waiting = false;
    if (this.on && this.state === "busy") { this.state = "armed"; this.cb.onState?.(this.state); }
  }
  _settle() {   // where to go after a sound turned out not to be speech
    return this.waiting ? "busy" : this.cb.isPlaying?.() ? "speaking" : "armed";
  }
  async rotate() {
    if (this.rotating) return; this.rotating = true;
    try {
      const fresh = await this.rec.newTake();
      if (!this.on || this.voiceAt) { this.rec.discard(fresh); return; }   // speech began meanwhile: keep the old take
      const old = this.rec.take; this.rec.take = fresh; this.rec.discard(old);
    } catch { } finally { this.rotating = false; }
  }
  restartTake() {
    const gen = this.gen;
    this.rec.newTake().then(t => { if (!this.on || gen !== this.gen || this.rec.take) { this.rec.discard(t); return; } this.rec.take = t; })
      .catch(() => { if (gen === this.gen) this.disable("mic"); });
  }
  sendNow() { if (this.on && this.state === "voice") this.send(); }
  async send() {
    // A new utterance while the last reply is pending or held: that reply is superseded.
    if (this.waiting) { this.waiting = false; this.cb.onBargeIn?.(); }
    this.noisyRuns = 0;
    const take = this.rec.take; this.rec.take = null;
    const endAt = this.lastLoud;
    this.voiceAt = 0; this.loudMs = 0; this.state = "busy"; this.waiting = true; this.sentAt = performance.now(); this.cb.onState?.(this.state);
    this.restartTake();                            // ready for a follow-up straight away
    const r = await this.rec.finish(take);
    if (r) { r.stoppedAt = endAt || r.stoppedAt; this.cb.onUtterance?.(r); }
  }
  tick() {
    if (!this.on) return;
    const now = performance.now(), lv = this.rec.level(), st = this.state;
    // Noise floor: falls fast, rises slowly (~20 s), also while someone talks.
    this.floor = lv < this.floor ? this.floor * 0.9 + lv * 0.1 : this.floor * 0.9975 + lv * 0.0025;
    const trig = st === "speaking" ? Math.max(0.1, this.floor * 6) : Math.max(0.02, this.floor * 3);
    const loud = lv > trig;
    this.cb.onLevel?.(Math.min(1, lv / 0.15), loud);
    if (this.armedAt && now - this.armedAt < 600) { this.floor = this.floor * 0.7 + lv * 0.3; return; }
    if (!this.rec.take || st === "arming" || st === "off") return;
    if (loud) { this.loudMs += 50; this.lastLoud = now; } else if (now - this.lastLoud > 150) this.loudMs = 0;
    if (!this.voiceAt) {
      if (this.loudMs >= (st === "speaking" ? 350 : 250)) {
        this.voiceAt = now - this.loudMs; this.lastSpeech = now; this.vSum = 0; this.vN = 0; this.qSum = 0; this.qN = 0;
        const was = st; this.state = "voice";
        // Talking over a playing reply stops it at once. A reply still on its way is only
        // HELD by the page (see send() and onSettle): a horn mustn't lose the rider's answer.
        if (was === "speaking") this.cb.onBargeIn?.();
        this.cb.onState?.(this.state);
        return;
      }
      if (now - this.rec.take.t0 > (st === "speaking" ? 1500 : 3000)) this.rotate();
      // A reply that never came back (dropped, or the network died): stop waiting after 30 s.
      if (this.waiting && now - this.sentAt > 30000) { this.waiting = false; if (st === "busy") { this.state = "armed"; this.cb.onState?.(this.state); } }
      if ((st === "armed" || st === "busy") && now - this.lastSpeech > 120000) this.disable("idle");
      return;
    }
    if (loud) { this.vSum += lv; this.vN++; this.qSum = 0; this.qN = 0; } else { this.qSum += lv; this.qN++; }
    if (now - this.lastLoud > 900) {
      if (this.lastLoud - this.voiceAt < 400) {   // a bump
        this.voiceAt = 0; this.loudMs = 0; this.state = this._settle(); this.cb.onState?.(this.state); this.cb.onSettle?.(); return;
      }
      // "Quiet" only because the noise floor caught up with a steady sound (a generator,
      // traffic hum): over the whole quiet window the level never dropped, so it's noise.
      if (this.vN && this.qN && this.qSum / this.qN > 0.5 * (this.vSum / this.vN)) return this._noise(lv);
      this.send(); return;
    }
    if (now - this.voiceAt > 15000) this._noise(lv);   // 15 s without a pause: noise, not a rider
  }
  _noise(lv) {
    this.rec.discard(); this.voiceAt = 0; this.loudMs = 0; this.floor = Math.max(this.floor, lv);
    this.state = this._settle(); this.noisyRuns++; this.restartTake();
    this.cb.onState?.(this.state); this.cb.onNoise?.(this.noisyRuns); this.cb.onSettle?.();
    if (this.noisyRuns >= 2) this.disable("noisy");
  }
}
const audioExt = t => t.includes("mp4") ? "m4a" : t.includes("ogg") ? "ogg" : "webm";

// ---------------------------------------------------------------- playback
// Every playback is tagged with a turn id. stop() is immediate; play() for a turn
// that is no longer current is dropped (a late reply never talks over a correction).
class Player {
  constructor() { this.ctx = null; this.src = null; this.turn = null; this.onstate = null; this.gen = 0; }
  unlock() {  // inside a tap (iOS needs this, BUG-008)
    try {
      this.ctx = audioCtx();
      const s = this.ctx.createBufferSource(); s.buffer = this.ctx.createBuffer(1, 1, 22050); s.connect(this.ctx.destination); s.start(0);
    } catch { }
  }
  get playing() { return !!this.src; }
  stop() {
    this.gen++;                                    // a play() still decoding will not start
    const was = !!this.src;
    try { this.src?.stop(); } catch { }
    this.src = null; this.turn = null;
    if (was) this.onstate?.("stopped");
    return was;
  }
  async play(bytes, turnId, isCurrent) {
    this.stop();
    const gen = this.gen;
    if (!bytes) return false;
    try {
      if (!this.ctx) this.unlock();
      if (this.ctx.state === "suspended") await this.ctx.resume();
      const buf = await this.ctx.decodeAudioData(bytes.slice(0));
      if (gen !== this.gen || (isCurrent && !isCurrent(turnId))) return false;     // superseded while decoding
      const src = this.ctx.createBufferSource();
      src.buffer = buf; src.connect(this.ctx.destination);
      src.onended = () => { if (this.src === src) { this.src = null; this.turn = null; this.onstate?.("ended"); } };
      src.start(0);
      this.src = src; this.turn = turnId;
      this.onstate?.("playing", performance.now(), buf.duration);
      return true;
    } catch { this.onstate?.("failed"); return false; }
  }
}
function b64bytes(b64) {
  const bin = atob(b64); const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
}

// ---------------------------------------------------------------- offline at the station (B5)
// The same choice the server makes when a rider taps a place (resolver.outgoing), made on
// the phone from the step pack fetched while there was signal. Only the customer's saved
// steps are in the pack, so nothing here can invent a direction.
function minutesOf(hhmm) { const m = /^(\d\d):(\d\d)$/.exec(hhmm || ""); return m ? +m[1] * 60 + +m[2] : null; }
function closedAt(closed, nowMin) {
  if (!closed || nowMin == null) return false;
  const a = minutesOf(closed.from), b = minutesOf(closed.to);
  if (a == null || b == null || a === b) return false;
  return a < b ? nowMin >= a && nowMin < b : nowMin >= a || nowMin < b;
}
// lids: the landmark ids behind the tapped place (two ids = two shops with that name).
// Returns {kind:"step", step, closedStep} | {kind:"ambiguous"} | {kind:"closed", closedStep} | {kind:"none"}
function pickOfflineStep(pack, lids, nowMin, blocked = []) {
  if (!pack || !pack.steps || !lids || !lids.length) return { kind: "none" };
  const known = new Set((pack.landmarks || []).map(l => l.id));
  const ids = lids.filter(id => known.has(id));
  if (ids.length > 1) return { kind: "ambiguous" };
  if (!ids.length) return { kind: "none" };
  const lid = ids[0], out = pack.steps.filter(s => s.from === lid);
  const shut = new Set(out.filter(s => closedAt(s.closed, nowMin)).map(s => s.id));
  const no = new Set([...blocked, ...shut]);
  const primary = out.find(s => !s.alternate_for && !no.has(s.id));
  const closedStep = out.find(s => !s.alternate_for && shut.has(s.id)) || null;
  if (primary) return { kind: "step", step: primary, closedStep: null };
  const alt = out.find(s => s.alternate_for && !no.has(s.id));
  if (alt) return { kind: "step", step: alt, closedStep };
  return closedStep ? { kind: "closed", closedStep } : { kind: "none" };
}
