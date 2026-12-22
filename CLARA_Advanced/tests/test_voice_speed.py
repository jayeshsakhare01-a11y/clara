import random
from array import array
from contextlib import nullcontext

import pytest

from jarvis.ducking import Ducker
from jarvis.voice import CHUNK, RATE, VoiceInput, repair


def chunk(level):
    return array("h", [random.choice((-level, level)) for _ in range(CHUNK)]).tobytes()


class Stream:
    def __init__(self, levels, tail=400):
        self.levels, self.tail = iter(levels), tail

    def read(self, n):
        return chunk(next(self.levels, self.tail)), False


def recorded_seconds(levels, tail=400, threshold=60):
    random.seed(1)
    voice = VoiceInput(open_stream=lambda: nullcontext(Stream(levels, tail)))
    voice.threshold = threshold
    sound = voice._record()
    return None if sound is None else len(sound) / 2 / RATE


SPEECH = [2000, 1800, 2200, 1500] * 12  # about 5 seconds
QUIET_START = [30] * 3 + [30] * 10


def music(n):
    return [400 + random.choice((-80, 0, 80)) for _ in range(n)]


def test_quiet_room_is_unchanged():
    assert 5 < recorded_seconds(QUIET_START + [30] * 8 + SPEECH + [30] * 40, tail=30) < 8


def test_music_playing_no_longer_runs_to_the_limit():
    random.seed(2)
    seconds = recorded_seconds(QUIET_START + music(8) + SPEECH + music(500))
    assert seconds < 10  # it was 45 seconds before the fix


@pytest.mark.parametrize("music_level", [250, 400, 700])
def test_different_music_volumes(music_level):
    random.seed(3)
    loud = [music_level + random.choice((-50, 0, 50)) for _ in range(500)]
    assert recorded_seconds(QUIET_START + loud[:8] + SPEECH + loud, tail=music_level) < 10


def test_waiting_for_the_wake_word_ignores_steady_music():
    random.seed(4)
    voice = VoiceInput(open_stream=lambda: nullcontext(Stream(music(500))))  # music was already playing
    voice.threshold, voice.quiet = 60, True
    assert voice._record() is None  # music alone is not speech, so nothing is sent to Google


def test_steady_loud_speech_is_not_mistaken_for_music():
    assert recorded_seconds(QUIET_START + [1800] * 150 + [30] * 40, tail=30) > 15


def test_a_long_command_over_music_is_kept():
    random.seed(5)
    long_command = SPEECH * 3  # about 15 seconds of speech with word gaps
    assert recorded_seconds(QUIET_START + music(8) + long_command + music(300)) > 14


@pytest.mark.parametrize("heard, fixed", [
    ("paws the song", "pause the song"), ("pass the music", "pause the music"),
    ("pause the song", "pause the song"), ("plaay the song", "play the song"),
    ("open spotify", "open spotify"), ("pass me the salt", "pass me the salt"),
])
def test_first_word_repairs(heard, fixed):
    assert repair(heard) == fixed


class Volume:
    def __init__(self, level=0.8):
        self.level = level

    def master_volume(self, set_to=None):
        now = self.level
        if set_to is not None:
            self.level = set_to
        return now


def test_volume_is_lowered_then_restored():
    system, voice = Volume(), None
    ducker = Ducker(system)
    ducker.duck()
    assert system.level == 0.12
    ducker.unduck()
    assert system.level == 0.8


def test_a_volume_you_changed_yourself_is_not_overwritten():
    system = Volume()
    ducker = Ducker(system)
    ducker.duck()
    system.level = 0.5  # you turned it up while CLARA was listening
    ducker.unduck()
    assert system.level == 0.5


def test_volume_is_restored_even_if_the_microphone_fails():
    system = Volume()
    ducker = Ducker(system)

    def broken():
        raise OSError("no microphone")

    voice = VoiceInput(open_stream=broken)
    voice.duck, voice.unduck = ducker.duck, ducker.unduck
    with pytest.raises(OSError):
        voice._record()
    assert system.level == 0.8


def test_listening_time_is_recorded():
    random.seed(6)
    voice = VoiceInput(open_stream=lambda: nullcontext(Stream(QUIET_START + SPEECH + [30] * 30, tail=30)))
    voice.threshold = 60
    voice.recognizer.recognize_google = lambda audio, language, **kw: "x"
    voice.listen()
    assert "listening" in voice.timings and "recognizing" in voice.timings


def test_speech_over_music_is_heard_in_wake_mode():
    random.seed(7)
    voice = VoiceInput(open_stream=lambda: nullcontext(Stream(music(40) + SPEECH + music(500))))
    voice.threshold, voice.quiet = 60, True
    sound = voice._record()
    assert sound is not None and len(sound) / 2 / RATE < 12
