# What a rider question costs

The host page's "This demo, so far" shows **AI + voice per rider question** and **the customer's one-time setup**, in rupees, from the app's own meters (Groq tokens, voice characters, seconds of audio transcribed) multiplied by list prices. Nothing is charged by the app; the figure is an estimate for the pitch.

## Prices used (checked 12 Dec 2026)

Where sources disagreed, the **higher** price is used. One thing can make the real bill higher: Groq bills each Whisper request as at least 10 seconds, and the estimate uses the seconds actually spoken (a 3 s question is billed as 10 s, about ₹0.03 instead of ₹0.01).

| Service | Used for | Price used | Notes |
|---|---|---|---|
| Groq `openai/gpt-oss-120b` | Understanding a rider sentence; drafting and translating the customer's steps | **$0.71 per 1M tokens** | Every token priced as an output token. A tracker reported input $0.15 → $0.33 and output $0.60 → $0.71 on 1 Dec 2026. |
| ElevenLabs Flash v2.5 | Voice replies | **$0.05 per 1K characters** | The English API page shows $0.04; other pages show $0.05. |
| ElevenLabs Scribe | Customer's recording to text | **$0.22 per hour** | The English page shows $0.20 for v2/v3. |
| Groq `whisper-large-v3` | Rider's speech to text | **$0.111 per hour** | 10-second minimum per request at Groq. |
| Exchange rate | | **₹96 per US$** | July 2026 reference; set `USD_INR` to update. |

All prices are set in `.env.local` / `app/config.py` (`PRICE_GROQ_PER_M_TOKENS`, `PRICE_TTS_PER_1K_CHARS`, `PRICE_SCRIBE_PER_HOUR`, `PRICE_WHISPER_PER_HOUR`, `USD_INR`). Check them on the day you quote them.

## What drives the cost

- **Voice replies** are most of it. A saved step's voice is cached by its text, so the second rider to the same address pays almost nothing for it.
- **Understanding** a sentence with Groq: about 1,100 tokens (measured on the rider sentence set, see `docs/eval_results.md`).
- **Transcription**: a few seconds of audio per question.

## Not measured

- A real platform's volume discounts.
- Voices made ahead of time for offline use, and the customer's recording and drafting, are counted as **one-time per address**, not per question. A demo reset starts the figure again.
- Network and hosting costs.

Sources:
- [Groq pricing](https://groq.com/pricing), [Groq price change report](https://pricingsaas.com/news/article/groq-raised-gpt-oss-120b-and-20b-token-prices)
- [ElevenLabs API pricing](https://elevenlabs.io/pricing/api)
- [Exchange rate reference](https://www.bankbazaar.com/currency-exchange/usd-to-inr.html)
