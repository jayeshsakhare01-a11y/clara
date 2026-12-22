"""Settings, read from the .env file (defaults are used if it is missing)."""
import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    assistant_name: str
    log_level: str
    log_file: Path
    speech_language: str
    mic_index: int | None
    api_key: str
    model: str
    speak_replies: bool


def load_config() -> Config:
    # utf-8-sig copes with the hidden marker some Windows editors add
    load_dotenv(BASE_DIR / ".env", encoding="utf-8-sig")
    mic = os.getenv("MIC_INDEX", "").strip()
    return Config(
        assistant_name=os.getenv("ASSISTANT_NAME", "CLARA"),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        log_file=BASE_DIR / "logs" / "jarvis.log",
        speech_language=os.getenv("SPEECH_LANGUAGE", "en-IN"),
        mic_index=int(mic) if mic.isdigit() else None,
        api_key=os.getenv("ANTHROPIC_API_KEY", "").strip(),
        model=os.getenv("CLAUDE_MODEL", "claude-haiku-5-5"),
        speak_replies=os.getenv("SPEAK_REPLIES", "yes").lower() == "yes",
    )
