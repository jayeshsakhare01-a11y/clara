"""Matches Windows commands and runs only approved actions."""
import difflib
import os
import random
import re
import time
import urllib.parse
from pathlib import Path

from . import skills, speaker
from .results import classify, done, failed, unverified
from .system import Windows
from .understand import normalize

# name: (what to start, process to close)
APPS = {
    "chrome": ("chrome.exe", "chrome.exe"),
    "spotify": ("spotify:", "Spotify.exe"),
    "vs code": (None, "Code.exe"),
    "notepad": ("notepad.exe", "notepad.exe"),
    "calculator": ("calc.exe", "CalculatorApp.exe"),
    "file explorer": ("explorer.exe", None),
}
ALIASES = {"google chrome": "chrome", "visual studio code": "vs code",
           "vscode": "vs code", "v s code": "vs code", "note pad": "notepad",
           "explorer": "file explorer"}
# Never opened by voice: a misheard word there could damage the laptop
BLOCKED = ("powershell", "command prompt", "terminal", "registry", "uninstall", "cmd")
SITE = r"(spotify|youtube)"
ORDER = {"first": 0, "1st": 0, "second": 1, "2nd": 1, "third": 2, "3rd": 2}
SURPRISE = ["latest hindi hit songs", "arijit singh best songs",
            "marathi hit songs", "top english pop songs"]


def clean(what: str) -> str:
    """'any song of justin bieber' -> 'justin bieber'"""
    query = re.sub(r"^(?:(?:any|a|some|the|one|me)\s+)*(?:(?:songs?|videos?|music)\b\s*)?"
                   r"(?:(?:of|by|from|like|for)\s+)?", "", what)
    return "" if re.match(r"(you|u)\b|anything|something|whatever|random", query) else query


def preset(said: str):
    """'normal level' or 'full' as a number match."""
    for words, level in (("normal|comfortable|medium|half", "60"),
                         ("full|maximum|max", "100"), ("minimum|lowest", "10")):
        if re.search(rf"\b(?:{words})\b", said):
            return re.match(r"(\d+)", level)
    return None


# what you say: keys sent to the app in front
APP_KEYS = {
    r"(?:skip |fast )?forward(?: it| the video| the song)?": ("right",),
    r"(?:skip )?(?:backward|backwards|rewind)(?: it| the video| the song)?": ("left",),
    r"go back": ("alt", "left"),
    r"go forward": ("alt", "right"),
    r"scroll down": ("pagedown",),
    r"scroll up": ("pageup",),
    r"full ?screen": ("f",),
    r"press enter": ("enter",),
}
# Only these file types can be opened, never programs or scripts
SAFE_FILES = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
              ".txt", ".md", ".csv", ".jpg", ".jpeg", ".png", ".mp3", ".mp4"}
NUMBERS = {"one": 1, "two": 2, "to": 2, "three": 3, "four": 4, "five": 5}
FOLDERS = ["desktop", "downloads", "documents", "pictures", "music", "videos"]
# Websites used when there is no installed app with that name
SITES = {"youtube": "youtube.com", "google": "google.com", "gmail": "mail.google.com",
         "whatsapp": "web.whatsapp.com", "instagram": "instagram.com",
         "facebook": "facebook.com", "linkedin": "linkedin.com", "github": "github.com"}



class Automation:
    def __init__(self, system=None, bases=None, spotify=None):
        self.spotify = spotify
        self.folder = None
        self.system = system or Windows()
        # OneDrive first, because Windows often moves Desktop and Documents there
        self.bases = bases or [Path(p) for p in
                               (os.getenv("OneDrive"), Path.home()) if p]
        self.results = []
        self.pending = None
        self.last_app = None
        self.installed = None
        self.topic = None
        self.site = None  # where "search ..." goes
        self.on_play = None  # memory records what was played

    def handle(self, text: str) -> str | None:
        """Return a reply, or None if this is not a Windows command."""
        said = normalize(text)
        # "skip song 3 times", "keep the song hundred times" (misheard "skip")
        words = {"two": 2, "three": 3, "four": 4, "five": 5, "ten": 10,
                 "twenty": 20, "fifty": 50, "hundred": 100}
        said = re.sub(r"\b(%s)\b(?= (?:times?|songs|videos)\b)" % "|".join(words),
                      lambda m: str(words[m[1]]), said).replace("a 100 ", "100 ")
        if m := (re.fullmatch(r"(skip|next|previous|keep)((?: the| this)?(?: songs?| videos?)?) (\d+) times?", said)
                 or re.fullmatch(r"(skip)( the| next)? (\d+) (songs|videos)", said)):
            verb = "previous" if m[1] == "previous" else "next"
            thing = "video" if "video" in m[0] else "song"
            count = min(int(m[3]), 100)
            for _ in range(count):
                self.handle(f"{verb} {thing}")
                self.system.wait(0.3)
            return f"I sent {count} skips. The app may limit how many it accepts."
        try:
            return self._route(said)
        except (OSError, AttributeError, KeyError) as error:
            return f"I could not do that: {error}"

    def _spotify(self) -> bool:
        return bool(self.spotify and self.spotify.ready())

    def _extra(self, said: str) -> str | None:
        """Spotify controls, Instagram and folder sorting."""
        if m := re.fullmatch(r"(?:set )?spotify volume(?: to)? (\d{1,3}).*", said):
            return (self.spotify.control("volume", int(m[1])) if self._spotify()
                    else "Connect Spotify first with connect_spotify.cmd.")
        if self._spotify():
            if re.fullmatch(r"what(?:'s| is) (?:playing|this song)", said):
                state = self.spotify.state()
                return (f"{self.spotify.describe(state)} is {'playing' if state.get('is_playing') else 'paused'}."
                        if state else "Nothing is playing on Spotify.")
            m = re.fullmatch(r"(pause|stop|resume|continue|next|skip|previous)(?: the| this)?(?: song| music| track)?", said)
            if m and said != "stop" and self.site == "spotify":
                action = {"stop": "pause", "resume": "play", "continue": "play", "skip": "next"}.get(m[1], m[1])
                return self.spotify.control(action)
        if m := re.fullmatch(r"scroll (down|up)(?: (\d+|one|two|three|four|five))?(?: posts?| times?)?", said):
            if self.site != "instagram":
                return None
            count = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}.get(m[2]) or int(m[2] or 1)
            if not self.system.focus("instagram"):
                return "I could not find an Instagram window, so I did not scroll."
            self.system.combo("pagedown" if m[1] == "down" else "pageup") if count == 1 else [
                self.system.combo("pagedown" if m[1] == "down" else "pageup") for _ in range(min(count, 20))]
            return f"I sent {min(count, 20)} scrolls {m[1]} on Instagram. I can't confirm the number of posts."
        if self.site == "instagram":
            if m := re.fullmatch(r"search(?: for)? (.+)", said):
                self.system.open_url("https://www.instagram.com/explore/search/keyword/?q=" + urllib.parse.quote(m[1]))
                return f"I opened an Instagram search for {m[1]}."
        if m := re.fullmatch(r"(?:sort|arrange)(?: the| my)?(?: files| them)? by (last modified|date modified|modified|date|name|size)", said):
            if not self.folder:
                return "Open a folder first."
            prop = {"name": "System.ItemNameDisplay", "size": "-System.Size"}.get(m[1], "-System.DateModified")
            sorted_ok = self.system.sort_folder(self.folder, prop)
            if sorted_ok:
                return done(f"Sorted by {m[1]}.", "Explorer reports the sort order")
            return unverified("The folder is open, but I could not confirm the sorting.")
        return None

    def _route(self, said: str) -> str | None:
        if self.pending:
            action, self.pending = self.pending, None
            if said in {"yes", "yes close it", "confirm", "do it", "sure"}:
                return action()
            if said in {"no", "cancel"}:
                return "Cancelled."

        if (reply := self._extra(said)) is not None:
            return reply
        if (re.search(r"\b(volume|mute|unmute)\b", said)
                and not re.match(r"(search|google|play|open|find)\b", said)):
            return self._volume(said)
        if m := re.search(r"\b(?:brightness|britness|brightnes|britenes|brightne?ss)\b", said):
            number = re.search(r"\b(\d{1,3})\b", said) or preset(said)
            down = re.search(r"\b(decrease|lower|reduce|down|kam|dim)\b", said)
            level = self.system.brightness(int(number[1]) if number else None,
                                           -20 if down else 20)
            if level is None:
                return "I could not change the brightness on this screen."
            return done(f"Brightness set to {level} percent.", f"screen reports {level} percent")
        if re.fullmatch(r"(?:what(?:'s| is) (?:the |my )?)?battery(?: level| percentage)?", said):
            return self.system.battery()
        if (reply := skills.handle(said)) is not None:
            return reply
        if re.search(r"\b(kill myself|want to die|end my life|hurt myself)\b", said):
            return ("I'm really sorry you're hurting. Please call Tele-MANAS on "
                    "14416 now, or 112 if you are in danger, and tell someone near you.")
        if m := re.fullmatch(r"(?:change|switch)(?: your| the)? voice(?: to (.+))?", said):
            return speaker.change(m[1])
        if m := re.search(r"\bi(?:'m|m| am| feel| am feeling| m feeling)(?: very| so| feeling)? (sad|lonely|stressed|angry|happy|excited|bored|tired)\b", said):
            mood = m[1]
            sorry = mood in ("sad", "lonely", "stressed", "angry")
            want = "calm comforting" if sorry else "relaxing" if mood == "tired" else "happy upbeat"
            opening = f"I'm sorry you feel {mood}. " if sorry else ""
            return opening + self.play_video(f"{want} songs")
        if m := re.fullmatch(r"(?:(?:on|in) )?spotify (?:i )?(?:just )?search(?: for)? (.+?)(?: and)? play(?: the| that)?(?: song| it)?", said):
            return self.play(m[1])
        said = re.sub(r"^(?:play|go to) (?:the )?(?=(next|previous)\b)", "", said)
        if re.fullmatch(r"(?:skip|next|change|previous)(?:(?: to| the| this| a| another)*(?: next| previous)? (?:song|video|track|music|one|it))?", said):
            return self._skip("previous" in said, "video" in said)
        if m := re.fullmatch(r"(pause|resume|continue|stop(?= ))(?: the| this)?(?: song| video| music| track| it)?", said):
            return self.system.media("play" if m[1] in ("resume", "continue") else "pause")
        if re.fullmatch(r"(?:on |in )?spotify", said):
            return "What should I search on Spotify? Say search, the name, then on Spotify."
        if m := re.fullmatch(r"(?:(?:open |go to |in |on )?(?:the )?(spotify|youtube)(?: and)? )?play (.+?)(?: (?:on|in) (spotify|youtube))?", said):
            site, what = m[1] or m[3], m[2]
            if n := re.fullmatch(r"(?:the )?(first|second|third|1st|2nd|3rd)(?: video| one| song)?(?: (?:by|from|in|of|on)(?: the| my)? search(?: results?)?)?", what):
                return self.play_video(self.topic or random.choice(SURPRISE), ORDER[n[1]])
            if what in {"music", "song", "the song", "the music", "it", "video", "the video"}:
                return self.system.media("play")
            query = clean(what) or random.choice(SURPRISE)
            if "playlist" in query:
                topic = re.sub(r"\b(videos?|playlist|a|the)\b", "", query).strip()
                query = f"{topic or 'popular songs'} playlist"
            if site == "spotify" or (not site and self.site == "spotify" and self._spotify()):
                return self.play(query)
            return self.play_video(query)
        if re.search(r"\bunlock\b", said):
            return ("I can't unlock the computer. Turn on Windows Voice Access "
                    "before sign-in to do that by voice.")
        if re.fullmatch(r"lock(?: my| the)?(?: pc| laptop| computer)?", said):
            self.system.lock()
            return "Locking."
        for pattern, keys in APP_KEYS.items():
            if re.fullmatch(pattern, said):
                self.system.switch_back()
                self.system.combo(*keys)
                return "Done."
        if m := re.fullmatch(r"type (.+)", said):
            self.system.switch_back()
            self.system.type_text(m[1])
            return "Typed."
        if re.fullmatch(r"close (?:this |the )?window", said):
            self.pending = self._close_window
            return "Should I close the window you used last? Say yes to confirm."
        if m := re.fullmatch(r"(?:(?:open|go to|in|on)(?: the)? )?" + SITE + r"(?: app)?(?: and)? (?:search|play|find)(?: a| the)?(?: song| video)?(?: for| called| named)? (.+)", said):
            return self._site(m[1], m[2])
        if m := re.fullmatch(r"(?:search|play|find)(?: for)? (.+) (?:on|in) " + SITE, said):
            return self._site(m[2], m[1])
        if m := re.fullmatch(r"search " + SITE + r" for (.+)", said):
            return self._site(m[1], m[2])
        if (re.search(r"\b(mails?|e-?mails?|inbox)\b", said)
                and re.search(r"\b(important|unread|new|check|read)\b", said)
                and not said.startswith(("search", "find", "open"))):
            kind = "unread" if re.search(r"unread|new", said) else "important"
            self.site = "gmail"
            self.system.open_url("https://mail.google.com/mail/u/0/#search/is%3A" + kind)
            return f"I can't read your mail, but I opened the {kind} messages in Gmail."
        if self.site == "gmail" and "google" not in said:
            if m := re.fullmatch(r"search(?: for)? (.+)", said):
                self.system.open_url("https://mail.google.com/mail/u/0/#search/" + urllib.parse.quote(m[1]))
                return f"Searching your Gmail for {m[1]}."
        if self.site in ("spotify", "youtube") and "google" not in said:
            if m := re.fullmatch(r"search(?: for)?(?: a| the)?(?: song| video)?(?: for)? (.+)", said):
                if not re.match(r"(my |a |the )?(file|document)", m[1]):
                    return self._site(self.site, m[1])
        if (re.match(r"(what|who|where) (is|are) ", said)
                and not re.search(r"\b(time|date|day|today|your?)\b", said)):
            self.system.search_web(said)
            return f"I searched Google for {said}."
        if re.search(r"\bon (my |the )?phone\b", said):
            return "Phone control comes in Phase 6."
        if m := re.fullmatch(r"(?:search|find|look)(?: for)?(?: the| my| a)? (?:files?|documents?)(?: named| called)? (.+)", said):
            return self._find(m[1])
        if m := (re.fullmatch(r"(?:open spotify and )?(?:play|search spotify for) (.+?)(?: on spotify)?", said)
                 or re.fullmatch(r"(?:open spotify and search|search) (?:for )?(.+) on spotify", said)):
            return self.play(m[1])
        if said == "play":
            return self.system.media("play")
        if m := re.fullmatch(r"(?:search|google)(?: on)?(?: google)?(?: for)? (.+?)(?: on google)?", said):
            self.site = "google"
            self.system.search_web(m[1])
            return f"Searching Google for {m[1]}."
        if m := re.fullmatch(r"open (?:number )?(\d|one|two|to|three|four|five)", said):
            return self._open_result(NUMBERS.get(m[1]) or int(m[1]))
        if m := re.fullmatch(r"open (?:the |my )?(?:file|document) (.+)", said):
            reply = self._find(m[1])
            return self._open_result(1) if len(self.results) == 1 else reply
        if m := (re.fullmatch(r"open (?:the |my )?(.+?) folder", said)
                 or re.fullmatch(r"open (?:the |my )?(%s)" % "|".join(FOLDERS), said)):
            return self._folder(m[1])
        if m := re.fullmatch(r"close (?:the |my )?(.+?)(?: app)?", said):
            app = ALIASES.get(m[1], m[1])
            if app in APPS and APPS[app][1]:
                self.pending = lambda: self._close(app)
                return f"Should I close {app}? Say yes to confirm."
            return None if app in ("jarvis", "clara") else f"I am not allowed to close {app}."
        if m := re.fullmatch(r"(?:open|launch|start)(?: up)?(?: the| my)? (.+?)(?: app| application)?", said):
            if len(m[1].split()) > 3 or re.search(
                    r"\b(and|then|search|compare|summari\w*|create|articles?|results?|tutorials?|websites?|webpages?|sites?)\b", m[1]):
                return None  # a task description, not an app name: leave it to the planner
            return self.open_app(m[1])
        return None

    def open_app(self, name: str) -> str:
        app = ALIASES.get(name.lower(), name.lower())
        if app.endswith(" web") and app[:-4] in SITES:
            self.system.open_url("https://web.whatsapp.com" if app == "whatsapp web"
                                 else "https://" + SITES[app[:-4]])
            return f"Opening {app}."
        if app not in APPS and app != "youtube":
            reply = self._open_installed(app)
            if reply:
                return reply
            if app not in SITES:
                close = difflib.get_close_matches(app, [*APPS, *ALIASES, *SITES], 1, 0.75)
                if not close:
                    return f"I could not find an app called {app}."
                app = ALIASES.get(close[0], close[0])
        if app in SITES and app not in APPS:
            self.system.open_url("https://www." * (app == "youtube") + "https://" * (app != "youtube") + SITES[app])
        self.last_app = app
        if app in ("spotify", "youtube", "gmail", "instagram"):
            self.site = app
        elif app in ("chrome", "google"):
            self.site = "google"
        if app in SITES:
            pass
        elif app == "vs code":
            self.system.start_vscode()
        else:
            self.system.start(APPS[app][0])
        if app in APPS and APPS[app][1] and not self.system.confirm_app(APPS[app][1]):
            return unverified(f"I asked Windows to open {app}, but I could not confirm it started.")
        if app in APPS and APPS[app][1]:
            return done(f"Opening {app}.", f"{APPS[app][1]} is running")
        return unverified(f"Opening {app}.")

    def _skip(self, back: bool, video: bool) -> str:
        if video or self.last_app == "youtube":
            self.system.switch_back()
            self.system.combo(*(("alt", "left") if back else ("shift", "n")))
        else:
            return self.system.media("previous" if back else "next")
        return "Done."

    def play_video(self, query: str, number: int = 0) -> str:
        """Open a YouTube video directly, so it starts playing."""
        ids = self.system.youtube_videos(query)
        if len(ids) <= number:
            return self._site("youtube", query)
        self.topic, self.last_app, self.site = query, "youtube", "youtube"
        url = "https://www.youtube.com/watch?v=" + ids[number]
        before = self.system.browser_playing()
        self.system.open_url(url)
        title = self.system.wait_for_video(before)
        if self.on_play:
            self.on_play("video", query, url)
        if title:
            return done(f"YouTube is playing {title}.", f"browser media session reports {title}")
        return unverified(f"I opened a video for {query}, but I could not confirm that it is playing.")

    def play(self, query: str) -> str:
        query = clean(query) or query
        if query in {"music", "song", "the music", "the song"}:
            return self.system.media("play")
        self.last_app, self.topic, self.site = "spotify", query, "spotify"
        url = "spotify:search:" + urllib.parse.quote(query)
        if self._spotify():
            reply = self.spotify.play(query, self.system.start)
            if reply.startswith("Playing"):
                if self.on_play:
                    self.on_play("song", query, url)
                return done(reply, "Spotify reports this track is playing")
            return classify(reply)
        self.system.start(url)
        if self.on_play:
            self.on_play("song", query, url)
        return f"Spotify is not connected, so I only searched for {query}. Run connect_spotify.cmd."

    def _site(self, site: str, query: str) -> str:
        if site == "spotify":
            return self.play(query)
        self.last_app, self.topic, self.site = "youtube", query, "youtube"
        self.system.open_url("https://www.youtube.com/results?search_query="
                             + urllib.parse.quote_plus(query))
        return f"Searching YouTube for {query}."

    def _open_installed(self, name: str) -> str:
        if any(word in name for word in BLOCKED):
            return "I don't open system tools by voice."
        if not self.installed:  # ask again if the list failed last time
            self.installed = self.system.installed_apps()
        words = name.split()
        matches = [(title, app_id) for title, app_id in self.installed
                   if len(name) > 2
                   and (title.lower().replace(" ", "") == name.replace(" ", "")
                        or all(re.search(rf"\b{re.escape(w)}\b", title.lower()) for w in words))
                   and not any(word in title.lower() for word in BLOCKED)]
        if not matches:
            return None
        title, app_id = min(matches, key=lambda m: (m[0].lower() != name, len(m[0])))
        self.system.start("shell:AppsFolder\\" + app_id)
        self.last_app = title.lower()
        return f"Opening {title}."

    def _close_window(self) -> str:
        self.system.switch_back()
        self.system.combo("alt", "f4")
        return "I asked the window to close."

    def _close(self, app: str) -> str:
        if self.system.close(APPS[app][1]):
            return f"I asked {app} to close."
        return f"I could not close {app}. It may not be running."

    def _volume(self, said: str) -> str:
        reply = self._volume_keys(said)
        if m := re.fullmatch(r"Volume set to about (\d+) percent\.", reply):
            level = self.system.volume_level()
            if level is None:
                return unverified(f"I sent the volume keys for {m[1]} percent, but could not read the level.")
            return done(f"Volume is now {level} percent.", f"Windows reports {level} percent")
        return reply

    def _volume_keys(self, said: str) -> str:
        if "mute" in said:
            self.system.press("mute")
            return "Done."
        if m := re.search(r"\b(\d{1,3})\b", said) or preset(said):
            level = min(int(m[1]), 100)
            self.system.press("down", 50)  # each key press is 2 percent
            self.system.press("up", level // 2)
            return f"Volume set to about {level} percent."
        if re.search(r"\b(up|increase|raise|louder)\b", said):
            self.system.press("up", 5)
            return "Volume up."
        if re.search(r"\b(down|decrease|lower|reduce)\b", said):
            self.system.press("down", 5)
            return "Volume down."
        return "Say volume up, volume down, mute, or set volume to 40."

    def _folder(self, name: str) -> str:
        custom = os.getenv("FOLDER_" + name.upper().replace(" ", "_"), "")
        choices = [Path(custom)] if custom else []
        for base in self.bases:
            if name in FOLDERS:
                choices.append(base / name.title())
            else:
                choices += [base / top / name for top in ("Desktop", "Documents", "Downloads")]
        for folder in choices:
            if folder.is_dir():
                self.system.start(str(folder))
                self.folder, self.site = str(folder), None
                return f"Opening {name}."
        return f"I could not find a folder called {name}."

    def _find(self, query: str) -> str:
        words, found, stop = query.split(), [], time.monotonic() + 8
        for base in self.bases:
            for top in ("Desktop", "Documents", "Downloads"):
                for root, dirs, files in os.walk(base / top):
                    dirs[:] = [d for d in dirs if not d.startswith(".")
                               and d not in ("node_modules", "__pycache__")]
                    for name in files:
                        path = Path(root) / name
                        if (path.suffix.lower() in SAFE_FILES
                                and all(w in name.lower() for w in words)
                                and path not in found):
                            found.append(path)
                    if len(found) >= 5 or time.monotonic() > stop:
                        break
        self.results = found[:5]
        if not self.results:
            return f"I found no files matching {query}."
        for number, path in enumerate(self.results, 1):
            print(f"  {number}. {path}")
        return f"I found {len(self.results)}. Say open number 1 to open the first."

    def _open_result(self, number: int) -> str:
        if not 1 <= number <= len(self.results):
            return "Search for a file first."
        path = self.results[number - 1]
        self.system.start(str(path))
        return f"Opening {path.name}."
