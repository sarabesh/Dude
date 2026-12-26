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
    "DUDE_SANDBOX",
    "DUDE_SANDBOX_IMAGE",
    "DUDE_SANDBOX_USER",
    "DUDE_HOST_WORKSPACE",
)


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for var in TRACING_VARS:
        monkeypatch.setenv(var, "")
        monkeypatch.delenv(var)
    monkeypatch.setenv("DUDE_SANDBOX", "none")
    monkeypatch.chdir(tmp_path)
