# CLARA v7 local PWA notes (historical)

The original v7 web interface was a local/LAN remote control for the computer running CLARA. It was not designed for public internet exposure. Do not deploy `web_server.py` as a public service.

The cloud-connected beta architecture is documented in [`CLARA_CLOUD_DEPLOYMENT.md`](CLARA_CLOUD_DEPLOYMENT.md). It uses `cloud_server.py` for web accounts and one-time device pairing, and `cloud_agent.py` on each user's own Windows computer.

The browser speech-recognition mode remains foreground-only. It may stop when the phone locks or the PWA is backgrounded. The PWA uses HTTPS in cloud hosting, which is required by mobile browsers for microphone and installable service-worker features.
