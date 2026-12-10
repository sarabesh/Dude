"""Keep tests offline and independent of your real keys and .env."""

from pathlib import Path

import pytest

TRACING_VARS = (
    "LANGSMITH_TRACING",
    "LANGCHAIN_TRACING_V2",
    "LANGSMITH_API_KEY",
    "DUDE_MODEL",
    "DUDE_TRACING",
    "DUDE_TRACE_FILE",
    "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT",
    "DUDE_SHELL",
)


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for var in TRACING_VARS:
        # setenv first so pytest records the original value and restores it afterwards,
        # even if a test's .env sets the variable again
        monkeypatch.setenv(var, "")
        monkeypatch.delenv(var)  # no traces sent to LangSmith from tests
    monkeypatch.chdir(tmp_path)  # dude reads ./.env, so the repo's real .env is never loaded
