import pytest

from jarvis.assistant import Assistant


def test_wake_word_and_punctuation_are_ignored():
    assert Assistant().handle("Hey Jarvis, status!") == "All systems are working."


def test_unknown_command_is_handled():
    assert "don't know" in Assistant().handle("make tea")


def test_empty_input():
    assert Assistant().handle("   ") == "I did not get a command."


def test_exit_stops_the_assistant():
    assistant = Assistant()
    assistant.handle("Jarvis exit")
    assert assistant.running is False


@pytest.mark.parametrize("sentence, expected", [
    ("please tell me how to run your voice", "Press Enter"),
    ("please tell me how to", "Press Enter"),
    ("what time is it", "The time is"),
    ("what's today's date", "Today is"),
    ("what can you do", "Commands:"),
    ("that's fine", "Okay"),
])
def test_full_sentences(sentence, expected):
    assert expected in Assistant().handle(sentence)


def test_stop_inside_a_sentence_does_not_exit():
    assistant = Assistant()
    assistant.handle("do not stop")
    assert assistant.running

class NeverCallBrain:
    def understand(self, text):
        raise AssertionError("AI must not be called for deterministic commands")


def test_fast_local_commands_do_not_wait_for_ai():
    assistant = Assistant(brain=NeverCallBrain())
    assert "All systems" in assistant.handle("hey clara status")
    assert "The time is" in assistant.handle("what time is it")
    assert "Commands:" in assistant.handle("help")


def test_fast_exit_does_not_call_ai():
    assistant = Assistant(brain=NeverCallBrain())
    assert assistant.handle("exit clara") == "Goodbye."
    assert assistant.running is False
