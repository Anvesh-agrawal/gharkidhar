"""Speech-to-text (Groq Whisper or ElevenLabs Scribe) and text-to-speech (ElevenLabs).

TTS results are cached on disk by a hash of (voice, model, text), so replaying a
step's audio never spends ElevenLabs credits twice.
"""
import hashlib
from typing import Optional

import httpx

from . import config, guard


class VoiceError(RuntimeError):
    pass


_EXT = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/x-m4a": "m4a",
        "audio/aac": "m4a", "audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-wav": "wav"}


def _filename(content_type: str) -> str:
    # BUG-004: Safari records audio/mp4, Chrome audio/webm;codecs=opus. Whisper picks
    # the decoder from the file extension, so it must match the real format.
    base = (content_type or "").split(";")[0].strip().lower()
    return f"speech.{_EXT.get(base, 'webm')}"


STT_LANG = {"hi": ("hin", "hi"), "mr": ("mar", "mr"), "en": ("eng", "en")}  # (Scribe ISO-639-3, Whisper ISO-639-1)


async def transcribe(audio: bytes, content_type: str, provider: Optional[str] = None,
                     lang: str = "hi", fallback=True, duration_ms: Optional[int] = None,
                     max_s: float = 60.0) -> str:
    """provider: "elevenlabs" (Scribe — best on landmark names, BUG-014) or "groq"
    (Whisper — free, fast). fallback:
      True       -> the other provider after any failure (old prototype).
      False      -> the chosen provider only.
      "on_error" -> the other provider only when the first one never answered: network
                    error, rate limit (429) or server error (5xx) — BUG-044, one Scribe
                    502. An empty transcript or a timeout is NOT retried: the audio was
                    heard (or may still be billed), and a second try doubles the wait."""
    if not audio or len(audio) < 800:
        raise VoiceError("Recording bahut chhoti thi, phir se boliye / Recording too short, please try again.")
    fname = _filename(content_type)
    ctype = content_type or "audio/webm"
    provider = (provider or config.STT_PROVIDER).lower()
    order = ["elevenlabs", "groq"] if provider == "elevenlabs" else ["groq", "elevenlabs"]
    on_error = fallback == "on_error"
    if not fallback:
        order = order[:1]
    if on_error and not ((order[1] == "elevenlabs" and config.ELEVENLABS_API_KEY) or (order[1] == "groq" and config.GROQ_API_KEY)):
        order = order[:1]
    scribe_lang, whisper_lang = STT_LANG.get(lang, STT_LANG["hi"])
    last_err = ""
    if not any((p == "elevenlabs" and config.ELEVENLABS_API_KEY) or (p == "groq" and config.GROQ_API_KEY) for p in order):
        raise VoiceError("Speech-to-text is not set up (no API key)")
    if not guard.budget.allow("stt_seconds"):
        raise VoiceError("daily speech-to-text budget used")
    # Seconds billed up front: the client's measured length, but never less than the
    # size implies at our recorder's 32 kbit/s (4 kB/s), and never more than the
    # endpoint's time limit (a junk file can't bill 4 minutes). The provider's own
    # duration, when it reports one, is charged afterwards; nothing is charged when no
    # provider took the audio (security review, finding 4).
    billed = min(max_s, max((duration_ms or 0) / 1000, len(audio) / 4000))
    guard.budget.add("stt_seconds", billed)
    taken = False
    async with httpx.AsyncClient(timeout=25) as c:
        for p in order:
            try:
                if p == "elevenlabs":
                    if not config.ELEVENLABS_API_KEY:
                        continue
                    r = await c.post("https://api.elevenlabs.io/v1/speech-to-text",
                                     headers={"xi-api-key": config.ELEVENLABS_API_KEY},
                                     data={"model_id": config.ELEVENLABS_STT_MODEL, "language_code": scribe_lang,
                                           "tag_audio_events": "false"},
                                     files={"file": (fname, audio, ctype)})
                else:
                    if not config.GROQ_API_KEY:
                        continue
                    # No prompt: the old "Mumbai ke raaste…" hint sometimes merged words
                    # ("रिद्धिसिद्धि") and didn't help names (BUG-014). Landmark names are
                    # therefore NOT passed as hints; matching happens after transcription.
                    r = await c.post("https://api.groq.com/openai/v1/audio/transcriptions",
                                     headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
                                     data={"model": config.GROQ_STT_MODEL, "language": whisper_lang, "temperature": "0",
                                           "response_format": "verbose_json"},
                                     files={"file": (fname, audio, ctype)})
            except httpx.TimeoutException as e:
                last_err = f"{p} network: {type(e).__name__}"
                if isinstance(e, httpx.ReadTimeout):
                    taken = True    # it was sent and may still be processed and billed: keep the charge
                if on_error:
                    break           # don't send it twice
                continue
            except httpx.HTTPError as e:
                last_err = f"{p} network: {type(e).__name__}"
                continue
            if r.status_code == 200:
                taken = True
                try:
                    body = r.json()
                except ValueError:
                    body = {}
                # The provider's own measurement replaces the estimate, up or down: an
                # iPhone clip is ~4x bigger per second than ours, so size alone over-charges.
                real, exact = _audio_seconds(body)
                real = min(real, max_s * 1.5)
                # Whisper's "duration" is the file's real length and may lower the
                # estimate. Scribe only says when the last WORD ended (a 60 s clip
                # with one word at the start ends at 0.7 s), so it may only raise it
                # (review 2, finding 3).
                if real > 0 and (exact or real > billed):
                    guard.budget.add("stt_seconds", real - billed)
                    billed = real
                text = (body.get("text") or "").strip()
                if text:
                    return text
                last_err = f"{p}: empty transcript"
                if on_error:
                    break           # heard, but nothing in it: a second provider won't help
                continue
            last_err = f"{p} {r.status_code}: {r.text[:150]}"
            if on_error and not (r.status_code in (401, 402, 403, 429) or r.status_code >= 500):
                break               # 400/413/422: our request is wrong; the other provider gets the same file
                                    # (401/402/403 = this provider's key or credit: the other one can still help)
    if not taken:
        guard.budget.add("stt_seconds", -billed)      # no provider took it: nothing was spent
    raise VoiceError(f"Speech-to-text failed ({last_err})")


def _audio_seconds(body: dict) -> tuple[float, bool]:
    """(seconds, exact). Whisper's verbose_json "duration" is the file length (exact);
    ElevenLabs Scribe only gives word timings, a lower bound."""
    try:
        if body.get("duration"):
            return float(body["duration"]), True
        ends = [float(w.get("end") or 0) for w in (body.get("words") or []) if isinstance(w, dict)]
        return (max(ends) if ends else 0.0), False
    except (TypeError, ValueError):
        return 0.0, False


def _cache_path(voice: str, text: str, lang_code: str = "hi"):
    h = hashlib.sha256(f"{voice}|{config.ELEVENLABS_TTS_MODEL}|{lang_code}|{text}".encode()).hexdigest()[:24]
    d = config.CACHE_DIR / "tts"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{h}.mp3"


_blocked_voices: set[str] = set()


def forget(texts: list[tuple[str, str]]) -> int:
    """Delete cached voice clips for these (text, language) pairs, for every voice that
    may have spoken them. Used when a customer deletes their directions."""
    n = 0
    for voice in {v for v in (config.ELEVENLABS_VOICE_ID, config.ELEVENLABS_FALLBACK_VOICE_ID) if v}:
        for text, lang in texts:
            for code in {TTS_LANG.get(lang, "hi"), "hi"}:
                p = _cache_path(voice, (text or "").strip(), code)
                if p.exists():
                    p.unlink(missing_ok=True); n += 1
    return n


# eleven_flash_v2_5 has no Marathi language code; read as "hi" it pronounces Marathi
# Devanagari correctly (checked: Scribe transcribed it back word for word).
TTS_LANG = {"hi": "hi", "mr": "hi", "en": "en"}
MAX_SPEECH_CHARS = 600


async def speak(text: str, lang: str = "hi") -> Optional[bytes]:
    """Returns MP3 bytes, or None if TTS is disabled/unavailable (the browser then
    shows the text)."""
    text = (text or "").strip()
    if not text or config.TTS_PROVIDER != "elevenlabs" or not config.ELEVENLABS_API_KEY:
        return None
    if len(text) > MAX_SPEECH_CHARS:   # every app message is far shorter; refuse free-text abuse
        return None
    voices = [v for v in (config.ELEVENLABS_VOICE_ID, config.ELEVENLABS_FALLBACK_VOICE_ID) if v and v not in _blocked_voices]
    for voice in voices:
        lang_code = TTS_LANG.get(lang, "hi")
        cp = _cache_path(voice, text, lang_code)
        if cp.exists():
            return cp.read_bytes()
        if not guard.budget.allow("tts_chars"):
            return None
        try:
            async with httpx.AsyncClient(timeout=15) as c:
                r = await c.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}",
                                 params={"output_format": "mp3_44100_64"},
                                 headers={"xi-api-key": config.ELEVENLABS_API_KEY},
                                 json={"text": text, "model_id": config.ELEVENLABS_TTS_MODEL, "language_code": lang_code})
        except httpx.HTTPError:
            return None
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("audio"):
            guard.budget.add("tts_chars", len(text))
            cp.write_bytes(r.content)
            return r.content
        # BUG-002: free plan returns 402 for Voice Library voices; 404 for unknown voices.
        # Remember and try the fallback default voice.
        if r.status_code in (402, 404):
            _blocked_voices.add(voice)
            continue
        # 401 (quota/permission) or other errors -> give up, browser voice takes over
        return None
    return None
