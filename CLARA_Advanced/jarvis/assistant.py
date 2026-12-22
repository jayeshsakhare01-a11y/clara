"""The brain: takes a command as text and returns a reply.

Voice input (Phase 2) will feed the same handle() method.
"""
import json
import logging
import re
import threading
import time
from datetime import datetime

from .automation import Automation
from .brain import BrainError
from . import audit
from .compound import split
from . import intents
from .executor import Confirmer, Executor
from .stop import STOP, WORDS
from .understand import normalize

log = logging.getLogger("jarvis")


class Assistant:
    def __init__(self, name: str = "JARVIS", brain=None, automation=None, local=None, memory=None,
                 planner=None, registry=None, notify=None, background=False):
        self.planner, self.background = planner, background
        self.notify = notify or (lambda message: None)
        self.confirmer = Confirmer(self.notify)
        self.executor = Executor(registry or {}, self.confirmer)
        self.worker = None  # the thread running a plan
        self.plan_context = []  # recent steps, for follow-ups
        self.memory = memory
        self.recent = ("", 0.0)  # ignores accidental repeats
        self.previous = None  # for "no, I meant ..."
        self.local = local
        self.automation = automation or Automation()
        self.brain = brain
        self.last = None  # last command, for 'again'
        self.subject = None  # 'volume' or 'brightness', for 'a bit more'
        self.name = name
        self.running = True
        # The only actions JARVIS is allowed to run
        self.commands = {
            "hello": self._hello,
            "help": self._help,
            "time": self._time,
            "date": self._date,
            "status": self._status,
            "exit": self._exit,
        }

    def handle(self, text: str) -> str:
        """One sentence can hold several commands and refer to the last one."""
        said = " ".join(text.lower().split()).strip(" .?!")
        said = re.sub(r"^(?:(?:hey )?clara[ ,]*)", "", said)
        if WORDS.fullmatch(said):
            STOP.set()
            self.confirmer.feed("no")  # also ends any question being asked
            audit.log("stop", source="voice")
            return ("Stopping. I will finish the step in progress and skip the rest."
                    if self.worker and self.worker.is_alive() else "Nothing is running.")
        if self.confirmer.waiting:
            self.confirmer.feed(said)  # this was the answer to a question
            return ""
        routed = intents.route(said) if "find_duplicates" in self.executor.registry else None
        if routed:  # everyday file, web and screen requests need no AI
            steps, approved = routed
            if approved:  # saying "apply the plan" is the approval
                self.confirmer.answers.put("yes")
            reply = self._run_plan(steps, report_only=True)
            while not self.confirmer.answers.empty():
                self.confirmer.answers.get_nowait()
            return reply
        if not self.planner and self._needs_ai(said):
            return ("I can't do that without the Claude planner, which needs an API key in .env. "
                    "I did not start any part of it.")
        if self.planner and self._complex(text, said):
            if self.worker and self.worker.is_alive():
                return "I am still working on the last plan. Say stop everything to cancel it."
            reply = self._plan(text)
            if reply is not None:
                return reply
        if re.match(r"(open|play|launch) ", said):
            if said == self.recent[0] and time.monotonic() - self.recent[1] < 3:
                return "I just did that, so I did not repeat it."
            self.recent = (said, time.monotonic())
        if self.last and re.fullmatch(
                r"(?:do (?:it|that) )?(?:again|once more|one more time)|repeat that", said):
            text = self.last
        elif self.subject and (m := re.fullmatch(
                r"(?:(?:a )?(?:little|bit) )?(more|less)|(increase|decrease) it(?: more)?", said)):
            verb, thing = self.subject
            if m[2]:
                verb = m[2]
            elif m[1] == "less":
                verb = "decrease" if verb == "increase" else "increase"
            text = f"{verb} {thing}"

        if self.memory:
            plain = normalize(text)
            fix = re.fullmatch(r"(?:(?:no|wrong|that'?s wrong)[, ]*)?i (?:meant|mean) (.+)", plain)
            if fix and self.previous:  # learn from the mistake
                self.memory.learn(self.previous, fix[1])
                text = plain = fix[1]
            text = self.memory.meaning(plain) or text
            if not getattr(self.automation, "pending", None):
                reply = self.memory.command(normalize(text), self.automation)
                if reply is not None:
                    self.memory.add(plain, reply)
                    return reply
            self.previous = plain
            self.automation.site = self.automation.site or self.memory.get("site")
            self.automation.on_play = self.memory.played

        parts = split(text)
        replies = []
        for index, part in enumerate(parts):
            if index:
                self.automation.system.wait(1.5)  # let the app open
            replies.append(self._one(part))
            if getattr(self.automation, "pending", None) or not self.running:
                break  # wait for a yes before doing anything else
        self.last = text
        joined = " ".join(parts).lower()
        if m := re.search(r"volume|brightness", joined):
            verb = "decrease" if re.search(r"decrease|lower|reduce|down", joined) else "increase"
            self.subject = (verb, m[0])
        reply = " ".join(map(str, replies))
        if self.memory:
            self.memory.add(self.previous, reply)
            if site := getattr(self.automation, "site", None):
                self.memory.set("site", site)
        return reply

    @staticmethod
    def _needs_ai(said: str) -> bool:
        """Research, comparing and writing cannot be done by fixed rules."""
        return bool(re.search(r"\b(research|compare|summari[sz]e|analy[sz]e|checklist|tutorials?|articles?)\b", said)
                    and len(said.split()) >= 7)

    def _complex(self, text: str, said: str) -> bool:
        """Only long or open-ended requests use the paid planner."""
        return (len(split(text)) >= 3 or bool(re.search(r"\b(session|workspace|project)\b", said))
                or len(said.split()) > 25)

    def _plan(self, text: str) -> str | None:
        """Ask Claude for a plan and run it. None means: use the normal commands."""
        print("(Planning with Claude: your sentence is sent to Anthropic.)", flush=True)
        try:
            steps, answer = self.planner.plan(text, self._context())
        except Exception as error:  # API down, bad plan, no network
            audit.log("plan_failed", error=error)
            print(f"({error})")
            return None
        if not steps:
            return answer or None
        audit.log("plan", request=text, steps=[s.tool for s in steps])
        STOP.clear()  # a new plan starts with a clean stop flag
        names = ", ".join(s.why.lower() for s in steps)
        if self.background:
            self.worker = threading.Thread(target=self._run_plan, args=(steps,), daemon=True)
            self.worker.start()
            return f"Starting {len(steps)} tasks: {names}. Say stop everything to cancel."
        return self._run_plan(steps, report_only=True)

    def _run_plan(self, steps: list, report_only: bool = False):
        report = self.executor.run(steps)
        self.plan_context = (self.plan_context + [f"{s.why} -> {s.status}" for s in report.steps])[-8:]
        summary = report.reply()
        if report_only:
            return summary
        self.notify(summary)

    def _context(self) -> str:
        site = getattr(self.automation, "site", None)
        return "; ".join(self.plan_context + ([f"last site: {site}"] if site else []))

    def _one(self, text: str) -> str:
        command = self._clean(text)
        if not command:
            if self.name.lower() in text.lower():
                return "Yes, I am listening."
            return "I did not get a command."
        reply = self.automation.handle(text)
        if reply is not None:
            log.info("command=windows")
            return reply
        # Deterministic local commands must run BEFORE any AI call. This is the
        # low-latency path for greetings, help, time/date/status and exits.
        quick_name = self._match(command)
        if quick_name and quick_name not in ("later", "voice"):
            log.info("command=fast_local:%s", quick_name)
            return self.commands[quick_name]()
        if quick_name == "voice":
            return self._one_voice_help()

        # AI is only a fallback for commands that the deterministic layer did not
        # recognize. Do not pay cloud latency for commands CLARA already knows.
        if self.brain and command not in self.commands:
            try:
                return self._run(self.brain.understand(text))
            except BrainError as error:
                log.error("%s", error)
                print(error)
        name = self._match(command)
        if (self.local and command not in self.commands
                and name not in ("time", "date", "exit")):
            print("Thinking...", flush=True)
            if result := self.local.translate(text):
                wanted, answer = result
                if wanted and not self.automation.pending:
                    done = self.automation.handle(wanted)
                    # the AI must never be able to close CLARA
                    if done is None and self._match(wanted) in set(self.commands) - {"exit"}:
                        done = self.commands[self._match(wanted)]()
                    if done:
                        return done
                # never let the AI pretend it did an action
                if re.match(r"(?:can you |please )?(open|close|play|skip|next|increase|"
                            r"decrease|set|turn|stop|pause)\b", command):
                    return "I can't do that yet."
                if answer and not wanted:
                    return answer
        # Log only known command names, never everything the user says
        log.info("command=%s", name or "unknown")
        if name == "later":
            return "Try: open Chrome, open my downloads folder, or search Google for Python."
        if name == "voice":
            return ("Press Enter, wait for 'Listening', then speak. Try: what time "
                    "is it, what is today's date, status, help, or exit.")
        if name == "thanks":
            return "Okay. I am here if you need me."
        if name is None and not self.planner and len(command.split()) >= 7 and re.search(
                r"\b(research|compare|summari[sz]e|report|checklist|analy[sz]e|tutorial|articles?|prepare|write)\b", command):
            return ("I can't do that without the Claude planner, which needs an API key in .env. "
                    "I did not start anything.")
        if name is None:
            if "password" not in command:
                log.info("not understood: %s", command)
            return "I don't know that yet. Say 'help' to hear what I can do."
        return self.commands[name]()

    def _run(self, command: dict) -> str:
        """Carry out only approved actions."""
        action = command["action"]
        log.info("claude action=%s", action)
        if action in self.commands:
            return self.commands[action]()
        if action == "chat":
            return command.get("reply") or "I am not sure how to answer that."
        print("Command:", json.dumps(command))
        if command.get("device") != "phone" and command.get("app"):
            if action == "open_app":
                return self.automation.open_app(command["app"])
            return self.automation.play(command["app"])
        task = "open" if action == "open_app" else "play"
        phase = 4 if action == "open_app" else 5
        if command.get("device") == "phone":
            phase = "6 and 7"
        return (f"I understood: {task} {command.get('app') or 'that'} on your "
                f"{command.get('device', 'laptop')}. That is added in Phase {phase}.")

    def _match(self, command: str) -> str | None:
        """Find which approved command a sentence is asking for."""
        words = set(command.split())
        if command in {"exit", "quit", "stop", "bye", "goodbye", "close",
                       "close jarvis", "exit jarvis", "close clara", "exit clara", "quit jarvis", "stop listening"}:
            return "exit"
        if words & {"open", "launch", "play"}:
            return "later"
        if "how are you" in command:
            return "status"
        if "how" in words and (
            words & {"voice", "speak", "talk", "use", "run", "you", "your"}
            or command.endswith("how to")
        ):
            return "voice"
        if words & {"help", "commands"} or "what can you do" in command:
            return "help"
        if "time" in words:
            return "time"
        if words & {"date", "day", "today"}:
            return "date"
        if words & {"status", "working"}:
            return "status"
        if words & {"hello", "hi", "hey", "morning", "evening"}:
            return "hello"
        if words & {"thanks", "thank", "fine", "okay", "ok", "good"}:
            return "thanks"
        return None

    def _clean(self, text: str) -> str:
        """'Hey Jarvis, time!' -> 'time'"""
        words = re.sub(r"[^\w\s]", " ", text.lower().replace("'", "")).split()
        wake = self.name.lower()
        if words[:2] == ["hey", wake]:
            words = words[2:]
        elif words[:1] == [wake]:
            words = words[1:]
        return " ".join(words)

    def _one_voice_help(self) -> str:
        return ("Press Enter, wait for 'Listening', then speak. Try: what time "
                "is it, what is today's date, status, help, or exit.")

    def _hello(self) -> str:
        return f"Hello, I am {self.name}. How can I help?"

    def _help(self) -> str:
        print("  open <any installed app>  |  lock my pc\n"
              "  search Spotify for ...  |  search YouTube for ...\n"
              "  forward / rewind / scroll down / full screen / type ...\n"
              "  close notepad  |  open my college folder\n"
              "  search file resume  |  open number 1\n"
              "  search Google for ...  |  play <song>  |  pause  |  next song\n"
              "  volume up / volume down / mute / set volume to 40")
        return "Commands: " + ", ".join(self.commands) + ", and Windows controls."

    def _time(self) -> str:
        return "The time is " + datetime.now().strftime("%I:%M %p")

    def _date(self) -> str:
        return "Today is " + datetime.now().strftime("%A, %d %B %Y")

    def _status(self) -> str:
        return "All systems are working."

    def _exit(self) -> str:
        self.running = False
        return "Goodbye."
