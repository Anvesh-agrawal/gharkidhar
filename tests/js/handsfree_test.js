// Offline test of the hands-free state machine (static/gk/gk.js HandsFree), with a
// fake microphone and a fake clock. Run: node tests/js/handsfree_test.js
"use strict";
const fs = require("fs"), vm = require("vm"), path = require("path"), assert = require("assert");

let T = 1000, LV = 0.001;
const ctx = { performance: { now: () => T }, setInterval: () => 1, clearInterval: () => { }, setTimeout, clearTimeout, console,
  addEventListener: () => { }, location: { hash: "", reload() { } }, navigator: {}, window: {} };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, "../../static/gk/gk.js"), "utf8") + "\n;globalThis.HandsFree = HandsFree;", ctx);

function fakeRec() {
  const r = {
    take: null, released: 0, opened: 0, openGate: null,
    async open() { r.opened++; if (r.openGate) await r.openGate; },
    level: () => LV,
    async newTake() { return { t0: T }; },
    discard(t) { if (!t) r.take = null; },
    release() { r.released++; r.take = null; },
    async finish(take) { return { ms: 1200, blob: null, stoppedAt: T }; },
  };
  return r;
}
function make() {
  const ev = { utter: 0, barge: 0, off: [], noise: 0, settle: 0, states: [] };
  const rec = fakeRec();
  const hf = new ctx.HandsFree(rec, {
    onState: s => ev.states.push(s), onBargeIn: () => ev.barge++, onUtterance: () => ev.utter++,
    onNoise: () => ev.noise++, onOff: r => ev.off.push(r), onSettle: () => ev.settle++, isPlaying: () => false,
  });
  return { hf, rec, ev };
}
const flush = () => new Promise(r => setImmediate(r));
async function armed() { const m = make(); await m.hf.enable(); await run(m.hf, 700, 0.001); return m; }
async function run(hf, ms, level) {
  LV = level;
  for (let t = 0; t < ms; t += 50) { T += 50; hf.tick(); await flush(); }
}
const tests = {
  async "speech then silence sends once and waits for the reply"() {
    const { hf, ev } = await armed(); assert.equal(hf.state, "armed");
    await run(hf, 600, 0.2); assert.equal(hf.state, "voice");
    await run(hf, 1100, 0.001);
    assert.equal(ev.utter, 1); assert.equal(hf.state, "busy"); assert.equal(hf.waiting, true);
    hf.replyArrived(); assert.equal(hf.state, "armed"); assert.equal(hf.waiting, false);
  },
  async "a short bump does not send"() {
    const { hf, ev } = await armed();
    await run(hf, 300, 0.2); await run(hf, 1200, 0.001);
    assert.equal(ev.utter, 0); assert.equal(hf.state, "armed");
  },
  async "a new utterance while a reply is on its way supersedes it"() {
    const { hf, ev } = await armed();
    await run(hf, 600, 0.2); await run(hf, 1100, 0.001); assert.equal(hf.state, "busy");
    await run(hf, 600, 0.2);
    assert.equal(ev.barge, 0); assert.equal(hf.state, "voice");          // only held, not dropped yet
    await run(hf, 1100, 0.001);
    assert.equal(ev.barge, 1); assert.equal(ev.utter, 2); assert.equal(hf.waiting, true);
  },
  async "a horn while a reply is on its way keeps that reply"() {
    const { hf, ev } = await armed();
    await run(hf, 600, 0.2); await run(hf, 1100, 0.001);
    await run(hf, 300, 0.2); await run(hf, 1100, 0.001);
    assert.equal(ev.barge, 0); assert.equal(ev.settle, 1); assert.equal(hf.state, "busy"); assert.equal(hf.waiting, true);
  },
  async "switching off while the rider talks releases a held reply"() {
    const { hf, ev } = await armed();
    await run(hf, 600, 0.2); await run(hf, 1100, 0.001);
    await run(hf, 500, 0.2); assert.equal(hf.state, "voice");
    hf.disable("hidden");
    assert.equal(ev.settle, 1); assert.equal(ev.barge, 0);
  },
  async "noise heard while arming becomes the floor, not speech"() {
    const { hf, ev } = make(); await hf.enable();
    await run(hf, 700, 0.03);                 // a busy road when hands-free is switched on
    await run(hf, 3000, 0.03);
    assert.equal(ev.noise, 0); assert.equal(hf.state, "armed");
  },
  async "a good utterance resets the noise count"() {
    const { hf, ev } = await armed();
    await run(hf, 16000, 0.2); assert.equal(ev.noise, 1);
    await run(hf, 3000, 0.001);
    for (let i = 0; i < 4; i++) { await run(hf, 400, 0.25); await run(hf, 200, 0.05); }
    await run(hf, 1200, 0.002); assert.equal(ev.utter, 1);
    hf.replyArrived(); await run(hf, 3000, 0.001);
    await run(hf, 16000, 0.2);
    assert.equal(hf.on, true);                // one more noise run is not "too noisy" any more
  },
  async "a reply that never comes back does not leave it stuck"() {
    const { hf } = await armed();
    await run(hf, 600, 0.2); await run(hf, 1100, 0.001); assert.equal(hf.state, "busy");
    await run(hf, 31000, 0.001);
    assert.equal(hf.state, "armed"); assert.equal(hf.waiting, false);
  },
  async "two minutes of nothing switches it off and frees the mic"() {
    const { hf, rec, ev } = await armed();
    await run(hf, 121000, 0.001);
    assert.deepEqual(ev.off, ["idle"]); assert.equal(hf.on, false); assert.ok(rec.released >= 1);
  },
  async "15 s of sound without a pause is noise; twice switches it off"() {
    const { hf, ev } = await armed();
    await run(hf, 16000, 0.2); assert.equal(ev.noise, 1); assert.equal(ev.utter, 0);
    await run(hf, 1000, 0.001);
    await run(hf, 16000, 0.2);
    assert.equal(ev.noise, 2); assert.deepEqual(ev.off, ["noisy"]); assert.equal(hf.on, false);
  },
  async "a steady hum is never sent once the noise floor catches up"() {
    const { hf, ev } = await armed();
    await run(hf, 12000, 0.08);
    assert.equal(ev.utter, 0); assert.equal(ev.noise, 1);
  },
  async "speech that varies, then real silence, is sent"() {
    const { hf, ev } = await armed();
    for (let i = 0; i < 6; i++) { await run(hf, 400, 0.25); await run(hf, 200, 0.05); }
    await run(hf, 1200, 0.002);
    assert.equal(ev.utter, 1); assert.equal(ev.noise, 0);
  },
  async "switching off during the permission prompt sticks"() {
    const { hf, rec } = make();
    let open; rec.openGate = new Promise(r => open = r);
    const p = hf.enable(); hf.disable("user"); open(); await p;
    assert.equal(hf.on, false); assert.ok(rec.released >= 1);
  },
};
(async () => {
  let failed = 0;
  for (const [name, fn] of Object.entries(tests)) {
    try { await fn(); console.log("ok  ", name); }
    catch (e) { failed++; console.log("FAIL", name, "\n     ", e.message); }
  }
  process.exit(failed ? 1 : 0);
})();
