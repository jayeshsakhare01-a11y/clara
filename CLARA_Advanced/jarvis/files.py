"""Real local file operations inside the folders you allow. Nothing is deleted or overwritten here."""
import hashlib
import json
import re
import shutil
import time
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .safety import inside

SKIP = {".git", ".venv", "node_modules", "__pycache__", ".pytest_cache"}
CATEGORIES = {
    "PDFs": {".pdf"}, "Word documents": {".doc", ".docx"}, "Spreadsheets": {".xls", ".xlsx", ".csv"},
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp"}, "Text files": {".txt", ".md"},
    "Videos": {".mp4", ".mov", ".mkv", ".avi"}, "Music": {".mp3", ".wav", ".flac"},
}
SECRET_PATTERNS = {
    "Anthropic API key": r"sk-ant-[A-Za-z0-9_-]{20,}", "AWS access key": r"AKIA[0-9A-Z]{16}",
    "GitHub token": r"gh[pousr]_[A-Za-z0-9]{30,}", "Private key": r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "Hard-coded secret": r"(?i)(?:api[_-]?key|secret|token|passw(?:or)?d)\w*\s*[:=]\s*['\"]?[A-Za-z0-9_\-/+=]{12,}",
}
NAMED = ("desktop", "downloads", "documents", "pictures", "videos", "music")


@dataclass
class Finding:
    path: Path
    line: int
    kind: str  # the secret itself is never stored


class Files:
    def __init__(self, roots: list, undo_dir=None):
        self.roots = [Path(r) for r in roots]
        self.undo_dir = Path(undo_dir or Path.home() / ".clara" / "undo")
        self.plan = None  # a proposed organisation, waiting for your approval

    def folder(self, name: str) -> Path:
        key = re.sub(r"^(my|the)\s+|\s+folder$", "", name.lower().strip())
        for root in self.roots:
            if root.name.lower() == key:
                return root
        for root in self.roots:
            candidate = root / key
            if candidate.is_dir():
                return candidate
        path = Path(name).expanduser()
        if path.is_absolute() and path.is_dir() and inside(path, self.roots):
            return path
        raise FileNotFoundError(f"I could not find a folder called {name} in the folders you allowed.")

    @staticmethod
    def _walk(folder: Path, recursive: bool = True):
        for path in sorted(folder.iterdir()):
            if path.name.startswith(".") or path.name in SKIP:
                continue
            if path.is_dir():
                if recursive:
                    yield from Files._walk(path)
            else:
                yield path

    @staticmethod
    def _hash(path: Path, limit: int | None = None) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as file:
            remaining = limit
            while chunk := file.read(1024 * 1024 if limit is None else min(65536, remaining)):
                digest.update(chunk)
                if limit is not None:
                    remaining -= len(chunk)
                    if remaining <= 0:
                        break
        return digest.hexdigest()

    def duplicates(self, folder: Path, recursive: bool = True) -> list:
        """Groups of files with identical content: size first, then a quick hash, then the full hash."""
        by_size = defaultdict(list)
        for path in self._walk(folder, recursive):
            try:
                if path.stat().st_size:
                    by_size[path.stat().st_size].append(path)
            except OSError:
                continue
        groups = []
        for same_size in (g for g in by_size.values() if len(g) > 1):
            quick = defaultdict(list)
            for path in same_size:
                quick[self._hash(path, 65536)].append(path)
            for candidates in (g for g in quick.values() if len(g) > 1):
                full = defaultdict(list)
                for path in candidates:
                    full[self._hash(path)].append(path)
                groups += [g for g in full.values() if len(g) > 1]
        return groups

    def count(self, folder: Path) -> int:
        return sum(1 for _ in self._walk(folder))

    def empty_folders(self, folder: Path) -> list:
        return [p for p in sorted(folder.rglob("*")) if p.is_dir() and not any(p.iterdir())
                and not any(part in SKIP or part.startswith(".") for part in p.relative_to(folder).parts)]

    def report(self, folder: Path) -> dict:
        files = list(self._walk(folder))
        kinds = defaultdict(int)
        for f in files:
            kinds[f.suffix.lower() or "(none)"] += 1
        stats = [(f, f.stat()) for f in files]
        return {"files": len(files), "bytes": sum(s.st_size for _, s in stats), "kinds": dict(kinds),
                "largest": max(stats, key=lambda x: x[1].st_size)[0].name if stats else None,
                "newest": max(stats, key=lambda x: x[1].st_mtime)[0].name if stats else None}

    def find(self, query: str, folder: Path) -> list:
        words = query.lower().split()
        wanted_ext = next((w for w in words if w.startswith(".")), None)
        names = [w for w in words if not w.startswith(".")]
        return [p for p in self._walk(folder)
                if (not wanted_ext or p.suffix.lower() == wanted_ext) and all(w in p.name.lower() for w in names)][:50]

    def find_secrets(self, folder: Path) -> list:
        """Where secrets seem to be (file, line, kind). The secret values are never read out."""
        found = []
        for path in self._walk(folder):
            try:
                if path.stat().st_size > 2_000_000:
                    continue
                data = path.read_bytes()
            except OSError:
                continue
            if b"\0" in data[:4096]:
                continue
            for number, line in enumerate(data.decode("utf-8", "ignore").splitlines(), 1):
                for kind, pattern in SECRET_PATTERNS.items():
                    if re.search(pattern, line):
                        found.append(Finding(path, number, kind))
                        break
        return found

    # --- reorganising: propose first, change nothing until you approve ---
    def propose(self, folder: Path, only: set | None = None) -> list:
        moves = []
        for path in sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith(".")):
            for category, extensions in CATEGORIES.items():
                if path.suffix.lower() in extensions and (not only or category in only):
                    moves.append((path, folder / category / path.name))
        self.plan = moves
        return moves

    @staticmethod
    def _free_name(target: Path) -> Path:
        n, new = 1, target
        while new.exists():  # never overwrite
            new, n = target.with_name(f"{target.stem} ({n}){target.suffix}"), n + 1
        return new

    def apply(self, moves: list) -> tuple:
        done, failed, record = [], [], []
        for source, target in moves:
            try:
                target.parent.mkdir(exist_ok=True)
                destination = self._free_name(target)
                shutil.move(str(source), str(destination))
                if destination.exists() and not source.exists():  # verify
                    done.append(destination)
                    record.append((str(destination), str(source)))
                else:
                    failed.append(source)
            except OSError:
                failed.append(source)
        if record:
            self.undo_dir.mkdir(parents=True, exist_ok=True)
            (self.undo_dir / f"{int(time.time())}.json").write_text(json.dumps(record), encoding="utf-8")
        self.plan = None
        return done, failed

    def undo_last(self) -> int:
        manifests = sorted(self.undo_dir.glob("*.json")) if self.undo_dir.exists() else []
        if not manifests:
            return 0
        restored = 0
        for moved, original in json.loads(manifests[-1].read_text(encoding="utf-8")):
            if Path(moved).exists() and not Path(original).exists():
                shutil.move(moved, original)
                restored += 1
        manifests[-1].unlink()
        return restored

    def make_folder(self, name: str, parent: Path) -> Path:
        target = parent / re.sub(r'[<>:"/\\|?*]', "", name).strip()
        if not inside(target, self.roots):
            raise OSError("That folder is outside the folders you allowed.")
        target.mkdir(exist_ok=True)
        if not target.is_dir():
            raise OSError("The folder was not created.")
        return target
