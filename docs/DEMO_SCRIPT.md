# Two-minute demo

**Setup:** run the server and open http://localhost:8000 on a laptop. Customer is on the left, rider on the right. Click **Reset demo**. Order **GK-1042** is selected and its directions are empty. Turn the sound on.

---

**0:00 — The problem** (one line)
"My delivery pin drops riders on the east side of the station. I live on the west. Every rider calls me."

**0:10 — Customer records once** (left pane)
- Tap **Record directions** and say:
  > "Station ke East Gate pe ho toh Station Road flyover se west side aao. West Gate ke bahar Amul hai. Amul ki taraf muh karke khade ho, toh left wali gali mein teesra ghar mera hai."
- Tap again to stop. Point at the **Check the words** box: "I can fix a name before anything is saved."
- Tap **Turn into steps**. Three rows appear: **East Gate → West Gate → Amul → Home**. Click **Amul**: "Each step keeps my exact words."

**0:40 — Spoken correction**
- Tap **Say a fix** and say: "Teesra nahi, chautha ghar."
- The Amul row shows ~~teesra ghar~~ → **chautha ghar** and reads the new step aloud.
- Tap **Confirm chautha ghar**, then **Save for riders**.

**1:00 — Rider starts at East Gate** (right pane)
- Tap **Jagah boliye** and say: "East Gate pe hoon."
- It speaks the flyover step. The sketch lights up **East Gate → flyover**.

**1:10 — Rider corrects mid-sentence** (the key moment)
- While it's still speaking, tap the mic and say: "East Gate nahi, Amul ke saamne hoon."
- The old audio stops at once. The reply is: "Amul ki taraf muh karke khade ho. Left wali gali mein **chautha** ghar…"
- The sketch moves **You** to Amul. Point out that it's the corrected house number and that it says which way to face before "left".

**1:30 — Try to confuse it**
- Say "Station ke paas hoon." It asks "East Gate ya Amul?" and shows two buttons.
- Say "Flyover band hai." The customer saved no other way, so it offers **Contact customer**. Tap it: "the host app would open its call here. No call is placed."

**1:45 — Second order, different route** (order picker → **GK-2077**, Rider)
- Say "Apollo Medical ke saamne hoon." It replies "There are two. Bus Depot wala ya School wala?"
- Say "School wala." It gives that shop's step and never the other order's route.
- Optional: tap **मरा** to hear the same step in Marathi.

**2:00 — Close**
"Customers record once and confirm. Riders say what they see. The AI only interprets what was said. Every direction comes from the customer's confirmed route."

---

**If something fails live:**
- **Mic blocked:** type into **Type instead**. The flow is the same.
- **No sound:** the instruction is always on screen.
- **Groq rate limit** (free tier, 8,000 tokens per minute): rider turns fall back to the offline rules. The rider page footer says "rules only".
