"""What the agent may change.

Paths are relative to the workspace root and use '/' (e.g. ".github/workflows/ci.yml").
Matching ignores case, because Windows treats ".ENV" and ".env" as the same file.
"""

from fnmatch import fnmatch

PROTECTED = (
    ".git/*",  # git history
    ".github/*",  # CI workflows: the agent must not change its own checks
    ".env",  # secrets
    ".env.*",
    "CHANGELOG.md",  # release-please owns these
    ".release-please-manifest.json",
    "release-please-config.json",
)


def is_protected(rel_path: str) -> bool:
    path = rel_path.lower()
    return any(fnmatch(path, pattern.lower()) for pattern in PROTECTED)
