// Offline step choice (static/gk/gk.js pickOfflineStep) must match the server's choice.
// Run: node tests/js/offline_test.js
"use strict";
const fs = require("fs"), vm = require("vm"), path = require("path"), assert = require("assert");
const ctx = { performance: { now: () => 0 }, setInterval: () => 1, clearInterval() { }, setTimeout, clearTimeout, console,
  addEventListener() { }, location: { hash: "", reload() { } }, navigator: {}, window: {} };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, "../../static/gk/gk.js"), "utf8") + "\n;globalThis.pick = pickOfflineStep;", ctx);
const pick = ctx.pick;

// The second demo order, as /pack returns it (words shortened).
const pack = {
  landmarks: [{ id: "l1", name: "Kalyani Pada Bus Depot" }, { id: "l2", name: "Apollo Medical" }, { id: "l3", name: "Shiv Mandir" }, { id: "l4", name: "Apollo Medical" }],
  steps: [
    { id: "s1", from: "l1", to: "l3", alternate_for: null, closed: { from: "23:00", to: "06:00" }, display: "Market gali" },
    { id: "s5", from: "l1", to: "l3", alternate_for: "s1", closed: null, display: "service road" },
    { id: "s2", from: "l2", to: "l3", alternate_for: null, closed: null, display: "road cross mat karo" },
    { id: "s3", from: "l3", to: "home", alternate_for: null, closed: null, display: "seedhi" },
    { id: "s4", from: "l4", to: "l3", alternate_for: null, closed: null, display: "ulta mud" },
  ],
};
const NOON = 12 * 60, NIGHT = 23 * 60 + 30;
let r;

r = pick(pack, ["l1"], NOON);           assert.strictEqual(r.kind, "step"); assert.strictEqual(r.step.id, "s1");
r = pick(pack, ["l1"], NIGHT);          assert.strictEqual(r.step.id, "s5"); assert.strictEqual(r.closedStep.id, "s1");
r = pick(pack, ["l1"], 3 * 60);         assert.strictEqual(r.step.id, "s5");          // past midnight, still closed
r = pick(pack, ["l1"], 6 * 60);         assert.strictEqual(r.step.id, "s1");          // reopens at 6:00
r = pick(pack, ["l1"], NOON, ["s1"]);   assert.strictEqual(r.step.id, "s5");          // rider said Market gali is blocked
r = pick(pack, ["l1"], NOON, ["s1", "s5"]); assert.strictEqual(r.kind, "none");
r = pick(pack, ["l2", "l4"], NOON);     assert.strictEqual(r.kind, "ambiguous");      // two Apollo Medicals: never guess
r = pick(pack, ["l3"], NOON);           assert.strictEqual(r.step.id, "s3");
r = pick(pack, ["l9"], NOON);           assert.strictEqual(r.kind, "none");           // not in this order's route
r = pick(null, ["l1"], NOON);           assert.strictEqual(r.kind, "none");
r = pick(pack, [], NOON);               assert.strictEqual(r.kind, "none");

// A closed step with no other way: say it's closed, don't send the rider down it.
const lone = { landmarks: [{ id: "a", name: "Gate" }], steps: [{ id: "x", from: "a", to: "home", alternate_for: null, closed: { from: "22:00", to: "05:00" } }] };
r = pick(lone, ["a"], 23 * 60);         assert.strictEqual(r.kind, "closed"); assert.strictEqual(r.closedStep.id, "x");
r = pick(lone, ["a"], 12 * 60);         assert.strictEqual(r.step.id, "x");
// A place the customer marked closed is not in the pack's landmarks: no step from it.
const gone = { landmarks: [{ id: "b", name: "Other" }], steps: [{ id: "y", from: "a", to: "home", alternate_for: null, closed: null }] };
r = pick(gone, ["a"], NOON);            assert.strictEqual(r.kind, "none");
console.log("offline step choice: all checks passed");
