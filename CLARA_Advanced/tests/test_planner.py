import threading
import time
from types import SimpleNamespace

import anthropic
import pytest

from jarvis import audit, planner as planner_module
from jarvis.assistant import Assistant
from jarvis.automation import Automation
from jarvis.executor import Confirmer, Executor
from jarvis.planner import PlanError, Planner, build_registry, validate
from jarvis.projects import Projects
from jarvis.results import classify, done
from jarvis.stop import STOP
from tests.test_stress import FakeWindows


@pytest.fixture(autouse=True)
def clean_stop():
    STOP.clear()
    yield
    STOP.clear()


class Windows(FakeWindows):
    """FakeWindows that also knows about VS Code windows."""
    def __init__(self, vscode_window=True):
        super().__init__()
        self.vscode_window = vscode_window

    def wait_window(self, word, seconds=12):
        return self.vscode_window

    def open_in_vscode(self, folder):
        self.calls.append(("open_in_vscode", folder))


def setup(tmp_path, vscode_window=True, names=("alpha-site", "Holy Hidden Web", "Holy Hidden App")):
    for name in names:
        (tmp_path / "Projects" / name).mkdir(parents=True, exist_ok=True)
    pc = Windows(vscode_window)
    auto = Automation(pc, [tmp_path])
    registry = build_registry(auto, Projects(tmp_path / "Projects"))
    return pc, auto, registry


def fake_claude(steps, reply=""):
    block = SimpleNamespace(type="tool_use", name="submit_plan", input={"steps": steps, "reply": reply})
    create = lambda **kwargs: SimpleNamespace(content=[block])
    return SimpleNamespace(messages=SimpleNamespace(create=create))


CODING = [
    {"id": "s1", "tool": "open_project", "args": {"project": "alpha"}, "why": "Open the project"},
    {"id": "s2", "tool": "open_app", "args": {"app": "chrome"}, "why": "Open Chrome"},
    {"id": "s3", "tool": "search_google", "args": {"query": "cybersecurity internships"}, "depends_on": ["s2"], "why": "Search"},
    {"id": "s4", "tool": "play_music", "args": {"query": "Alfaaz", "service": "youtube"}, "why": "Play Alfaaz"},
]


def runner(tmp_path, steps, answers=(), **kw):
    pc, auto, registry = setup(tmp_path, **kw)
    confirmer = Confirmer(lambda m: None, wait=1)
    for a in answers:
        confirmer.feed(a)
    return pc, Executor(registry, confirmer, log=lambda *a, **k: None), validate({"steps": steps}, registry)


def test_successful_plan_reports_each_step_honestly(tmp_path):
    pc, ex, steps = runner(tmp_path, CODING)
    report = ex.run(steps)
    assert [s.status for s in report.steps] == ["done", "done", "unverified", "unverified"]
    assert "2 of 4 tasks completed and verified" in report.summary() and "not verified" in report.summary()


def test_failure_skips_dependants_but_continues_others(tmp_path):
    pc, ex, steps = runner(tmp_path, CODING)
    ex.registry["open_app"].run = lambda args: classify("I could not find an app called chrome.")
    report = ex.run(steps)
    assert [s.status for s in report.steps] == ["done", "failed", "skipped", "unverified"]
    assert "Needs step s2" in report.summary()


def test_vscode_window_not_seen_is_not_called_done(tmp_path):
    pc, ex, steps = runner(tmp_path, CODING[:1], vscode_window=False)
    assert ex.run(steps).steps[0].status == "unverified"


def test_ambiguous_project_asks_instead_of_guessing(tmp_path):
    steps = [{"id": "s1", "tool": "open_project", "args": {"project": "holy hidden"}, "why": "Open it"}]
    pc, ex, plan = runner(tmp_path, steps, answers=["holy hidden app"])
    report = ex.run(plan)
    assert report.steps[0].status == "done" and pc.calls[-1][1].endswith("Holy Hidden App")
    pc, ex, plan = runner(tmp_path, steps)  # nobody answers
    assert ex.run(plan).steps[0].status == "failed" and not pc.calls


def test_risky_steps_need_a_yes(tmp_path):
    close = [{"id": "s1", "tool": "close_app", "args": {"app": "notepad"}, "why": "Close Notepad"}]
    pc, ex, plan = runner(tmp_path, close, answers=["no"])
    assert ex.run(plan).steps[0].status == "skipped" and pc.calls == []
    pc, ex, plan = runner(tmp_path, close, answers=["yes"])
    ex.run(plan)
    assert ("close", "notepad.exe") in pc.calls


@pytest.mark.parametrize("bad", [
    [{"id": "s1", "tool": "run_powershell", "args": {"command": "del *"}, "why": "x"}],
    [{"id": "s1", "tool": "open_app", "args": {"app": "chrome", "extra": "x"}, "why": "x"}],
    [{"id": "s1", "tool": "set_volume", "args": {"level": "loud"}, "why": "x"}],
    [{"id": "s1", "tool": "media_control", "args": {"action": "format"}, "why": "x"}],
    [{"id": "s1", "tool": "open_app", "args": {"app": "chrome"}, "depends_on": ["s9"], "why": "x"}],
    [{"id": "s1", "tool": "open_app", "args": {"app": "a\nb"}, "why": "x"}],
    [{"id": f"s{i}", "tool": "open_app", "args": {"app": "chrome"}, "why": "x"} for i in range(21)],
])
def test_unsafe_plans_are_rejected(tmp_path, bad):
    with pytest.raises(PlanError):
        validate({"steps": bad}, setup(tmp_path)[2])


def test_stop_cancels_remaining_steps(tmp_path):
    pc, ex, steps = runner(tmp_path, CODING)
    original = ex.registry["open_project"].run
    ex.registry["open_project"].run = lambda args: (STOP.set(), original(args))[1]
    report = ex.run(steps)
    assert [s.status for s in report.steps] == ["done", "skipped", "skipped", "skipped"]


def test_assistant_with_background_plan_and_voice_stop(tmp_path):
    pc, auto, registry = setup(tmp_path)
    gate, messages = threading.Event(), []
    registry["open_project"].run = lambda args: (gate.wait(5), done("ok", "x"))[1]
    claude = Planner(fake_claude(CODING), "m", registry)
    clara = Assistant("CLARA", automation=auto, planner=claude, registry=registry, notify=messages.append, background=True)
    assert "Starting 4 tasks" in clara.handle("start my coding session, open my project, chrome then play Alfaaz")
    assert "Stopping" in clara.handle("Clara, stop everything")
    gate.set()
    clara.worker.join(5)
    assert "skipped" in messages[-1]


def test_api_down_falls_back_to_normal_commands(tmp_path):
    pc, auto, registry = setup(tmp_path)

    def broken(**kwargs):
        raise anthropic.APIError("network is down", None, body=None)

    claude = Planner(SimpleNamespace(messages=SimpleNamespace(create=broken)), "m", registry)
    clara = Assistant("CLARA", automation=auto, planner=claude, registry=registry)
    reply = clara.handle("open chrome then open notepad then open calculator")
    assert [c[1] for c in pc.calls if c[0] == "start"] == ["chrome.exe", "notepad.exe", "calc.exe"]
    assert reply


def test_no_key_means_no_planner_and_simple_commands_work(tmp_path):
    assert planner_module.make_planner("", {}) is None
    assert Assistant("CLARA", automation=setup(tmp_path)[1]).handle("what is 3 times 4") == "The answer is 12."


def test_follow_up_context_is_sent_to_the_planner(tmp_path):
    pc, auto, registry = setup(tmp_path)
    seen = []
    block = SimpleNamespace(type="tool_use", name="submit_plan", input={"steps": [], "reply": "ok"})
    create = lambda **kw: (seen.append(kw["messages"][0]["content"]), SimpleNamespace(content=[block]))[1]
    clara = Assistant("CLARA", automation=auto, planner=Planner(SimpleNamespace(messages=SimpleNamespace(create=create)), "m", registry),
                      registry=registry)
    clara.plan_context = ["Open Chrome -> done"]
    clara.handle("open my latest project and then come back to chrome please for the next task now")
    assert "Open Chrome -> done" in seen[0]


def test_audit_log_never_stores_secrets(tmp_path):
    log = tmp_path / "audit.log"
    audit.log("x", path=log, note="key sk-ant-abc123 and password: hunter2")
    text = log.read_text()
    assert "sk-ant-abc123" not in text and "hunter2" not in text and "[hidden]" in text


def test_project_search(tmp_path):
    setup(tmp_path)
    p = Projects(tmp_path / "Projects")
    assert [x.name for x in p.find("alpha site")] == ["alpha-site"]
    assert len(p.find("holy hidden")) == 2 and p.find("nonexistent project") == []


def test_plan_runs_without_a_background_thread(tmp_path):
    pc, auto, registry = setup(tmp_path)
    clara = Assistant("CLARA", automation=auto, planner=Planner(fake_claude(CODING[1:2]), "m", registry), registry=registry)
    reply = clara.handle("start my coding session please and open chrome for me")
    assert "Opening chrome" in reply
