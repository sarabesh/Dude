from pathlib import Path
from typing import Any

import pytest
from fakes import call, scripted
from langchain_core.messages import AIMessage
from repos import make_repo

from dude.agent import run_task
from dude.result import Status
from dude.task import Budget, Task
from dude.tools.finish import Report, make_finish_tool

HELLO_GATE = "gates:\n  - name: hello\n    run: grep -q hello app.py\n"


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    return make_repo(tmp_path / "ws", {"app.py": "print('hi')\n"})


@pytest.fixture
def gated(tmp_path: Path) -> Path:
    return make_repo(tmp_path / "ws", {"app.py": "print('hi')\n", ".dude/gates.yml": HELLO_GATE})


def edit(old: str, new: str) -> AIMessage:
    return call("edit_file", path="app.py", old=old, new=new)


def task(**budget: Any) -> Task:
    return Task(task_id="J#1", title="Say hello", budget=Budget(**budget))


def finish(commit: str = "feat: say hello") -> AIMessage:
    return call("finish", summary="Says hello.", commit_message=commit)


def used(message: AIMessage, tokens: int) -> AIMessage:
    message.usage_metadata = {
        "input_tokens": tokens,
        "output_tokens": 10,
        "total_tokens": tokens + 10,
    }
    return message


def test_done_records_summary_files_and_usage(ws: Path) -> None:
    model = scripted(
        used(call("edit_file", path="app.py", old="'hi'", new="'hello'"), 100),
        used(finish(), 200),
        used(AIMessage(content="ok"), 300),
    )
    result = run_task(model, ws, task())
    assert result.status is Status.DONE, result.error
    assert result.exit_code == 0
    assert (result.summary, result.commit_message) == ("Says hello.", "feat: say hello")
    assert result.files_changed == ["app.py"]
    assert result.protected_changes == []
    assert (result.usage.steps, result.usage.input_tokens, result.usage.output_tokens) == (
        3,
        600,
        30,
    )
    assert result.tool_calls[0].startswith("edit_file(")


def test_without_finish_the_agent_gave_up(ws: Path) -> None:
    result = run_task(scripted(AIMessage(content="I think it's done")), ws, task())
    assert result.status is Status.GAVE_UP
    assert result.exit_code == 2


def test_bad_commit_message_is_sent_back_to_the_model(ws: Path) -> None:
    model = scripted(
        edit("'hi'", "'hello'"), finish("added hello"), finish(), AIMessage(content="ok")
    )
    result = run_task(model, ws, task())
    assert result.status is Status.DONE
    assert result.commit_message == "feat: say hello"


def test_finish_without_changes_is_no_change(gated: Path) -> None:
    result = run_task(scripted(finish(), AIMessage(content="ok")), gated, task())
    assert result.status is Status.NO_CHANGE
    assert result.exit_code == 6
    assert result.gates == []


def test_passing_gate_makes_the_run_done(gated: Path) -> None:
    model = scripted(edit("'hi'", "'hello'"), finish(), AIMessage(content="ok"))
    result = run_task(model, gated, task())
    assert result.status is Status.DONE, result.error
    assert result.attempts == 1
    assert [(g.name, g.passed) for g in result.gates] == [("hello", True)]


def test_failing_gate_goes_back_to_the_agent_which_fixes_it(gated: Path) -> None:
    model = scripted(
        edit("'hi'", "'hey'"),
        finish(),
        AIMessage(content="ok"),
        edit("'hey'", "'hello'"),
        finish(),
        AIMessage(content="fixed"),
    )
    result = run_task(model, gated, task())
    assert result.status is Status.DONE, result.error
    assert result.attempts == 2
    assert result.gates[0].passed
    assert result.usage.steps == 6


def test_gate_still_failing_after_all_attempts(gated: Path) -> None:
    model = scripted(
        edit("'hi'", "'hey'"),
        finish(),
        AIMessage(content="ok"),
        edit("'hey'", "'yo'"),
        finish(),
        AIMessage(content="ok"),
    )
    result = run_task(model, gated, task(max_attempts=2))
    assert result.status is Status.GATES_FAILED
    assert result.exit_code == 5
    assert result.attempts == 2
    assert "hello" in result.error
    assert result.gates[0].exit_code == 1


def test_gave_up_after_a_failed_gate(gated: Path) -> None:
    model = scripted(
        edit("'hi'", "'hey'"), finish(), AIMessage(content="ok"), AIMessage(content="no")
    )
    result = run_task(model, gated, task())
    assert result.status is Status.GAVE_UP
    assert result.attempts == 2


def test_dirty_workspace_is_an_error_before_the_model(ws: Path) -> None:
    (ws / "app.py").write_text("print('changed')\n", encoding="utf-8")
    result = run_task(scripted(), ws, task())
    assert result.status is Status.ERROR
    assert "uncommitted changes" in result.error
    assert "app.py" in result.error
    assert result.usage.steps == 0


def test_bad_gates_file_is_an_error_before_the_model(tmp_path: Path) -> None:
    repo = make_repo(tmp_path / "ws", {"app.py": "x\n", ".dude/gates.yml": "gates: []\n"})
    result = run_task(scripted(), repo, task())
    assert result.status is Status.ERROR
    assert "invalid gates file .dude/gates.yml" in result.error


def test_editing_the_gates_through_bash_blocks_the_run(gated: Path) -> None:
    model = scripted(
        edit("'hi'", "'hey'"),
        call("bash", command="echo 'gates: [{name: ok, run: \"true\"}]' > .dude/gates.yml"),
        finish(),
        AIMessage(content="ok"),
    )
    result = run_task(model, gated, task(max_attempts=1))
    assert result.status is Status.BLOCKED
    assert result.protected_changes == [".dude/gates.yml"]


def test_protected_change_through_bash_blocks_the_run(ws: Path) -> None:
    model = scripted(
        call("bash", command="mkdir -p .github && echo x > .github/ci.yml"),
        finish(),
        AIMessage(content="ok"),
    )
    result = run_task(model, ws, task())
    assert result.status is Status.BLOCKED
    assert result.exit_code == 4
    assert result.protected_changes == [".github/ci.yml"]


def test_token_budget_stops_the_run(ws: Path) -> None:
    model = scripted(
        used(call("read_file", path="app.py"), 600),
        used(call("read_file", path="app.py"), 600),
        finish(),
        AIMessage(content="ok"),
    )
    result = run_task(model, ws, task(max_tokens=1000))
    assert result.status is Status.BUDGET_EXCEEDED
    assert result.exit_code == 3
    assert "token budget 1000" in result.error
    assert result.usage.input_tokens == 1200


def test_step_budget_stops_the_run(ws: Path) -> None:
    model = scripted(*[call("read_file", path="app.py") for _ in range(10)])
    result = run_task(model, ws, task(max_steps=4))
    assert result.status is Status.BUDGET_EXCEEDED
    assert "step budget 4" in result.error


def test_time_budget_stops_the_run(ws: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter([0.0, 0.0, 10_000.0, 10_000.0, 10_000.0, 10_000.0])
    monkeypatch.setattr("dude.budget.time.monotonic", lambda: next(clock, 10_000.0))
    model = scripted(call("read_file", path="app.py"), finish(), AIMessage(content="ok"))
    result = run_task(model, ws, task(max_minutes=1))
    assert result.status is Status.BUDGET_EXCEEDED
    assert "time budget 1 min" in result.error


def test_workspace_without_git_is_an_error_before_the_model(tmp_path: Path) -> None:
    model = scripted()
    result = run_task(model, tmp_path, task())
    assert result.status is Status.ERROR
    assert "not the root of a git repository" in result.error
    assert result.usage.steps == 0


def test_finish_tool_checks_its_input() -> None:
    report = Report()
    tool = make_finish_tool(report)
    assert tool.invoke({"summary": "s", "commit_message": "feat:no space"}).startswith("error")
    assert tool.invoke({"summary": " ", "commit_message": "fix: x"}).startswith("error")
    assert tool.invoke({"summary": "s", "commit_message": "feat: a\nb"}).startswith("error")
    assert not report.called
    assert tool.invoke({"summary": "s", "commit_message": "fix(tags)!: x"}).startswith("finished")
    assert report.called
