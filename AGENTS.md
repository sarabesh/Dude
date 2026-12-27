# AGENTS.md

Conventions for anyone (human or AI) working on dude.

- Python 3.12, `uv`; source in `src/dude/`, tests in `tests/`.
- Before committing: `uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy` (mypy is strict).
- Keep it small: add a file only when the step being built needs it.
- **Every folder explains itself in its own `README.md`.** Before changing a file, read the `README.md` in its folder; after changing it, update that README in the same change. A new folder gets a README: a one-line purpose, a `Files` table, then one `##` section per file.
  | Folder | README covers |
  |---|---|
  | repo root (`README.md`) | trying dude, dude's own image (`Dockerfile`, `.dockerignore`), `.github/workflows/images.yml`, `.github/workflows/agent-solve.yml` (the issue → PR pipeline) |
  | `src/dude/` | cli, model, agent + roles, task and result contracts, budget meter, gates and retries, sandbox runner, tracing, and the flow of one run |
  | `src/dude/tools/` | file tools, protected paths, the `bash` tool, the `finish` tool |
  | `sandbox/` | the sandbox image (Dockerfile) |
  | `tests/` | test setup, the fake LLM, what each test checks |
  | `observability/` | replaying saved traces |
  | `examples/` | a sample task file for `dude code --task` and a sample `.dude/gates.yml` |
- **No comments in code.** What a comment would say goes in the folder's `README.md`. Exceptions: `@tool` docstrings (they are the model's tool descriptions), `# type: ignore[...]` / `# noqa: ...` directives, and CLI `help=` text.
- Tests never call a real LLM: use the scripted fake model in `tests/fakes.py`.
- Tools never crash the agent: errors come back as text the model can read. File tools stay inside the workspace.
- No GitHub credentials inside the agent.
- Conventional Commit messages (`feat:`, `fix:`, `ci:`, `docs:`, ...).
