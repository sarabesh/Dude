from pathlib import Path

from fakes import call, scripted
from langchain_core.messages import AIMessage
from pytest import MonkeyPatch
from typer.testing import CliRunner

from dude import __version__
from dude.cli import app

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
        used.append(name)  # remember which model name the CLI picked
        return scripted(AIMessage(content="ok"))

    monkeypatch.setattr("dude.cli.make_model", fake_make_model)

    runner.invoke(app, ["ask", "q?", "--workspace", str(tmp_path)])
    monkeypatch.setenv("DUDE_MODEL", "ollama:from-shell")
    runner.invoke(app, ["ask", "q?", "--workspace", str(tmp_path)])

    assert used == ["ollama:from-dotenv", "ollama:from-shell"]
