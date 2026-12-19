from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from dude import __version__
from dude.agent import Answer, ask, code
from dude.model import make_model
from dude.tools.policy import protected_changes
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
Model = Annotated[str, typer.Option(envvar="DUDE_MODEL", help="provider:model")]
DEFAULT_WORKSPACE = Path("workspaces/jotter")
DEFAULT_MODEL = "anthropic:claude-haiku-5-5"


def print_answer(answer: Answer, model: str) -> None:
    typer.echo(answer.text)
    typer.echo(f"\n--- {model}: {len(answer.tool_calls)} tool calls", err=True)
    for tool_call in answer.tool_calls:
        typer.echo(f"    {tool_call}", err=True)
    typer.echo(f"    tokens in {answer.input_tokens}, out {answer.output_tokens}", err=True)


@app.command("ask", help="Ask a read-only agent a question about a repository.")
def ask_cmd(
    question: str, workspace: Workspace = DEFAULT_WORKSPACE, model: Model = DEFAULT_MODEL
) -> None:
    print_answer(ask(make_model(model), workspace, question), model)


@app.command("code", help="Let the agent change code in the repository to complete a task.")
def code_cmd(
    task: str, workspace: Workspace = DEFAULT_WORKSPACE, model: Model = DEFAULT_MODEL
) -> None:
    print_answer(code(make_model(model), workspace, task), model)
    try:
        protected = protected_changes(workspace)
    except RuntimeError as e:
        typer.echo(f"\nerror: protected paths not checked: {e}", err=True)
        raise typer.Exit(1) from e
    if protected:
        typer.echo("\nerror: the agent changed protected paths:", err=True)
        for path in protected:
            typer.echo(f"    {path}", err=True)
        typer.echo(f"review and undo them: git -C {workspace} status", err=True)
        raise typer.Exit(1)
    typer.echo(f"\nsee the changes: git -C {workspace} diff", err=True)
