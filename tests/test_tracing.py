import json
from pathlib import Path

import pytest
from fakes import call, scripted
from langchain_core.messages import AIMessage
from pytest import MonkeyPatch
from typer.testing import CliRunner

from dude.agent import ask
from dude.cli import app
from dude.tracing import setup_tracing


def spans_in(path: Path) -> list[dict[str, object]]:
    """All spans from an OTLP JSON lines file."""
    spans = []
    for line in path.read_text(encoding="utf-8").splitlines():
        for rs in json.loads(line)["resourceSpans"]:
            for ss in rs["scopeSpans"]:
                spans += ss["spans"]
    return spans


def test_off_by_default() -> None:
    tracing = setup_tracing()
    assert tracing.targets == []
    tracing.shutdown()  # no-op


def test_unknown_target_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown target"):
        setup_tracing("file,jaeger")


def test_agent_run_is_written_as_otlp_json(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    trace_file = tmp_path / "out" / "traces.jsonl"
    monkeypatch.setenv("DUDE_TRACE_FILE", str(trace_file))
    (tmp_path / "app.py").write_text("print('hello')\n", encoding="utf-8")

    tracing = setup_tracing("file")
    model = scripted(call("read_file", path="app.py"), AIMessage(content="It prints hello."))
    ask(model, tmp_path, "What does app.py do?")
    tracing.shutdown()

    spans = spans_in(trace_file)
    names = {s["name"] for s in spans}
    assert "dude ask" in names  # our run_name is the root span
    assert "read_file" in names  # tool call recorded
    root = next(s for s in spans if s["name"] == "dude ask")
    assert len(str(root["traceId"])) == 32  # hex ids, as the OTLP JSON spec requires
    assert all(s["traceId"] == root["traceId"] for s in spans)  # one trace per run


def test_cli_writes_traces_when_enabled(tmp_path: Path, monkeypatch: MonkeyPatch) -> None:
    (tmp_path / ".env").write_text("DUDE_TRACING=file\n", encoding="utf-8")
    model = scripted(AIMessage(content="ok"))
    monkeypatch.setattr("dude.cli.make_model", lambda name: model)
    result = CliRunner().invoke(app, ["ask", "q?", "--workspace", str(tmp_path)])
    assert result.exit_code == 0
    assert spans_in(tmp_path / "out" / "traces.jsonl")  # default path, relative to cwd
