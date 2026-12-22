"""Thousands of ways of saying commands, run against a simulated Windows."""
from jarvis.assistant import Assistant
from jarvis.automation import Automation

PREFIX = ["", "please ", "can you ", "jarvis ", "hey jarvis ", "could you please ",
          "i want you to ", "just ", "ok jarvis ", "will you ", "now ", "can you please ", "clara ", "hey clara "]
SUFFIX = ["", " please", " for me", " now", ".", "?"]
CASES = {
    ("start", "chrome.exe"): "open chrome|open google chrome|launch chrome|start chrome|open the chrome browser|open chrome app|open crome|chrome kholo|chrome open karo",
    ("start", "spotify:"): "open spotify|open my spotify app|spotify kholo|open spotifi",
    ("start", "notepad.exe"): "open notepad|open note pad|start notepad|notepad kholo",
    ("start_vscode",): "open vs code|open visual studio code|open bs code",
    ("open_url", "https://www.youtube.com"): "open youtube|youtube kholo|go to youtube",
    ("youtube_videos", "kesariya"): "play kesariya|play the song kesariya|kesariya bajao|kesariya chalao|put on kesariya|listen to kesariya|open youtube and play kesariya|youtube pe kesariya chalao|play kesariya on youtube",
    ("start", "spotify:search:kesariya"): "play kesariya on spotify|search kesariya on spotify|open spotify and search kesariya|spotify pe kesariya bajao|open spotify and play kesariya",
    ("search_web", "python"): "search google for python|google python|search python|look up python|open chrome and search python|open google and search for python",
    ("media", "next"): "next song|skip the song|skip this song|change the song|play next song|play another song|play something else|i don't like this song|agla gaana|gaana change karo",
    ("media", "pause"): "pause|stop the song|pause the video|stop the music|stop playing|turn off the music|gaana band karo",
    ("media", "play"): "resume|resume the song|continue the video|play music|start the music",
    ("press", "up", 5): "volume up|increase the volume|increase volume|make it louder|louder|awaaz badhao|volume badhao",
    ("press", "down", 5): "volume down|decrease the volume|lower the volume|make it quieter|awaaz kam karo|volume kam karo",
    ("lock",): "lock my pc|lock the laptop",
}


class FakeWindows:
    def __init__(self):
        self.calls = []

    def browser_playing(self):
        return None

    def wait_for_video(self, before):
        return None

    def confirm_app(self, process):
        return True

    def volume_level(self):
        return None

    def focus(self, word):
        return True

    def installed_apps(self):
        return []

    def youtube_videos(self, query):
        self.calls.append(("youtube_videos", query))
        return ["a" * 11]

    def __getattr__(self, name):
        return lambda *args: self.calls.append((name, *args)) or True


def test_thousands_of_sentences(tmp_path):
    total, failed = 0, []
    for expected, phrases in CASES.items():
        for phrase in phrases.split("|"):
            for start in PREFIX:
                for end in SUFFIX:
                    pc = FakeWindows()
                    Assistant(automation=Automation(pc, [tmp_path])).handle(start + phrase + end)
                    total += 1
                    if not pc.calls or pc.calls[0] != expected:
                        failed.append(start + phrase + end)
    print(f"\n{total} sentences, {total - len(failed)} understood, {len(failed)} failed")
    print("\n".join(sorted({f for f in failed if not f.startswith(tuple(PREFIX[1:])) and f[-1].isalpha()})))
    assert not failed, f"{len(failed)} of {total} failed, for example {failed[:5]}"
