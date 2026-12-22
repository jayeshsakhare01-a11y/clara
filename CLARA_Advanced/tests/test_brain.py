from types import SimpleNamespace

import pytest

from jarvis.assistant import Assistant
from jarvis.brain import Brain, BrainError


def make_brain(command):
    block = SimpleNamespace(type="tool_use", input=command)
    create = lambda **kwargs: SimpleNamespace(content=[block])
    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    return Brain("test", "test-model", client)


def test_open_app_becomes_a_structured_command():
    brain = make_brain({"action": "open_app", "app": "Chrome",
                        "device": "laptop", "reply": ""})
    opened = []
    pc = SimpleNamespace(handle=lambda text: None,
                         open_app=lambda name: opened.append(name) or "ok")
    assert Assistant(brain=brain, automation=pc).handle("browser time") == "ok"
    assert opened == ["Chrome"]
    assert len(brain.history) == 2


def test_unapproved_action_is_rejected():
    with pytest.raises(BrainError):
        make_brain({"action": "delete_files"}).understand("delete everything")


def test_keywords_still_work_if_claude_fails():
    brain = make_brain({"action": "bad"})
    assert "The time is" in Assistant(brain=brain).handle("what time is it")
