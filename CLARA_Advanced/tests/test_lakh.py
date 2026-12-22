"""More than a lakh two-command sentences, run against a simulated Windows."""
from jarvis.assistant import Assistant
from jarvis.automation import Automation
from tests.test_stress import FakeWindows

COMMANDS = {
    "open chrome": [("start", "chrome.exe")], "launch notepad": [("start", "notepad.exe")],
    "open vs code": [("start_vscode",)], "lock my pc": [("lock",)],
    "skip the song": [("media", "next")], "next song": [("media", "next")],
    "change the song": [("media", "next")], "skip song 3 times": [("media", "next")] * 3,
    "pause": [("media", "pause")], "stop the music": [("media", "pause")],
    "resume the song": [("media", "play")], "volume up": [("press", "up", 5)],
    "decrease the volume": [("press", "down", 5)],
    "increase brightness to 80%": [("brightness", 80, 20)],
    "decrease brightness": [("brightness", None, -20)],
    "search google for python": [("search_web", "python")],
    "play kesariya": [("youtube_videos", "kesariya"),
                      ("open_url", "https://www.youtube.com/watch?v=aaaaaaaaaaa")],
}
PREFIX = ["", "please ", "can you ", "clara ", "hey clara ", "could you ", "just ",
          "i want you to ", "ok clara ", "can you please ", "will you ", "i want to ",
          "hey clara can you ", "now ", "would you ", "kindly "]
JOIN = [" and ", " then ", " and then ", " after that ", ", ", " and also "]
SUFFIX = ["", " please", " for me", "."]


def test_more_than_a_lakh_sentences(tmp_path):
    total, failed = 0, []
    for first, a in COMMANDS.items():
        for join in JOIN:
            for second, b in COMMANDS.items():
                for start in PREFIX:
                    for end in SUFFIX:
                        pc = FakeWindows()
                        Assistant("CLARA", automation=Automation(pc, [tmp_path])).handle(
                            start + first + join + second + end)
                        total += 1
                        after = b
                        if first == "play kesariya":  # skipping now means skipping on YouTube
                            after = []
                            for call in b:
                                after += ([("switch_back",), ("combo", "shift", "n")]
                                          if call == ("media", "next") else [call])
                        if [c for c in pc.calls if c[0] != "wait"] != a + after:
                            failed.append(start + first + join + second + end)
    print(f"\n{total} sentences, {total - len(failed)} understood, {len(failed)} failed")
    assert not failed, f"{len(failed)} of {total} failed, for example {failed[:8]}"
