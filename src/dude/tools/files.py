"""Read-only file tools, confined to the workspace (A1).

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


def _cap(text: str) -> str:
    if len(text) <= MAX_CHARS:
        return text
    return text[:MAX_CHARS] + f"\n... [truncated, {len(text) - MAX_CHARS} more characters]"


def make_file_tools(workspace: Path) -> list[BaseTool]:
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
            return _cap(target.read_text(encoding="utf-8", errors="replace"))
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

    return [list_dir, read_file, grep]
