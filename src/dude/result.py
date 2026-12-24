from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, Field

from dude import __version__

DEFAULT_RESULT = Path("out/result.json")


class Status(StrEnum):
    DONE = "done"
    ERROR = "error"
    GAVE_UP = "gave_up"
    BUDGET_EXCEEDED = "budget_exceeded"
    BLOCKED = "blocked"
    GATES_FAILED = "gates_failed"
    NO_CHANGE = "no_change"


EXIT_CODES: dict[Status, int] = {
    Status.DONE: 0,
    Status.ERROR: 1,
    Status.GAVE_UP: 2,
    Status.BUDGET_EXCEEDED: 3,
    Status.BLOCKED: 4,
    Status.GATES_FAILED: 5,
    Status.NO_CHANGE: 6,
}


class GateResult(BaseModel):
    name: str
    command: str
    passed: bool
    exit_code: int
    output: str = ""


class Usage(BaseModel):
    model: str = ""
    steps: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0


class Result(BaseModel):
    task_id: str
    status: Status
    error: str = ""
    summary: str = ""
    commit_message: str = ""
    files_changed: list[str] = Field(default_factory=list)
    protected_changes: list[str] = Field(default_factory=list)
    tool_calls: list[str] = Field(default_factory=list)
    attempts: int = 0
    gates: list[GateResult] = Field(default_factory=list)
    usage: Usage = Field(default_factory=Usage)
    dude_version: str = __version__

    @property
    def exit_code(self) -> int:
        return EXIT_CODES[self.status]


def write_result(result: Result, path: Path = DEFAULT_RESULT) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
