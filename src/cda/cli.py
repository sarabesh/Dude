"""The `cda` command. Today it has one job: `cda ask "question"`."""

from pathlib import Path
from typing import Annotated

import typer
from dotenv import load_dotenv

from cda import __version__
from cda.agent import ask
from cda.model import make_model
from cda.tracing import setup_tracing

app = typer.Typer(help="cda: our coding agent.")


def show_version(value: bool) -> None:
    if value:
        typer.echo(f"cda {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    version: Annotated[bool, typer.Option("--version", callback=show_version)] = False,
) -> None:
    """Runs before every command: load settings, start tracing."""
    load_dotenv(Path.cwd() / ".env", override=False)  # ./.env; shell variables win
    tracing = setup_tracing()  # CDA_TRACING=off|file|otlp
    ctx.call_on_close(tracing.shutdown)  # flush traces when the command ends


@app.command("ask")
def ask_cmd(
    question: str,
    workspace: Annotated[Path, typer.Option(exists=True, file_okay=False)] = Path(
        "workspaces/jotter"
    ),
    model: Annotated[str, typer.Option(envvar="CDA_MODEL")] = "anthropic:claude-haiku-5-5",
) -> None:
    """Ask a read-only agent a question about a repository."""
    answer = ask(make_model(model), workspace, question)
    typer.echo(answer.text)
    typer.echo(f"\n--- {model}: {len(answer.tool_calls)} tool calls", err=True)
    for tool_call in answer.tool_calls:
        typer.echo(f"    {tool_call}", err=True)
    typer.echo(f"    tokens in {answer.input_tokens}, out {answer.output_tokens}", err=True)
