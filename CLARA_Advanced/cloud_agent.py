"""Private Windows companion: makes an outbound HTTPS connection to CLARA Cloud."""
from __future__ import annotations

import argparse
import json
import os
import platform
import threading
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from jarvis.runtime import build_assistant
from jarvis.stop import WORDS

CONFIG_FILE = Path(__file__).resolve().parent / ".clara_device.json"


def request_json(url: str, *, method: str = "GET", data: dict | None = None,
                 token: str | None = None, timeout: int = 35) -> dict:
    body = json.dumps(data).encode("utf-8") if data is not None else None
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:500]
        raise RuntimeError(f"Cloud returned HTTP {exc.code}: {detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Cannot reach CLARA Cloud: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError("The CLARA Cloud request timed out.") from exc


def normalize_server(value: str) -> str:
    value = value.strip().rstrip("/")
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise ValueError("Server must be a full URL such as https://your-clara.onrender.com")
    if parsed.scheme != "https" and parsed.hostname not in ("localhost", "127.0.0.1"):
        raise ValueError("Use HTTPS for remote CLARA Cloud connections.")
    return value


def pair(server: str, code: str, device_name: str) -> dict:
    data = request_json(f"{server}/api/agent/pair", method="POST",
                        data={"code": code, "device_name": device_name}, timeout=20)
    config = {"server": server, "device_token": data["device_token"],
              "device_id": data["device_id"], "device_name": device_name}
    CONFIG_FILE.write_text(json.dumps(config, indent=2), encoding="utf-8")
    try:
        os.chmod(CONFIG_FILE, 0o600)
    except OSError:
        pass
    return config


def run_agent(config: dict) -> None:
    if platform.system() != "Windows":
        print("The CLARA desktop automation agent is designed for Windows.")
        sys.exit(2)
    server = normalize_server(config["server"])
    token = config["device_token"]
    print(f"CLARA Desktop Agent connected to {server}")
    print("This computer's apps and files stay local. Press Ctrl+C to stop.")
    _, assistant, _, _ = build_assistant(background=False)
    deferred: list[dict] = []
    active_lock = threading.Lock()
    active_thread: threading.Thread | None = None
    active_task_id: str | None = None

    def report_result(task_id: str, reply: str, ok: bool) -> None:
        payload = {"command_id": task_id, "reply": str(reply)[:8000], "ok": ok}
        while True:
            try:
                request_json(f"{server}/api/agent/result", method="POST", data=payload,
                             token=token, timeout=35)
                return
            except RuntimeError as exc:
                message = str(exc)
                if "HTTP 401" in message or "HTTP 404" in message:
                    print(f"Could not submit command result: {message}")
                    return
                print("Network unavailable while submitting a result. Retrying in 5 seconds.")
                time.sleep(5)

    def execute_task(task: dict) -> None:
        print(f"\nCLARA command received: {task['command']}")
        try:
            reply = assistant.handle(task["command"]) or "Done."
            ok = True
        except Exception as exc:  # never expose traceback or secrets to cloud users
            reply = f"The desktop agent encountered an error: {type(exc).__name__}. Check its local terminal."
            ok = False
            print(f"Local execution error: {type(exc).__name__}: {exc}")
        report_result(task["id"], reply, ok)
        print(f"CLARA: {reply}")

    def start_task(task: dict) -> threading.Thread:
        thread = threading.Thread(target=execute_task, args=(task,), daemon=True)
        thread.start()
        return thread

    while True:
        try:
            # Finish one deferred command at a time; poll continuously while it runs so
            # mobile confirmations (yes/no/choices) and emergency-stop commands can reach it.
            with active_lock:
                if active_thread is not None and not active_thread.is_alive():
                    active_thread = None
                    active_task_id = None
                if active_thread is None and deferred:
                    next_task = deferred.pop(0)
                    active_task_id = next_task["id"]
                    active_thread = start_task(next_task)
                active_ids = [task_id for task_id in [active_task_id] if task_id]
                active_ids.extend(item["id"] for item in deferred)
            query = urllib.parse.urlencode({"wait_seconds": 18, "active_ids": ",".join(active_ids)})
            result = request_json(f"{server}/api/agent/poll?{query}", token=token, timeout=28)
            task = result.get("task")
            if not task:
                continue

            with active_lock:
                running = active_thread is not None and active_thread.is_alive()
                waiting_for_answer = assistant.confirmer.waiting
            command_text = str(task.get("command", "")).strip()
            is_emergency_stop = bool(WORDS.fullmatch(command_text.lower().strip(" .?!")))

            if running and (waiting_for_answer or is_emergency_stop):
                # Assistant.handle() routes answers into its waiting confirmation queue.
                try:
                    reply = assistant.handle(command_text) or "Okay."
                    report_result(task["id"], reply, True)
                except Exception as exc:
                    report_result(task["id"], f"Could not process the confirmation: {type(exc).__name__}.", False)
            elif running:
                deferred.append(task)
            else:
                with active_lock:
                    if active_thread is None or not active_thread.is_alive():
                        active_task_id = task["id"]
                        active_thread = start_task(task)
                    else:
                        deferred.append(task)
        except KeyboardInterrupt:
            print("\nCLARA Desktop Agent stopped.")
            break
        except RuntimeError as exc:
            if "HTTP 401" in str(exc):
                print("This desktop agent was revoked or its credential expired. Re-pair this PC to reconnect.")
                break
            print(f"Connection issue: {exc}. Retrying in 5 seconds.")
            time.sleep(5)


def main() -> None:
    parser = argparse.ArgumentParser(description="Connect this Windows computer to your CLARA Cloud account.")
    parser.add_argument("--server", help="Your deployed CLARA Cloud URL")
    parser.add_argument("--pair-code", help="One-time pairing code shown in the CLARA web app")
    parser.add_argument("--device-name", default=platform.node() or "Windows PC")
    parser.add_argument("--reset", action="store_true", help="Forget this computer's saved pairing")
    args = parser.parse_args()
    if args.reset:
        CONFIG_FILE.unlink(missing_ok=True)
        print("Saved pairing removed from this computer. Revoke the old device in your CLARA account too.")
        return
    if args.pair_code:
        if not args.server:
            parser.error("--server is required when pairing")
        server = normalize_server(args.server)
        try:
            config = pair(server, args.pair_code, args.device_name)
        except RuntimeError as exc:
            print(exc)
            sys.exit(1)
        print("This computer is paired successfully. Keep .clara_device.json private.")
    else:
        if not CONFIG_FILE.exists():
            parser.error("This computer is not paired. Use --server URL --pair-code CODE first.")
        config = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
    run_agent(config)


if __name__ == "__main__":
    main()
