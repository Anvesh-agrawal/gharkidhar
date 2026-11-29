// Shared browser helpers: API calls, GPS (real + demo), mic recording,
// audio playback with fallback, photo compression, map markers.
"use strict";

const MUMBAI = [19.0760, 72.8777];
const MIC_SVG = '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 14a3 3 0 0 0 3-3V5a3 3 0 1 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.92V21h2v-3.08A7 7 0 0 0 19 11h-2z"/></svg>';
const STOP_SVG = '<svg viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>';

function $(sel, root = document) { return root.querySelector(sel); }
function esc(s) { return String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

function toast(msg, ms = 2800) {
  const t = document.createElement("div");
  t.className = "toast"; t.textContent = msg;
  document.body.appendChild(t);
  setTimeout(() => t.remove(), ms);
}

async function api(path, { method = "GET", json, form, headers = {} } = {}) {
  const opts = { method, headers: { ...headers } };
  if (json !== undefined) { opts.body = JSON.stringify(json); opts.headers["Content-Type"] = "application/json"; }
  if (form) opts.body = form;
  const r = await fetch(path, opts);
  if (r.status === 204) return null;
  let data = null;
  try { data = await r.json(); } catch { /* non-JSON */ }
  if (!r.ok) {
    const d = data && data.detail;
    const msg = typeof d === "string" ? d : Array.isArray(d) ? d.map(x => x.msg).join(", ") : `Error ${r.status}`;
    throw new Error(msg);
  }
  return data;
}

let APP_CONFIG = { fake_gps: true, tts: "elevenlabs" };
async function loadConfig() {
  try { APP_CONFIG = await api("/api/config"); } catch { /* keep defaults */ }
  return APP_CONFIG;
}

// ---------------------------------------------------------------- GPS
// Real GPS via watchPosition, or "demo" mode where tapping the map moves you.
class Locator {
  constructor(onChange) {
    this.onChange = onChange;
    this.pos = null;           // {lat, lng, accuracy, demo}
    this.mode = "real";        // "real" | "demo"
    this.watchId = null;
    this.error = null;
    this.demoStart = null;     // [lat, lng] where demo mode begins (BUG-009)
  }
  start() {
    if (this.mode !== "real") return;
    if (!("geolocation" in navigator) || !window.isSecureContext) {
      // BUG-007: phones block GPS on plain http:// (except localhost). Fall back to demo mode.
      this.error = window.isSecureContext ? "GPS not supported" : "GPS needs https:// — using demo GPS";
      this.setMode("demo");
      return;
    }
    this.watchId = navigator.geolocation.watchPosition(
      p => { if (this.mode === "real") { this.error = null; this.set(p.coords.latitude, p.coords.longitude, p.coords.accuracy, false); } },
      e => { this.error = e.code === 1 ? "Location permission denied — using demo GPS" : "GPS unavailable"; if (e.code === 1 && APP_CONFIG.fake_gps) this.setMode("demo"); else this.onChange(this); },
      { enableHighAccuracy: true, maximumAge: 3000, timeout: 15000 }
    );
  }
  stop() { if (this.watchId != null) navigator.geolocation.clearWatch(this.watchId); this.watchId = null; }
  setMode(m) {
    this.mode = m;
    if (m === "demo") {
      this.stop();
      const start = this.demoStart || MUMBAI;
      if (!this.pos) this.set(start[0], start[1], 5, true); else { this.pos.demo = true; this.onChange(this); }
    }
    else { this.pos = null; this.start(); this.onChange(this); }
  }
  set(lat, lng, accuracy = 5, demo = this.mode === "demo") {
    this.pos = { lat, lng, accuracy, demo };
    this.onChange(this);
  }
  label() {
    if (this.mode === "demo") return { cls: "warn", text: "Demo GPS · tap map to move" };
    if (!this.pos) return { cls: "", text: this.error || "Finding GPS…" };
    const a = Math.round(this.pos.accuracy || 0);
    return { cls: a <= 25 ? "ok" : "warn", text: `GPS ±${a} m` };
  }
}

// ---------------------------------------------------------------- recording
// Tap to start, tap to stop (more reliable on phones than press-and-hold).
class Recorder {
  // keepWarm: keep the mic open between recordings. The first getUserMedia() on a
  // phone takes ~0.3-1 s; if the user starts talking immediately, the first word
  // is lost ("Riddhi Siddhi" -> "दिसिद्धि", BUG-014). A warm mic starts instantly.
  constructor({ keepWarm = false } = {}) {
    this.keepWarm = keepWarm; this.rec = null; this.chunks = []; this.stream = null; this.started = 0;
    if (keepWarm) {
      const release = () => this.release();
      window.addEventListener("pagehide", release);
      document.addEventListener("visibilitychange", () => { if (document.hidden && !this.active) release(); });
    }
  }
  get active() { return !!this.rec && this.rec.state === "recording"; }
  _live() { return this.stream && this.stream.getAudioTracks().some(t => t.readyState === "live"); }
  async start() {
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("Mic not available (needs https:// or localhost)");
    if (!this._live()) {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    }
    // BUG-004: Safari can't record webm; pick the first type this browser supports.
    const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
    const mimeType = types.find(t => window.MediaRecorder && MediaRecorder.isTypeSupported(t));
    this.rec = new MediaRecorder(this.stream, mimeType ? { mimeType } : undefined);
    this.chunks = [];
    this.rec.ondataavailable = e => e.data.size && this.chunks.push(e.data);
    // Resolve only when the recorder is actually capturing, so the UI says
    // "speak now" at the right moment.
    await new Promise(res => { this.rec.onstart = res; this.rec.start(); setTimeout(res, 400); });
    this.started = Date.now();
  }
  stop() {
    return new Promise(resolve => {
      if (!this.rec) return resolve(null);
      this.rec.onstop = () => {
        if (!this.keepWarm) this.release();
        const type = (this.rec.mimeType || "audio/webm");
        const blob = new Blob(this.chunks, { type });
        const ms = Date.now() - this.started;
        this.rec = null;
        resolve({ blob, type, ms });
      };
      this.rec.stop();
    });
  }
  release() { try { this.stream?.getTracks().forEach(t => t.stop()); } catch {} this.stream = null; }
  cancel() { try { this.rec?.stop(); } catch {} this.rec = null; this.release(); }
}

function audioExt(type) {
  if (type.includes("mp4")) return "m4a";
  if (type.includes("ogg")) return "ogg";
  return "webm";
}

// ---------------------------------------------------------------- playback
// BUG-008: iOS Safari blocks audio that starts after an `await` (i.e. not directly
// inside the tap). Fix: create/resume one AudioContext inside the first tap, then
// play every reply through it — an unlocked context can play at any time later.
let actx = null, currentSrc = null;
function unlockAudio() {
  try {
    actx = actx || new (window.AudioContext || window.webkitAudioContext)();
    if (actx.state === "suspended") actx.resume();
    const s = actx.createBufferSource();
    s.buffer = actx.createBuffer(1, 1, 22050);
    s.connect(actx.destination); s.start(0);
  } catch { /* no Web Audio: browser voice fallback still works */ }
}

function stopAudio() {
  try { currentSrc?.stop(); } catch {}
  currentSrc = null;
  if ("speechSynthesis" in window) speechSynthesis.cancel();
}

function speakBrowser(text) {
  if (!("speechSynthesis" in window) || !text) return false;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "hi-IN";
  const v = speechSynthesis.getVoices().find(v => v.lang && v.lang.toLowerCase().startsWith("hi"));
  if (v) u.voice = v;
  u.rate = 0.95;
  speechSynthesis.speak(u);
  return true;
}

async function playBytes(arrayBuffer, fallbackText) {
  try {
    if (!actx) unlockAudio();
    if (actx.state === "suspended") await actx.resume();
    stopAudio();
    const buf = await actx.decodeAudioData(arrayBuffer);
    const src = actx.createBufferSource();
    src.buffer = buf; src.connect(actx.destination); src.start(0);
    currentSrc = src;
    return true;
  } catch {
    return speakBrowser(fallbackText);
  }
}

function playB64(b64, fallbackText) {
  if (!b64) return speakBrowser(fallbackText);
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return playBytes(bytes.buffer, fallbackText);
}

async function playStepAudio(code, step) {
  // 204 = server voice unavailable (free credits used up / disabled) -> browser voice
  try {
    const r = await fetch(`/api/routes/${code}/steps/${step.id}/audio`);
    if (r.status === 200) return playBytes(await r.arrayBuffer(), step.instruction_hi);
  } catch {}
  return speakBrowser(step.instruction_hi || step.instruction_display);
}

// ---------------------------------------------------------------- photos
// Phone photos are 3-8 MB; shrink to ~1280px JPEG (~200 KB) before upload.
async function compressImage(file, maxSide = 1280, quality = 0.8) {
  try {
    const bmp = await createImageBitmap(file, { imageOrientation: "from-image" });
    const scale = Math.min(1, maxSide / Math.max(bmp.width, bmp.height));
    const c = document.createElement("canvas");
    c.width = Math.round(bmp.width * scale); c.height = Math.round(bmp.height * scale);
    c.getContext("2d").drawImage(bmp, 0, 0, c.width, c.height);
    const blob = await new Promise(r => c.toBlob(r, "image/jpeg", quality));
    return blob || file;
  } catch { return file; }
}

// ---------------------------------------------------------------- map
function makeMap(el, center = MUMBAI, zoom = 17) {
  const map = L.map(el, { zoomControl: true, attributionControl: true }).setView(center, zoom);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: "© OpenStreetMap",
  }).addTo(map);
  return map;
}
function numIcon(n, dest = false) {
  return L.divIcon({ className: "", html: `<div class="marker-num ${dest ? "dest" : ""}">${dest ? "🏠" : n}</div>`, iconSize: [26, 26], iconAnchor: [13, 13] });
}
const meIcon = () => L.divIcon({ className: "", html: '<div class="marker-me"></div>', iconSize: [18, 18], iconAnchor: [9, 9] });

function drawRoute(map, layer, steps, { activeStep = null } = {}) {
  layer.clearLayers();
  const pts = steps.filter(s => s.lat != null).map(s => [s.lat, s.lng]);
  if (pts.length > 1) L.polyline(pts, { color: "#e2572b", weight: 5, opacity: .8, dashArray: "8 6" }).addTo(layer);
  let i = 0;
  steps.forEach((s, idx) => {
    if (s.lat == null) return;
    const last = idx === steps.length - 1 && steps.length > 1;
    const m = L.marker([s.lat, s.lng], { icon: numIcon(idx + 1, last), zIndexOffset: activeStep === idx + 1 ? 1000 : 0 }).addTo(layer);
    m.bindPopup(`<b>${idx + 1}.</b> ${esc(s.instruction_hi || s.raw_text)}<br><small>${esc(s.instruction_display || "")}</small>`);
    i++;
  });
  return pts;
}

function setChip(el, { cls, text }) {
  el.className = "chip " + (cls || "");
  el.innerHTML = `<span class="dot"></span>${esc(text)}`;
}
