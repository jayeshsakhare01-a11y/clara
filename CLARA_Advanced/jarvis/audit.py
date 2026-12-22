"""Action log in the user's .clara folder. Secrets are removed before writing."""
import json
import re
import time
from pathlib import Path

PATH = Path.home() / ".clara" / "audit.log"
SECRET = re.compile(r"(sk-ant-[\w-]+|Bearer\s+\S+|(?:password|passcode|token|secret|api[_-]?key)\S*\s*[:=]\s*\S+)", re.I)


def log(event: str, path=None, **fields) -> None:
    safe = {k: SECRET.sub("[hidden]", str(v)) for k, v in fields.items()}
    try:
        target = Path(path or PATH)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as file:
            file.write(json.dumps({"at": round(time.time(), 1), "event": event, **safe}) + "\n")
    except OSError:
        pass  # logging must never break CLARA
