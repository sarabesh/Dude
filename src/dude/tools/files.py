"""File tools, confined to the workspace: read (list_dir, read_file, grep) and, in coder
mode, write (write_file, edit_file) with protected paths from policy.py.

Rules for every tool:
- Paths are relative to the workspace root; anything that resolves outside it
  (`..`, absolute paths, symlinks pointing out) is refused.
- A tool never raises into the agent: problems come back as an "error: ..." string
  so the model can read it and correct itself.
- Output is capped so one big file can't flood the context window.
"""

import re
from pathlib import Path

from langchain_core.tools import BaseTool, tool

from dude.tools.policy import is_protected

MAX_CHARS = 20_000
MAX_MATCHES = 100
HIDDEN = {".git", ".venv", "__pycache__", ".mypy_cache", ".ruff_cache", ".pytest_cache"}


class OutsideWorkspace(Exception):
    pass


def resolve_in(root: Path, path: str) -> Path:
    """Resolve `path` against `root` and refuse anything that ends up outside it."""
    target = (root / path).resolve()
    if not target.is_relative_to(root):
        raise OutsideWorkspace(path)
    return target


def cap(text: str) -> str:
    if len(text) <= MAX_CHARS:
        return text
    return text[:MAX_CHARS] + f"\n... [truncated, {len(text) - MAX_CHARS} more characters]"


def make_file_tools(workspace: Path, writable: bool = False) -> list[BaseTool]:
    """Read tools always; write tools only when writable=True (coder mode)."""
    root = workspace.resolve()

    @tool
    def list_dir(path: str = ".") -> str:
        """List files and folders in a repository directory. `path` is relative to the
        repository root; folders end with '/'."""
        try:
            target = resolve_in(root, path)
            if not target.is_dir():
                return f"error: not a directory: {path}"
            entries = sorted(
                (p for p in target.iterdir() if p.name not in HIDDEN),
                key=lambda p: (not p.is_dir(), p.name),
            )
            return "\n".join(p.name + "/" if p.is_dir() else p.name for p in entries) or "(empty)"
        except OutsideWorkspace:
            return f"error: path is outside the repository: {path}"

    @tool
    def read_file(path: str) -> str:
        """Read a text file from the repository. `path` is relative to the repository root."""
        try:
            target = resolve_in(root, path)
            if not target.is_file():
                return f"error: no such file: {path}"
            return cap(target.read_text(encoding="utf-8", errors="replace"))
        except OutsideWorkspace:
            return f"error: path is outside the repository: {path}"

    @tool
    def grep(pattern: str, path: str = ".") -> str:
        """Search files for a regular expression. Returns 'file:line: text' matches (max 100).
        `path` is a folder or file relative to the repository root."""
        try:
            target = resolve_in(root, path)
            regex = re.compile(pattern)
        except OutsideWorkspace:
            return f"error: path is outside the repository: {path}"
        except re.error as e:
            return f"error: bad pattern: {e}"
        if not target.exists():
            return f"error: no such file or directory: {path}"
        if target.is_file():
            files = [target]
        else:
            files = sorted(
                p
                for p in target.rglob("*")
                if p.is_file() and not HIDDEN & set(p.relative_to(root).parts)
            )
        matches: list[str] = []
        for f in files:
            try:
                lines = f.read_text(encoding="utf-8").splitlines()
            except (UnicodeDecodeError, OSError):
                continue  # binary or unreadable file: skip it
            for n, line in enumerate(lines, start=1):
                if regex.search(line):
                    matches.append(f"{f.relative_to(root).as_posix()}:{n}: {line.strip()}")
                    if len(matches) >= MAX_MATCHES:
                        return "\n".join(matches) + "\n... [more matches, narrow the search]"
        return "\n".join(matches) or "no matches"

    def writable_target(path: str) -> Path | str:
        """The resolved path if the agent may change it, else an 'error: ...' message."""
        try:
            target = resolve_in(root, path)
        except OutsideWorkspace:
            return f"error: path is outside the repository: {path}"
        if target == root or target.is_dir():
            return f"error: is a directory, not a file: {path}"
        if is_protected(target.relative_to(root).as_posix()):
            return f"error: protected path, not allowed to change: {path}"
        return target

    @tool
    def write_file(path: str, content: str) -> str:
        """Create a file, or replace a whole file, with `content`. For small changes to an
        existing file use edit_file instead."""
        target = writable_target(path)
        if isinstance(target, str):
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"wrote {path} ({len(content)} characters)"

    @tool
    def edit_file(path: str, old: str, new: str) -> str:
        """Replace the exact text `old` with `new` in a file. `old` must appear exactly once:
        copy it from read_file and include enough surrounding lines to make it unique."""
        target = writable_target(path)
        if isinstance(target, str):
            return target
        if not target.is_file():
            return f"error: no such file: {path} (use write_file to create it)"
        if not old:
            return "error: `old` is empty; give the exact text to replace"
        text = target.read_text(encoding="utf-8")
        count = text.count(old)
        if count != 1:
            return f"error: `old` found {count} times in {path}; it must match exactly once"
        target.write_text(text.replace(old, new, 1), encoding="utf-8")
        return f"edited {path}"

    read_tools: list[BaseTool] = [list_dir, read_file, grep]
    return [*read_tools, write_file, edit_file] if writable else read_tools
