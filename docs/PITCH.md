# GharKidhar: deck text

*Voice directions for the last stretch to an Indian home.*

---

## 1. Problem and solution

### The problem
- In Indian cities the map pin gets a rider **near** the house, not **to** it. The last stretch is lanes, gates, wings and landmarks that maps don't know.
- Riders solve it with a phone call: "Bhaiya, kidhar aana hai?" The customer explains the same detour, again, to every new rider.
- Our test case: a customer lives **west** of a Mumbai suburban station, and the pin drops riders on the **east** side. Every rider calls to ask how to cross. The answer is always the same: "Flyover se west side aao, Amul ke saamne left wali gali, chautha ghar."
- **Who has the problem:**
  - **Riders** lose minutes per drop and call while riding.
  - **Customers** answer calls while working, cooking or sleeping.
  - **Delivery platforms** pay for slower deliveries, failed deliveries and support tickets.
- **Evidence it is large:**
  - Poor addresses are estimated to cost India **$10–14 billion a year (~0.5% of GDP)** ([arXiv 1802.04625](https://arxiv.org/pdf/1802.04625)). This is a 2018 estimate that is still widely cited.
  - The last mile is **~35% of delivery cost in India vs 10–12% in countries with structured addresses** (same paper).
  - An average Indian PIN code covers **~170 km²**, so couriers find the door by landmark and phone call ([Clickpost](https://www.clickpost.ai/blog/address-quality-digipin-statistics-india)).

### The solution: GharKidhar
The customer explains the way **once, by voice**. Every rider after that gets those directions **by voice, one step at a time, starting from what the rider can see**.

1. **Customer records once.** "Station ke East Gate pe ho toh flyover se west side aao…" GharKidhar turns it into steps. Each step starts at a landmark and keeps the customer's own words.
2. **Customer checks and corrects by voice.** "Teesra nahi, chautha ghar" becomes a highlighted change. Nothing is saved for riders until the customer confirms it.
3. **Rider says what they see.** "East Gate nahi, Amul ke saamne hoon." The old instruction stops and the rider hears: "Amul ki taraf muh karke khade ho. Left wali gali mein chautha ghar."
4. **Works in Hindi, Marathi, English and Hinglish**, in either script.
5. **When unsure, it asks rather than guesses:**
   - "East Gate ka board hai ya Amul ki dukaan?"
   - "Yahan do Apollo Medical hain, kaunsa?"
   - After two unclear answers it offers buttons, typing or "contact customer".

### What makes it trustworthy
- **The AI only works out what a person meant. It never makes up directions.** Every instruction a rider hears is a step the customer confirmed for that order.
- If the AI misses a "nahi", built-in rules catch it and GharKidhar asks a question instead of sending the rider the wrong way.
- It never suggests crossing railway tracks and never flips left and right to invent a reverse route.
- Each order's rider sees only that order's directions.

### Built and tested (hackathon prototype)
- **Live audio:** 19/19 rider voice turns gave the right decision. That covers paraphrases, Marathi, English, a noisy correction, two shops with the same name, and a closed lane with the customer's other way. The test voice was ElevenLabs-generated, not a human.
- **Speed:** about **1.6 s** from the end of the rider's speech to the first spoken reply, measured in the browser on a local server (5 turns).
- **Automated tests:** 78, run without any API keys.
- **Hosted:** on Vercel, with a passcode, and runs with one Docker command even with **no API keys**.

---

## 2. Who it is for

| User | What they get | Who pays |
|---|---|---|
| **Delivery riders** (food, grocery, parcels) | Spoken next step and fewer calls | — (free inside the platform's rider app) |
| **Customers with hard-to-find homes** | Explain once, never again | — (free inside the customer app) |
| **Delivery platforms and brands with their own riders** (food delivery, quick commerce, couriers, restaurant chains, cloud kitchens) | Faster last stretch, fewer "where is it?" calls and failed deliveries | **The platform**, as an add-on it builds into its existing apps (B2B per-delivery or monthly fee) |

### How many people
- **Platforms:** India's food delivery is two large players at roughly equal share, plus fast-growing quick commerce.
  - Zomato recorded **4.22 crore orders in Delhi NCR alone in 2025** ([LatestLY](https://www.latestly.com/lifestyle/food/zomato-crowns-delhi-ncr-as-indias-food-capital-with-4-22-crore-orders-in-2025-7258433.html)).
  - Swiggy peaked at **2.2 lakh orders in a single hour** during Navratri 2025 ([Business Today](https://www.businesstoday.in/latest/trends/story/indias-festive-food-boom-swiggy-records-over-22-lakh-orders-in-an-hour-during-navratri-and-durga-puja-498138-2025-10-14)).
- **Riders:** each delivery has one rider, so every platform's rider fleet is a potential user base.
- **Homes:** first, homes where riders regularly call for directions. These are near stations, inside chawls and large societies, and in lanes without names or signs.
- **Our sizing method** (to be measured in a pilot, not assumed):
  - *Addressable deliveries = city orders/day × share of orders that need a direction call.*
  - The share comes from the pilot: we log direction-related handoffs per 100 deliveries.
  - Even a small share is large, because the base is crores of orders a year in one city.

### First users (beachhead)
**Mumbai**: homes near suburban railway stations, where a pin on the wrong side of the tracks is common. Hindi + Marathi + Hinglish from day one.

---

## 3. What it depends on, and what happens if a service gets costly or stops

| Job | Service today | If it gets costly or stops |
|---|---|---|
| Customer speech → text | ElevenLabs **Scribe** (best on landmark names) | Switch to Groq Whisper with one setting (`STT_PROVIDER`), or type. Typing always works. |
| Rider speech → text | Groq **Whisper large-v3** | Switch to Scribe (`ASK_STT_PROVIDER`), or type. The mic turns off and the typing box opens. |
| Understanding sentences | Groq **gpt-oss-120b** (open-weight model) | Built-in **rules take over automatically**. All 78 tests run with the AI switched off. The model is open-weight, so it can be self-hosted or moved to another provider. Customers can add steps by typing. |
| Spoken replies | ElevenLabs **eleven_flash_v2_5** | The instruction is always shown as text. Replies are cached, so a repeated step costs nothing. A browser-voice option exists (`TTS_PROVIDER=browser`). |
| Storage | **Supabase** Storage | Falls back to local files automatically. The data is plain JSON documents, easy to move. |
| Hosting | **Vercel** (prototype); Docker for anywhere | Same app runs in one Docker container on any server. |

**Cost control built in:**
- One transcription per spoken turn.
- The AI's task is small and bounded (what the rider meant), not writing free-form answers.
- Cached voice audio.
- A demo passcode so strangers can't spend credits.
- **Observed limit:** Groq's free tier allows 8,000 tokens per minute. Above that, rider turns fall back to the rules and the screen says "rules only". A paid tier or self-hosting removes this.

**What still needs proof:** per-delivery cost at scale, real noisy streets, a human voice on real phones, and iPhone Safari. All are planned for the pilot.

---

## 4. Launch plan

### Phase 0: prove it with real people (weeks 1–4)
- **Interviews:** 8 riders and 8 residents in one Mumbai station area. What do riders ask on calls? Where do they get stuck? What do residents say every time?
- **Field test:**
  - 20 homes record their route.
  - Riders use GharKidhar on real drops.
  - Every confusion goes to our bug log.
- **Measure:**
  - direction calls per 100 deliveries;
  - time from reaching the area to handing over the order;
  - wrong or unnecessary instructions.

### Phase 1: first partners (months 2–4)
- Start with businesses that **run their own riders**: local restaurant chains, cloud kitchens, pharmacies and grocery stores in Mumbai. They feel the cost of calls directly and can adopt in days.
- **Distribution to homes:** housing-society WhatsApp groups and building secretaries ("save your directions once, stop getting calls"). The customer shares one link.
- **Pilot target:** 30% fewer direction calls per 100 deliveries. This is a **target**, not a measured result yet.

### Phase 2: platforms (months 4–12)
- Offer GharKidhar as an **add-on platforms build into their own apps**: a customer view inside the address screen and a rider view inside the order screen. The prototype already runs as these two separate views.
- **Pricing:** per guided delivery, or a monthly fee per city.
- **Growth loop:** every saved home helps **every future rider** to that door. The more homes saved in an area, the more useful the add-on is to every platform delivering there.

### Phase 3: expand
- More cities and languages (Tamil, Telugu, Bengali, Kannada).
- Couriers and e-commerce last mile.
- Gate and security instructions for large societies.
- Directions shared across platforms with the customer's consent.

---

### One-line summary
**GharKidhar lets a customer explain the way to their door once, by voice. Every rider after that gets it step by step, in their own language, and the app never guesses when it's unsure.**
