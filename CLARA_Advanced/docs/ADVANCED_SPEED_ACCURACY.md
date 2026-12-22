# CLARA Advanced Speed & Accuracy Update

## What changed
- Deterministic local commands (status, time, date, help, greeting, exit) are routed before any AI request.
- Cloud command-understanding requests use an 8-second timeout and zero automatic retries, so a failed network call returns sooner instead of silently multiplying latency.
- Planner and writer client connections use a 25-second timeout with zero retries. Multi-step planning remains a cloud task and is not expected to be instant.
- Ollama/local AI fallback timeout is configurable with `CLARA_LOCAL_AI_TIMEOUT` and defaults to 3.5 seconds. If it stalls, CLARA can return to deterministic handling rather than wait 12 seconds.
- Added regression tests to ensure fast local commands never call the AI layer.

## Latency reality
- Keyboard commands and deterministic actions should be near-instant apart from Windows/app startup.
- Voice recognition still uses the configured Google Speech Recognition service and requires recording, network round-trip and recognition time. Cloud AI chat/planning and spoken TTS also add latency.
- This update reduces avoidable waits; it cannot guarantee instant responses or improve factual accuracy beyond the chosen AI model and available sources.

## Configuration
In `.env`, optional:

```env
CLARA_LOCAL_AI_TIMEOUT=3.5
CLARA_TIMING=yes
```

`CLARA_TIMING=yes` shows per-stage timing after each request. If AI answers time out too often, increase the local timeout modestly (e.g. 5), understanding this may increase wait time.

## Verify on Windows
Run `test.cmd`. Then use `run.cmd` and try `status`, `what time is it`, `open chrome`, and a longer multi-step request. Timing output helps distinguish microphone, recognition, understanding, and execution delays.
