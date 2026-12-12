"""The 'brain': Groq LLM calls.

1. clean_step  - turns a customer's rambling voice note into one clear instruction.
2. answer      - answers a rider's question using ONLY the recorded route + GPS.

Both return Devanagari (for the voice) and Romanized Hinglish (for the screen).
If Groq fails or returns junk, we fall back to the recorded text so the app
never goes silent mid-delivery.
"""
import json
import re
from typing import Optional

import httpx

from . import config, guard
from .geo import Position

# Devanagari LETTERS only (U+0905-U+0939 vowels/consonants, U+0958-U+0961 nukta forms).
# BUG-003: the danda "।" (U+0964) is in the Devanagari block, so a Roman-script
# reply ending in "।" used to pass a whole-block check.
DEVANAGARI_LETTER = re.compile("[अ-हक़-ॡ]")


WORD = re.compile(r"[^\s,.!?।॥:;()\"'-]+")


def is_devanagari(text: str) -> bool:
    """Mostly-Devanagari check, counted in WORDS.
    - Must fail half-Roman Hindi: 'Gate ke andar B wing, lift se teesri मंज़िल' (BUG-003b)
    - Must pass Mumbai Hinglish with long English names:
      'Riddhi Siddhi Tower के main gate से अंदर आओ, फिर right लो' (BUG-015).
      Counting letters failed this one, because the English names hold most of the letters."""
    words = WORD.findall(text or "")
    if not words or len(DEVANAGARI_LETTER.findall(text)) < 3:
        return False
    dev_words = sum(1 for w in words if DEVANAGARI_LETTER.search(w))
    return dev_words / len(words) >= 0.35


class AIError(RuntimeError):
    pass


async def _chat(system: str, user: str, temperature: float = 0.2, max_tokens: int = 600, timeout: float = 30) -> dict:
    body = {
        "model": config.GROQ_CHAT_MODEL,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_object"},
        "temperature": temperature,
        "max_completion_tokens": max_tokens,
    }
    if config.GROQ_CHAT_MODEL.startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"  # faster replies; directions don't need deep reasoning
    if not config.GROQ_API_KEY:
        raise AIError("GROQ_API_KEY missing")
    if not guard.budget.allow("groq_tokens"):
        raise AIError("daily AI budget used")
    try:
        async with httpx.AsyncClient(timeout=timeout) as c:
            r = await c.post("https://api.groq.com/openai/v1/chat/completions",
                             headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"}, json=body)
    except httpx.HTTPError as e:
        raise AIError(f"Groq unreachable: {type(e).__name__}")
    if r.status_code != 200:
        raise AIError(f"Groq error {r.status_code}: {r.text[:200]}")
    data = r.json()
    guard.budget.add("groq_tokens", (data.get("usage") or {}).get("total_tokens") or (len(system) + len(user)) // 3 + max_tokens // 4)
    content = data["choices"][0]["message"].get("content") or ""
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", content, re.S)
        if m:
            return json.loads(m.group(0))
        raise AIError(f"Groq returned non-JSON: {content[:200]}")


# ---------------------------------------------------------------- clean_step

CLEAN_SYSTEM = """You turn a Mumbai resident's spoken note about ONE turn on the way to their home into a clear direction for a delivery rider.
Rules:
- Keep it to ONE short sentence, simple spoken Hindi, the way a local gives directions.
- Keep landmark and place names EXACTLY as said (Navrang Hotel, Amul, Station Road, Gate 2). Never translate names.
- Keep useful details: left/right, gate number, colour, floor, wing.
- Keep spatial words EXACTLY as said: saamne = opposite (सामने), aage = ahead (आगे), peeche = behind (पीछे), bagal/paas = next to (बगल/पास). Never swap one for another — BUG-005.
- Do not invent anything that is not in the note.
Return JSON with exactly these keys:
{"instruction_hi": "<the sentence in Devanagari script>",
 "instruction_display": "<the same sentence in Roman-script Hinglish>",
 "landmark": "<main landmark name, or empty string>"}
Example input: "haan toh yahan se na woh Amul wala dukaan hai uske saamne se left lena"
Example output: {"instruction_hi": "Amul दुकान के सामने से बाएँ मुड़िए।", "instruction_display": "Amul dukaan ke saamne se left mudiye.", "landmark": "Amul"}"""


async def clean_step(raw: str, step_no: int, prev: list[dict]) -> dict:
    raw = (raw or "").strip()
    if not raw:
        return {"instruction_hi": "", "instruction_display": "", "landmark": ""}
    context = "\n".join(f"Step {i + 1}: {s.get('instruction_display') or s.get('raw_text', '')}" for i, s in enumerate(prev[-3:]))
    user = f"Previous steps (for context only):\n{context or '(none)'}\n\nNote for step {step_no}: {raw}"
    best = None
    for attempt in range(2):
        try:
            out = await _chat(CLEAN_SYSTEM if attempt == 0 else CLEAN_SYSTEM + "\nIMPORTANT: instruction_hi MUST be written in Devanagari letters.", user)
            hi = str(out.get("instruction_hi", "")).strip()
            disp = str(out.get("instruction_display", "")).strip()
            if not hi:
                continue
            cleaned = {"instruction_hi": hi, "instruction_display": disp or raw,
                       "landmark": str(out.get("landmark", "")).strip()}
            # BUG-003: models sometimes put Roman text in the Devanagari field. Retry once.
            if is_devanagari(hi):
                return cleaned
            best = cleaned
        except (AIError, json.JSONDecodeError, KeyError):
            pass
    # BUG-015: a cleaned sentence that failed the script check is still far better
    # than the raw note, so prefer it. Raw text only if the AI gave nothing at all.
    return best or {"instruction_hi": raw, "instruction_display": raw, "landmark": ""}


# ---------------------------------------------------------------- answer

ANSWER_SYSTEM = """You are Gharkidr, a voice guide helping a delivery rider reach a customer's door in Mumbai.
You get the customer's recorded route (numbered steps, each in Hindi and Hinglish), the rider's GPS position relative to the route (if available), and the rider's question.
Rules:
- Use ONLY the route. Never invent roads, shops or turns. Keep spatial words exactly as in the route (saamne = opposite, aage = ahead, peeche = behind, left, right).
- Give ONLY the next instruction (max 2 short sentences). The rider is on a bike and will ask again.
- CURRENT RIDER POSITION is live GPS and is the newest fact. Always base distance and direction on it.
  NEVER copy a distance or direction from your earlier replies in the conversation — the rider has moved since then (BUG-017).
- If the rider names a landmark that matches a step, trust that over GPS.
- If the rider names a place NOT in the route and there is no GPS, say you don't know that place and ask which route landmark they can see (name 1-2 from the route).
- If the rider has arrived (last step), give the final door details.
- Friendly simple Hindi. Keep landmark names in English letters (Navrang Hotel, Amul, Station Road).
Output JSON: {"speak": "...", "display": "...", "step": N}
- "speak" is read aloud by a Hindi voice engine, so it MUST be in Devanagari script, with only landmark names in English letters.
- "display" is the same sentence in Roman-script Hinglish for the screen.
- "step" is the route step number your reply is about.
Example:
{"speak": "सीधे आगे जाइए, आपको Navrang Hotel दिखेगा, उसके सामने Amul की दुकान है।", "display": "Seedhe aage jaiye, aapko Navrang Hotel dikhega, uske saamne Amul ki dukaan hai.", "step": 2}"""


def route_text(route: dict) -> str:
    lines = []
    steps = route.get("steps", [])
    for i, s in enumerate(steps, 1):
        tag = " (DESTINATION)" if i == len(steps) else ""
        lm = f" [landmark: {s['landmark']}]" if s.get("landmark") else ""
        hi, disp = s.get("instruction_hi") or "", s.get("instruction_display") or s.get("raw_text", "")
        text = f"{hi} ({disp})" if hi and hi != disp else disp
        lines.append(f"Step {i}{tag}: {text}{lm}")
    if route.get("destination_note"):
        lines.append(f"Final door details: {route['destination_note']}")
    return "\n".join(lines)


async def answer(route: dict, question: str, pos: Optional[Position], history: Optional[list[dict]] = None) -> dict:
    gps = pos.describe() if pos else "No GPS available — rely on what the rider says."
    hist = ""
    if history:
        hist = ("EARLIER CONVERSATION (old — the rider may have moved since; do not reuse its distances or directions):\n"
                + "\n".join(f"Rider: {h.get('q', '')}\nYou: {h.get('a', '')}" for h in history[-3:]) + "\n\n")
    # BUG-017: position used to come BEFORE the history, so the model copied the
    # previous answer's "158 meter" instead of the new live GPS. Live position now
    # sits last, right next to the question.
    user = f"ROUTE:\n{route_text(route)}\n\n{hist}CURRENT RIDER POSITION (live GPS, newest): {gps}\n\nRIDER ASKS NOW: {question}"
    for attempt in range(2):
        try:
            out = await _chat(ANSWER_SYSTEM if attempt == 0 else ANSWER_SYSTEM + "\nIMPORTANT: 'speak' MUST be in Devanagari letters.", user, 0.3)
            speak_ = str(out.get("speak", "")).strip()
            if is_devanagari(speak_):
                step = out.get("step")
                try:
                    step = int(step)
                    step = step if step >= 1 else None
                except (TypeError, ValueError):
                    step = pos.next_step if pos else None
                return {"speak": speak_, "display": str(out.get("display", "")).strip() or speak_,
                        "step": step, "source": "ai"}
        except (AIError, json.JSONDecodeError, KeyError):
            pass
    return fallback_answer(route, pos)


def fallback_answer(route: dict, pos: Optional[Position]) -> dict:
    """No AI available: read out the next recorded step based on GPS."""
    steps = route.get("steps", [])
    if not steps:
        return {"speak": "माफ़ कीजिए, इस पते का रास्ता अभी रिकॉर्ड नहीं है।",
                "display": "Maaf kijiye, is pate ka raasta abhi record nahi hai.", "step": None, "source": "fallback"}
    n = pos.next_step if pos and pos.status != "no_steps" else 1
    s = steps[min(n, len(steps)) - 1]
    return {"speak": s.get("instruction_hi") or s.get("raw_text", ""),
            "display": s.get("instruction_display") or s.get("raw_text", ""),
            "step": n, "source": "fallback"}
