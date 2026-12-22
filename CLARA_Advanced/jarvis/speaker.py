"""Reads replies aloud: Cartesia or ElevenLabs (when configured), Edge TTS, or Windows Speech."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

CHOICE = Path(__file__).resolve().parent.parent / "voice.txt"
DEFAULT_ELEVENLABS_VOICE_ID = "nb1GK53FXLxQTyAOOaC0"
CACHE = Path.home() / ".clara" / "voice_cache"  # repeated phrases are replayed without using credits
WARNED = set()  # each problem is shown once, not hidden and not repeated

# Natural Microsoft voices (need internet). "windows" is the offline voice.
VOICES = {
    "british man": "en-GB-RyanNeural",
    "indian man": "en-IN-PrabhatNeural",
    "indian woman": "en-IN-NeerjaNeural",
    "british woman": "en-GB-SoniaNeural",
    "american woman": "en-US-JennyNeural",
    "clara": "en-US-AvaMultilingualNeural",
    "windows": "",
}


def current() -> str:
    try:
        name = CHOICE.read_text().strip()
    except OSError:
        name = "indian woman"
    return name if name in VOICES else "indian woman"


def change(wanted: str | None = None) -> str:
    names = list(VOICES)
    if wanted and wanted not in names:
        return "My voices are: " + ", ".join(names) + "."
    name = wanted or names[(names.index(current()) + 1) % len(names)]
    CHOICE.write_text(name)
    return f"This is my {name} voice."


def _play_mp3(path: str) -> None:
    import ctypes

    mci = ctypes.windll.winmm.mciSendStringW
    if mci(f'open "{path}" type mpegvideo alias clara', None, 0, None):
        raise OSError("cannot play the voice file")
    try:
        mci("play clara wait", None, 0, None)
    finally:
        mci("close clara", None, 0, None)


def _clip(text: str) -> str:
    """Long replies cost credits, so cloud voices speak only the start."""
    limit = int(os.getenv("VOICE_MAX_CHARS", "400"))
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0]


def _warn(provider: str, error: Exception) -> None:
    if provider in WARNED:
        return
    WARNED.add(provider)
    code = getattr(error, "code", None)
    reason = {401: "the API key was rejected", 402: "no credits left", 429: "the free limit is used up",
              404: "the voice ID was not found"}.get(code, "the service is unavailable")
    print(f"({provider} voice failed: {reason}. Using the next voice.)")


def _cloud_file(provider: str, voice: str, model: str, text: str, request_for, send=urllib.request.urlopen) -> Path:
    path = CACHE / (hashlib.sha256(f"{provider}|{voice}|{model}|{text}".encode()).hexdigest()[:24] + ".mp3")
    if not path.exists():
        with send(request_for(text), timeout=20) as resp:
            audio = resp.read()
        if len(audio) < 1000:
            raise OSError("the service returned no audio")
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_bytes(audio)
    return path


def _elevenlabs_request(api_key: str, voice_id: str, model: str):
    def build(text: str):
        return urllib.request.Request(
            f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}",
            data=json.dumps({"text": text, "model_id": model,
                             "voice_settings": {"stability": 0.45, "similarity_boost": 0.78}}).encode("utf-8"),
            headers={"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "audio/mpeg"},
            method="POST")
    return build


def _cartesia_request(api_key: str, voice_id: str, model: str):
    """Cartesia free plan: 20,000 characters a month, no card. Docs: docs.cartesia.ai/api-reference/tts/bytes"""
    def build(text: str):
        return urllib.request.Request(
            "https://api.cartesia.ai/tts/bytes",
            data=json.dumps({"model_id": model, "transcript": text, "voice": {"id": voice_id},
                             "language": os.getenv("CARTESIA_LANGUAGE", "en"),
                             "output_format": {"container": "mp3", "sample_rate": 44100, "bit_rate": 128000}}).encode("utf-8"),
            headers={"Authorization": f"Bearer {api_key}", "Cartesia-Version": "2026-08-14",
                     "Content-Type": "application/json"},
            method="POST")
    return build


def _providers() -> list:
    """Cloud voices that are set up in .env, in the order they are tried."""
    found = []
    key, voice = os.getenv("CARTESIA_API_KEY", "").strip(), os.getenv("CARTESIA_VOICE_ID", "").strip()
    if key and voice:
        model = os.getenv("CARTESIA_MODEL", "sonic-3.6")
        found.append(("Cartesia", voice, model, _cartesia_request(key, voice, model)))
    key = os.getenv("ELEVENLABS_API_KEY", "").strip()
    if key:
        voice = os.getenv("ELEVENLABS_VOICE_ID", DEFAULT_ELEVENLABS_VOICE_ID).strip() or DEFAULT_ELEVENLABS_VOICE_ID
        model = os.getenv("ELEVENLABS_MODEL_ID", "eleven_flash_v2_5")  # Flash uses half the credits
        found.append(("ElevenLabs", voice, model, _elevenlabs_request(key, voice, model)))
    wanted = os.getenv("VOICE_PROVIDER", "").strip().lower()
    return [p for p in found if not wanted or p[0].lower() == wanted]


def _natural(text: str, voice: str) -> None:
    import edge_tts

    with tempfile.TemporaryDirectory() as folder:
        path = str(Path(folder) / "reply.mp3")
        edge_tts.Communicate(text, voice).save_sync(path)
        _play_mp3(path)


# The reply is sent as input data, never as part of the command
SCRIPT = (
    "Add-Type -AssemblyName System.Speech; "
    "(New-Object System.Speech.Synthesis.SpeechSynthesizer)"
    ".Speak([Console]::In.ReadToEnd())"
)


def speak(text: str) -> None:
    if sys.platform != "win32":
        return
    selected = current()
    if selected != "windows":
        for provider, voice_id, model, request_for in _providers():
            try:
                return _play_mp3(str(_cloud_file(provider, voice_id, model, _clip(text), request_for)))
            except Exception as error:  # wrong key, no credits, no internet
                _warn(provider, error)
    if voice := os.getenv("EDGE_VOICE", "").strip() or VOICES[selected]:  # any Edge voice name works
        try:
            return _natural(text, voice)
        except Exception:
            pass  # no internet or service problem: use the Windows voice
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", SCRIPT],
            input=text.encode("ascii", "ignore"),
            capture_output=True, timeout=60, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        print("(I could not speak. The reply is shown above.)")
