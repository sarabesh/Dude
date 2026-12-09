# AGENTS.md

Conventions for anyone (human or AI) working on cda-agent.

- Python 3.12, `uv`; source in `src/cda/`, tests in `tests/`.
- Before committing: `uv run pytest && uv run ruff check . && uv run ruff format --check . && uv run mypy` (mypy is strict).
- Keep it small: add a file only when the step being built needs it.
- Tests never call a real LLM: use the scripted fake model in `tests/fakes.py`.
- Tools never crash the agent: errors come back as text the model can read. File tools stay inside the workspace.
- No GitHub credentials inside the agent.
- Conventional Commit messages (`feat:`, `fix:`, `ci:`, `docs:`, ...).
