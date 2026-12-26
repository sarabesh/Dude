# tests: how the tests work and what each one checks

The code has no comments. This file explains every file in this folder. Read it before changing one, and update it in the same change. The code under test: [../src/dude/README.md](../src/dude/README.md).

Run: `uv run pytest --basetemp=.pytest-tmp`. All offline: no real LLM, no key, no network. `--basetemp` keeps pytest's temp folders inside the project; without it pytest uses `%TEMP%\pytest-of-<user>`, which fails with `PermissionError` if that folder was created with other permissions.

## Files
| File | What it does |
|---|---|
| `conftest.py` | shared setup before every test: clean environment, host mode, temp folder |
| `fakes.py` | the scripted fake LLM |
| `repos.py` | `make_repo`: a throwaway git repository with committed files |
| `test_agent.py` | loop, read tools, `make_model` |
| `test_write_tools.py` | `write_file`, `edit_file`, protected paths |
| `test_shell.py` | the `bash` tool on the host |
| `test_sandbox.py` | runner switch and the Docker sandbox |
| `test_task.py` | task files: loading, rejection, cleaning, prompt fencing |
| `test_gates.py` | gates files, defaults, running gates, the retry message |
| `test_run.py` | `run_task`: every status, usage counting, gates and retries, the `finish` tool |
| `test_cli.py` | the `dude` command end to end |
| `test_tracing.py` | OpenTelemetry output |

## pytest features used
| Feature | Meaning |
|---|---|
| `test_*` functions with `assert` | pytest finds and runs them |
| fixtures | ingredients passed in by parameter name, e.g. `repo`, `tmp_path` (fresh empty folder per test), `monkeypatch` (temporary env or attribute changes, undone afterwards) |
| `@pytest.mark.parametrize` | the same test with several inputs |
| `@pytest.mark.skipif` | skip when a condition holds (Docker tests without Docker) |
| `pytest.raises` | the code must raise this error |
| `conftest.py` | shared fixtures; `autouse=True` runs before every test |

---

## conftest.py
Keeps tests offline and independent of your real keys and `.env`. Before every test, for each of `LANGSMITH_TRACING`, `LANGCHAIN_TRACING_V2`, `LANGSMITH_API_KEY`, `DUDE_MODEL`, `DUDE_TRACING`, `DUDE_TRACE_FILE`, `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT`, `DUDE_SHELL`, `DUDE_SANDBOX`, `DUDE_SANDBOX_IMAGE`:
- `setenv("")` first, so pytest records the original value and restores it afterwards (deleting an absent variable records nothing, and a test's `.env` could set it again)
- then `delenv`, so no traces go to LangSmith or Phoenix from tests

Then `DUDE_SANDBOX=none` (tests run `bash` on the host, no Docker needed) and `chdir(tmp_path)`: dude reads `./.env`, so the repo's real `.env` is never loaded.

## fakes.py
`ScriptedModel` subclasses LangChain's `GenericFakeChatModel` and returns pre-written messages in order. `bind_tools` returns itself because the script already decides which tools get called (`# type: ignore[override]`: the signature differs from the base class). Helpers: `scripted(*messages)`, `call(name, **args)` (an AI message that calls a tool). The real loop and real tools run; only the LLM is pretend. A test that needs token counts sets `usage_metadata` on a scripted message (`used(...)` in `test_run.py`); the fake passes the message through, so the meter sees the tokens as if a real model reported them.

## repos.py
`make_repo(path, files)` runs `git init`, writes the files (making folders as needed), and commits them, so the workspace starts **clean**: `run_task` refuses a workspace with uncommitted changes. `git(repo, *args)` passes a throwaway name and email (`-c user.name=t -c user.email=t@example.com`), so `commit` works on any machine without a git identity, and fails the test with git's output if git fails. Like `fakes.py`, it is a plain module the tests import (`from repos import make_repo`), not a fixture.

## What each test file checks
| File | Checks |
|---|---|
| `test_agent.py` | the loop runs a tool then answers; `list_dir` hides `.git` and lists folders first; `read_file`; path escapes refused (parametrized, also for grep); big files truncated; grep finds `file:line`, searches one file, skips `.git` (`.git/HEAD` also contains the word but isn't matched), reports bad patterns and missing paths, stops at 100; `make_model` needs a provider and builds Anthropic and Ollama models without network |
| `test_write_tools.py` | read-only mode has no write tools; `write_file` creates folders; `edit_file` replaces exactly once; not found / ambiguous (` = ` is in both lines) / empty edits refused and the file unchanged; protected paths refused (`.github/`, `.dude/gates.yml`, secrets, changelog, `.git/`), including `.ENV`; outside paths and directories refused; normal code allowed (`docs/github-notes.md` is fine, only the `.github` folder is protected); `changed_paths` in a real git repo: nothing after the first commit, then the edited `app.py` and `CHANGELOG.md`, both sides of a rename into `.github/` and a new `.env.local`, of which the protected ones are exactly `CHANGELOG.md`, `.github/ci.yml` and `.env.local` (the `git` helper passes a throwaway name and email so `commit` works anywhere) |
| `test_task.py` | JSON and YAML load with defaults; rejected: unknown field (`branch`), model without provider, budget over the ceiling, a title that is only a hidden comment, broken JSON, a list instead of an object; `clean_text` removes HTML comments (also unclosed), zero-width and right-to-left characters, keeps accents, Chinese and tabs, caps length; fields are cleaned when a `Task` is created; `from_text` for one line and for several; the prompt has exactly one `<issue>` fence and a fake `</issue>` in the body is defused |
| `test_gates.py` | a `.dude/gates.yml` is loaded; no file + `pyproject.toml` gives `DEFAULT_GATES`; neither gives no gates; rejected files (parametrized: empty list, unknown field, missing command, a list instead of an object, broken YAML); `run_gates` on the host records pass and fail with exit codes and output; `tail` keeps the end and marks the cut; `failure_message` names the attempt and only the failing gate, with its command and output |
| `test_run.py` | (`run_task` directly, host mode, a committed `make_repo` workspace; the `gated` fixture adds a `.dude/gates.yml` whose gate `grep -q hello app.py` passes only once `app.py` says hello) `done` with summary, commit message, `files_changed`, steps and summed tokens; no `finish` → `gave_up`; a bad commit message goes back to the model, which retries; `finish` without changes → `no_change`, gates not run; a passing gate → `done`, 1 attempt; a failing gate goes back to the agent, which fixes it → `done`, 2 attempts, steps counted across both; still failing after `max_attempts` 2 → `gates_failed` (exit 5); no `finish` after a failed gate → `gave_up`; uncommitted changes, or a bad gates file → `error` before any model call; a `.github` file or `.dude/gates.yml` written through bash → `blocked`; token budget (two calls of 600 against 1000), step budget (4 model calls, counted by the meter) and time budget (a fake clock jumps ahead) → `budget_exceeded`; no git → `error` before any model call; `finish` rejects bad commit lines, multi-line messages and empty summaries, accepts `fix(tags)!: x` |
| `test_shell.py` | (through `LocalRunner`) runs in the workspace and returns the exit code, stderr included; denylisted commands refused; file commands point to the file tools; piping into `tail` works; normal `rm -rf junk` and `git` allowed; `ANTHROPIC_API_KEY` and `GITHUB_TOKEN` are empty inside; timeout (shortened to 1 s); `DUDE_SHELL` override |
| `test_sandbox.py` | `DUDE_SANDBOX=none` gives `LocalRunner`; unknown modes rejected. `DUDE_SANDBOX_USER` defaults to `1000:1000`, can be set, and anything but `number:number` (`root`, `0`, extra flags) is refused. `mounts()` uses the workspace itself by default, the `DUDE_HOST_WORKSPACE` path (for `/work` and `/work/.git`) when set, and refuses a relative one. **Docker tests** (skipped unless Docker runs and `dude-sandbox` is built; `docker_ready()` decides): only the workspace is shared (a file made inside shows up on the host, `/c` doesn't exist), no network, `ANTHROPIC_API_KEY` empty, runs as uid 1000, system files read-only, `.git` read-only (`git status` works, writing `.git/hooks/pre-commit` fails, the rest of `/work` stays writable), timeout kills the command. The `box` fixture runs `git init` in the workspace first, so the `.git` mount is there. It is a generator: it yields the running sandbox to the test, and the `with open_runner(...)` around the `yield` removes the container afterwards |
| `test_cli.py` | `--version`; `ask` prints the answer and tool calls; `.env` loaded but the shell wins; `code "text"` edits a file, runs bash, calls `finish`, prints the commit line and the `see the changes` hint, writes `out/result.json` (`done`, task id `cli`, `files_changed`) and builds the default model; `code --task` uses the file's task id and `--model` beats the file's model; text and `--task` together, or neither, exit 2 with no result file, and only "both" says "not both"; a task file with a typo exits 1 with `status: error` naming the field, and the model is never built; `ask` cannot write (the fake model tries `write_file`, the file is unchanged) |
| `test_tracing.py` | off by default (`shutdown()` is a no-op); unknown targets rejected; a run is written as OTLP JSON: `dude ask` root span, `read_file` span, 32-character hex trace id, one trace id per run; the CLI writes `out/traces.jsonl` (default path, relative to the current folder) when enabled |
