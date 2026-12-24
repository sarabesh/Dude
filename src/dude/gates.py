from pathlib import Path
from typing import Any

import yaml
from pydantic import Field, ValidationError

from dude.result import GateResult
from dude.sandbox import Runner
from dude.task import Strict

GATES_FILE = Path(".dude/gates.yml")
GATE_TIMEOUT_S = 600
OUTPUT_TAIL = 3000


class GatesError(Exception):
    pass


class Gate(Strict):
    name: str = Field(min_length=1, max_length=50)
    run: str = Field(min_length=1)


class GatesFile(Strict):
    gates: list[Gate] = Field(min_length=1)


DEFAULT_GATES = [
    Gate(name="tests", run="uv run pytest -q"),
    Gate(name="lint", run="uv run ruff check ."),
]


def load_gates(workspace: Path) -> list[Gate]:
    path = workspace / GATES_FILE
    if not path.is_file():
        return list(DEFAULT_GATES) if (workspace / "pyproject.toml").is_file() else []
    try:
        data: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
        return GatesFile.model_validate(data).gates
    except (OSError, yaml.YAMLError, ValidationError) as e:
        raise GatesError(f"invalid gates file {GATES_FILE.as_posix()}:\n{e}") from e


def tail(text: str, limit: int = OUTPUT_TAIL) -> str:
    text = text.strip()
    return text if len(text) <= limit else "[...]\n" + text[-limit:]


def run_gates(runner: Runner, gates: list[Gate]) -> list[GateResult]:
    results = []
    for gate in gates:
        ran = runner.run(gate.run, GATE_TIMEOUT_S)
        output = f"timed out after {GATE_TIMEOUT_S}s" if ran.timed_out else tail(ran.output)
        results.append(
            GateResult(
                name=gate.name,
                command=gate.run,
                passed=not ran.timed_out and ran.code == 0,
                exit_code=ran.code,
                output=output,
            )
        )
    return results


def failure_message(results: list[GateResult], attempt: int, max_attempts: int) -> str:
    parts = [
        f"The checks failed after `finish` (attempt {attempt} of {max_attempts}). "
        "Fix the problems, run the failing checks yourself, then call `finish` again."
    ]
    for gate in results:
        if not gate.passed:
            parts.append(
                f"Gate `{gate.name}` (`{gate.command}`) failed with exit code {gate.exit_code}:\n"
                f"```\n{gate.output}\n```"
            )
    return "\n\n".join(parts)
