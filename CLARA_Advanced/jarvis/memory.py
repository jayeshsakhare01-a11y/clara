"""CLARA's long-term memory: a small database on this laptop only."""
import re
import sqlite3
import time
from pathlib import Path

PRIVATE = re.compile(r"\b(password|passcode|otp|pin|cvv|card number)\b")
UNITS = {"minute": 60, "hour": 3600, "day": 86400}
HISTORY = "https://www.youtube.com/feed/history"


class Memory:
    def __init__(self, path=None, clock=time.time):
        # Outside the project folder, so a new version keeps the memory
        path = Path(path or Path.home() / ".clara" / "memory.db")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.clock = clock
        self.started = clock()  # this session
        self.db = sqlite3.connect(path)
        self.db.executescript(
            "CREATE TABLE IF NOT EXISTS log(at REAL, said TEXT, reply TEXT);"
            "CREATE TABLE IF NOT EXISTS played(at REAL, kind TEXT, label TEXT, url TEXT);"
            "CREATE TABLE IF NOT EXISTS facts(fact TEXT UNIQUE);"
            "CREATE TABLE IF NOT EXISTS pairs(key TEXT PRIMARY KEY, value TEXT);")

    def _write(self, sql: str, *values) -> None:
        with self.db:
            self.db.execute(sql, values)

    def _rows(self, sql: str, *values) -> list:
        return self.db.execute(sql, values).fetchall()

    def add(self, said: str, reply: str) -> None:
        if not PRIVATE.search(said):
            self._write("INSERT INTO log VALUES(?,?,?)", self.clock(), said, reply)

    def played(self, kind: str, label: str, url: str) -> None:
        self._write("INSERT INTO played VALUES(?,?,?,?)", self.clock(), kind, label, url)

    def get(self, key: str) -> str | None:
        rows = self._rows("SELECT value FROM pairs WHERE key=?", key)
        return rows[0][0] if rows else None

    def set(self, key: str, value: str) -> None:
        self._write("INSERT OR REPLACE INTO pairs VALUES(?,?)", key, value)

    def meaning(self, said: str) -> str | None:
        """What you taught CLARA that a sentence means."""
        return self.get("learned:" + said)

    def learn(self, said: str, meant: str) -> None:
        if not PRIVATE.search(said + meant):
            self.set("learned:" + said, meant)

    def clear(self) -> str:
        for table in ("log", "played", "facts", "pairs"):
            self._write(f"DELETE FROM {table}")
        return "I have forgotten everything."

    def command(self, said: str, automation) -> str | None:
        """Questions and orders about memory. None if this is not one."""
        system = automation.system
        if m := re.fullmatch(r"what (?:was i doing|did i do|have i done|was i up to)(?: (\w+) (minute|hour)s? (?:ago|before))?", said):
            words = "one two three four five six seven eight nine ten".split()
            count = words.index(m[1]) + 1 if m[1] in words else int(m[1]) if (m[1] or "").isdigit() else 0
            until = self.clock() - count * UNITS.get(m[2], 0)
            if until < self.started:
                return "This session started after that time, so I have no activity for it."
            rows = self._rows("SELECT said, reply FROM log WHERE at BETWEEN ? AND ? ORDER BY at DESC LIMIT 3",
                              self.started, until)
            return (" ".join(f"You asked: {s}. I answered: {r}" for s, r in reversed(rows))
                    if rows else "I have no recorded activity for that time.")
        if m := re.fullmatch(r"(?:show |open )?(?:me )?(?:my )?(?:youtube |watch )history", said):
            system.open_url(HISTORY)
            return "Opening your YouTube history."
        if re.match(r"(?:what|which) .*\b(?:watch|watched|play|played|listen|listened)\b", said):
            rows = self._rows("SELECT label FROM played ORDER BY at DESC LIMIT 5")
            return ("Recently I played: " + ", ".join(r[0] for r in rows) + "."
                    if rows else "I have not played anything yet.")
        if (re.match(r"(?:play|open|give|show|watch)\b", said)
                and re.search(r"\b(video|song|music)\b", said)
                and re.search(r"\b(recently|recent|last|just watched|just played|earlier|before|again)\b", said)
                and not re.search(r"\b(next|previous)\b", said)):
            kind = ("video" if "video" in said else "song")
            rows = (self._rows("SELECT label,url FROM played WHERE kind=? ORDER BY at DESC LIMIT 1", kind)
                    or self._rows("SELECT label,url FROM played ORDER BY at DESC LIMIT 1"))
            if not rows:
                system.open_url(HISTORY)
                return "I have no record yet, so I opened your YouTube history."
            label, url = rows[0]
            system.open_url(url) if url.startswith("http") else system.start(url)
            return f"Opening your last one: {label}."
        if m := re.fullmatch(r"what did (?:i|we) (?:say|ask|tell you)(?: (\d+) (minute|hour|day)s? (?:ago|before))?", said):
            until = self.clock() - int(m[1]) * UNITS[m[2]] if m[1] else self.clock()
            rows = self._rows("SELECT said FROM log WHERE at<=? ORDER BY at DESC LIMIT 3", until)
            return ("You said: " + "; ".join(r[0] for r in reversed(rows)) + "."
                    if rows else "I have nothing from that time.")
        if m := re.fullmatch(r"(?:remember|keep in mind)(?: that)? (.+)|(my name is .+)", said):
            fact = m[1] or m[2]
            if PRIVATE.search(fact):
                return "I don't store passwords or card details."
            self._write("INSERT OR IGNORE INTO facts VALUES(?)", fact)
            return f"I will remember that {fact}."
        if re.fullmatch(r"what do you (?:remember|know)(?: about me)?", said):
            rows = self._rows("SELECT fact FROM facts")
            return "; ".join(r[0] for r in rows) + "." if rows else "You have not asked me to remember anything."
        if m := re.fullmatch(r"(?:what|who|where|when) (?:is|are|was) (my .+)", said):
            rows = self._rows("SELECT fact FROM facts WHERE fact LIKE ? ORDER BY rowid DESC", f"%{m[1]}%")
            return f"You told me: {rows[0][0]}." if rows else None
        if re.fullmatch(r"(?:forget everything|clear (?:your |my )?memory)", said):
            automation.pending = self.clear
            return "Should I erase my whole memory? Say yes to confirm."
        if m := re.fullmatch(r"when i say (.+?),? (?:then |you should |do )?((?:open|play|close|search|volume|set|skip|pause)\b.*)", said):
            self.learn(m[1], m[2])
            return f"Learned. When you say {m[1]}, I will {m[2]}."
        return None
