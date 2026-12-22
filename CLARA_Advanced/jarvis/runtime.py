"""Shared runtime factory used by the local web bridge and cloud desktop agent."""
from __future__ import annotations

import os
import threading

from .assistant import Assistant
from .automation import Automation
from .brain import Brain
from .config import load_config
from .local_brain import LocalBrain
from .logger import setup_logger
from .memory import Memory
from .planner import make_planner
from .projects import Projects
from .speaker import speak
from .spotify import Spotify
from .stop import hotkey
from .wiring import make_registry


def build_assistant(*, background: bool = True):
    """Build an assistant instance for one user's own Windows computer."""
    config = load_config()
    setup_logger(config)
    brain = Brain(config.api_key, config.model) if config.api_key else None
    local = LocalBrain(os.getenv("LOCAL_MODEL", "llama3.2:3b"))
    local = local if not brain and local.available() else None

    def notify(message: str) -> None:
        print(f"\n{config.assistant_name}: {message}")
        if config.speak_replies:
            threading.Thread(target=speak, args=(message,), daemon=True).start()

    automation = Automation(spotify=Spotify())
    registry = make_registry(config, automation)
    planner = make_planner(config.api_key, registry)
    assistant = Assistant(
        config.assistant_name,
        brain,
        local=local,
        memory=Memory(),
        automation=automation,
        planner=planner,
        registry=registry,
        notify=notify,
        background=background,
    )
    # Ctrl+Alt+X is a local emergency stop on supported Windows installations.
    hotkey(lambda: print("\nEmergency stop (Ctrl+Alt+X): cancelling the current plan."))
    if local:
        threading.Thread(target=local.warm, daemon=True).start()
    return config, assistant, bool(local), bool(planner)
