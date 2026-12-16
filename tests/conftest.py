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
        monkeypatch.setenv(var, "")
        monkeypatch.delenv(var)
    monkeypatch.chdir(tmp_path)
