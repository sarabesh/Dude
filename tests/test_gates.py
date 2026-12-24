from pathlib import Path

import pytest

from dude.gates import (
    DEFAULT_GATES,
    Gate,
    GatesError,
    failure_message,
    load_gates,
    run_gates,
    tail,
)
from dude.sandbox import LocalRunner


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_gates_file_is_loaded(tmp_path: Path) -> None:
    write(tmp_path / ".dude/gates.yml", "gates:\n  - name: tests\n    run: uv run pytest\n")
    assert load_gates(tmp_path) == [Gate(name="tests", run="uv run pytest")]


def test_python_project_without_file_gets_the_defaults(tmp_path: Path) -> None:
    write(tmp_path / "pyproject.toml", "[project]\nname = 'x'\n")
    assert load_gates(tmp_path) == DEFAULT_GATES


def test_no_file_and_no_project_means_no_gates(tmp_path: Path) -> None:
    assert load_gates(tmp_path) == []


@pytest.mark.parametrize(
    "text",
    [
        "gates: []\n",
        "gates:\n  - name: t\n    run: x\n    shell: sh\n",
        "gates:\n  - name: t\n",
        "- name: t\n  run: x\n",
        "gates: [\n",
    ],
    ids=["empty", "unknown field", "no command", "list not object", "broken yaml"],
)
def test_bad_gates_file_is_rejected(tmp_path: Path, text: str) -> None:
    write(tmp_path / ".dude/gates.yml", text)
    with pytest.raises(GatesError, match="invalid gates file"):
        load_gates(tmp_path)


def test_run_gates_records_pass_and_fail(tmp_path: Path) -> None:
    gates = [Gate(name="ok", run="echo fine"), Gate(name="bad", run="echo broken; exit 3")]
    results = run_gates(LocalRunner(tmp_path), gates)
    assert [(r.name, r.passed, r.exit_code) for r in results] == [
        ("ok", True, 0),
        ("bad", False, 3),
    ]
    assert results[1].output == "broken"


def test_long_output_keeps_the_end() -> None:
    text = "x" * 5000 + "the error"
    out = tail(text, 100)
    assert out.startswith("[...]\n")
    assert out.endswith("the error")
    assert len(out) == 106


def test_failure_message_names_only_the_failing_gates(tmp_path: Path) -> None:
    gates = [Gate(name="ok", run="true"), Gate(name="lint", run="echo F401; exit 1")]
    message = failure_message(run_gates(LocalRunner(tmp_path), gates), 1, 3)
    assert "attempt 1 of 3" in message
    assert "Gate `lint` (`echo F401; exit 1`) failed with exit code 1" in message
    assert "F401" in message
    assert "`ok`" not in message
