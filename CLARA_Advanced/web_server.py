"""Local web bridge for CLARA. Serves the website and connects commands to main.py's assistant."""
import json
import os
import threading
import webbrowser
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from jarvis.runtime import build_assistant
from jarvis.speaker import current as current_voice, speak

ROOT = Path(__file__).resolve().parent
WEB_INDEX = ROOT / "web" / "index.html"
HOST = os.getenv("CLARA_WEB_HOST", "127.0.0.1")
WEB_TOKEN = os.getenv("CLARA_WEB_TOKEN", "").strip()
PORT = int(os.getenv("PORT", os.getenv("CLARA_WEB_PORT", "8765")))

_lock = threading.Lock()



CONFIG, ASSISTANT, HAS_LOCAL, HAS_PLANNER = build_assistant()


class ClaraHandler(BaseHTTPRequestHandler):
    def _send_json(self, code: int, data: dict) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        if self.path in ("/", "/index.html"):
            if not WEB_INDEX.exists():
                self._send_json(404, {"error": "web/index.html not found"})
                return
            html = WEB_INDEX.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return
        if self.path == "/manifest.webmanifest":
            self._send_file(ROOT / "web" / "manifest.webmanifest", "application/manifest+json")
            return
        if self.path == "/sw.js":
            self._send_file(ROOT / "web" / "sw.js", "application/javascript")
            return
        if self.path == "/api/status":
            self._send_json(200, {
                "ok": True,
                "name": ASSISTANT.name,
                "voice": current_voice(),
                "elevenlabs": bool(os.getenv("ELEVENLABS_API_KEY", "").strip()),
                "local_ai": HAS_LOCAL,
                "planner": HAS_PLANNER,
            })
            return
        self._send_json(404, {"error": "Not found"})

    def _send_file(self, path: Path, content_type: str) -> None:
        if not path.exists():
            self._send_json(404, {"error": "File not found"})
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        if self.path != "/api/command":
            self._send_json(404, {"error": "Not found"})
            return
        try:
            if WEB_TOKEN and not hmac.compare_digest(self.headers.get("X-Clara-Token", ""), WEB_TOKEN):
                self._send_json(401, {"ok": False, "error": "Unauthorized. Set your CLARA access token in the app settings."})
                return
            length = int(self.headers.get("Content-Length", "0"))
            if length < 0 or length > 16_384:
                self._send_json(413, {"ok": False, "error": "Request too large"})
                return
            raw = self.rfile.read(length).decode("utf-8")
            payload = json.loads(raw or "{}")
            cmd = str(payload.get("command", "")).strip()
            if not cmd:
                self._send_json(400, {"ok": False, "error": "Empty command"})
                return
            print(f"Web -> You: {cmd}")
            with _lock:
                reply = ASSISTANT.handle(cmd) or "Done."
            print(f"{ASSISTANT.name}: {reply}")
            if CONFIG.speak_replies and payload.get("speak", True):
                threading.Thread(target=speak, args=(reply,), daemon=True).start()
            self._send_json(200, {"ok": True, "reply": reply})
        except Exception as exc:
            self._send_json(500, {"ok": False, "error": str(exc)})

    def log_message(self, format: str, *args) -> None:
        return  # keep terminal output clean


def main() -> None:
    if HOST not in ("127.0.0.1", "localhost", "::1") and not WEB_TOKEN:
        raise RuntimeError("Refusing non-local bind without CLARA_WEB_TOKEN. Use the cloud relay for internet access.")
    server = ThreadingHTTPServer((HOST, PORT), ClaraHandler)
    display_host = "127.0.0.1" if HOST == "0.0.0.0" else HOST
    url = f"http://{display_host}:{PORT}"
    print(f"{ASSISTANT.name} web bridge running at {url}")
    if HOST == "0.0.0.0":
        print(f"LAN/mobile access: http://<YOUR-PC-LAN-IP>:{PORT}")
        print("Keep CLARA on a trusted network. Set CLARA_WEB_TOKEN before enabling LAN access.")
    print("Press Ctrl+C in this terminal to stop.")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping Clara web bridge.")
        server.server_close()


if __name__ == "__main__":
    main()
