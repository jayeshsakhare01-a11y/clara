"""Finds projects inside the one folder you approved (PROJECTS_DIR)."""
import difflib
import os
import re
from pathlib import Path


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


class Projects:
    def __init__(self, root=None):
        root = root or os.getenv("PROJECTS_DIR", "")
        self.root = Path(root) if root else None

    def _folders(self) -> list:
        if not self.root or not self.root.is_dir():
            return []
        return [p for p in self.root.iterdir() if p.is_dir() and not p.name.startswith(".")]

    @staticmethod
    def _changed(folder: Path) -> float:
        times = [folder.stat().st_mtime]
        times += [c.stat().st_mtime for c in list(folder.iterdir())[:200]]
        return max(times)

    def find(self, query: str) -> list:
        """One path if clear, several if ambiguous, none if not found."""
        folders = self._folders()
        words = re.findall(r"[a-z0-9]+", query.lower())
        if not folders:
            return []
        if not words or query.lower().strip() in {"latest", "last", "recent", "newest", "latest project"}:
            return [max(folders, key=self._changed)]
        wanted = _plain(query)
        exact = [f for f in folders if _plain(f.name) == wanted]
        if exact:
            return exact[:1]
        partial = [f for f in folders if all(w in f.name.lower() for w in words)]
        if partial:
            return sorted(partial, key=self._changed, reverse=True)[:5]
        scored = sorted(((difflib.SequenceMatcher(None, wanted, _plain(f.name)).ratio(), f) for f in folders),
                        key=lambda s: -s[0])
        close = [f for score, f in scored if score >= 0.8]
        return close[:5]
