# Autonomous upgrade: what changed

New modules: safety.py, files.py, documents.py, web.py, tools.py, intents.py, wiring.py
Changed: planner.py (risk levels, text arguments, $sN references, 20 steps, 27 tools), executor.py (passes step output to later steps,
one retry for network steps, never runs the same step twice, state log), results.py, assistant.py, automation.py, system.py,
main.py, web_server.py (shared tool list), requirements.txt, .env.example. spotify.py is unchanged.

New libraries (and why): python-docx (Word files), openpyxl (Excel files), fpdf2 (PDF files), pypdf (reopen PDFs to verify), Pillow (screenshots).

Risk levels: LOW opens, searches, reads, scans, screenshots. MEDIUM creates folders and files (an existing file is never
overwritten silently) and moves files only after you approve a plan. HIGH (closing apps) always asks. Deleting is not available.

Known limitations
- Not tested on a real Windows desktop: Chrome navigation checks, screenshots, window arranging, VS Code.
- Research and writing need the Claude API key. Without it CLARA says so and starts nothing.
- Sources opened in Chrome are reported as unverified: CLARA cannot confirm each tab opened.
- No clicking of buttons inside other apps, no UI Automation, no parallel steps yet.
- PDF output uses a basic font: characters outside Latin-1 are replaced.
- Duplicate scan is content-exact, not "similar" images.
