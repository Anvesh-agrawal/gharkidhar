// Turn arrows (static/gk/gk.js turnArrows) come only from the step's own words.
// Run: node tests/js/arrows_test.js
"use strict";
const fs = require("fs"), vm = require("vm"), path = require("path"), assert = require("assert");
const ctx = { performance: { now: () => 0 }, setInterval: () => 1, clearInterval() { }, setTimeout, clearTimeout, console,
  addEventListener() { }, location: { hash: "", reload() { } }, navigator: {}, window: {} };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, "../../static/gk/gk.js"), "utf8") + "\n;globalThis.ta = turnArrows;", ctx);
const ta = t => Array.from(ctx.ta(t));
const cases = [
  // the demo steps, in each language the rider can pick
  ["Station Road flyover se west side aao.", []],
  ["West Gate ke bahar Amul hai.", []],
  ["Amul ki taraf muh karke khade ho. Left wali gali mein chautha ghar mera hai.", []],   // face Amul first: no arrow
  ["Left च्या गल्लीत तिसरे घर माझे आहे.", []],
  ["My house is the third house in the lane on the left.", []],
  ["Bus Depot se Market gali mein ghuso, pehla right lo, Shiv Mandir dikhega.", ["right"]],
  ["Bus Depot पासून Market गल्लीत शिरा, पहिला right घ्या, Shiv Mandir दिसेल.", ["right"]],
  ["From the Bus Depot go into Market lane, take the first right, and you'll see Shiv Mandir.", ["right"]],
  ["Market gali band ho toh Depot ke peeche wali service road se seedha aao, Shiv Mandir left mein aayega.", ["straight"]],
  ["Market गल्ली बंद असेल तर Depot च्या मागच्या service road ने सरळ या, Shiv Mandir left ला येईल.", ["straight"]],
  ["If Market lane is closed, come straight along the service road behind the Depot; Shiv Mandir will be on your left.", []],
  ["Apollo Medical se road cross mat karo, isi side pe aage chalo, Shiv Mandir aayega.", []],
  ["Saamne wali peeli building Shanti Niwas hai, doosri manzil, room 12. Gate pe watchman ko Shanti Niwas bolo, seedhi chadh ke doosri manzil pe left mat mudna, seedha aakhri darwaza.", []],
  ["जिना चढून दुसऱ्या मजल्यावर left ला वळू नका, सरळ शेवटच्या दरवाज्यापर्यंत जा.", []],
  ["climb to the second floor, don't turn left, go straight to the last door.", []],
  ["School wale Apollo Medical se ulta mud ke 50 kadam, Shiv Mandir.", ["uturn"]],
  ["School जवळच्या Apollo Medical पासून मागे वळून 50 पावलं, Shiv Mandir.", ["uturn"]],
  ["From the Apollo Medical by the school, turn back and walk 50 steps to Shiv Mandir.", ["uturn"]],
  // more phrasings
  ["Pehle left, phir right, phir seedha.", []],
  ["Seedhe haath pe mudo", []],
  ["Dukaan right side pe hai, aap seedha aao", []],
  ["Lift se teesri manzil", []],
  ["Right? Haan, wahi gali.", []],
  ["Amul is right in front of the West Gate.", []],
  ["My house is right there, the blue door.", []],
  ["Turn right at the signal, then straight.", []],
  ["Take the first right after Amul.", ["right"]],
  ["Signal pe right lo, Amul right in front hoga.", ["right"]],
  ["We meet every day at the gate.", []],
  ["Today the lane is busy.", []],
  ["बाएं मुड़ो फिर सीधे", []],
  ["दाएं नहीं, बाएं मुड़ो", []],
  // reviewer: any "not / avoid / instead" in the step = no arrows at all
  ["Don't take the left, go straight.", []],
  ["Left wali gali mein mat jaana, seedha chalo.", []],
  ["डावीकडे नाही, उजवीकडे वळा.", []],
  ["डावीकडे वळायचं नाही, सरळ जा.", []],
  ["बाएं ना मुड़ें, सीधे जाएं", []],
  ["Instead of turning left, go right", []],
  ["Left ki jagah right lo", []],
  ["Avoid the left lane, take the right", []],
  ["the left one is wrong, take the right", []],
  ["Amul ke baad ulta mudna, 20 kadam", ["uturn"]],
  ["Gate no 2 se andar aao", []],
  // "face X first" in the text itself: no arrows
  ["Amul ki taraf muh karke left wali gali mein aao.", []],
  ["Stand facing Amul. Take the lane on your left, third house.", []],
  ["Amul कडे तोंड करून उभे राहा. डावीकडच्या गल्लीत तिसरं घर.", []],
  ["Amul की तरफ़ मुँह करके खड़े हो। बाएँ वाली गली में तीसरा घर।", []],
  ["Mandir ki taraf peeth karke khade ho, right wali gali", []],
  // reviewer, round 3: a side or a turn back anywhere = no arrows; a direction needs a turn verb next to it
  ["Bayen haath pe Amul, daayein mudo", []],
  ["उजव्या हाताला दुकान आहे, सरळ जा", []],
  ["बाएँ हाथ पर मंदिर है, सीधे चलो", []],
  ["Keep Amul on your left and go straight", []],
  ["Amul ko left pe rakh ke seedha chalo", []],
  ["Station se bahar aake left. Right side mein Amul dikhega.", []],
  ["Peeche mud ke left", []],
  ["Amul se left lo, phir seedha chalo", ["left", "straight"]],
  ["पहला राइट लो", ["right"]],
  // reviewer, round 4: coming back / reversing first, or a turn the arrows would leave out = none
  ["Wapas aake left lo", []],
  ["come back and turn left", []],
  ["Back out and go left", []],
  ["Reverse and take right", []],
  ["Pehle right lo phir left", []],
  ["U-turn lo phir left", []],
  ["left lo, right lo, left lo, right lo", []],
  ["turn around and go left", ["uturn", "left"]],
  // reviewer, round 5: either/or and time-dependent steps = none
  ["Gate band ho toh left lo, warna right lo", []],
  ["Raat ko left lo, din mein right lo", []],
  ["take right if Amul is open, otherwise take left", []],
  ["left lo ya right lo, dono chalega", []],
  ["बाएं या दाएं मुड़ो", []],
  ["सरळ या.", ["straight"]],
  ["School जवळच्या Apollo Medical पासून मागे वळून 50 पावलं, Shiv Mandir.", ["uturn"]],
  ["", []],
];
for (const [t, want] of cases) assert.deepStrictEqual(ta(t), want, t);
console.log(`arrows: ${cases.length} cases ok`);
