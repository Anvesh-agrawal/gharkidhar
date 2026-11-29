"""Speech-to-text (Groq Whisper or ElevenLabs Scribe) and text-to-speech (ElevenLabs).

TTS results are cached on disk by a hash of (voice, model, text), so replaying a
step's audio never spends ElevenLabs credits twice.
"""
import hashlib
from typing import Optional

import httpx

from . import config


class VoiceError(RuntimeError):
    pass


_EXT = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/x-m4a": "m4a",
        "audio/aac": "m4a", "audio/mpeg": "mp3", "audio/wav": "wav", "audio/x-wav": "wav"}


def _filename(content_type: str) -> str:
    # BUG-004: Safari records audio/mp4, Chrome audio/webm;codecs=opus. Whisper picks
    # the decoder from the file extension, so it must match the real format.
    base = (content_type or "").split(";")[0].strip().lower()
    return f"speech.{_EXT.get(base, 'webm')}"


async def transcribe(audio: bytes, content_type: str, provider: Optional[str] = None) -> str:
    """provider: "elevenlabs" (Scribe — best on landmark names, BUG-014) or "groq"
    (Whisper — free, fast). Whichever is chosen, the other is the fallback."""
    if not audio or len(audio) < 800:
        raise VoiceError("Recording bahut chhoti thi, phir se boliye / Recording too short, please try again.")
    fname = _filename(content_type)
    ctype = content_type or "audio/webm"
    provider = (provider or config.STT_PROVIDER).lower()
    order = ["elevenlabs", "groq"] if provider == "elevenlabs" else ["groq", "elevenlabs"]
    last_err = ""
    async with httpx.AsyncClient(timeout=60) as c:
        for p in order:
            if p == "elevenlabs":
                if not config.ELEVENLABS_API_KEY:
                    continue
                r = await c.post("https://api.elevenlabs.io/v1/speech-to-text",
                                 headers={"xi-api-key": config.ELEVENLABS_API_KEY},
                                 data={"model_id": "scribe_v1", "language_code": "hin", "tag_audio_events": "false"},
                                 files={"file": (fname, audio, ctype)})
            else:
                if not config.GROQ_API_KEY:
                    continue
                # No prompt: the old "Mumbai ke raaste…" hint sometimes merged words
                # ("रिद्धिसिद्धि") and didn't help names (BUG-014).
                r = await c.post("https://api.groq.com/openai/v1/audio/transcriptions",
                                 headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
                                 data={"model": config.GROQ_STT_MODEL, "language": "hi", "temperature": "0"},
                                 files={"file": (fname, audio, ctype)})
            if r.status_code == 200:
                text = (r.json().get("text") or "").strip()
                if text:
                    return text
            last_err = f"{p} {r.status_code}: {r.text[:150]}"
    raise VoiceError(f"Speech-to-text failed ({last_err})")


def _cache_path(voice: str, text: str):
    h = hashlib.sha256(f"{voice}|{config.ELEVENLABS_TTS_MODEL}|{text}".encode()).hexdigest()[:24]
    d = config.CACHE_DIR / "tts"
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{h}.mp3"


_blocked_voices: set[str] = set()


async def speak(text: str) -> Optional[bytes]:
    """Returns MP3 bytes, or None if TTS is disabled/unavailable (the browser then
    speaks with its built-in voice)."""
    text = (text or "").strip()
    if not text or config.TTS_PROVIDER != "elevenlabs" or not config.ELEVENLABS_API_KEY:
        return None
    voices = [v for v in (config.ELEVENLABS_VOICE_ID, config.ELEVENLABS_FALLBACK_VOICE_ID) if v and v not in _blocked_voices]
    for voice in voices:
        cp = _cache_path(voice, text)
        if cp.exists():
            return cp.read_bytes()
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}",
                             params={"output_format": "mp3_44100_64"},
                             headers={"xi-api-key": config.ELEVENLABS_API_KEY},
                             json={"text": text, "model_id": config.ELEVENLABS_TTS_MODEL, "language_code": "hi"})
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("audio"):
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
