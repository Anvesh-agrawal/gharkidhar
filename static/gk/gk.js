// GharKidhar shared browser code: scoped API calls, push-to-talk recording,
// turn-tagged playback that can be stopped instantly.
"use strict";

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const isDeva = s => /[ऀ-ॿ]/.test(s || "");
const ICON = {
  mic: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 14a3 3 0 0 0 3-3V5a3 3 0 1 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z"/></svg>',
  stop: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><rect fill="currentColor" x="6" y="6" width="12" height="12" rx="2"/></svg>',
  play: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M8 5v14l11-7z"/></svg>',
  keyboard: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M20 5H4a2 2 0 0 0-2 2v10a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2zM11 8h2v2h-2zm0 3h2v2h-2zM8 8h2v2H8zm0 3h2v2H8zM5 11h2v2H5zm0-3h2v2H5zm11 8H8v-2h8zm0-3h-2v-2h2zm0-3h-2V8h2zm3 3h-2v-2h2zm0-3h-2V8h2z"/></svg>',
  phone: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2a1 1 0 0 1 1-.25 11.4 11.4 0 0 0 3.6.57 1 1 0 0 1 1 1V20a1 1 0 0 1-1 1A17 17 0 0 1 3 4a1 1 0 0 1 1-1h3.5a1 1 0 0 1 1 1c0 1.25.2 2.45.57 3.6a1 1 0 0 1-.25 1z"/></svg>',
  edit: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M3 17.25V21h3.75L17.8 9.94l-3.75-3.75zM20.7 7.04a1 1 0 0 0 0-1.41l-2.34-2.34a1 1 0 0 0-1.41 0l-1.83 1.83 3.75 3.75z"/></svg>',
  trash: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M6 19a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7H6zM19 4h-3.5l-1-1h-5l-1 1H5v2h14z"/></svg>',
  home: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M10 20v-6h4v6h5v-8h3L12 3 2 12h3v8z"/></svg>',
  check: '<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M9 16.2 4.8 12l-1.4 1.4L9 19 21 7l-1.4-1.4z"/></svg>',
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

// ---------------------------------------------------------------- recording
// One utterance per press: tap to start, tap to finish. Keeps the mic warm between
// turns so the first word isn't clipped (BUG-014).
class Recorder {
  constructor() { this.rec = null; this.stream = null; this.chunks = []; this.started = 0; this.onlevel = null; }
  get active() { return !!this.rec && this.rec.state === "recording"; }
  static supported() { return !!(navigator.mediaDevices?.getUserMedia && window.MediaRecorder); }
  async start() {
    if (!Recorder.supported()) throw Object.assign(new Error("This browser can't record audio here."), { kind: "unsupported" });
    const live = this.stream && this.stream.getAudioTracks().some(t => t.readyState === "live");
    if (!live) {
      try { this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } }); }
      catch (e) {
        const kind = e.name === "NotAllowedError" || e.name === "SecurityError" ? "denied" : e.name === "NotFoundError" ? "nomic" : "error";
        throw Object.assign(new Error(e.message), { kind });
      }
    }
    const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
    const mimeType = types.find(t => MediaRecorder.isTypeSupported(t));
    this.rec = new MediaRecorder(this.stream, mimeType ? { mimeType } : undefined);
    this.chunks = [];
    this.rec.ondataavailable = e => e.data.size && this.chunks.push(e.data);
    await new Promise(res => { this.rec.onstart = res; this.rec.start(); setTimeout(res, 400); });
    this.started = performance.now();
    this._meter();
  }
  _meter() {
    // Real input level (drives the listening indicator; no fake animation).
    try {
      this.actx = this.actx || new (window.AudioContext || window.webkitAudioContext)();
      const src = this.actx.createMediaStreamSource(this.stream);
      const an = this.actx.createAnalyser(); an.fftSize = 512; src.connect(an);
      const buf = new Uint8Array(an.fftSize);
      const tick = () => {
        if (!this.active) { this.onlevel?.(0); return; }
        an.getByteTimeDomainData(buf);
        let m = 0; for (const v of buf) m = Math.max(m, Math.abs(v - 128));
        this.onlevel?.(Math.min(1, m / 64));
        requestAnimationFrame(tick);
      };
      tick();
    } catch { }
  }
  stop() {
    return new Promise(resolve => {
      if (!this.rec) return resolve(null);
      const rec = this.rec;
      rec.onstop = () => {
        const type = rec.mimeType || "audio/webm";
        resolve({ blob: new Blob(this.chunks, { type }), type, ms: Math.round(performance.now() - this.started), stoppedAt: performance.now() });
      };
      this.rec = null; rec.stop();
    });
  }
  release() { try { this.stream?.getTracks().forEach(t => t.stop()); } catch { } this.stream = null; }
}
const audioExt = t => t.includes("mp4") ? "m4a" : t.includes("ogg") ? "ogg" : "webm";

// ---------------------------------------------------------------- playback
// Every playback is tagged with a turn id. stop() is immediate; play() for a turn
// that is no longer current is dropped (a late reply never talks over a correction).
class Player {
  constructor() { this.ctx = null; this.src = null; this.turn = null; this.onstate = null; }
  unlock() {  // inside a tap (iOS needs this, BUG-008)
    try {
      this.ctx = this.ctx || new (window.AudioContext || window.webkitAudioContext)();
      if (this.ctx.state === "suspended") this.ctx.resume();
      const s = this.ctx.createBufferSource(); s.buffer = this.ctx.createBuffer(1, 1, 22050); s.connect(this.ctx.destination); s.start(0);
    } catch { }
  }
  get playing() { return !!this.src; }
  stop() {
    const was = !!this.src;
    try { this.src?.stop(); } catch { }
    this.src = null; this.turn = null;
    if (was) this.onstate?.("stopped");
    return was;
  }
  async play(bytes, turnId, isCurrent) {
    this.stop();
    if (!bytes) return false;
    try {
      if (!this.ctx) this.unlock();
      if (this.ctx.state === "suspended") await this.ctx.resume();
      const buf = await this.ctx.decodeAudioData(bytes.slice(0));
      if (isCurrent && !isCurrent(turnId)) return false;     // superseded while decoding
      const src = this.ctx.createBufferSource();
      src.buffer = buf; src.connect(this.ctx.destination);
      src.onended = () => { if (this.src === src) { this.src = null; this.turn = null; this.onstate?.("ended"); } };
      src.start(0);
      this.src = src; this.turn = turnId;
      this.onstate?.("playing", performance.now());
      return true;
    } catch { this.onstate?.("failed"); return false; }
  }
}
function b64bytes(b64) {
  const bin = atob(b64); const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out.buffer;
}
