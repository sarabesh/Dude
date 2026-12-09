"""Build and run a LangChain agent (A1: read-only "ask" mode).

`create_agent` is the turn loop: ask the model -> run the tools it calls -> feed the
results back -> repeat until the model answers without calling a tool.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage

from dude.tools.files import make_file_tools

ROLES = Path(__file__).parent / "roles"
MAX_STEPS = 25  # LangGraph recursion limit: model + tool steps before we stop


def load_role(name: str) -> str:
    return (ROLES / f"{name}.md").read_text(encoding="utf-8")


@dataclass
class Answer:
    text: str
    tool_calls: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


def build_agent(model: BaseChatModel, workspace: Path) -> Any:
    return create_agent(model, tools=make_file_tools(workspace), system_prompt=load_role("ask"))


def ask(model: BaseChatModel, workspace: Path, question: str) -> Answer:
    agent = build_agent(model, workspace)
    state = agent.invoke(
        {"messages": [{"role": "user", "content": question}]},
        config={
            "recursion_limit": MAX_STEPS,
            # Labels shown in LangSmith when LANGSMITH_TRACING=true (ignored otherwise)
            "run_name": "dude ask",
            "tags": ["dude", "ask"],
            "metadata": {"workspace": workspace.resolve().name},
        },
    )
    answer = Answer(text="")
    for msg in state["messages"]:
        if not isinstance(msg, AIMessage):
            continue
        answer.tool_calls += [f"{c['name']}({c['args']})" for c in msg.tool_calls]
        if msg.usage_metadata:
            answer.input_tokens += msg.usage_metadata["input_tokens"]
            answer.output_tokens += msg.usage_metadata["output_tokens"]
        answer.text = msg.text
    return answer
