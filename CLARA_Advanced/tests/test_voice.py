from contextlib import nullcontext

import pytest
import speech_recognition as sr

from jarvis.voice import CHUNK, VoiceError, VoiceInput

QUIET = bytes(CHUNK * 2)
LOUD = b"\x00\x10" * CHUNK


class FakeStream:
    def __init__(self, chunks):
        self.chunks = iter(chunks)

    def read(self, size):
        return next(self.chunks, QUIET), False


def make_voice(chunks, result):
    voice = VoiceInput(open_stream=lambda: nullcontext(FakeStream([QUIET] * 3 + chunks)))
    voice.threshold = 200

    def recognize(audio, language, **options):
        if isinstance(result, Exception):
            raise result
        return result

    voice.recognizer.recognize_google = recognize
    return voice


def test_speech_is_recorded_and_recognized():
    assert make_voice([LOUD] * 5, "what time").listen() == "what time"


def test_silence_returns_none():
    assert make_voice([], "unused").listen() is None


def test_unclear_speech_returns_none():
    assert make_voice([LOUD] * 2, sr.UnknownValueError()).listen() is None


def test_internet_problem_is_reported():
    with pytest.raises(VoiceError):
        make_voice([LOUD] * 2, sr.RequestError("offline")).listen()


def test_missing_microphone_is_reported():
    def broken():
        raise OSError("no default input device")

    with pytest.raises(VoiceError):
        VoiceInput(open_stream=broken).listen()


def test_single_click_is_ignored():
    assert make_voice([LOUD], "unused").listen() is None


def test_short_pause_does_not_cut_the_sentence():
    chunks = [LOUD] * 3 + [QUIET] * 12 + [LOUD] * 3
    assert len(make_voice(chunks, "x")._record()) > 18 * CHUNK * 2


def test_the_guess_that_is_a_command_wins():
    from jarvis.voice import pick

    guesses = {"alternative": [{"transcript": "hopen chrome"}, {"transcript": "open chrome"}]}
    assert pick(guesses) == "open chrome"
    assert pick([]) is None


def test_a_long_command_with_a_late_pause_is_not_cut_off():
    # 12.5 s of speech, a 2 s pause, then more speech: the old 15 s cap and 1.5 s pause would cut this
    chunks = [LOUD] * 125 + [QUIET] * 20 + [LOUD] * 20
    assert len(make_voice(chunks, "x")._record()) > 160 * CHUNK * 2


def test_a_two_second_pause_early_on_still_ends_the_command():
    chunks = [LOUD] * 30 + [QUIET] * 20 + [LOUD] * 20
    assert len(make_voice(chunks, "x")._record()) < 60 * CHUNK * 2
