import os
from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from dude import __version__
from dude.agent import Answer, ask, run_task
from dude.model import make_model
from dude.result import DEFAULT_RESULT, Result, Status, write_result
from dude.task import DEFAULT_MODEL, Task, TaskError, load_task
from dude.tracing import setup_tracing

app = typer.Typer(help="dude: our coding agent.")


def show_version(value: bool) -> None:
    if value:
        typer.echo(f"dude {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    version: Annotated[bool, typer.Option("--version", callback=show_version)] = False,
) -> None:
    load_dotenv(Path.cwd() / ".env", override=False)
    tracing = setup_tracing()
    ctx.call_on_close(tracing.shutdown)


Workspace = Annotated[Path, typer.Option(exists=True, file_okay=False, help="Repository folder")]
DEFAULT_WORKSPACE = Path("workspaces/jotter")


def print_answer(answer: Answer, model: str) -> None:
    typer.echo(answer.text)
    typer.echo(f"\n--- {model}: {len(answer.tool_calls)} tool calls", err=True)
    for tool_call in answer.tool_calls:
        typer.echo(f"    {tool_call}", err=True)
    typer.echo(f"    tokens in {answer.input_tokens}, out {answer.output_tokens}", err=True)


def print_result(result: Result, workspace: Path, result_file: Path) -> None:
    if result.summary:
        typer.echo(result.summary)
    if result.commit_message:
        typer.echo(f"\ncommit: {result.commit_message}")
    usage = result.usage
    typer.echo(f"\n--- {usage.model}: {len(result.tool_calls)} tool calls", err=True)
    for tool_call in result.tool_calls:
        typer.echo(f"    {tool_call}", err=True)
    typer.echo(
        f"    {usage.steps} steps, tokens in {usage.input_tokens}, out {usage.output_tokens}, "
        f"{usage.seconds}s, {result.attempts} attempts",
        err=True,
    )
    for gate in result.gates:
        verdict = "passed" if gate.passed else f"failed (exit {gate.exit_code})"
        typer.echo(f"    gate {gate.name}: {verdict}", err=True)
    typer.echo(f"\nstatus: {result.status} (exit {result.exit_code}), see {result_file}", err=True)
    if result.error:
        typer.echo(f"error: {result.error}", err=True)
    for path in result.protected_changes:
        typer.echo(f"    {path}", err=True)
    if result.files_changed:
        typer.echo(f"see the changes: git -C {workspace} diff", err=True)


@app.command("ask", help="Ask a read-only agent a question about a repository.")
def ask_cmd(
    question: str,
    workspace: Workspace = DEFAULT_WORKSPACE,
    model: Annotated[str, typer.Option(envvar="DUDE_MODEL", help="provider:model")] = DEFAULT_MODEL,
) -> None:
    print_answer(ask(make_model(model), workspace, question), model)


@app.command("code", help="Let the agent change code in the repository to complete a task.")
def code_cmd(
    text: Annotated[str | None, typer.Argument(help="The task as text")] = None,
    task_file: Annotated[
        Path | None,
        typer.Option("--task", exists=True, dir_okay=False, help="Task file (.json, .yml)"),
    ] = None,
    workspace: Workspace = DEFAULT_WORKSPACE,
    model: Annotated[str | None, typer.Option(help="provider:model, overrides the task")] = None,
    result_file: Annotated[Path, typer.Option("--result", help="Where to write the result")] = (
        DEFAULT_RESULT
    ),
) -> None:
    if text is None and task_file is None:
        raise typer.BadParameter("give the task as text or with --task FILE")
    if text is not None and task_file is not None:
        raise typer.BadParameter("give the task as text or with --task FILE, not both")
    task_id = "unknown"
    try:
        if task_file is not None:
            task = load_task(task_file)
        else:
            task = Task.from_text(text or "", os.getenv("DUDE_MODEL") or DEFAULT_MODEL)
        if model:
            task = task.with_model(model)
        task_id = task.task_id
        result = run_task(make_model(task.model), workspace, task)
    except (TaskError, ValueError) as e:
        result = Result(task_id=task_id, status=Status.ERROR, error=str(e))
    write_result(result, result_file)
    print_result(result, workspace, result_file)
    raise typer.Exit(result.exit_code)
