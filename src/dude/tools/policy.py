from fnmatch import fnmatch
from pathlib import Path

from dude.sandbox import execute

PROTECTED = (
    ".git/*",
    ".github/*",
    ".env",
    ".env.*",
    "CHANGELOG.md",
    ".release-please-manifest.json",
    "release-please-config.json",
)


def is_protected(rel_path: str) -> bool:
    path = rel_path.lower()
    return any(fnmatch(path, pattern.lower()) for pattern in PROTECTED)


def changed_paths(workspace: Path) -> list[str]:
    if not (workspace / ".git").exists():
        raise RuntimeError(f"{workspace} is not the root of a git repository")
    argv = ["git", "-C", str(workspace), "status", "--porcelain=v1", "-z", "--untracked-files=all"]
    ran = execute(argv, 30)
    if ran.timed_out or ran.code != 0:
        raise RuntimeError(f"cannot list changes with git: {ran.output.strip() or 'timed out'}")
    paths: list[str] = []
    entries = iter(ran.output.split("\0"))
    for entry in entries:
        if not entry:
            continue
        paths.append(entry[3:])
        if entry[0] in "RC":
            paths.append(next(entries, ""))
    return [p for p in paths if p]


def protected_changes(workspace: Path) -> list[str]:
    return [path for path in changed_paths(workspace) if is_protected(path)]
