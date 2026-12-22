"""Emergency stop: the voice words and Ctrl+Alt+X both set one flag."""
import re
import threading

STOP = threading.Event()
WORDS = re.compile(r"(?:emergency stop|stop everything|stop all(?: tasks)?|abort|"
                   r"cancel (?:everything|the task|the plan|all tasks|that))")


def hotkey(on_stop) -> None:
    """Register Ctrl+Alt+X. Windows only; silently skipped elsewhere."""
    def listen():
        try:
            import ctypes
            from ctypes import wintypes

            user = ctypes.windll.user32
            if not user.RegisterHotKey(None, 1, 0x1 | 0x2, 0x58):  # Alt + Ctrl + X
                return
            message = wintypes.MSG()
            while user.GetMessageW(ctypes.byref(message), None, 0, 0):
                if message.message == 0x0312:  # WM_HOTKEY
                    STOP.set()
                    on_stop()
        except (OSError, AttributeError):
            pass

    threading.Thread(target=listen, daemon=True).start()
