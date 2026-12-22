# CLARA Cloud + Private Windows Agent (v8 beta architecture)

## What this upgrade changes

- Adds a hosted FastAPI cloud relay with account registration and login.
- Stores password hashes (PBKDF2-HMAC-SHA256) and server-side sessions in SQLite.
- Stores sessions in HttpOnly, SameSite=Lax cookies; Render deployment enables Secure cookies.
- Adds one-time, 10-minute desktop pairing codes and revocable device credentials.
- Routes commands only to the signed-in account's paired desktop agent.
- The Windows agent makes outbound HTTPS polling requests. No router port forwarding or inbound PC port is required.
- The cloud service does not import or execute Windows automation tools. Desktop automation stays on the user's own PC.
- Adds PWA account/device UI and a Render Blueprint with persistent storage.

## Architecture

`Phone / browser -> HTTPS CLARA Cloud -> account-scoped command queue <- outbound HTTPS poll <- user's Windows agent -> local CLARA Assistant`

Each user must pair their own Windows machine. If the agent is offline, commands are rejected with an offline message rather than falsely reported as completed.

## Deploy to Render

1. The ZIP contains a top-level `CLARA_Advanced` folder. Create a **private GitHub repository** and upload the *contents inside* `CLARA_Advanced` to the repository root (so `render.yaml`, `cloud_server.py` and `requirements-cloud.txt` are at the root). Never commit `.env`, `.clara_device.json`, API keys or passwords.
2. In Render, choose **New + -> Blueprint** and connect the private repository containing `render.yaml`.
3. Review the Blueprint. It defines a paid Starter web service and a 1 GB persistent disk mounted at `/var/data`; the disk is required for the SQLite account/session/queue database in this beta implementation.
4. Deploy. Render sets `PORT`; the service binds to `0.0.0.0` and serves HTTPS through Render's managed edge.
5. Open the generated `https://<service>.onrender.com` URL. Create an account.

Do not use a free Render web service for this SQLite beta: free services have ephemeral filesystems and cannot attach persistent disks. Free services also spin down after 15 minutes idle. Render currently lists the smallest paid web-service compute at $7/month and persistent SSD storage at $0.25/GB/month, so this 1 GB disk makes the basic service roughly $7.25/month before taxes, usage or other charges. Check current pricing before deploying.

## Pair each Windows computer

1. Extract the same CLARA project ZIP on the Windows PC. Open PowerShell in the `CLARA_Advanced` folder.
2. Copy `.env.example` to `.env` with `Copy-Item .env.example .env`, then open `.env` in Notepad and add your own `ANTHROPIC_API_KEY` if you want Claude-powered planning. Save it and keep it on this PC; do not upload it to GitHub or Render. Basic rule-based local commands can run without this key.
3. Open the deployed CLARA HTTPS website and sign in.
4. Select **Pair a Windows computer**. The website displays a one-time code and the exact pairing command.
5. Paste the pairing command shown by the website (it begins with `cmd /c run_cloud_agent.cmd`). The command creates a private `.venv`, installs the project's Python dependencies, pairs this computer, and starts the agent. The first installation requires internet access and can take several minutes.
6. Keep the agent terminal open and keep the Windows PC awake and connected to the internet. The PWA device list should show the computer as online. If that PC sleeps, shuts down or the agent is closed, remote desktop actions will be unavailable until it reconnects.
7. Install the PWA from the browser menu on the phone if desired. Sign in using the same account. The phone can now send commands over any internet connection.

The `.clara_device.json` file contains a long-lived device credential. Keep it private. To disconnect a computer, revoke it in the CLARA account UI, then delete `.clara_device.json` from the PC. Re-pair to reconnect.

## Local development

```powershell
python -m pip install -r requirements.txt
$env:CLARA_DATA_DIR = "$PWD\data"
$env:CLARA_COOKIE_SECURE = "false"
uvicorn cloud_server:app --host 127.0.0.1 --port 8000
```

For local browser testing, use `http://127.0.0.1:8000`. For agent pairing against a local server, use `--server http://127.0.0.1:8000`; remote connections must use HTTPS.

## Important beta limitations / production checklist

This is a private beta foundation, not a finished commercial SaaS. Before accepting public customers, add verified email ownership, password reset, account deletion/export, explicit privacy/terms consent, abuse/rate limiting at the edge, billing/usage quotas, security monitoring, automated dependency scanning, stronger database migrations/backups, and a managed PostgreSQL database. The current SQLite deployment is intentionally single-instance and cannot be horizontally scaled. Review all local automation permissions and add per-tool approval policies before broad release.

Commands can control apps/files on the paired Windows computer according to the existing local CLARA automation registry. Only pair computers you own or administer. The desktop agent is not a remote desktop viewer and does not send screen contents to the cloud by default.

Browser speech recognition varies by browser and may use the browser vendor's recognition service. This PWA does not support reliable always-on listening while the phone is locked or the browser is backgrounded.
