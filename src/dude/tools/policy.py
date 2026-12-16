from fnmatch import fnmatch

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
