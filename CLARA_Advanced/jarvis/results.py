"""Every action reports done, failed or unverified. Unknown means unverified."""
import re

FAILED = re.compile(r"^(I could not|I couldn't|I can't|Spotify (found nothing|refused)|No Spotify|"
                    r"Nothing is|Nothing from|The app would not|I don't see|Connect Spotify|"
                    r"I don't open|I am not allowed|Open a folder first)", re.I)


class Result(str):
    """Text that still behaves like a string, plus status and evidence."""

    def __new__(cls, text, status="unverified", evidence=None, choices=None, data=None):
        obj = super().__new__(cls, text)
        obj.status, obj.evidence, obj.choices, obj.data = status, evidence, choices, data
        return obj


def done(text, evidence):
    return Result(text, "done", evidence)


def failed(text, evidence=None):
    return Result(text, "failed", evidence)


def unverified(text, evidence=None):
    return Result(text, "unverified", evidence)


def classify(reply) -> Result:
    if isinstance(reply, Result):
        return reply
    text = str(reply)
    return Result(text, "failed" if FAILED.match(text) else "unverified")
