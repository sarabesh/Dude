# The `dude` command

Files: `src/dude/cli.py`, `src/dude/__init__.py`, `src/dude/__main__.py`.

## Package files
- `__init__.py` marks `src/dude/` as the `dude` package and sets `__version__` from the installed package metadata (`importlib.metadata.version("dude")`), so the version lives only in `pyproject.toml`. The name: **D**esperate **U**nemployed **D**eveloper's **E**ngine.
- `__main__.py` makes `python -m dude` work (the VS Code debugger starts it that way). It just calls `app()`.
- `uv run dude …` uses the launcher uv creates from `[project.scripts] dude = "dude.cli:app"`. Both routes call the same `app()`.

## `cli.py`
Built with Typer (on top of Click): function signatures and type hints become the command-line interface.

### `main` (the callback)
Runs before every command:
1. `load_dotenv(Path.cwd() / ".env", override=False)` reads `./.env` from the folder you run dude in. `override=False` means variables already set in your shell win. The explicit path matters: `load_dotenv()` without arguments searches from the module's location, not the current folder.
2. `setup_tracing()` turns tracing on according to `DUDE_TRACING` (off, file, otlp). See [tracing.md](tracing.md).
3. `ctx.call_on_close(tracing.shutdown)` registers the cleanup. Click calls it when the command ends, even on errors, so traces are flushed.

`--version` uses an eager callback (`show_version`) that prints and exits before any command runs.

### Shared options
- `Workspace`: `Annotated[Path, typer.Option(exists=True, file_okay=False)]`. Typer refuses a missing folder or a file. Default `workspaces/jotter`.
- `Model`: `Annotated[str, typer.Option(envvar="DUDE_MODEL")]`. Falls back to `DUDE_MODEL`, then `anthropic:claude-haiku-5-5`.
- Type aliases keep both commands identical without repeating the option settings.

### `print_answer`
- The answer goes to **stdout** (`typer.echo`), so `dude ask "…" > answer.txt` saves just the answer.
- Run stats (model, tool calls, tokens) go to **stderr** (`err=True`): visible on screen, kept out of pipes and files.
- `typer.echo` is `print` plus safe handling of odd characters on the Windows console and colour codes in pipes.

### Commands
| Command | Role | What it does |
|---|---|---|
| `dude ask "question"` | `ask` | read-only agent answers a question about the workspace |
| `dude code "task"` | `coder` | agent changes code, runs checks, then prints a hint to `git -C <workspace> diff` |

The help text for each command is passed as `help=` in `@app.command(...)`.
