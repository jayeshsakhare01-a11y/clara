"""Finds the name CLARA in what was heard, including common mishearings."""
import re

NAME = r"\b(?:clara|klara|claire|clare|clera|cara)\b"


def after_wake(text: str) -> str | None:
    """None if CLARA was not called, else the command ('' for just the name)."""
    match = re.search(NAME, text.lower())
    if not match:
        return None
    after = text[match.end():].strip(" ,.!?")
    before = re.sub(r"\b(hey|hi|hello|ok|okay)\b", "", text[:match.start()].lower())
    return after or before.strip(" ,.!?")
