# Two-minute demo
> **On branch `order-app` (ordering-site UI):** the link opens the Beige ordering site. Demo it as: pick **Saffron Table** → add a Veg Thali → **View cart** → at checkout step 2 record or type the directions → **Save for riders** → **Place order** → on the tracking page press **Open rider app** (or scan the QR with a phone) → **Ask the way**. The side-by-side page the script below describes is at `/host` (stage tools at `/host#stage`).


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
- Before the save the rider pane says "Customer ke directions abhi nahi aaye…" with the mic off. After **Save for riders** it changes to "Aapko abhi kya dikh raha hai?" within a second or two (up to 6 s on a phone opened from the QR code).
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


---

## Round 2 additions (finals)

**Setup:** open http://localhost:8000/host#stage and enter the presenter code, so you present from the fixed stage demo. Run `scripts/preflight.py` first. Put the rider view on a real phone with **Rider on phone** (QR), and keep the laptop's customer view on the projector. Don't project the QR: it is the rider's link.

**Hands-free (replace 1:00–1:30 if the room is quiet enough):**
- On the phone, turn on **Hands-free**. Put the phone down.
- Say "East Gate pe hoon." It answers without a tap.
- While it speaks, say loudly "East Gate nahi, Amul ke saamne hoon." The reply stops and the corrected step plays.

**Every call teaches the route (30 s, after "Try to confuse it"):**
- Rider says "Big Bazaar ke paas hoon." The rider is asked which saved landmark they can see.
- On the customer view: "Riders asked you" shows the question. Type "Big Bazaar se seedha aao, signal ke baad right, Shiv Mandir dikhega" and tap **Add as a draft step**.
- Point at the orange "New · from a rider's question" rows: "Nothing reaches riders until I check and Save." Tap **Save for riders**.

**Why this reply? (15 s, right after any rider turn):** point at the host's **Why this reply?** card: *Heard* (the rider's words), *Understood* (the saved place it matched, or "not East Gate"), *Decided* (which rule picked the customer's step). "The AI fills in fields. Code picks a step the customer confirmed, and it can show its working." The same panel is under every reply in the rider's **Earlier turns**.

**Cost (5 s, on the host's Numbers tab):** "AI + voice per rider question" in rupees at list prices, and the customer's one-time setup. Voice for a saved step is cached, so the second rider to the same door costs less.

**Photo + live status (15 s):** tap **Add photo** on Shiv Mandir. On the rider view, the photo appears under the next step. The customer card shows "Rider is at Apollo Medical · Next: Shiv Mandir": landmark only, never GPS.

**Pick one or two of these if a judge asks "what about…?" (each about 15 s, order GK-2077):**
- *Night:* on the host, tap **Pretend it's 11:30 pm**. Rider taps Bus Depot: "The Market gali way is closed at this hour (11 pm to 6 am). The customer's other way: …". The rider screen says "Demo time", so it's honest.
- *A shop closed:* rider says "Shiv Mandir band ho gaya." The rider is asked what else they can see; the customer gets "A rider said Shiv Mandir has closed. Is it still there?". Point out: nothing changes until the customer taps **It has closed**.
- *No signal:* open the rider page, wait for it to load, then turn on airplane mode on the phone. Tap a place: the step still shows and plays. Turn signal back on: "Network wapas aa gaya. Abhi aapko kya dikh raha hai?"
- *Access ends:* tap **Mark delivered**. Within 20 s the rider phone shows "Directions closed", and the route is gone from the phone.
- *Unsafe step:* in the customer view, type a step "Mandir ke peeche patri cross karke aao". It turns red, and Save is refused: "Riders won't be told to cross or walk on railway tracks."

**Numbers you can say (all measured; say which):**
- **Wrong directions: 0.** 216 rider sentences (Hindi, Marathi, English, Hinglish, Devanagari, typos, negations, destinations, closures, "closed, can't go", "where is Amul") with the built-in rules: 216 right, 0 wrong.
- **With the Groq model:** 39 of 40 right on the first run. The one wrong step (a closed lane lost when combining the model and rules) was traced, fixed in code and re-checked: 6 of 6. Say it this way; it shows the test set doing its job. Details in `docs/eval_results.md`.
- **Speed:** about **2 s** from the end of the rider's speech to the first sound: median 2.15 s in the demo video, 1.6 s in an earlier browser test (5 turns). The server's own part is about 1.25 s. Don't quote 1.25 s as "end to end": a judge timing it with a phone will get the bigger number.
- **Tests:** the full offline suite (`pytest -q`) and the browser tests pass; the count is in `docs/VERIFICATION.md`.
- **Not measured yet:** real riders, real streets, real phones in a station crowd. Say so if asked.

**If something fails on stage:** the instruction is always on screen, typing always works, and the status line says what's off. Keep going in text.
