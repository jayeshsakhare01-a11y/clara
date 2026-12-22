# Windows test checklist (Milestones 1 and 2)

Set PROJECTS_DIR in .env first. Tick each line only when you SAW it happen.

1. `python -m pytest` shows all tests passed.
2. Start CLARA: it prints "Claude planner: on" (with a key) or "off" (without). Both are fine.
3. Spotify: `play Alfaaz on Spotify` -> music plays and CLARA names the track. Then `pause`, `resume`.
4. Simple commands still work: `open notepad`, `volume up`, `set brightness to 50`, `set a timer for 10 seconds`.
5. Long command by voice (about 20 s): speak the coding-session example. It must not be cut off.
6. Planner: "start my coding session: open my latest project in VS Code, open Chrome and search for cybersecurity internships, then play Alfaaz on YouTube".
   - Every task is attempted in order; the final report lists done / not verified / failed / skipped.
   - A task shown as "completed and verified" really happened. Report any that did not.
7. Ambiguity: ask for a project name that matches two folders. CLARA must ask which one.
8. Failure: close Chrome's installer or rename the folder so a step fails. Later dependent steps must say "skipped".
9. Confirmation: "close notepad" inside a plan asks "May I ...? Say yes to confirm." and does nothing without "yes".
10. Stop: during a plan say "stop everything" or press Ctrl+Alt+X. Remaining steps are skipped.
11. No API key: remove ANTHROPIC_API_KEY, restart. Simple commands work; long requests fall back to normal commands.
12. Look at %USERPROFILE%\.clara\audit.log: steps are listed and no key or token appears.
