from pathlib import Path

import pytest
from langchain_core.tools import BaseTool

from dude.tools.files import make_file_tools
from dude.tools.policy import is_protected


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "app.py").write_text("x = 1\ny = 2\n", encoding="utf-8")
    return tmp_path


def tools(repo: Path) -> dict[str, BaseTool]:
    """Coder-mode tools by name, e.g. tools(repo)["edit_file"]."""
    return {t.name: t for t in make_file_tools(repo, writable=True)}


def test_read_only_mode_has_no_write_tools(repo: Path) -> None:
    names = {t.name for t in make_file_tools(repo)}
    assert names == {"list_dir", "read_file", "grep"}


def test_write_file_creates_folders_and_file(repo: Path) -> None:
    out = tools(repo)["write_file"].invoke({"path": "pkg/new.py", "content": "z = 3\n"})
    assert out == "wrote pkg/new.py (6 characters)"
    assert (repo / "pkg" / "new.py").read_text(encoding="utf-8") == "z = 3\n"


def test_edit_file_replaces_exactly_one_match(repo: Path) -> None:
    out = tools(repo)["edit_file"].invoke({"path": "app.py", "old": "y = 2", "new": "y = 20"})
    assert out == "edited app.py"
    assert (repo / "app.py").read_text(encoding="utf-8") == "x = 1\ny = 20\n"


@pytest.mark.parametrize(
    ("old", "expected"),
    [
        ("nope", "found 0 times"),  # not there
        (" = ", "found 2 times"),  # ambiguous: in both lines
        ("", "`old` is empty"),
    ],
)
def test_edit_file_refuses_unclear_edits(repo: Path, old: str, expected: str) -> None:
    out = tools(repo)["edit_file"].invoke({"path": "app.py", "old": old, "new": "?"})
    assert expected in out
    assert (repo / "app.py").read_text(encoding="utf-8") == "x = 1\ny = 2\n"  # unchanged


def test_edit_file_needs_an_existing_file(repo: Path) -> None:
    out = tools(repo)["edit_file"].invoke({"path": "missing.py", "old": "a", "new": "b"})
    assert out.startswith("error: no such file")


@pytest.mark.parametrize(
    "path", [".github/workflows/ci.yml", ".env", ".ENV", ".env.local", "CHANGELOG.md", ".git/HEAD"]
)
def test_protected_paths_are_refused(repo: Path, path: str) -> None:
    out = tools(repo)["write_file"].invoke({"path": path, "content": "hacked"})
    assert out.startswith("error: protected path")
    assert not (repo / path).exists()


@pytest.mark.parametrize("path", ["../outside.py", ".", "pkg/.."])
def test_outside_or_directory_targets_are_refused(repo: Path, path: str) -> None:
    out = tools(repo)["write_file"].invoke({"path": path, "content": "x"})
    assert out.startswith("error:")
    assert not (repo.parent / "outside.py").exists()


def test_policy_allows_normal_code_and_tests() -> None:
    assert not is_protected("jotter/web.py")
    assert not is_protected("tests/test_tags.py")
    assert not is_protected("docs/github-notes.md")  # only the .github folder is protected
