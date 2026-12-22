"""Builds the tool list once, so the terminal and the web page get exactly the same abilities."""
import os
from pathlib import Path

from .files import NAMED, Files
from .planner import build_registry
from .projects import Projects
from .web import Web, Writer


def make_registry(config, automation):
    projects = Projects()
    roots = [b / n.title() for b in automation.bases for n in NAMED if (b / n.title()).is_dir()]
    roots += [projects.root] if projects.root and projects.root.is_dir() else []
    roots += [Path(p) for p in os.getenv("CLARA_FOLDERS", "").split(";") if p.strip() and Path(p).is_dir()]
    writer = None
    if config.api_key:
        import anthropic

        client = anthropic.Anthropic(api_key=config.api_key, timeout=25, max_retries=0)
        writer = Writer(client, os.getenv("WRITER_MODEL") or config.model, os.getenv("RESEARCH_MODEL", "claude-sonnet-5-5"))
    return build_registry(automation, projects, Files(roots), Web(), writer)
