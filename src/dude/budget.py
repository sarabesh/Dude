import time
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import LLMResult

from dude.task import Budget


class BudgetExceeded(Exception):
    pass


class Meter(BaseCallbackHandler):
    raise_error = True

    def __init__(self, budget: Budget) -> None:
        self.budget = budget
        self.started: float | None = None
        self.steps = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.tool_calls: list[str] = []

    def start(self) -> None:
        self.started = time.monotonic()

    @property
    def seconds(self) -> float:
        if self.started is None:
            return 0.0
        return time.monotonic() - self.started

    def check(self) -> None:
        used = self.input_tokens + self.output_tokens
        if used > self.budget.max_tokens:
            raise BudgetExceeded(f"token budget {self.budget.max_tokens} exceeded ({used} used)")
        if self.seconds > self.budget.max_minutes * 60:
            raise BudgetExceeded(f"time budget {self.budget.max_minutes} min exceeded")

    def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: list[list[BaseMessage]],
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        if self.steps >= self.budget.max_steps:
            raise BudgetExceeded(f"step budget {self.budget.max_steps} reached")
        self.check()
        self.steps += 1

    def on_llm_end(
        self,
        response: LLMResult,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        **kwargs: Any,
    ) -> None:
        for generations in response.generations:
            for generation in generations:
                message = getattr(generation, "message", None)
                if isinstance(message, AIMessage) and message.usage_metadata:
                    self.input_tokens += message.usage_metadata["input_tokens"]
                    self.output_tokens += message.usage_metadata["output_tokens"]
        self.check()

    def on_tool_start(
        self,
        serialized: dict[str, Any],
        input_str: str,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        inputs: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        self.check()
        name = kwargs.get("name") or serialized.get("name", "?")
        self.tool_calls.append(f"{name}({inputs if inputs is not None else input_str})")
