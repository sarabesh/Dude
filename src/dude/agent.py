from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool

from dude.tools.files import make_file_tools
from dude.tools.shell import make_shell_tool

Role = Literal["ask", "coder"]
ROLES = Path(__file__).parent / "roles"
MAX_STEPS: dict[Role, int] = {"ask": 25, "coder": 60}


def load_role(name: Role) -> str:
    return (ROLES / f"{name}.md").read_text(encoding="utf-8")


@dataclass
class Answer:
    text: str
    tool_calls: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


def make_tools(workspace: Path, role: Role) -> list[BaseTool]:
    if role == "ask":
        return make_file_tools(workspace)
    return [*make_file_tools(workspace, writable=True), make_shell_tool(workspace)]


def build_agent(model: BaseChatModel, workspace: Path, role: Role) -> Any:
    return create_agent(model, tools=make_tools(workspace, role), system_prompt=load_role(role))


def run_agent(model: BaseChatModel, workspace: Path, prompt: str, role: Role) -> Answer:
    agent = build_agent(model, workspace, role)
    state = agent.invoke(
        {"messages": [{"role": "user", "content": prompt}]},
        config={
            "recursion_limit": MAX_STEPS[role],
            "run_name": f"dude {role}",
            "tags": ["dude", role],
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


def ask(model: BaseChatModel, workspace: Path, question: str) -> Answer:
    return run_agent(model, workspace, question, role="ask")


def code(model: BaseChatModel, workspace: Path, task: str) -> Answer:
    return run_agent(model, workspace, task, role="coder")
