"""Records from the microphone and turns speech into text."""
from array import array
from collections import deque

import difflib
import re
import time

import speech_recognition as sr

from .understand import normalize

VERBS = ("open", "close", "play", "search", "pause", "resume", "stop", "next",
         "skip", "volume", "change", "what", "lock", "type")
RATE = 16000
CHUNK = 1600  # 0.1 second of sound


class VoiceError(Exception):
    """A microphone or internet problem the user should know about."""


def loudness(chunk: bytes) -> float:
    samples = array("h", chunk)
    return (sum(s * s for s in samples) / max(len(samples), 1)) ** 0.5


def boost(sound: bytes) -> bytes:
    """Make a quiet recording louder (up to 8x) without distortion."""
    samples = array("h", sound)
    peak = max(map(abs, samples), default=0)
    if not peak:
        return sound
    gain = max(1.0, min(20000 / peak, 8.0))
    return array("h", (int(s * gain) for s in samples)).tobytes()


HEARD_AS_PAUSE = {"paws", "pours", "pose", "post", "pass", "paused"}


def repair(text: str | None) -> str | None:
    """Fix a misheard first word ('paws the song') so the quick commands, not the slow AI, handle it."""
    if not text:
        return text
    first, _, rest = text.partition(" ")
    word = first.lower()
    known = [v for v in VERBS if v != "what"]
    if word in known or not re.match(r"(the|this|that|my|it|song|music|video|track)\b", rest.lower()):
        return text
    if word in HEARD_AS_PAUSE:
        return "pause " + rest
    close = difflib.get_close_matches(word, known, 1, 0.75)
    return f"{close[0]} {rest}" if close else text


def pick(result) -> str | None:
    """Choose among Google's guesses: prefer one that starts like a command."""
    if isinstance(result, str):
        return result
    if not result:
        return None
    guesses = [a["transcript"] for a in result["alternative"]]
    for guess in guesses:
        if normalize(guess).startswith(VERBS):
            return guess
    return guesses[0]


class VoiceInput:
    def __init__(self, language="en-IN", mic_index=None, open_stream=None):
        self.language = language
        self.mic_index = mic_index
        self.open_stream = open_stream or self._open_microphone
        self.recognizer = sr.Recognizer()
        self.threshold = None
        self.quiet = False  # True while waiting for the wake word
        self.duck = self.unduck = None  # lower and restore the volume while listening
        self.timings = {}
        self.room = deque(maxlen=30)  # the last 3 seconds of room sound, kept between listens (wake mode)

    def _open_microphone(self):
        import sounddevice as sd

        return sd.RawInputStream(
            samplerate=RATE, blocksize=CHUNK, channels=1,
            dtype="int16", device=self.mic_index,
        )

    def say(self, message: str) -> None:
        if not self.quiet:
            print(message)

    def _record(self) -> bytes | None:
        ducked = False
        try:
            if self.duck and not self.quiet:  # wake-word mode ducks only once you start speaking
                self.duck()
                ducked = True
            return self._record_audio(lambda: self.duck and self.duck(), ducked)
        finally:
            if self.unduck:
                self.unduck()

    def _record_audio(self, duck_now, ducked) -> bytes | None:
        with self.open_stream() as stream:
            def read() -> bytes:
                return bytes(stream.read(CHUNK)[0])

            for _ in range(3):  # skip the sound of the Enter key
                read()

            if self.threshold is None:
                print("Checking room noise, stay quiet...")
                noise = sorted(loudness(read()) for _ in range(10))[5]
                self.threshold = min(max(noise * 1.8, 60), 1000)

            self.say("Listening... speak now")
            before = deque(maxlen=5)  # keeps the start of the first word
            room = self.room
            loud = 0
            for _ in range(80):  # wait up to 8 seconds
                before.append(read())
                level, needed = loudness(before[-1]), self.threshold
                if self.quiet:  # waiting for "Clara": steady music must not count as speech
                    if len(room) >= 10:
                        needed = max(needed, 2.5 * sorted(room)[len(room) // 4])
                    warming_up = len(room) < 10  # the first second only measures the room
                    room.append(level)
                    loud = 0 if warming_up else (loud + 1 if level > needed else 0)
                else:
                    loud = loud + 1 if level > needed else 0
                if loud == 2:  # a single click is not speech
                    break
            else:
                if not self.quiet:
                    loudest = max(map(loudness, before))
                    print(f"Mic level {loudest:.0f}, needed {self.threshold:.0f}.")
                    self.threshold = max(self.threshold * 0.6, 50)  # listen harder
                return None

            self.say("Speech started...")
            if self.quiet and not ducked:
                duck_now()
            chunks = list(before)
            levels = [loudness(c) for c in chunks]
            quiet = 0
            # The end of speech is judged against the level of your own voice (75th percentile), not a fixed
            # number, so music or fan noise playing in the room cannot keep the recording open.
            # 1.5s pause ends a command (2.5s after 12s of speech); 30s is the longest command.
            while len(chunks) < 300:
                chunks.append(read())
                levels.append(loudness(chunks[-1]))
                voice_level = sorted(levels)[int(len(levels) * 0.75)]
                quiet = quiet + 1 if levels[-1] <= max(voice_level * 0.45, 40) else 0
                if quiet >= (15 if len(chunks) < 120 else 25):
                    break
                if len(chunks) >= 40 and self._only_background(levels, voice_level):
                    break
            return boost(b"".join(chunks))

    @staticmethod
    def _only_background(levels: list, voice_level: float) -> bool:
        """True when the last 2.5s are a steady sound (music, hum) and not speech."""
        recent = levels[-25:]
        steady = max(recent) <= 2.2 * max(min(recent), 20)
        after_speech = sum(recent) / len(recent) < 0.7 * voice_level  # clearly quieter than you were
        return steady and after_speech

    def listen(self) -> str | None:
        """Return what was said, or None if nothing clear was heard."""
        started = time.monotonic()
        try:
            sound = self._record()
        except Exception as error:
            raise VoiceError(
                f"Microphone problem: {error}. Check that it is connected and "
                "allowed in Windows Settings > Privacy & security > Microphone."
            ) from error
        self.timings = {"listening": time.monotonic() - started}
        if sound is None:
            return None

        self.say("You stopped speaking. Recognizing...")
        started = time.monotonic()
        try:
            return repair(pick(self.recognizer.recognize_google(
                sr.AudioData(sound, RATE, 2), language=self.language, show_all=True
            )))
        except sr.UnknownValueError:
            return None
        except sr.RequestError as error:
            raise VoiceError(
                f"Speech service failed: {error}. Check your internet."
            ) from error
        finally:
            self.timings["recognizing"] = time.monotonic() - started
