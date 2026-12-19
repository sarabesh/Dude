from pathlib import Path

import pytest

from dude import sandbox
from dude.sandbox import LocalRunner
from dude.tools import shell
from dude.tools.shell import make_shell_tool


def run(repo: Path, command: str) -> str:
    return str(make_shell_tool(LocalRunner(repo)).invoke({"command": command}))


def test_runs_in_the_workspace_and_returns_exit_code(tmp_path: Path) -> None:
    assert run(tmp_path, "echo -n hi > hello.txt && wc -c < hello.txt") == "exit code 0\n2\n"
    assert run(tmp_path, "echo oops >&2; exit 3") == "exit code 3\noops\n"


@pytest.mark.parametrize(
    "command",
    [
        "git push origin main",
        "curl https://example.com",
        "wget x",
        "ssh host",
        "rm -rf /",
        "SUDO ls",
    ],
)
def test_denied_commands_are_refused(tmp_path: Path, command: str) -> None:
    assert run(tmp_path, command).startswith("error: command not allowed")


def test_normal_rm_and_git_are_allowed(tmp_path: Path) -> None:
    (tmp_path / "junk").mkdir()
    assert run(tmp_path, "rm -rf junk && git --version").startswith("exit code 0\ngit version")


def test_secrets_are_not_passed_down(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp-secret")
    out = run(tmp_path, 'echo "[${ANTHROPIC_API_KEY:-}][${GITHUB_TOKEN:-}]"')
    assert out == "exit code 0\n[][]\n"


def test_long_commands_time_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shell, "TIMEOUT_S", 1)
    assert run(tmp_path, "sleep 5").startswith("error: timed out after 1s")


def test_dude_shell_overrides_the_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DUDE_SHELL", "/custom/bash")
    assert sandbox.find_shell() == "/custom/bash"


@pytest.mark.parametrize(
    "command",
    ["cat app.py", "grep -r secret .", "  ls -la", "find . -name '*.py'", "sed -i s/a/b/ x"],
)
def test_file_commands_point_to_the_file_tools(tmp_path: Path, command: str) -> None:
    assert run(tmp_path, command).startswith("error: use the file tools")


def test_piping_output_through_tail_is_fine(tmp_path: Path) -> None:
    assert run(tmp_path, "printf 'a\\nb\\nc\\n' | tail -1") == "exit code 0\nc\n"
