"""Asks Claude which approved action a sentence means. It never runs code."""
import json

import anthropic

ACTIONS = ["hello", "help", "time", "date", "status", "exit",
           "open_app", "play_music", "chat"]

SYSTEM = (
    "You are CLARA, a voice assistant on a Windows laptop. The text comes from "
    "speech recognition and may contain mistakes. Call jarvis_command once. "
    "Use action 'chat' for questions and talk, with a reply of one or two short "
    "plain sentences. The laptop can open approved apps and search Spotify. You cannot browse, see live "
    "information or control a phone, so never claim you did."
)

TOOL = {
    "name": "jarvis_command",
    "description": "Record what the user wants.",
    "input_schema": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ACTIONS},
            "app": {"type": "string", "description": "App or song, if any"},
            "device": {"type": "string", "enum": ["laptop", "phone"]},
            "reply": {"type": "string", "description": "Answer for 'chat'"},
        },
        "required": ["action", "device", "reply"],
    },
}


class BrainError(Exception):
    pass


class Brain:
    def __init__(self, api_key: str, model: str, client=None):
        self.model = model
        self.client = client or anthropic.Anthropic(
            api_key=api_key, timeout=8, max_retries=0
        )
        self.history = []  # recent turns, for follow-up questions

    def understand(self, text: str) -> dict:
        question = {"role": "user", "content": text}
        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=500,
                system=SYSTEM,
                tools=[TOOL],
                tool_choice={"type": "tool", "name": TOOL["name"]},
                messages=self.history + [question],
            )
        except anthropic.APIError as error:
            raise BrainError(f"Claude is unavailable: {error.message}") from error

        for block in response.content:
            if block.type == "tool_use" and block.input.get("action") in ACTIONS:
                command = dict(block.input)
                answer = {"role": "assistant", "content": json.dumps(command)}
                self.history = (self.history + [question, answer])[-12:]
                return command
        raise BrainError("Claude did not return an approved command.")
