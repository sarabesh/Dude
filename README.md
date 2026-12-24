# dude

**D**esperate **U**nemployed **D**eveloper's **E**ngine: an AI coding agent that works inside a DevSecOps pipeline.

Our coding agent, built step by step. `dude ask` answers questions about a repository;
`dude code` completes one task (as text or a task file): it reads and edits files, runs
commands in a locked-down Docker sandbox, then runs the project's checks (gates) and sends
failures back to the agent to fix (up to 3 attempts). It reports a `result.json` with a
status and exit code. Next: CI (A5). Plan: coding-devops-agent `docs/`.

## The code
```
src/dude/
├── cli.py           `dude ask "..."` / `dude code "..." | --task file`: load .env, tracing, run, print
├── task.py          the task contract: fields, budget ceilings, text cleaning, the fenced prompt
├── result.py        the result contract: status, exit code, out/result.json
├── model.py         "provider:model" -> LangChain chat model (Anthropic, Ollama, ...)
├── agent.py         the turn loop: ask() answers, run_task() turns a Task into a Result
├── budget.py        Meter: counts steps, tokens, time; stops the run over budget
├── gates.py         checks after finish (.dude/gates.yml or pytest + ruff), the retry message
├── tools/files.py   list_dir, read_file, grep (+ write_file, edit_file in coder mode), locked to the workspace
├── tools/policy.py  protected paths (.github, .dude, .env, CHANGELOG, ...) and what git says changed
├── tools/shell.py   bash tool (coder mode): text checks, then hands the command to a runner
├── tools/finish.py  finish tool: summary + Conventional Commit message end the run
├── sandbox.py       runners: Docker sandbox (default) or host (DUDE_SANDBOX=none)
├── roles/*.md       system prompts: ask.md (read-only), coder.md (changes code)
└── tracing.py       OpenTelemetry traces -> out/traces.jsonl and/or Phoenix
sandbox/Dockerfile   the sandbox image        examples/   a sample task + Jotter's gates
```
How each file works, in detail: the `README.md` in its folder (the code itself has no comments):
[src/dude](src/dude/README.md), [src/dude/tools](src/dude/tools/README.md), [sandbox](sandbox/README.md),
[examples](examples/README.md), [tests](tests/README.md), [observability](observability/README.md).

## Develop
```bash
uv sync
uv run pytest --basetemp=.pytest-tmp && uv run ruff check . && uv run ruff format --check . && uv run mypy
```

## Try the agent
1. Keys: copy `.env.example` to `.env` (git-ignored) and fill in `ANTHROPIC_API_KEY`.
   dude reads `./.env` from the folder you run it in; variables set in your shell win.
2. A throwaway repo to explore: `git clone https://github.com/sarabesh/Jotter workspaces/jotter`
3. Ask (read-only): `uv run dude ask "What does parse_tags do?"` (add `--model ollama:qwen3-coder` for Ollama)
4. Sandbox for `dude code` (Docker Desktop running; once, and after Dockerfile changes):
   `docker build -t dude-sandbox sandbox`. Its commands then run in a locked-down container
   (only the workspace, no network, no keys). `DUDE_SANDBOX=none` runs them on the host instead.
5. Code (changes files in the workspace, runs its tests), from text or a task file. The
   workspace must have no uncommitted changes (undo an earlier run first, see below):
   `uv run dude code "Reject tags longer than 30 characters, with a test"`
   `uv run dude code --task examples/task.json`
   Read `out/result.json` (status, summary, commit message, files, gates, attempts, tokens); the
   exit code is the status (0 done, 1 error, 2 gave up, 3 over budget, 4 blocked by a protected
   path, 5 gates still failing, 6 no change needed).
   Then look: `git -C workspaces/jotter diff`. Undo everything:
   `git -C workspaces/jotter checkout . ; git -C workspaces/jotter clean -fd`

### Tracing, local (OpenTelemetry)
`DUDE_TRACING=file` (in `.env`) writes every model call and tool call as **standard OTLP JSON**
to `out/traces.jsonl`, one span per line, one trace per run (root span `dude ask`). The file
stays on your PC and any OpenTelemetry tool can read it.

To **see it as a graph**, run Phoenix (local web UI) with its data in a folder of yours:
```powershell
docker run -d --name phoenix -p 6006:6006 -v Z:\projects\cda-traces:/data -e PHOENIX_WORKING_DIR=/data -e PHOENIX_ENABLE_AUTH=false arizephoenix/phoenix
```
(Current Phoenix images turn login on by default, which also blocks trace uploads with 401.
For a local, single-user viewer we switch it off; the port is only on your PC.)
- Live: `DUDE_TRACING=file,otlp` + `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://localhost:6006/v1/traces`
- Saved files (also ones downloaded from CI): replay with the Collector config in
  [`observability/replay-collector.yaml`](observability/replay-collector.yaml), then open
  http://localhost:6006.

### Tracing with LangSmith (cloud, optional)
Set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` in `.env` (key from smith.langchain.com).
Every run then shows up in project `dude-dev` as a tree: model calls (full prompt, answer,
tool calls, tokens) and tool calls (input, output). Runs are named `dude ask`, tagged
`dude`/`ask`. **This sends prompts and file contents to LangSmith's cloud.** Tests never trace:
`tests/conftest.py` clears the tracing variables and ignores your `.env`.
