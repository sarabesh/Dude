from pathlib import Path

import pytest
from fakes import call, scripted
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool

from dude.agent import ask
from dude.model import make_model
from dude.tools.files import make_file_tools


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    (tmp_path / "app.py").write_text("print('hello')\n", encoding="utf-8")
    (tmp_path / "pkg").mkdir()
    (tmp_path / ".git").mkdir()
    return tmp_path


def tools(repo: Path) -> dict[str, BaseTool]:
    """The file tools by name, e.g. tools(repo)["grep"]."""
    return {t.name: t for t in make_file_tools(repo)}


def test_agent_reads_a_file_then_answers(repo: Path) -> None:
    model = scripted(call("read_file", path="app.py"), AIMessage(content="It prints hello."))
    answer = ask(model, repo, "What does app.py do?")
    assert answer.text == "It prints hello."
    assert answer.tool_calls == ["read_file({'path': 'app.py'})"]


def test_read_file_and_list_dir(repo: Path) -> None:
    list_dir, read_file = tools(repo)["list_dir"], tools(repo)["read_file"]
    assert list_dir.invoke({"path": "."}) == "pkg/\napp.py"  # .git hidden, dirs first
    assert read_file.invoke({"path": "app.py"}) == "print('hello')\n"
    assert read_file.invoke({"path": "nope.py"}).startswith("error: no such file")


@pytest.mark.parametrize("path", ["../secret.txt", "pkg/../../secret.txt", "/etc/passwd"])
def test_paths_outside_workspace_are_refused(repo: Path, path: str) -> None:
    (repo.parent / "secret.txt").write_text("s3cret", encoding="utf-8")
    assert "outside the repository" in tools(repo)["read_file"].invoke({"path": path})
    assert "outside the repository" in tools(repo)["grep"].invoke({"pattern": "s3", "path": path})


def test_big_files_are_truncated(repo: Path) -> None:
    (repo / "big.txt").write_text("x" * 30_000, encoding="utf-8")
    out = tools(repo)["read_file"].invoke({"path": "big.txt"})
    assert out.endswith("[truncated, 10000 more characters]")


def test_grep_finds_matches_with_file_and_line(repo: Path) -> None:
    (repo / "pkg" / "tags.py").write_text(
        "def parse_tags(raw):\n    return raw\n", encoding="utf-8"
    )
    (repo / ".git" / "HEAD").write_text("parse_tags in git internals\n", encoding="utf-8")
    grep = tools(repo)["grep"]
    assert grep.invoke({"pattern": r"def parse_\w+"}) == "pkg/tags.py:1: def parse_tags(raw):"
    assert grep.invoke({"pattern": "parse_tags", "path": "app.py"}) == "no matches"  # one file
    # .git/HEAD also mentions parse_tags but is skipped, so only one match above


def test_grep_reports_bad_input_as_text(repo: Path) -> None:
    grep = tools(repo)["grep"]
    assert grep.invoke({"pattern": "("}).startswith("error: bad pattern")
    assert grep.invoke({"pattern": "x", "path": "missing"}).startswith("error: no such file")


def test_grep_caps_the_number_of_matches(repo: Path) -> None:
    (repo / "many.txt").write_text("hit\n" * 150, encoding="utf-8")
    out = tools(repo)["grep"].invoke({"pattern": "hit"})
    assert out.count("many.txt:") == 100
    assert out.endswith("[more matches, narrow the search]")


def test_make_model_needs_provider_prefix() -> None:
    with pytest.raises(ValueError, match="provider:model"):
        make_model("claude-haiku-5-5")


def test_make_model_builds_without_network(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    assert type(make_model("anthropic:claude-haiku-5-5")).__name__ == "ChatAnthropic"
    assert type(make_model("ollama:qwen3-coder:30b")).__name__ == "ChatOllama"
