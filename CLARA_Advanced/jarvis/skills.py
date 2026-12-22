"""Everyday skills like a smart speaker: timers, weather, maths, notes, jokes."""
import json
import os
import random
import re
import threading
import urllib.parse
import urllib.request
from pathlib import Path

from .speaker import speak

NOTES = Path(__file__).resolve().parent.parent / "notes.txt"
UNITS = {"second": 1, "minute": 60, "hour": 3600}
JOKES = ["Why do programmers prefer dark mode? Because light attracts bugs.",
         "I told my laptop I needed a break, so it froze.",
         "There are ten kinds of people: those who know binary and those who don't."]


def fetch(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=10) as response:
        return json.load(response)


def ring(label: str) -> None:
    message = f"Time is up: {label}."
    print(f"\nCLARA: {message}")
    speak(message)


def weather(city: str) -> str:
    if not city:
        return "Which city? Say, for example, weather in Pune."
    try:
        places = fetch("https://geocoding-api.open-meteo.com/v1/search?count=1&name="
                       + urllib.parse.quote(city)).get("results")
        if not places:
            return f"I could not find {city}."
        now = fetch("https://api.open-meteo.com/v1/forecast?current=temperature_2m,"
                    "relative_humidity_2m&latitude={latitude}&longitude={longitude}"
                    .format(**places[0]))["current"]
    except (OSError, ValueError, KeyError):
        return "I could not get the weather. Check your internet."
    return (f"{places[0]['name']} is {now['temperature_2m']} degrees Celsius with "
            f"{now['relative_humidity_2m']} percent humidity.")


NUMBERS = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
           "fifteen sixteen seventeen eighteen nineteen twenty").split()


def handle(said: str) -> str | None:
    said = re.sub(r" while (?:the |my )?(?:music|song|video)\b.*$", "", said)
    said = re.sub(r"\b(%s)\b(?= (?:second|minute|hour))" % "|".join(NUMBERS),
                  lambda m: str(NUMBERS.index(m[1]) + 1), said)
    if m := (re.fullmatch(r"(?:set|open|create)(?: a| an)? (?:timer|alarm)(?: for| of)? (\d+) (second|minute|hour)s?", said)
             or re.fullmatch(r"remind me (?:in|after) (\d+) (second|minute|hour)s?(?: to (.+))?", said)
             or re.fullmatch(r"remind me to (?P<what>.+) (?:in|after) (?P<n>\d+) (?P<u>second|minute|hour)s?", said)):
        g = m.groupdict()
        number, unit = (g["n"], g["u"]) if g else (m[1], m[2])
        label = g.get("what") or (m[3] if m.re.groups > 2 and not g else None) or "your timer"
        timer = threading.Timer(int(number) * UNITS[unit], ring, [label])
        timer.daemon = True
        timer.start()
        return f"Okay, {number} {unit}s for {label}. Keep me running."
    if m := re.fullmatch(r"(?:what(?:'s| is) |calculate )?(\d+(?:\.\d+)?) ?(plus|\+|minus|-|times|multiplied by|into|x|\*|divided by|/|percent of|% of) ?(\d+(?:\.\d+)?)", said):
        a, op, b = float(m[1]), m[2], float(m[3])
        if op in ("divided by", "/") and b == 0:
            return "I can't divide by zero."
        result = (a + b if op in ("plus", "+") else a - b if op in ("minus", "-")
                  else a / b if op in ("divided by", "/")
                  else a * b / 100 if op.endswith("of") else a * b)
        return f"The answer is {round(result, 4):g}."
    if m := re.fullmatch(r"(?:(?:what(?:'s| is)|how(?:'s| is)|tell me)(?: the)? )?(?:weather|temperature)(?: like)?(?: (?:in|of|at) (.+?))?(?: today)?", said):
        return weather(m[1] or os.getenv("CITY", ""))
    if m := re.fullmatch(r"(?:take|make|write|add)(?: a)? note(?: that| to|:)? (.+)", said):
        with NOTES.open("a", encoding="utf-8") as file:
            file.write(m[1] + "\n")
        return "Noted."
    if re.fullmatch(r"(?:read|show)(?: me)?(?: my)? notes", said):
        lines = NOTES.read_text(encoding="utf-8").splitlines() if NOTES.exists() else []
        return ". ".join(lines[-5:]) or "You have no notes."
    if re.fullmatch(r"(?:tell me )?(?:a )?joke|make me laugh", said):
        return random.choice(JOKES)
    if re.fullmatch(r"(?:who are you|what is your name|what's your name)", said):
        return "I am CLARA, your Cognitive Logic and Automated Response Assistant."
    return None
