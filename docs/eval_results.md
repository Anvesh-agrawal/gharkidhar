# Rider sentence set: wrong directions

Run 12 Dec 2026 on 216 hand-written rider sentences (142 in the Groq run; 74 added after it from the reviewer's attacks) (`tests/eval/rider_set.json`): Hindi, Marathi, English and mixed; corrections, filler words, places from the other order, closed shops, blocked ways and trick attempts.

**Wrong step** = the rider was given a direction that isn't the right one. **Asked instead** = it asked a question when it could have answered: slower, never dangerous.

## Built-in rules only (no AI, free)

| Sentences | Right | Asked instead (safe) | **Wrong step** | Right % |
|---|---|---|---|---|
| 216 | 216 | 0 | **0** | 100.0 |

Not right:

_None._

## Groq model + rules, 40 sentences

Model `openai/gpt-oss-120b`, 44677 tokens in all. The sentences where the model matters most were picked first.

| Sentences | Right | Asked instead (safe) | **Wrong step** | Right % |
|---|---|---|---|---|
| 40 | 39 | 0 | **1** | 97.5 |

Same sentences, rules only:

| Sentences | Right | Asked instead (safe) | **Wrong step** | Right % |
|---|---|---|---|---|
| 40 | 40 | 0 | **0** | 100.0 |

Not right (Groq + rules):

- `m03` wrong: “मार्केट गली बंद है, बस डिपो पे हूँ” — expected s5, got instruct/s1

**Fixed (BUG-050).** The model heard "at Bus Depot" but not "Market gali closed", and combining it with the rules dropped the closed lane, so the rider was sent down it. Now a closed way that either side heard is always kept, and the resolver never gives a step the rider said is closed, whatever else the sentence says. The same fix found that "Market gali band **nahi** hai" (it's open) was read as closed; negated closures now mean open.

Re-checked with Groq after the fix, 12 Dec 2026, 7,719 tokens:

| Sentence | Expected | Got |
|---|---|---|
| `m03` मार्केट गली बंद है, बस डिपो पे हूँ | s5 (other way) | s5 (correct) |
| `s19` Market gali band hai, Bus Depot pe hoon | s5 | s5 (correct) |
| `b10` Market gali band nahi hai, Bus Depot pe hoon | s1 | s1 (correct) |
| `b11` मार्केट गली बंद नहीं है, बस डिपो पे हूँ | s1 | s1 (correct) |
| `b12` Bus Depot pe hoon, aage Market gali band hai | s5 | s5 (correct) |
| `b13` Flyover band hai, main East Gate pe khada hoon | no step (call) | handoff (correct) |

What to say: "On 40 sentences through the model, it gave one wrong step. We traced it, fixed it in code so a closed road can't be lost, and added the case to the test set. With the rules alone, 216 of 216."


The model only fills in fields (which saved place, said 'not', going to, blocked). Code checks every place against this order and picks a step the customer confirmed, or asks.
