# dude: code documentation

The code has no comments. Everything a comment would say lives here, one file per area.

| Doc | Covers |
|---|---|
| [cli.md](cli.md) | `src/dude/cli.py`, `__init__.py`, `__main__.py`: the `dude` command |
| [model.md](model.md) | `src/dude/model.py`: "provider:model" to a chat model |
| [agent.md](agent.md) | `src/dude/agent.py`, `roles/*.md`: the turn loop and the two roles |
| [tools.md](tools.md) | `src/dude/tools/files.py`, `policy.py`, `shell.py`: what the agent can do, and the guards |
| [tracing.md](tracing.md) | `src/dude/tracing.py`: OpenTelemetry traces to a file and Phoenix |
| [tests.md](tests.md) | `tests/`: how the tests work and what each one checks |

## Flow of one run
```
dude code "task"
 cli.py ──► model.py (pick LLM) ──► agent.py (loop)
                                      │ LLM asks for tools
                                      ▼
                         tools/files.py ── tools/policy.py
                         tools/shell.py  (bash)
                                      │ results back to the LLM … until it answers
 cli.py ◄── answer + tool calls + tokens
 tracing.py records every step → out/traces.jsonl and/or Phoenix
```

## The only text left in the code
- **Tool docstrings** (`list_dir`, `read_file`, `grep`, `write_file`, `edit_file`, `bash`). They are not comments: LangChain sends them to the model as the tool's description, so they are part of the prompt.
- **Tool directives** that ruff and mypy read: `# type: ignore[...]` and `# noqa: S603`. They are explained where they occur in these docs.
- **Help text** for the CLI, passed as `help=` arguments.
