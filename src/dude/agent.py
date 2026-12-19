from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import BaseTool

from dude.sandbox import Runner, open_runner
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


def run_agent(model: BaseChatModel, workspace: Path, prompt: str, role: Role) -> Answer:
    opener: AbstractContextManager[Runner | None] = (
        open_runner(workspace) if role == "coder" else nullcontext()
    )
    with opener as runner:
        tools: list[BaseTool] = make_file_tools(workspace, writable=role == "coder")
        if runner is not None:
            tools.append(make_shell_tool(runner))
        agent = create_agent(model, tools=tools, system_prompt=load_role(role))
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
