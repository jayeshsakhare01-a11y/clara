"""Free AI on this laptop (Ollama). It only rewrites speech into approved commands."""
import json
import urllib.request

URL = "http://127.0.0.1:11434/api/"
TIMEOUT = float(__import__("os").getenv("CLARA_LOCAL_AI_TIMEOUT", "3.5"))  # fast fallback; deterministic commands never wait on this
ALLOWED = ("play", "search", "open", "close", "next", "previous", "pause", "resume",
           "volume", "set volume", "mute", "forward", "rewind", "scroll",
           "full screen", "lock", "time", "date", "set brightness", "set a timer",
           "weather")
SYSTEM = (
    "You are CLARA, a friendly laptop voice assistant. Never say you have done something. The text comes from speech "
    "recognition. If the user wants something done, set command to ONE of: "
    "play <song or mood> | search youtube for <x> | search spotify for <x> | "
    "search google for <x> | open <app> | close <app> | next song | next video | "
    "previous song | pause | resume | volume up | volume down | mute | forward | "
    "rewind | scroll down | full screen | time | date. "
    "Match music or videos to the user's mood. Otherwise leave command empty and "
    "answer in reply with one or two short, kind sentences."
)
SCHEMA = {"type": "object", "required": ["command", "reply"],
          "properties": {"command": {"type": "string"}, "reply": {"type": "string"}}}


class LocalBrain:
    def __init__(self, model: str):
        self.model = model
        self.history = []  # recent talk, so follow-ups make sense
        # never send localhost traffic through a proxy
        self.web = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def available(self) -> bool:
        try:
            with self.web.open(URL + "tags", timeout=3) as response:
                return self.model in response.read().decode()
        except OSError:
            return False

    def _send(self, body: dict) -> dict:
        request = urllib.request.Request(
            URL + "chat", json.dumps(body).encode(),
            {"Content-Type": "application/json"})
        with self.web.open(request, timeout=TIMEOUT) as response:
            return json.load(response)

    def warm(self) -> None:
        """Load the model early so the first sentence is not slow."""
        try:
            self._send({"model": self.model, "messages": [],
                        "stream": False, "keep_alive": "30m"})
        except (OSError, ValueError):
            pass

    def translate(self, text: str) -> tuple[str, str] | None:
        """(command, reply), or None if the AI is not working."""
        try:
            answer = self._send({
                "model": self.model, "stream": False, "keep_alive": "30m", "format": SCHEMA,
                "options": {"temperature": 0},
                "messages": [{"role": "system", "content": SYSTEM},
                             *self.history, {"role": "user", "content": text}],
            })
            data = json.loads(answer["message"]["content"])
            command = str(data["command"]).strip().lower()
            reply = str(data["reply"]).strip()
            self.history = [*self.history, {"role": "user", "content": text},
                            {"role": "assistant", "content": answer["message"]["content"]}][-8:]
        except (OSError, ValueError, KeyError, TypeError):
            return None
        return (command if command.startswith(ALLOWED) else ""), reply
