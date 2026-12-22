import pytest

from jarvis.automation import Automation


class FakeWindows:
    def __init__(self):
        self.calls = []
        self.installed_apps = lambda: []
        self.browser_playing = lambda: None
        self.wait_for_video = lambda before: None
        self.confirm_app = lambda process: True
        self.volume_level = lambda: None
        self.youtube_videos = lambda q: (self.calls.append(("youtube_videos", q))
                                         or ["a" * 11, "b" * 11])

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, *args)) or True


@pytest.fixture
def pc(tmp_path):
    docs = tmp_path / "Documents"
    (docs / "college").mkdir(parents=True)
    (docs / "resume.pdf").write_text("x")
    (docs / "resume.bat").write_text("x")
    return Automation(FakeWindows(), [tmp_path])


@pytest.mark.parametrize("said, call", [
    ("Jarvis, open Chrome.", ("start", "chrome.exe")),
    ("can you launch VS Code", ("start_vscode",)),
    ("open Spotify", ("start", "spotify:")),
    ("play Arijit Singh", ("youtube_videos", "arijit singh")),
    ("search Google for cybersecurity projects", ("search_web", "cybersecurity projects")),
    ("volume up", ("press", "up", 5)),
    ("next song", ("media", "next")),
])
def test_commands(pc, said, call):
    pc.handle(said)
    assert call in pc.system.calls


def test_college_folder(pc):
    assert pc.handle("open my college folder") == "Opening college."


def test_search_skips_scripts_and_opens_by_number(pc):
    pc.handle("search file resume")
    assert [p.name for p in pc.results] == ["resume.pdf"]
    assert pc.handle("open number one") == "Opening resume.pdf."


def test_close_needs_a_yes(pc):
    assert "confirm" in pc.handle("close notepad")
    assert pc.system.calls == []
    pc.handle("yes")
    assert pc.system.calls == [("close", "notepad.exe")]


def test_unapproved_apps_are_refused(pc):
    pc.handle("open cmd")
    pc.handle("close windows")
    assert pc.system.calls == []


def test_other_speech_is_left_alone(pc):
    assert pc.handle("what time is it") is None
    assert pc.handle("close jarvis") is None


def test_web_search_words_are_not_taken_as_commands(pc):
    pc.handle("search Google for phone volume problems")
    assert pc.system.calls == [("search_web", "phone volume problems")]


@pytest.mark.parametrize("said", [
    "open Spotify and search for Tu chahiye",
    "open Spotify and search a song for Tu chahiye",
    "in the Spotify Search tu chahiye",
    "open Spotify and search Tu chahiye",
])
def test_sentences_from_the_screenshot(pc, said):
    pc.handle(said)
    assert pc.system.calls == [("start", "spotify:search:tu%20chahiye")]


def test_search_stays_in_spotify_after_opening_it(pc):
    pc.handle("open Spotify")
    pc.handle("search tu chahiye")
    assert pc.system.calls[-1] == ("start", "spotify:search:tu%20chahiye")


def test_any_installed_app_opens_but_not_system_tools(pc):
    pc.system.installed_apps = lambda: [("WhatsApp", "wa.id"),
                                        ("Windows PowerShell", "ps.id")]
    assert pc.handle("open WhatsApp") == "Opening WhatsApp."
    assert pc.system.calls == [("start", "shell:AppsFolder\\wa.id")]
    assert "system tools" in pc.handle("open powershell")


def test_forward_goes_to_the_other_window(pc):
    pc.handle("skip forward")
    assert pc.system.calls == [("switch_back",), ("combo", "right")]


def test_questions_open_google_but_time_stays_local(pc):
    pc.handle("what is python")
    assert pc.system.calls == [("search_web", "what is python")]
    assert pc.handle("what is the time") is None


@pytest.mark.parametrize("said, call", [
    ("skip the song", ("media", "next")),
    ("change the song", ("media", "next")),
    ("skip the video", ("combo", "shift", "n")),
    ("play any song of Justin Bieber", ("youtube_videos", "justin bieber")),
    ("search GGG on Spotify", ("start", "spotify:search:ggg")),
    ("I am feeling sad", ("youtube_videos", "calm comforting songs")),
])
def test_natural_commands(pc, said, call):
    pc.handle(said)
    assert call in pc.system.calls


def test_play_first_video_opens_it(pc):
    pc.handle("search YouTube for python")
    pc.handle("play first video on YouTube")
    assert pc.system.calls[-1] == ("open_url", "https://www.youtube.com/watch?v=" + "a" * 11)


def test_local_ai_can_only_use_approved_commands():
    from jarvis.local_brain import LocalBrain

    brain = LocalBrain("x")
    brain._send = lambda body: {"message": {"content": '{"command":"yes","reply":""}'}}
    assert brain.translate("go on") == ("", "")


@pytest.mark.parametrize("said, call", [
    ("stop the song", ("media", "pause")),
    ("resume the video", ("media", "play")),
    ("on Spotify I just search duru duru play the song", ("start", "spotify:search:duru%20duru")),
])
def test_latest_screenshot(pc, said, call):
    pc.handle(said)
    assert pc.system.calls == [call]


def test_first_song_of_search_uses_the_last_search(pc):
    pc.handle("play duru duru on Spotify")
    pc.handle("play the first song by search")
    assert ("youtube_videos", "duru duru") in pc.system.calls


def test_change_voice(pc, tmp_path, monkeypatch):
    monkeypatch.setattr("jarvis.speaker.CHOICE", tmp_path / "voice.txt")
    assert "british woman" in pc.handle("change your voice")


@pytest.mark.parametrize("start", ["", "please ", "can you ", "jarvis ", "hey jarvis, ", "could you "])
@pytest.mark.parametrize("command, call", [
    (f"{verb} {thing}", ("media", action))
    for verbs, action in ((("pause", "stop"), "pause"), (("resume", "continue"), "play"))
    for verb in verbs for thing in ("the song", "the video", "the music", "this song", "this video")
] + [(f"{verb} the song", ("media", "next")) for verb in ("skip", "change", "next")])
@pytest.mark.parametrize("end", ["", " please", "."])
def test_many_ways_of_saying_it(pc, start, command, end, call):
    pc.handle(start + command + end)
    assert pc.system.calls == [call]
