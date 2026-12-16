# Tests

Run: `uv run pytest` (in a restricted sandbox add `--basetemp=.pytest-tmp`). All offline: no real LLM, no key, no network.

## pytest features used
| Feature | Meaning |
|---|---|
| `test_*` functions with `assert` | pytest finds and runs them |
| fixtures | ingredients passed in by parameter name, e.g. `repo`, `tmp_path` (fresh empty folder per test), `monkeypatch` (temporary env or attribute changes, undone afterwards) |
| `@pytest.mark.parametrize` | the same test with several inputs |
| `pytest.raises` | the code must raise this error |
| `conftest.py` | shared fixtures; `autouse=True` runs before every test |

## `conftest.py`
Keeps tests offline and independent of your real keys and `.env`. Before every test, for each of `LANGSMITH_TRACING`, `LANGCHAIN_TRACING_V2`, `LANGSMITH_API_KEY`, `DUDE_MODEL`, `DUDE_TRACING`, `DUDE_TRACE_FILE`, `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `DUDE_SHELL`:
- `setenv("")` first, so pytest records the original value and restores it afterwards (deleting an absent variable records nothing, and a test's `.env` could set it again)
- then `delenv`, so no traces go to LangSmith or Phoenix from tests

Then `chdir(tmp_path)`: dude reads `./.env`, so the repo's real `.env` is never loaded.

## `fakes.py`
`ScriptedModel` subclasses LangChain's `GenericFakeChatModel` and returns pre-written messages in order. `bind_tools` returns itself because the script already decides which tools get called (`# type: ignore[override]`: the signature differs from the base class). Helpers: `scripted(*messages)`, `call(name, **args)` (an AI message that calls a tool). The real loop and real tools run; only the LLM is pretend.

## What each file checks
| File | Checks |
|---|---|
| `test_agent.py` | the loop runs a tool then answers; `list_dir` hides `.git` and lists folders first; `read_file`; path escapes refused (parametrized, also for grep); big files truncated; grep finds `file:line`, searches one file, skips `.git` (`.git/HEAD` also contains the word but isn't matched), reports bad patterns and missing paths, stops at 100; `make_model` needs a provider and builds Anthropic and Ollama models without network |
| `test_write_tools.py` | read-only mode has no write tools; `write_file` creates folders; `edit_file` replaces exactly once; not found / ambiguous (` = ` is in both lines) / empty edits refused and the file unchanged; protected paths refused, including `.ENV`; outside paths and directories refused; normal code allowed (`docs/github-notes.md` is fine, only the `.github` folder is protected) |
| `test_shell.py` | runs in the workspace and returns the exit code, stderr included; denylisted commands refused; file commands point to the file tools; piping into `tail` works; normal `rm -rf junk` and `git` allowed; `ANTHROPIC_API_KEY` and `GITHUB_TOKEN` are empty inside; timeout (shortened to 1 s); `DUDE_SHELL` override |
| `test_cli.py` | `--version`; `ask` prints the answer and tool calls; `.env` loaded but the shell wins; `code` edits a file and runs bash; `ask` cannot write (the fake model tries `write_file`, the file is unchanged) |
| `test_tracing.py` | off by default (`shutdown()` is a no-op); unknown targets rejected; a run is written as OTLP JSON: `dude ask` root span, `read_file` span, 32-character hex trace id, one trace id per run; the CLI writes `out/traces.jsonl` (default path, relative to the current folder) when enabled |
