import io
import json
import urllib.error

import pytest

from jarvis import speaker


class Reply(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


@pytest.fixture(autouse=True)
def clean(tmp_path, monkeypatch):
    monkeypatch.setattr(speaker, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(speaker, "CHOICE", tmp_path / "voice.txt")
    speaker.WARNED.clear()
    for name in ("CARTESIA_API_KEY", "CARTESIA_VOICE_ID", "ELEVENLABS_API_KEY", "VOICE_PROVIDER", "EDGE_VOICE"):
        monkeypatch.delenv(name, raising=False)


def test_cartesia_request_matches_the_documented_api(monkeypatch):
    monkeypatch.setenv("CARTESIA_API_KEY", "sk_car_test")
    monkeypatch.setenv("CARTESIA_VOICE_ID", "voice-1")
    (name, voice, model, build), = speaker._providers()
    request = build("Hello")
    body = json.loads(request.data)
    assert (name, request.full_url) == ("Cartesia", "https://api.cartesia.ai/tts/bytes")
    assert request.get_header("Authorization") == "Bearer sk_car_test"
    assert request.get_header("Cartesia-version") == "2026-08-14"
    assert body["voice"] == {"id": "voice-1"} and body["transcript"] == "Hello"
    assert body["output_format"]["container"] == "mp3" and body["model_id"] == "sonic-3.6"


def test_provider_order_and_choice(monkeypatch):
    monkeypatch.setenv("CARTESIA_API_KEY", "a")
    monkeypatch.setenv("CARTESIA_VOICE_ID", "v")
    monkeypatch.setenv("ELEVENLABS_API_KEY", "b")
    assert [p[0] for p in speaker._providers()] == ["Cartesia", "ElevenLabs"]
    monkeypatch.setenv("VOICE_PROVIDER", "elevenlabs")
    assert [p[0] for p in speaker._providers()] == ["ElevenLabs"]
    assert speaker._providers()[0][2] == "eleven_flash_v2_5"


def test_no_keys_means_free_voices_only():
    assert speaker._providers() == []


def test_repeated_phrases_come_from_the_cache(monkeypatch):
    monkeypatch.setenv("CARTESIA_API_KEY", "a")
    monkeypatch.setenv("CARTESIA_VOICE_ID", "v")
    provider, voice, model, build = speaker._providers()[0]
    sent = []
    send = lambda request, timeout: (sent.append(1), Reply(b"x" * 2000))[1]
    first = speaker._cloud_file(provider, voice, model, "Done.", build, send)
    assert speaker._cloud_file(provider, voice, model, "Done.", build, send) == first and len(sent) == 1


def test_long_replies_are_clipped(monkeypatch):
    monkeypatch.setenv("VOICE_MAX_CHARS", "20")
    assert speaker._clip("one two three four five six") == "one two three four"


@pytest.mark.parametrize("code, words", [(401, "rejected"), (429, "free limit"), (402, "no credits")])
def test_failures_are_shown_once_not_hidden(code, words, capsys):
    error = urllib.error.HTTPError("u", code, "x", {}, None)
    speaker._warn("Cartesia", error)
    speaker._warn("Cartesia", error)
    out = capsys.readouterr().out
    assert words in out and out.count("Cartesia voice failed") == 1


def test_speak_falls_back_to_edge_when_the_cloud_voice_fails(monkeypatch, capsys):
    monkeypatch.setattr(speaker.sys, "platform", "win32")
    monkeypatch.setenv("CARTESIA_API_KEY", "a")
    monkeypatch.setenv("CARTESIA_VOICE_ID", "v")
    monkeypatch.setattr(speaker, "_cloud_file", lambda *a, **k: (_ for _ in ()).throw(
        urllib.error.HTTPError("u", 401, "x", {}, None)))
    used = []
    monkeypatch.setattr(speaker, "_natural", lambda text, voice: used.append(voice))
    speaker.speak("hello")
    assert used == ["en-IN-NeerjaNeural"] and "rejected" in capsys.readouterr().out


def test_any_edge_voice_name_can_be_set(monkeypatch):
    monkeypatch.setattr(speaker.sys, "platform", "win32")
    monkeypatch.setenv("EDGE_VOICE", "en-GB-LibbyNeural")
    used = []
    monkeypatch.setattr(speaker, "_natural", lambda text, voice: used.append(voice))
    speaker.speak("hi")
    assert used == ["en-GB-LibbyNeural"]
