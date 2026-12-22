"""Spotify Web API with OAuth (PKCE): no password or client secret is ever used."""
import base64, difflib, hashlib, json, os, secrets, sys, time, webbrowser
import urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

STORE = Path.home() / ".clara" / "spotify.bin"
REDIRECT = "http://127.0.0.1:8888/callback"
SCOPES = "user-read-playback-state user-modify-playback-state user-read-currently-playing"


def protect(data: bytes, decrypt: bool = False) -> bytes:
    """Windows DPAPI: only your Windows account can read the saved tokens."""
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]

    buffer = ctypes.create_string_buffer(data, len(data))
    source, out = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), Blob()
    call = ctypes.windll.crypt32.CryptUnprotectData if decrypt else ctypes.windll.crypt32.CryptProtectData
    if not call(ctypes.byref(source), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("Windows could not protect the Spotify tokens")
    result = ctypes.string_at(out.data, out.size)
    ctypes.windll.kernel32.LocalFree(out.data)
    return result


def web(method, url, headers, data=None):
    request = urllib.request.Request(url, data, headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            status, raw = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, raw = error.code, error.read()
    try:
        return status, json.loads(raw or b"{}")
    except ValueError:
        return status, {}


class Spotify:
    def __init__(self, tokens=None, send=web, wait=time.sleep):
        self.send, self.wait, self.tokens = send, wait, tokens
        if tokens is None:
            try:
                self.tokens = json.loads(protect(STORE.read_bytes(), decrypt=True))
            except (OSError, ValueError, AttributeError):
                self.tokens = None

    def ready(self) -> bool:
        return bool(self.tokens)

    def _request_token(self, form: dict) -> None:
        status, data = self.send("POST", "https://accounts.spotify.com/api/token",
                                 {"Content-Type": "application/x-www-form-urlencoded"},
                                 urllib.parse.urlencode(form).encode())
        if status != 200:
            raise OSError("Spotify sign-in expired. Run connect_spotify.cmd again.")
        old = self.tokens or {}
        self.tokens = {"client_id": form["client_id"], "access": data["access_token"],
                       "refresh": data.get("refresh_token") or old.get("refresh"),
                       "expires": time.time() + data["expires_in"] - 60}
        STORE.parent.mkdir(exist_ok=True)
        STORE.write_bytes(protect(json.dumps(self.tokens).encode()))

    def api(self, method, path, body=None):
        if time.time() > self.tokens["expires"]:
            self._request_token({"grant_type": "refresh_token", "client_id": self.tokens["client_id"],
                                 "refresh_token": self.tokens["refresh"]})
        status, data = self.send(method, "https://api.spotify.com/v1" + path,
                                 {"Authorization": "Bearer " + self.tokens["access"],
                                  "Content-Type": "application/json"},
                                 json.dumps(body).encode() if body else (b"" if method != "GET" else None))
        if status >= 400:
            reason = data.get("error", {}).get("message", "") if isinstance(data.get("error"), dict) else ""
            raise OSError(f"Spotify refused ({status}): {reason or 'no reason given'}")
        return data

    def device(self, start_app) -> str:
        for attempt in range(8):
            devices = [d for d in self.api("GET", "/me/player/devices").get("devices", [])
                       if not d.get("is_restricted")]
            devices.sort(key=lambda d: (not d.get("is_active"), d.get("type") != "Computer"))
            if devices:
                return devices[0]["id"]
            if attempt == 0:
                start_app("spotify:")
            self.wait(1)
        raise OSError("No Spotify device found. Open the Spotify app and sign in.")

    def state(self) -> dict:
        return self.api("GET", "/me/player")

    def confirm(self, test) -> dict | None:
        for _ in range(8):
            self.wait(0.6)
            state = self.state()
            if state and test(state):
                return state
        return None

    @staticmethod
    def describe(state: dict) -> str:
        item = state.get("item") or {}
        return f"{item.get('name', 'something')} by {', '.join(a['name'] for a in item.get('artists', []))}"

    def play(self, query: str, start_app) -> str:
        found = self.api("GET", "/search?type=track,artist&limit=10&q=" + urllib.parse.quote(query))
        tracks = found.get("tracks", {}).get("items", [])
        artists = found.get("artists", {}).get("items", [])
        wanted = query.lower()
        artist = next((a for a in artists[:3] if a["name"].lower() == wanted), None)
        if artist:
            body = {"context_uri": artist["uri"]}
            match = lambda s: artist["name"] in self.describe(s)
        elif tracks:
            # best title match; Spotify's own ranking breaks ties
            title = wanted.split(" by ")[0]
            track = max(tracks, key=lambda t: difflib.SequenceMatcher(None, title, t["name"].lower()).ratio())
            body = {"uris": [track["uri"]]}
            match = lambda s: (s.get("item") or {}).get("name") == track["name"]
        else:
            return f"Spotify found nothing for {query}."
        self.api("PUT", "/me/player/play?device_id=" + self.device(start_app), body)
        state = self.confirm(lambda s: s.get("is_playing") and match(s))
        if state:
            return f"Playing {self.describe(state)} on Spotify."
        return "Spotify accepted the request, but I could not confirm that it is playing."

    def control(self, action: str, level: int | None = None) -> str:
        before = self.state()
        if not before:
            return "Nothing is active on Spotify."
        old = (before.get("item") or {}).get("uri")
        if action == "volume":
            self.api("PUT", f"/me/player/volume?volume_percent={max(0, min(level, 100))}")
            test = lambda s: abs((s.get("device") or {}).get("volume_percent", -99) - level) <= 2
            done = f"Spotify volume is {level} percent."
        elif action in ("pause", "play"):
            if before.get("is_playing") == (action == "play"):
                return "It is already playing." if action == "play" else "It is already paused."
            self.api("PUT", f"/me/player/{action}")
            test = lambda s: s.get("is_playing") == (action == "play")
            done = "Playing." if action == "play" else "Paused."
        else:
            self.api("POST", f"/me/player/{action}")
            test = lambda s: (s.get("item") or {}).get("uri") != old or (s.get("progress_ms") or 0) < 3000
            done = ""
        state = self.confirm(test)
        if not state:
            return f"I sent {action}, but Spotify did not confirm it."
        return done or f"Now on {self.describe(state)}."

    def login(self, client_id: str) -> None:
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        state, result = secrets.token_urlsafe(16), {}

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
                if query.get("state") == state:
                    result.update(query)
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"You can close this tab and return to CLARA.")

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 8888), Handler)
        server.timeout = 180
        webbrowser.open("https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
            "client_id": client_id, "response_type": "code", "redirect_uri": REDIRECT, "scope": SCOPES,
            "state": state, "code_challenge_method": "S256", "code_challenge": challenge}))
        deadline = time.time() + 180
        while not result and time.time() < deadline:
            server.handle_request()
        server.server_close()
        if "code" not in result:
            raise OSError("Sign-in was not completed.")
        self._request_token({"grant_type": "authorization_code", "code": result["code"],
                             "redirect_uri": REDIRECT, "client_id": client_id, "code_verifier": verifier})


if __name__ == "__main__":
    print("Paste the Client ID of your Spotify app (not the secret):")
    try:
        spotify = Spotify()
        spotify.login(input("> ").strip())
        print("Connected. Devices:", [d["name"] for d in spotify.api("GET", "/me/player/devices")["devices"]])
    except OSError as error:
        sys.exit(f"Failed: {error}")
