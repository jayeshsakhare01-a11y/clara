import pytest

from jarvis.assistant import Assistant
from jarvis.automation import Automation
from jarvis.memory import Memory
from tests.test_stress import FakeWindows

VIDEO = "https://www.youtube.com/watch?v=" + "a" * 11


def start(tmp_path, clock=None):
    """A fresh CLARA using the same memory file, like a restart."""
    pc = FakeWindows()
    memory = Memory(tmp_path / "m.db", *([clock] if clock else []))
    return pc, Assistant("CLARA", automation=Automation(pc, [tmp_path]), memory=memory)


@pytest.mark.parametrize("polite", ["", "please ", "can you ", "clara ", "i want you to "])
@pytest.mark.parametrize("verb", ["play", "open", "give me", "show me", "watch"])
@pytest.mark.parametrize("what", ["the video i watched recently", "that video that i recently watched",
                                  "my last video", "the video from before", "the video again"])
def test_recent_video_after_restart(tmp_path, polite, verb, what):
    start(tmp_path)[1].handle("play kesariya")
    pc, clara = start(tmp_path)
    clara.handle(f"{polite}{verb} {what}")
    assert pc.calls == [("open_url", VIDEO)]


def test_search_stays_on_spotify_after_restart(tmp_path):
    start(tmp_path)[1].handle("open Spotify and search kesariya")
    pc, clara = start(tmp_path)
    clara.handle("search Tera Fitoor")
    assert pc.calls == [("start", "spotify:search:tera%20fitoor")]


def test_important_mail_and_gmail_search(tmp_path):
    pc, clara = start(tmp_path)
    assert "can't read" in clara.handle("what are the important mails for me")
    clara.handle("search invoice")
    assert [c[1].split("#search/")[1] for c in pc.calls] == ["is%3Aimportant", "invoice"]


def test_learns_from_a_correction(tmp_path):
    clara = start(tmp_path)[1]
    clara.handle("open my music thing")
    clara.handle("no i meant open spotify")
    pc, clara = start(tmp_path)
    clara.handle("open my music thing")
    assert pc.calls == [("start", "spotify:")]


def test_teaching_facts_history_and_forgetting(tmp_path):
    now = [1000.0]
    pc, clara = start(tmp_path, lambda: now[0])
    clara.handle("when i say work time open chrome and notepad")
    clara.handle("work time")
    assert [c for c in pc.calls if c[0] != "wait"] == [("start", "chrome.exe"), ("start", "notepad.exe")]
    clara.handle("remember that my exam is on Friday")
    assert "friday" in clara.handle("when is my exam")
    clara.handle("remember my password is abc")
    now[0] += 7200
    assert "exam" in clara.handle("what did i say 2 hours ago")
    assert "abc" not in str(clara.memory._rows("SELECT * FROM log") + clara.memory._rows("SELECT * FROM facts"))
    clara.handle("forget everything")
    clara.handle("yes")
    assert clara.memory._rows("SELECT * FROM facts") == []


def test_exact_screenshot_sentence(tmp_path):
    pc, clara = start(tmp_path)
    clara.handle("play kesariya")
    pc.calls.clear()
    clara.handle("play the video on youtube i just watch recently")
    assert pc.calls == [("open_url", VIDEO)]
