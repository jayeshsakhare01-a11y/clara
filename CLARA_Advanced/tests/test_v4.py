import time

from jarvis.assistant import Assistant
from jarvis.automation import Automation
from jarvis.memory import Memory
from jarvis.spotify import Spotify
from tests.test_stress import FakeWindows


class FakeSpotify:
    """Behaves like the Web API. 'works' = False means playback never starts."""
    def __init__(self, works=True):
        self.works, self.playing, self.sent = works, False, []

    def __call__(self, method, url, headers, data=None):
        path = url.split("/v1", 1)[1]
        self.sent.append((method, path.split("?")[0]))
        track = {"name": "Alfaaz", "uri": "t:1", "artists": [{"name": "Singer"}]}
        if path.startswith("/search"):
            return 200, {"tracks": {"items": [track]}, "artists": {"items": []}}
        if path == "/me/player/devices":
            return 200, {"devices": [{"id": "pc", "type": "Computer", "name": "PC"}]}
        if method == "PUT":
            self.playing = self.works and "/pause" not in path
            return 204, {}
        return 200, {"is_playing": self.playing, "item": track}


def clara(tmp_path, spotify=None, clock=time.time):
    pc = FakeWindows()
    client = Spotify({"expires": 9e12, "access": "x"}, spotify, lambda s: None) if spotify else None
    return pc, Assistant("CLARA", automation=Automation(pc, [tmp_path], client),
                         memory=Memory(tmp_path / "m.db", clock))


def test_spotify_plays_then_pauses(tmp_path):
    api = FakeSpotify()
    app = clara(tmp_path, api)[1]
    assert app.handle("play Alfaaz on Spotify") == "Playing Alfaaz by Singer on Spotify."
    assert app.handle("pause the song") == "Paused."


def test_spotify_never_claims_unconfirmed_playback(tmp_path):
    assert "could not confirm" in clara(tmp_path, FakeSpotify(works=False))[1].handle("play Alfaaz on Spotify")


def test_instagram_scroll_and_context(tmp_path):
    pc, app = clara(tmp_path)
    app.handle("play kesariya on youtube")
    pc.calls.clear()
    assert "2 scrolls down on Instagram" in app.handle("open Instagram and scroll down two posts")
    assert [c for c in pc.calls if c[0] == "combo"] == [("combo", "pagedown")] * 2
    app.handle("search travel reels")
    assert "instagram.com" in pc.calls[-1][1]


def test_folder_and_sort(tmp_path):
    (tmp_path / "Documents" / "college").mkdir(parents=True)
    pc, app = clara(tmp_path)
    assert "Sorted by last modified" in app.handle("open my college folder and sort files by last modified")
    assert pc.calls[-1][0] == "sort_folder"
    assert "could not find" in app.handle("open my office folder")


def test_spoken_timer(tmp_path):
    assert "3 minutes" in clara(tmp_path)[1].handle("set a timer for three minutes while music keeps playing")


def test_session_history_is_not_invented(tmp_path):
    now = [1000.0]
    app = clara(tmp_path, clock=lambda: now[0])[1]
    assert "no activity" in app.handle("what was I doing five minutes ago")
    now[0] += 60
    app.handle("open notepad")
    now[0] += 300
    assert "open notepad" in app.handle("what was I doing five minutes ago")


def test_accidental_repeat_is_ignored(tmp_path):
    pc, app = clara(tmp_path)
    app.handle("open chrome")
    assert "did not repeat" in app.handle("open chrome")
    assert len(pc.calls) == 1
