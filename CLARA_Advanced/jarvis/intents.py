"""Quick, deterministic understanding of everyday file, web and screen requests."""
import re

from .planner import Step
from .web import DOMAIN

FOLDER = r"(desktop|downloads|documents|pictures|videos|music|projects)"
URL = rf"(https?://\S+|{DOMAIN})"


def _steps(*items) -> list:
    return [Step(f"s{i}", tool, args, deps, why) for i, (tool, args, deps, why) in enumerate(items, 1)]


def route(said: str):
    """(steps, approved) for a request CLARA can plan without the Claude API, else None."""
    s = " ".join(said.lower().split()).strip(" .?!")
    mentioned = re.search(rf"\b{FOLDER}\b", re.sub(r"\b(word|text|pdf|office|scanned) documents\b", "files", s))
    folder = mentioned[1] if mentioned else "desktop"
    if re.search(r"\b(apply|approve|carry out|execute|go ahead with)\b.*\b(plan|organi[sz]\w*)\b", s):
        return _steps(("apply_organization", {}, [], "Apply the organisation plan")), True
    if re.search(r"\bundo\b.*\b(organi[sz]\w*|move|plan)\b", s):
        return _steps(("undo_organization", {}, [], "Undo the last organising")), True
    if re.search(r"\b(find|check|scan|look for|show|list|detect|identify)\b.*\bduplicates?\b", s):
        return _steps(("find_duplicates", {"folder": folder}, [], f"Scan {folder} for duplicate files")), False
    if re.search(r"\b(api keys?|secrets?|passwords?|tokens?|credentials)\b", s) and \
            re.search(r"\b(find|check|scan|look|list|search)\b", s) and re.search(r"\b(files?|folders?)\b", s):
        return _steps(("find_secrets", {"folder": mentioned[1] if mentioned else "projects"}, [], "Scan for files that hold secrets")), False
    if re.search(r"\b(screenshot|screen shot|screen capture)\b", s) and re.search(r"\b(take|capture|grab|make)\b", s) \
            and "side by side" not in s:
        return _steps(("take_screenshot", {}, [], "Take a screenshot")), False
    if "side by side" in s:
        listed = re.match(r"(?:please )?open (.+?)(?:,? (?:and )?(?:then )?(?:arrange|put|place|tile|show)|,? (?:and )?(?:their )?windows)", s)
        apps = [a.strip() for a in re.split(r",| and ", listed[1]) if a.strip()] if listed else []
        if len(apps) >= 2:
            items = [("open_app", {"app": a}, [], f"Open {a}") for a in apps]
            ids = [f"s{i}" for i in range(1, len(apps) + 1)]
            items.append(("arrange_windows", {"apps": ", ".join(apps)}, ids, "Arrange the windows side by side"))
            if "screenshot" in s:
                items.append(("take_screenshot", {}, [f"s{len(apps) + 1}"], "Take a screenshot"))
            return _steps(*items), False
    if re.search(r"\b(organi[sz]e|sort|tidy|clean up)\b", s) and re.search(r"\b(files|pdfs?|documents|images|folders?|downloads|desktop)\b", s) \
            and "windows" not in s:
        target = mentioned[1] if mentioned else "downloads"
        return _steps(("propose_organization", {"folder": target}, [], f"Propose how to organise {target}")), False
    if m := re.search(r"\bcreate (?:a )?(?:new )?folder (?:called |named )?(.+?)(?: (?:on|in) (?:my )?" + FOLDER + r")?$", s):
        return _steps(("create_folder", {"name": m[1], "folder": m[2] or "desktop"}, [], f"Create the folder {m[1]}")), False
    link = re.search(URL, s)
    if link and re.search(r"\b(why|diagnose|not loading|won'?t load|isn'?t loading|not working|fails? to load|can'?t open)\b", s):
        return _steps(("diagnose_url", {"url": link[1]}, [], f"Find out why {link[1]} does not load")), False
    if link and re.search(r"\b(open|go to|navigate|visit|browse|load)\b", s):
        return _steps(("navigate_url", {"url": link[1]}, [], f"Open {link[1]} in Chrome")), False
    return None
