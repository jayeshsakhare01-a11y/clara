"""Runs a validated plan step by step. Honest about what was and was not verified."""
import difflib
import json
import queue
import re
from dataclasses import dataclass, field

from . import audit
from .results import classify
from .stop import STOP

YES = {"yes", "yes please", "confirm", "do it", "sure", "go ahead", "okay", "ok"}


class Confirmer:
    """Asks you a question and waits for your spoken or typed answer."""

    def __init__(self, notify, wait=60):
        self.notify, self.wait, self.waiting = notify, wait, False
        self.answers = queue.Queue()

    def feed(self, text: str) -> None:
        self.answers.put(text.lower().strip(" .!?"))

    def _ask(self, question: str) -> str | None:
        self.waiting = True
        self.notify(question)
        try:
            return self.answers.get(timeout=self.wait)
        except queue.Empty:
            return None
        finally:
            self.waiting = False

    def confirm(self, question: str) -> bool:
        return (self._ask(question + " Say yes to confirm.") or "") in YES

    def choose(self, question: str, options: list) -> str | None:
        said = self._ask(question)
        if not said or STOP.is_set():
            return None
        labels = [label.lower() for label, _ in options]
        best = difflib.get_close_matches(said, labels, 1, 0.5)
        if best:
            return options[labels.index(best[0])][1]
        number = re.search(r"\b(\d)\b|\b(first|second|third)\b", said)
        index = {"first": 1, "second": 2, "third": 3}.get(number and number[2], int(number[1]) if number and number[1] else 0)
        return options[index - 1][1] if 1 <= index <= len(options) else None


@dataclass
class StepReport:
    id: str
    why: str
    status: str  # done, failed, unverified, skipped
    message: str
    evidence: str | None = None


@dataclass
class Report:
    steps: list = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(s.status == status for s in self.steps)

    def reply(self) -> str:
        """What CLARA says: the real result of one step, or a verified summary of several."""
        if len(self.steps) == 1:
            step = self.steps[0]
            note = "" if step.status == "done" else f" ({step.status})"
            return step.message + note
        last = self.steps[-1] if self.steps else None
        tail = f" {last.message}" if last and last.status == "done" else ""
        return self.summary() + tail

    def summary(self) -> str:
        total = len(self.steps)
        parts = [f"{self.count('done')} of {total} tasks completed and verified"]
        for status, label in (("unverified", "not verified"), ("failed", "failed"), ("skipped", "skipped")):
            if self.count(status):
                parts.append(f"{self.count(status)} {label}")
        lines = [", ".join(parts) + "."]
        lines += [f"{s.why}: {s.message}" for s in self.steps if s.status != "done"]
        return " ".join(lines)


class Executor:
    def __init__(self, registry: dict, confirmer: Confirmer, log=audit.log):
        self.registry, self.confirmer, self.log = registry, confirmer, log

    def run(self, steps: list) -> Report:
        report, status, outputs, seen = Report(), {}, {}, set()
        produced = set()  # steps whose output exists, even if one side effect could not be confirmed
        for step in steps:
            tool = self.registry[step.tool]
            blocked = next((d for d in step.depends_on
                            if not (status.get(d) == "done" or (status.get(d) == "unverified" and d in produced))), None)
            key = (step.tool, json.dumps(step.args, sort_keys=True))
            self.log("state", step=step.id, state="RUNNING")
            if key in seen:  # never run the same action twice
                result = ("skipped", "This repeats an earlier step, so I did not run it twice.", None)
            elif STOP.is_set():
                result = ("skipped", "Stopped before this step.", None)
            elif blocked:
                result = ("skipped", f"Needs step {blocked}, which did not complete.", None)
            elif tool.permission == "never":
                result = ("failed", "This action is not allowed.", None)
            elif tool.permission == "confirm" and not (
                    self.log("state", step=step.id, state="WAITING_FOR_APPROVAL") or
                    self.confirmer.confirm(f"May I {step.why.lower()}? ({tool.risk} risk)")):
                result = ("skipped", "You did not confirm.", None)
            else:
                seen.add(key)
                result = self._call(step, tool, outputs)
            status[step.id] = result[0]
            produced |= outputs.pop("_produced", set())
            state = {"done": "COMPLETED", "unverified": "COMPLETED", "failed": "FAILED"}.get(
                result[0], "CANCELLED" if STOP.is_set() else "FAILED")
            report.steps.append(StepReport(step.id, step.why, *result))
            self.log("state", step=step.id, state=state)
            self.log("step", tool=step.tool, args=step.args, status=result[0],
                     message=result[1], evidence=result[2])
        return report

    @staticmethod
    def _fill(args: dict, outputs: dict) -> dict:
        """Put earlier steps' output where the plan wrote $s2."""
        return {k: re.sub(r"\$(s\d{1,2})", lambda m: str(outputs.get(m[1], "")), v) if isinstance(v, str) else v
                for k, v in args.items()}

    def _call(self, step, tool, outputs=None) -> tuple:
        args = self._fill(step.args, outputs or {})
        try:
            result = classify(tool.run(dict(args)))
            for _ in range(tool.retries if result.status == "failed" else 0):  # one sensible retry, no more
                result = classify(tool.run(dict(args)))
            if result.choices:  # ambiguous: ask, then run again with your choice
                choice = self.confirmer.choose(str(result), result.choices)
                if choice is None:
                    return "failed", "I need you to choose, and no choice was made.", None
                result = classify(tool.run({**args, "choice": choice}))
        except Exception as error:  # a failing step must not stop the others
            return "failed", f"{type(error).__name__}: {error}", None
        outputs[step.id] = result.data if result.data is not None else str(result)
        if result.data is not None:
            outputs.setdefault("_produced", set()).add(step.id)
        return result.status, str(result), result.evidence
