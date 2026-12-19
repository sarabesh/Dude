from pathlib import Path

from fakes import call, scripted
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


def test_code_edits_files_in_the_workspace(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    git_init(tmp_path)
    (tmp_path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    model = scripted(
        call("edit_file", path="app.py", old="'hi'", new="'hello'"),
        call("bash", command="git --version"),
        AIMessage(content="feat: say hello"),
    )
    monkeypatch.setattr("dude.cli.make_model", lambda name: model)
    result = runner.invoke(app, ["code", "say hello", "--workspace", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "print('hello')\n"
    assert "feat: say hello" in result.output
    assert "bash({'command': 'git --version'})" in result.output
    assert "see the changes" in result.output


def test_code_fails_when_bash_changed_a_protected_path(
    tmp_path: Path, monkeypatch: MonkeyPatch
) -> None:
    git_init(tmp_path)
    model = scripted(
        call("bash", command="mkdir -p .github && echo x > .github/ci.yml"),
        AIMessage(content="done"),
    )
    monkeypatch.setattr("dude.cli.make_model", lambda name: model)
    result = runner.invoke(app, ["code", "t", "--workspace", str(tmp_path)])
    assert result.exit_code == 1
    assert "changed protected paths" in result.output
    assert ".github/ci.yml" in result.output


def test_code_refuses_a_workspace_without_git(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setattr("dude.cli.make_model", lambda name: scripted(AIMessage(content="ok")))
    result = runner.invoke(app, ["code", "t", "--workspace", str(tmp_path)])
    assert result.exit_code == 1
    assert "protected paths not checked" in result.output


def test_ask_cannot_write(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    (tmp_path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    model = scripted(call("write_file", path="app.py", content="hacked"), AIMessage(content="done"))
    monkeypatch.setattr("dude.cli.make_model", lambda name: model)
    runner.invoke(app, ["ask", "q?", "--workspace", str(tmp_path)])
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == "print('hi')\n"
