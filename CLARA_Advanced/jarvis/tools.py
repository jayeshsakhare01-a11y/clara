"""The file, document, web and screen tools that plans (and quick commands) may use."""
import re
import time
from pathlib import Path

from . import documents, safety
from .results import Result, done, failed, unverified
from .web import ERROR_TITLES, normalize_url


def _choices(text, choices):
    return Result(text, "unverified", None, choices)


def build_extra(auto, files, web, writer):
    from .planner import Tool

    system = auto.system

    def where(args):
        try:
            return files.folder(args["folder"]), None
        except FileNotFoundError as error:
            return None, failed(str(error))

    def listing(paths, limit=6):
        shown = ", ".join(p.name for p in paths[:limit])
        return shown + (f" and {len(paths) - limit} more" if len(paths) > limit else "")

    def find_files(args):
        folder, problem = where(args)
        if problem:
            return problem
        found = files.find(args["name"], folder)
        text = f"I found {len(found)} files: {listing(found)}." if found else f"I found no files matching {args['name']}."
        return done(text, f"searched {folder}")

    def find_duplicates(args):
        folder, problem = where(args)
        if problem:
            return problem
        groups = files.duplicates(folder)
        scanned = files.count(folder)
        if not groups:
            return done(f"I scanned {scanned} files in {folder.name} by content and found no duplicates.",
                        "compared file contents with SHA-256")
        lines = "; ".join(" = ".join(p.name for p in g) for g in groups[:5])
        return done(f"I found {len(groups)} groups of identical files in {folder.name}: {lines}. Nothing was deleted.",
                    f"compared {scanned} files by content (SHA-256)")

    def folder_report(args):
        folder, problem = where(args)
        if problem:
            return problem
        r = files.report(folder)
        kinds = ", ".join(f"{n} {k}" for k, n in sorted(r["kinds"].items(), key=lambda x: -x[1])[:5])
        empty = len(files.empty_folders(folder))
        return done(f"{folder.name} has {r['files']} files ({r['bytes'] // 1024} KB): {kinds or 'none'}. "
                    f"Largest: {r['largest']}. Newest: {r['newest']}. Empty folders: {empty}.", "read the folder")

    def find_secrets(args):
        folder, problem = where(args)
        if problem:
            return problem
        found = files.find_secrets(folder)
        if not found:
            return done(f"I found no obvious secrets in {folder.name}.", "scanned text files")
        places = "; ".join(f"{f.path.name} line {f.line} ({f.kind})" for f in found[:8])
        return done(f"I found possible secrets in {len(found)} places: {places}. I did not read out any values.",
                    "pattern scan; values never shown")

    def propose(args):
        folder, problem = where(args)
        if problem:
            return problem
        moves = files.propose(folder)
        if not moves:
            return done(f"There is nothing in {folder.name} that I would reorganise.", "scanned the folder")
        counts = {}
        for _, target in moves:
            counts[target.parent.name] = counts.get(target.parent.name, 0) + 1
        plan = ", ".join(f"{n} into {k}" for k, n in counts.items())
        return done(f"Proposed plan for {folder.name}: {plan}. Nothing has been moved. Say 'apply the plan' to approve it.",
                    "proposal only; no file was changed")

    def apply_plan(args):
        if not files.plan:
            return failed("There is no plan to apply. Ask me to organise a folder first.")
        moved, bad = files.apply(files.plan)
        if bad:
            return unverified(f"I moved {len(moved)} files, but {len(bad)} could not be moved.", "checked each file")
        return done(f"I moved {len(moved)} files into folders. Say 'undo the organising' to put them back.",
                    "each file was checked at its new location")

    def undo(args):
        count = files.undo_last()
        return done(f"I put {count} files back.", "checked each file") if count else failed("There is nothing to undo.")

    def open_file(args):
        folder, problem = where(args)
        if problem:
            return problem
        found = [p for p in files.find(args["name"], folder) if p.suffix.lower() in documents.OPENABLE]
        if not found:
            return failed(f"I could not find a file called {args['name']} in {folder.name}.")
        if len(found) > 1:
            return _choices(f"I found {len(found)} matching files. Which one?", [(p.name, str(p)) for p in found[:5]])
        system.start(str(found[0]))
        return unverified(f"I asked Windows to open {found[0].name}.", "cannot confirm the program opened")

    def create_folder(args):
        folder, problem = where(args)
        if problem:
            return problem
        try:
            made = files.make_folder(args["name"], folder)
        except OSError as error:
            return failed(str(error))
        return done(f"Created the folder {made.name}.", f"{made} exists")

    def create_document(args):
        choice = args.get("choice") or ""
        try:
            fmt = documents.format_of(args["format"])
        except documents.SaveError as error:
            return failed(str(error))
        folder, problem = None, None
        if choice.startswith("folder:"):
            folder = Path(choice[7:])
        else:
            folder, problem = where(args)
        if problem:  # the folder is wrong: keep the text and ask for another place
            options = []
            for name in ("desktop", "documents"):
                try:
                    options.append((name, "folder:" + str(files.folder(name))))
                except FileNotFoundError:
                    pass
            return _choices(f"{problem} I still have the text. Where should I save it?", options)
        name = re.sub(r'[<>:"/\\|?*]', "", args["filename"]).strip() or "document"
        path = folder / f"{Path(name).stem}.{fmt}"
        if choice == "new":
            n = 1
            while path.exists():
                path, n = folder / f"{Path(name).stem} ({n}).{fmt}", n + 1
        elif path.exists() and choice != "overwrite":
            return _choices(f"{path.name} already exists. Overwrite it or save a new copy?",
                            [("overwrite it", "overwrite"), ("save a new copy", "new")])
        try:
            documents.save(path, args["content"], fmt, title=Path(name).stem)
        except documents.SaveError as error:
            return failed(f"I could not save the file: {error}")
        ok, evidence = documents.verify(path, args["content"])
        if ok:
            return done(f"Saved {path.name} in {folder.name}.", evidence)
        return failed(f"I saved {path.name} but its content did not check out ({evidence}).")

    def navigate(args):
        url = normalize_url(args["url"])
        if not url:
            return failed(f"{args['url']} is not a web address I can open.")
        system.open_chrome(url)
        title = system.browser_page_title(10)
        works, why = web.diagnose(url)
        if works and title and not ERROR_TITLES.search(title):
            return done(f"Opened {url}. Chrome shows: {title}.", f"window title is {title}")
        if not works:
            better = web.recover(url)
            if better:
                system.open_chrome(better)
                return done(f"{url} failed because {why}, so I opened {better} instead.", "the other address responds")
            return failed(f"I could not load {url}: {why}.")
        return unverified(f"{url} responds, but I could not confirm that Chrome is showing it.")

    def diagnose(args):
        url = normalize_url(args["url"])
        if not url:
            return failed(f"{args['url']} is not a web address I can check.")
        works, why = web.diagnose(url)
        if works:
            return done(f"{url} loads fine: {why}.", "made a real request")
        better = web.recover(url)
        extra = f" {better} does respond, so try that address." if better else ""
        return done(f"{url} does not load: {why}.{extra}", "made a real request")

    def read_page(args):
        url = normalize_url(args["url"])
        if not url:
            return failed(f"{args['url']} is not a web address I can read.")
        try:
            text = web.read(url)
        except OSError as error:
            return failed(str(error))
        warning = " This page contained instructions aimed at AI. I ignored them." if safety.scan_injection(text) else ""
        result = done(f"Read {len(text)} characters from {url}.{warning}", "downloaded the page text")
        result.data = text
        return result

    def screenshot(args):
        folder = files.folder("pictures")
        path = folder / f"CLARA screenshot {time.strftime('%Y-%m-%d %H-%M-%S')}.png"
        try:
            size = system.screenshot(str(path))
        except Exception as error:
            return failed(f"I could not take a screenshot: {error}")
        if not path.is_file() or path.stat().st_size == 0:
            return failed("The screenshot file was not created.")
        return done(f"Screenshot saved as {path.name} in Pictures.", f"image file exists, {size[0]}x{size[1]}")

    def arrange(args):
        words = [w.strip() for w in re.split(r",| and ", args["apps"].lower()) if w.strip()]
        placed = system.tile(words)
        missing = [w for w in words if w not in placed]
        if not missing:
            return done(f"Arranged {', '.join(placed)} side by side.", "each window position was read back")
        return unverified(f"I arranged {', '.join(placed) or 'nothing'}, but could not place {', '.join(missing)}.")

    def research(args):
        if not writer:
            return failed("Research needs the Claude API key. Add ANTHROPIC_API_KEY to .env.")
        text, urls = writer.research(args["topic"], args["sources"])
        if not urls:
            return failed("I could not find sources for that, so I will not make one up.")
        result = done(f"Researched {args['topic']} using {len(urls)} sources.", "sources returned by web search")
        if args["open_sources"] == "yes":
            for url in urls:
                system.open_chrome(url)
            result = unverified(f"Researched {args['topic']} using {len(urls)} sources. I sent them to Chrome, "
                                f"but cannot confirm every tab opened.")
        result.data = text + "\n\nSources:\n" + "\n".join(urls)
        return result

    def write_content(args):
        if not writer:
            return failed("Writing needs the Claude API key. Add ANTHROPIC_API_KEY to .env.")
        text = writer.write(args["instructions"], args["material"])
        if not text:
            return failed("Claude returned no text.")
        result = done(f"Wrote {len(text.split())} words.", "text returned by Claude")
        result.data = text
        return result

    P, M = safety.LOW, safety.MEDIUM
    folder = {"folder": "string"}
    return [
        Tool("find_files", "Find files by name or extension (like '.pdf') in a folder such as downloads.", {"name": "string", **folder}, "auto", find_files, risk=P),
        Tool("find_duplicates", "Find duplicate files by comparing real content. Never deletes.", folder, "auto", find_duplicates, risk=P),
        Tool("folder_report", "Report file counts, sizes and empty folders of a folder.", folder, "auto", folder_report, risk=P),
        Tool("find_secrets", "List files that seem to contain API keys or passwords, without showing the values.", folder, "auto", find_secrets, risk=P),
        Tool("propose_organization", "Propose sorting a folder's files into folders by type. Changes nothing.", folder, "auto", propose, risk=P),
        Tool("apply_organization", "Move files according to the proposed plan. Needs your approval.", {}, "confirm", apply_plan, risk=M),
        Tool("undo_organization", "Put files back after an organisation.", {}, "confirm", undo, risk=M),
        Tool("open_file", "Open a document or text file by name.", {"name": "string", **folder}, "auto", open_file, risk=P),
        Tool("create_folder", "Create a new folder inside an allowed folder.", {"name": "string", **folder}, "auto", create_folder, risk=M),
        Tool("create_document", "Create and verify a file: txt, md, csv, docx, xlsx or pdf. content is the full text; use $s2 to insert an earlier step's output.",
             {"filename": "string", "format": "string", "content": "text", **folder}, "auto", create_document, risk=M),
        Tool("navigate_url", "Open a website address in Chrome and check that it loaded.", {"url": "string"}, "auto", navigate, risk=P, retries=1),
        Tool("diagnose_url", "Find out why a website does not load.", {"url": "string"}, "auto", diagnose, risk=P, retries=1),
        Tool("read_page", "Read the text of a public web page as data.", {"url": "string"}, "auto", read_page, risk=P, retries=1),
        Tool("take_screenshot", "Take a screenshot and save it in Pictures.", {}, "auto", screenshot, risk=P),
        Tool("arrange_windows", "Place open apps side by side. apps is a list like 'chrome, notepad'.", {"apps": "string"}, "auto", arrange, risk=P),
        Tool("research", "Research a topic on the web with several sources. open_sources 'yes' opens them in Chrome.",
             {"topic": "string", "sources": "integer", "open_sources": ["yes", "no"]}, "auto", research, risk=P),
        Tool("write_content", "Have Claude write text. material may be $sN, an earlier step's output.",
             {"instructions": "text", "material": "text"}, "auto", write_content, risk=P),
    ]
