import json
from pathlib import Path
from typing import Any

import pytest
from fakes import ScriptedModel, call, scripted
from langchain_core.messages import AIMessage
from pytest import MonkeyPatch
from typer.testing import CliRunner

from dude import __version__
from dude.cli import app
from dude.sandbox import execute

runner = CliRunner()


def test_version() -> None:
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert __version__ in result.output


def test_ask_prints_answer_and_tool_calls(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    (tmp_path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    model = scripted(call("read_file", path="app.py"), AIMessage(content="Prints hi."))
    monkeypatch.setattr("dude.cli.make_model", lambda name: model)
    result = runner.invoke(app, ["ask", "what?", "--workspace", str(tmp_path)])
    assert result.exit_code == 0
    assert "Prints hi." in result.output
    assert "read_file({'path': 'app.py'})" in result.output


def test_dotenv_is_loaded_but_shell_wins(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    (tmp_path / ".env").write_text("DUDE_MODEL=ollama:from-dotenv\n", encoding="utf-8")
    used: list[str] = []

    def fake_make_model(name: str) -> object:
        used.append(name)
        return scripted(AIMessage(content="ok"))

    monkeypatch.setattr("dude.cli.make_model", fake_make_model)

    runner.invoke(app, ["ask", "q?", "--workspace", str(tmp_path)])
    monkeypatch.setenv("DUDE_MODEL", "ollama:from-shell")
    runner.invoke(app, ["ask", "q?", "--workspace", str(tmp_path)])

    assert used == ["ollama:from-dotenv", "ollama:from-shell"]


def git_init(path: Path) -> None:
    assert execute(["git", "init", "-q", str(path)], 30).code == 0


def say_hello_model() -> ScriptedModel:
    return scripted(
        call("edit_file", path="app.py", old="'hi'", new="'hello'"),
        call("bash", command="git --version"),
        call("finish", summary="Says hello now.", commit_message="feat: say hello"),
        AIMessage(content="done"),
    )


def workspace_with_app(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir()
    git_init(ws)
    (ws / "app.py").write_text("print('hi')\n", encoding="utf-8")
    return ws


def read_result(tmp_path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((tmp_path / "out" / "result.json").read_text("utf-8"))
    return data


def test_code_with_text_edits_files_and_writes_the_result(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    ws = workspace_with_app(tmp_path)
    used: list[str] = []
    monkeypatch.setattr("dude.cli.make_model", lambda name: used.append(name) or say_hello_model())
    result = runner.invoke(app, ["code", "say hello", "--workspace", str(ws)])
    assert result.exit_code == 0, result.output
    assert (ws / "app.py").read_text(encoding="utf-8") == "print('hello')\n"
    assert "commit: feat: say hello" in result.output
    assert "bash({'command': 'git --version'})" in result.output
    assert "see the changes" in result.output
    data = read_result(tmp_path)
    assert data["status"] == "done"
    assert data["task_id"] == "cli"
    assert data["files_changed"] == ["app.py"]
    assert used == ["anthropic:claude-haiku-5-5"]


def test_code_with_task_file_and_model_override(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    ws = workspace_with_app(tmp_path)
    task = {"task_id": "Jotter#7", "title": "Say hello", "model": "ollama:qwen3-coder"}
    (tmp_path / "task.json").write_text(json.dumps(task), encoding="utf-8")
    used: list[str] = []
    monkeypatch.setattr("dude.cli.make_model", lambda name: used.append(name) or say_hello_model())
    args = ["code", "--task", "task.json", "--workspace", str(ws), "--model", "anthropic:x"]
    result = runner.invoke(app, args)
    assert result.exit_code == 0, result.output
    assert used == ["anthropic:x"]
    assert read_result(tmp_path)["task_id"] == "Jotter#7"


@pytest.mark.parametrize("args", [[], ["text", "--task", "task.json"]])
def test_code_needs_exactly_one_task(tmp_path: Path, args: list[str]) -> None:
    (tmp_path / "task.json").write_text("{}", encoding="utf-8")
    result = runner.invoke(app, ["code", *args, "--workspace", str(tmp_path)])
    assert result.exit_code == 2
    assert not (tmp_path / "out" / "result.json").exists()


def test_bad_task_file_fails_before_any_model(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    (tmp_path / "task.json").write_text('{"task_id": "x", "titel": "typo"}', encoding="utf-8")
    monkeypatch.setattr("dude.cli.make_model", lambda name: pytest.fail("model must not be built"))
    result = runner.invoke(app, ["code", "--task", "task.json", "--workspace", str(tmp_path)])
    assert result.exit_code == 1
    data = read_result(tmp_path)
    assert data["status"] == "error"
    assert "titel" in data["error"]


def test_ask_cannot_write(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    (tmp_path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    model = scripted(call("write_file", path="app.py", content="hacked"), AIMessage(content="done"))
    monkeypatch.setattr("dude.cli.make_model", lambda name: model)
    runner.invoke(app, ["ask", "q?", "--workspace", str(tmp_path)])
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "print('hi')\n"
