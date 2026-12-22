"""CLARA. Press Enter to talk, or use --wake to listen for her name."""
import os
import sys
import threading
import time

from jarvis.assistant import Assistant
from jarvis.automation import Automation
from jarvis.spotify import Spotify
from jarvis.brain import Brain
from jarvis.config import load_config
from jarvis.ducking import Ducker
from jarvis.wiring import make_registry
from jarvis.local_brain import LocalBrain
from jarvis.logger import setup_logger
from jarvis.memory import Memory
from jarvis.planner import make_planner
from jarvis.stop import STOP, hotkey
from jarvis.speaker import speak
from jarvis.voice import VoiceError, VoiceInput
from jarvis.wake import after_wake


def main() -> None:
    if "--mics" in sys.argv:
        import sounddevice as sd

        print(sd.query_devices())
        return

    wake = "--wake" in sys.argv
    config = load_config()
    log = setup_logger(config)
    voice = VoiceInput(config.speech_language, config.mic_index)
    voice.quiet = wake
    brain = Brain(config.api_key, config.model) if config.api_key else None
    local = LocalBrain(os.getenv("LOCAL_MODEL", "llama3.2:3b"))
    local = local if not brain and local.available() else None
    def notify(message: str) -> None:  # used when a background plan speaks up
        print(f"\n{config.assistant_name}: {message}")
        if config.speak_replies:
            speak(message)

    automation = Automation(spotify=Spotify())
    if os.getenv("DUCK_VOLUME", "yes").lower() != "no":  # music is lowered while CLARA listens
        ducker = Ducker(automation.system)
        voice.duck, voice.unduck = ducker.duck, ducker.unduck
    registry = make_registry(config, automation)
    planner = make_planner(config.api_key, registry)
    assistant = Assistant(config.assistant_name, brain, local=local, memory=Memory(),
                          automation=automation, planner=planner, registry=registry,
                          notify=notify, background=True)
    hotkey(lambda: print("\nEmergency stop (Ctrl+Alt+X): cancelling the current plan."))
    if local:
        threading.Thread(target=local.warm, daemon=True).start()

    print(f"{assistant.name} is online. Free local AI: {'on' if local else 'off'}")
    print("Claude planner: " + ("on. Long or open-ended requests, and any steps they plan, are sent to Anthropic."
                                if planner else "off (no API key). Simple commands still work.")
          + " Emergency stop: say 'stop everything' or press Ctrl+Alt+X.")
    print(f"Say '{assistant.name}' then your command." if wake
          else "Press Enter and speak, or type a command.")
    called = False  # True after only the name was said

    while assistant.running:
        try:
            if wake:
                heard = voice.listen()
                if heard is None:
                    continue
                text = after_wake(heard)
                if text is None:
                    if not (called or assistant.automation.pending):
                        continue  # not talking to CLARA
                    text = heard
                print(f"You said: {heard}")
                called = not text
                text = text or "hello"
            else:
                text = input("You: ").strip()
                if not text:
                    text = voice.listen()
                    if text is None:
                        print("I did not catch that. Press Enter and try again.")
                        continue
                    print(f"You said: {text}")
            thinking = time.monotonic()
            reply = assistant.handle(text)
            took = {**voice.timings, "understanding": time.monotonic() - thinking}
            if sum(took.values()) > 6 or os.getenv("CLARA_TIMING"):  # shows which step was slow
                print("(timing: " + ", ".join(f"{k} {v:.1f}s" for k, v in took.items()) + ")")
            if reply:
                print(f"{assistant.name}: {reply}")
                if config.speak_replies:
                    speak(reply)
        except VoiceError as error:
            log.error("%s", error)
            print(error)
            if wake:
                break
        except (KeyboardInterrupt, EOFError):
            break
        except Exception:
            log.exception("command failed")
            print("Something went wrong. See logs/jarvis.log")


if __name__ == "__main__":
    main()
