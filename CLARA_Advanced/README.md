# CLARA v8 Cloud Beta — personal AI assistant + private Windows companion

CLARA is a Python assistant for Windows with a mobile-friendly PWA. This release adds a **cloud relay** so a user can access their own paired Windows computer from another Wi-Fi network or mobile data.

## Architecture

- **CLARA Cloud** hosts the PWA, account sessions, one-time pairing codes and account-scoped command queues.
- **CLARA Desktop Agent** runs on the user's own Windows PC and makes outbound HTTPS requests. It runs existing CLARA automation locally. No router port-forwarding is needed.
- A user's cloud commands are routed only to that user's paired, selected online PC. The cloud server itself does not import Windows automation code.

## Deploy the cloud service

Read [`docs/CLARA_CLOUD_DEPLOYMENT.md`](docs/CLARA_CLOUD_DEPLOYMENT.md). The included `render.yaml` defines a Render web service with a persistent disk. Use a private GitHub repository and never commit `.env` or `.clara_device.json`.

The current deployment uses SQLite on a single persistent disk and is a **private beta foundation**, not a horizontally scalable commercial SaaS. A production multi-instance service should use managed PostgreSQL, verified accounts, password recovery, monitoring, backups, quotas and a completed privacy/security review.

## Pair a Windows PC

1. Extract this project on the Windows PC. The ZIP contains a `CLARA_Advanced` folder; open PowerShell inside that folder.
2. Copy `.env.example` to `.env` with `Copy-Item .env.example .env`; open `.env` in Notepad and add your own Anthropic API key if you want Claude-based planning/reasoning. Keep that key on the PC; never upload it to GitHub or Render.
3. Sign into your deployed CLARA HTTPS site and choose **Pair a Windows computer**.
4. Paste the one-time command shown by the website in PowerShell. It invokes `run_cloud_agent.cmd`, installs requirements into `.venv`, pairs the PC, and starts the agent.
5. Keep the agent terminal running and keep the Windows PC awake and online. Sign in to the same account on your phone and send a command. Your phone can use any internet connection; desktop actions stop when the paired PC sleeps or the agent closes.

The `.clara_device.json` file contains a long-lived credential. Keep it private. Revoke a PC in the web account UI if it is lost or no longer trusted.

## Run the local desktop app (existing mode)

- `run.cmd` sets up and starts CLARA's local voice/desktop assistant.
- `start_web.cmd` starts the local browser bridge. It binds to localhost by default. Do **not** publish that local automation bridge directly to the internet.

## Tests

Run `python -m pytest -q` after installing project requirements. The cloud-specific tests can run separately with `python -m pytest -q tests/test_cloud_server.py`. Windows-only automation and voice integration tests require Windows, microphone/audio dependencies and the relevant installed apps.

## Current capabilities and boundaries

The PWA supports foreground browser speech recognition and chat. Mobile operating systems may suspend the microphone when the app is backgrounded or the phone is locked; this is not an always-on native wake-word app. Local desktop actions run on the user's paired PC and depend on Windows permissions, installed apps and CLARA's existing approved automation tools.
