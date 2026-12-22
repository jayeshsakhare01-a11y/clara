# CLARA v4 -> Milestones 1 and 2

Baseline: v4 ZIP sha256 e7b51c0f5671a1f7..., 832 tests passed, spotify.py sha256 2e01a6b1f6d33606... (7 Spotify tests).
Dependencies: none added. Python 3.13, same pins as v4.

Created: jarvis/results.py, audit.py, stop.py, projects.py, planner.py, executor.py; tests/test_planner.py
Modified: main.py, .env.example, jarvis/assistant.py, automation.py, system.py, voice.py; tests/test_voice.py
Deleted: none. spotify.py unchanged (hash identical).

Known limitations
- The planner was tested only with a simulated Claude, never a real API call.
- Windows-only parts are untested here: hotkey, VS Code window detection, focus, long recording on a real microphone, real Spotify playback.
- Stop cannot interrupt a step already running; it skips the rest. Voice stop is not heard while CLARA is speaking.
- Older actions that have no check report "unverified". Only app launch, YouTube, Spotify, volume, brightness, sort and media controls report "done".
- Browser searches go to your default browser and are unverified.
- Questions on ambiguity exist only for projects, not yet for files or apps.
- memory.py was not changed: plan context lasts for the session; the audit log is a separate file.
