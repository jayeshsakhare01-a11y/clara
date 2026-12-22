import pytest

from jarvis import skills
from jarvis.assistant import Assistant
from jarvis.automation import Automation
from jarvis.wake import after_wake
from tests.test_stress import FakeWindows


def make(tmp_path, local=None):
    pc = FakeWindows()
    return pc, Assistant("CLARA", automation=Automation(pc, [tmp_path]), local=local)


@pytest.mark.parametrize("heard, command", [
    ("Clara open Chrome", "open Chrome"), ("hey Claire, skip the song", "skip the song"),
    ("open chrome Clara", "open chrome"), ("Clara", ""), ("open chrome", None),
])
def test_wake_word(heard, command):
    assert after_wake(heard) == command


@pytest.mark.parametrize("said, times", [("skip 3 times", 3), ("can you skip song 100 times", 100)])
def test_skip_many_times(tmp_path, said, times):
    pc, clara = make(tmp_path)
    clara.handle(said)
    assert [c for c in pc.calls if c[0] != "wait"] == [("media", "next")] * times and clara.running


@pytest.mark.parametrize("said, call", [
    ("decrease britness for my pc", ("brightness", None, -20)),
    ("set brightness to 70", ("brightness", 70, 20)),
    ("open whatsapp web", ("open_url", "https://web.whatsapp.com")),
])
def test_screenshot_commands(tmp_path, said, call):
    pc, clara = make(tmp_path)
    clara.handle(said)
    assert pc.calls == [call]


@pytest.mark.parametrize("answer", [("close", ""), ("", "I have done it.")])
def test_ai_cannot_close_clara_or_pretend(tmp_path, answer):
    class AI:
        translate = staticmethod(lambda text: answer)

    clara = make(tmp_path, AI())[1]
    assert clara.handle("turn the thing purple") == "I can't do that yet."
    assert clara.running


@pytest.mark.parametrize("a", range(1, 21))
@pytest.mark.parametrize("b", range(1, 11))
def test_sums(a, b):
    assert skills.handle(f"what is {a} times {b}") == f"The answer is {a * b}."


def test_timer_weather_and_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(skills, "NOTES", tmp_path / "notes.txt")
    answers = iter([{"results": [{"name": "Pune", "latitude": 1, "longitude": 2}]},
                    {"current": {"temperature_2m": 25, "relative_humidity_2m": 40}}])
    monkeypatch.setattr(skills, "fetch", lambda url: next(answers))
    assert "25 degrees" in skills.handle("weather in pune")
    assert "5 minutes" in skills.handle("set a timer for 5 minutes")
    assert "call mom" in skills.handle("remind me to call mom in 2 hours")
    skills.handle("take a note buy milk")
    assert skills.handle("read my notes") == "buy milk"


@pytest.mark.parametrize("said, calls", [
    ("open Spotify and skip song 100 time", [("start", "spotify:")] + [("media", "next")] * 100),
    ("go to Spotify and keep the song 100 times", [("start", "spotify:")] + [("media", "next")] * 100),
    ("open YouTube and I just watch a video playlist video",
     [("youtube_videos", "popular songs playlist"),
      ("open_url", "https://www.youtube.com/watch?v=aaaaaaaaaaa")]),
    ("open Spotify and search a song for Tu chahiye", [("start", "spotify:search:tu%20chahiye")]),
    ("open chrome and notepad", [("start", "chrome.exe"), ("start", "notepad.exe")]),
    ("increase brightness to the normal level", [("brightness", 60, 20)]),
])
def test_latest_screenshot(tmp_path, said, calls):
    pc, clara = make(tmp_path)
    clara.handle(said)
    assert [c for c in pc.calls if c[0] != "wait"] == calls


def test_follow_ups_and_confirmation(tmp_path):
    pc, clara = make(tmp_path)
    clara.handle("decrease brightness")
    clara.handle("a bit more")
    clara.handle("again")
    assert pc.calls == [("brightness", None, -20)] * 3
    pc.calls.clear()
    assert "yes" in clara.handle("close notepad and open chrome")
    assert pc.calls == []


@pytest.mark.parametrize("said", ["search google for how to open and close a file",
                                  "type open and close", "play rock and roll"])
def test_and_inside_one_command_is_not_split(said):
    from jarvis.compound import split

    assert split(said) == [said]
