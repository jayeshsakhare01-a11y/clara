"""The only code that touches Windows. No shell and no text from speech is run."""
import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

KEYS = {"mute": 0xAD, "down": 0xAE, "up": 0xAF,
        "next": 0xB0, "previous": 0xB1, "playpause": 0xB3,
        "alt": 0x12, "shift": 0x10, "tab": 0x09, "enter": 0x0D, "f4": 0x73,
        "left": 0x25, "right": 0x27, "pageup": 0x21, "pagedown": 0x22,
        "f": 0x46, "n": 0x4E}


class Windows:
    def start(self, target: str) -> None:
        os.startfile(target)  # opens apps, folders, files and app links

    def start_vscode(self) -> None:
        places = [os.getenv("LOCALAPPDATA", "") + r"\Programs",
                  os.getenv("ProgramFiles", "")]
        for place in places:
            exe = Path(place) / "Microsoft VS Code" / "Code.exe"
            if exe.exists():
                return self.start(str(exe))
        found = shutil.which("code")
        self.start(found or "vscode:")

    def open_in_vscode(self, folder: str) -> None:
        """Open a folder in VS Code. The path is passed as an argument, never as shell text."""
        for place in (os.getenv("LOCALAPPDATA", "") + r"\Programs", os.getenv("ProgramFiles", "")):
            exe = Path(place) / "Microsoft VS Code" / "Code.exe"
            if exe.exists():
                subprocess.Popen([str(exe), folder])
                return
        found = shutil.which("code")
        if not found:
            raise OSError("VS Code was not found")
        subprocess.Popen([found, folder])

    def wait_window(self, word: str, seconds: int = 12) -> bool:
        import ctypes

        user = ctypes.windll.user32
        for _ in range(seconds * 2):
            titles = []

            @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def each(window, _):
                buffer = ctypes.create_unicode_buffer(256)
                user.GetWindowTextW(ctypes.c_void_p(window), buffer, 256)
                titles.append(buffer.value.lower())
                return True

            user.EnumWindows(each, None)
            if any(word.lower() in t for t in titles):
                return True
            time.sleep(0.5)
        return False

    def close(self, process: str) -> bool:
        # No /F: the app can still ask you to save your work
        done = subprocess.run(["taskkill", "/IM", process], capture_output=True)
        return done.returncode == 0 or b"SUCCESS" in done.stdout

    def media(self, action: str) -> str:
        from . import media

        reply = media.control(action)
        if reply:
            from .results import classify, done

            ok = reply in ("Paused.", "Playing.", "Skipped.", "Going back.")
            return done(reply, "Windows media session accepted it") if ok else classify(reply)
        self.press(action if action in ("next", "previous") else "playpause")
        return "I sent the media key."

    def press(self, key: str, times: int = 1) -> None:
        import ctypes

        for _ in range(times):
            ctypes.windll.user32.keybd_event(KEYS[key], 0, 1, 0)
            ctypes.windll.user32.keybd_event(KEYS[key], 0, 3, 0)

    def search_web(self, query: str) -> None:
        webbrowser.open(
            "https://www.google.com/search?q=" + urllib.parse.quote_plus(query)
        )

    def lock(self) -> None:
        import ctypes

        ctypes.windll.user32.LockWorkStation()

    def installed_apps(self) -> list:
        """(name, id) for every app in the Start menu."""
        script = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                  "Get-StartApps | ConvertTo-Json -Compress")
        done = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                              capture_output=True, timeout=30)
        try:
            apps = json.loads(done.stdout.decode("utf-8-sig"))
        except ValueError:
            return []
        apps = apps if isinstance(apps, list) else [apps]
        return [(a["Name"], a["AppID"]) for a in apps]

    def open_url(self, url: str) -> None:
        webbrowser.open(url)

    def _key(self, code: int, up: bool = False) -> None:
        import ctypes

        ctypes.windll.user32.keybd_event(code, 0, 2 if up else 0, 0)

    def combo(self, *keys: str) -> None:
        for key in keys:
            self._key(KEYS[key])
        for key in reversed(keys):
            self._key(KEYS[key], up=True)

    def switch_back(self) -> None:
        """Leave the JARVIS window and return to the app used just before."""
        import ctypes

        title = ctypes.create_unicode_buffer(256)
        window = ctypes.windll.user32.GetForegroundWindow()
        ctypes.windll.user32.GetWindowTextW(window, title, 256)
        if "CLARA" not in title.value.upper():
            return  # already in the other app (hands-free mode)
        self.combo("alt", "tab")
        time.sleep(0.5)

    def type_text(self, text: str) -> None:
        import ctypes

        for char in text:
            code = ctypes.windll.user32.VkKeyScanW(ord(char))
            if code == -1:
                continue
            if code & 0x100:
                self._key(KEYS["shift"])
            self._key(code & 0xFF)
            self._key(code & 0xFF, up=True)
            if code & 0x100:
                self._key(KEYS["shift"], up=True)

    def youtube_videos(self, query: str) -> list:
        """Video ids from a YouTube search, best match first."""
        request = urllib.request.Request(
            "https://www.youtube.com/results?search_query="
            + urllib.parse.quote_plus(query),
            headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                page = response.read().decode("utf-8", "ignore")
        except OSError:
            return []
        return list(dict.fromkeys(re.findall(r'"videoId":"([\w-]{11})"', page)))

    def brightness(self, level: int | None, step: int) -> int | None:
        """Set the laptop screen brightness. Only whole numbers reach PowerShell."""
        def run(script: str) -> str:
            done = subprocess.run(["powershell", "-NoProfile", "-Command", script],
                                  capture_output=True, text=True, timeout=20)
            return done.stdout.strip()

        if level is None:
            now = run("(Get-CimInstance -Namespace root/WMI "
                      "-ClassName WmiMonitorBrightness).CurrentBrightness")
            if not now.isdigit():
                return None
            level = int(now) + step
        level = max(0, min(100, int(level)))
        done = run("Get-CimInstance -Namespace root/WMI -ClassName "
                   "WmiMonitorBrightnessMethods | Invoke-CimMethod -MethodName "
                   f"WmiSetBrightness -Arguments @{{Timeout=1;Brightness={level}}}; "
                   "if ($?) {'ok'}")
        if "ok" not in done:
            return None
        now = run("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness).CurrentBrightness")
        return int(now) if now.isdigit() else None

    def battery(self) -> str:
        import ctypes

        class Status(ctypes.Structure):
            _fields_ = [(n, ctypes.c_byte) for n in "ac flag percent saver".split()]
            _fields_ += [("life", ctypes.c_ulong), ("full", ctypes.c_ulong)]

        status = Status()
        ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(status))
        if not 0 <= status.percent <= 100:
            return "I could not read the battery."
        return f"Battery is at {status.percent} percent."

    def wait(self, seconds: float) -> None:
        time.sleep(seconds)

    def browser_playing(self) -> str | None:
        from . import media

        return media.browser_title()

    def wait_for_video(self, before: str | None) -> str | None:
        for _ in range(10):
            time.sleep(1)
            title = self.browser_playing()
            if title and title != before:
                return title
        return None

    def confirm_app(self, process: str) -> bool:
        for _ in range(8):
            done = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {process}", "/NH"],
                                  capture_output=True)
            if process.lower().encode() in done.stdout.lower():
                return True
            time.sleep(0.5)
        return False

    def master_volume(self, set_to: float | None = None) -> float | None:
        """Read (and optionally set) the Windows master volume, 0.0 to 1.0."""
        try:
            from pycaw.pycaw import AudioUtilities

            endpoint = AudioUtilities.GetSpeakers().EndpointVolume
            now = endpoint.GetMasterVolumeLevelScalar()
            if set_to is not None:
                endpoint.SetMasterVolumeLevelScalar(max(0.0, min(1.0, set_to)), None)
            return now
        except Exception:
            return None

    def volume_level(self) -> int | None:
        try:
            from pycaw.pycaw import AudioUtilities

            time.sleep(0.3)
            return round(AudioUtilities.GetSpeakers().EndpointVolume.GetMasterVolumeLevelScalar() * 100)
        except Exception:
            return None

    def focus(self, word: str) -> bool:
        """Bring the window whose title contains the word to the front."""
        import ctypes

        user, found = ctypes.windll.user32, []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def each(window, _):
            title = ctypes.create_unicode_buffer(256)
            user.GetWindowTextW(ctypes.c_void_p(window), title, 256)
            if user.IsWindowVisible(ctypes.c_void_p(window)) and word in title.value.lower():
                found.append(window)
            return True

        for _ in range(6):
            user.EnumWindows(each, None)
            if found:
                self._key(KEYS["alt"])  # lets Windows allow the focus change
                user.SetForegroundWindow(ctypes.c_void_p(found[0]))
                self._key(KEYS["alt"], up=True)
                time.sleep(0.5)
                return user.GetForegroundWindow() == found[0]
            time.sleep(0.5)
        return False

    def sort_folder(self, folder: str, prop: str) -> bool:
        # the folder path travels as an environment value, never as script text
        script = ("Start-Sleep 1; $w = (New-Object -ComObject Shell.Application).Windows() | "
                  "Where-Object { $_.Document.Folder.Self.Path -eq $env:CLARA_FOLDER } | Select-Object -First 1; "
                  f"$w.Document.SortColumns = 'prop:{prop};'; $w.Document.SortColumns")
        done = subprocess.run(["powershell", "-NoProfile", "-Command", script], capture_output=True,
                              text=True, timeout=20, env={**os.environ, "CLARA_FOLDER": folder})
        return prop in done.stdout

    # --- browser, screenshots and window layout (Windows only) ---
    def open_chrome(self, url: str) -> None:
        """Open a web address in Chrome (or Edge). The address is passed as an argument, never as shell text."""
        for place in (os.getenv("ProgramFiles", ""), os.getenv("ProgramFiles(x86)", ""), os.getenv("LOCALAPPDATA", "")):
            for name in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe"):
                exe = Path(place) / name
                if place and exe.exists():
                    subprocess.Popen([str(exe), url])
                    return
        webbrowser.open(url)

    def window_titles(self) -> list:
        import ctypes

        user, titles = ctypes.windll.user32, []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def each(window, _):
            buffer = ctypes.create_unicode_buffer(256)
            user.GetWindowTextW(ctypes.c_void_p(window), buffer, 256)
            if user.IsWindowVisible(ctypes.c_void_p(window)) and buffer.value:
                titles.append(buffer.value)
            return True

        user.EnumWindows(each, None)
        return titles

    def browser_page_title(self, wait: int = 10) -> str | None:
        """The page title Chrome or Edge is showing, once a page has loaded."""
        for _ in range(wait * 2):
            for title in self.window_titles():
                if re.search(r" - (Google Chrome|Microsoft.? Edge)$", title) and not title.startswith("New Tab"):
                    return re.sub(r" - (Google Chrome|Microsoft.? Edge)$", "", title)
            time.sleep(0.5)
        return None

    def screenshot(self, path: str) -> tuple:
        from PIL import ImageGrab

        image = ImageGrab.grab(all_screens=True)
        image.save(path)
        return image.size

    def tile(self, words: list) -> list:
        """Place the windows whose titles contain these words side by side. Returns what was placed."""
        import ctypes

        user = ctypes.windll.user32
        found = []

        @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def each(window, _):
            buffer = ctypes.create_unicode_buffer(256)
            user.GetWindowTextW(ctypes.c_void_p(window), buffer, 256)
            for word in words:
                if user.IsWindowVisible(ctypes.c_void_p(window)) and word.lower() in buffer.value.lower() \
                        and all(word.lower() != w for w, _ in found):
                    found.append((word.lower(), window))
            return True

        user.EnumWindows(each, None)
        width, height = user.GetSystemMetrics(0), user.GetSystemMetrics(1) - 40
        placed = []
        for index, (word, window) in enumerate(found):
            slot = width // max(len(found), 1)
            user.ShowWindow(ctypes.c_void_p(window), 9)  # restore if minimised
            user.MoveWindow(ctypes.c_void_p(window), index * slot, 0, slot, height, True)
            rect = (ctypes.c_long * 4)()
            user.GetWindowRect(ctypes.c_void_p(window), rect)
            if abs(rect[0] - index * slot) < 40:  # check it really moved
                placed.append(word)
        return placed
