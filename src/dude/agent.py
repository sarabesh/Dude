from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from langchain.agents import create_agent
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.errors import GraphRecursionError

from dude.budget import BudgetExceeded, Meter
from dude.gates import Gate, GatesError, failure_message, load_gates, run_gates
from dude.result import Result, Status, Usage
from dude.sandbox import open_runner
from dude.task import Task
from dude.tools.files import make_file_tools
from dude.tools.finish import Report, make_finish_tool
from dude.tools.policy import changed_paths, is_protected
from dude.tools.shell import make_shell_tool

Role = Literal["ask", "coder"]
ROLES = Path(__file__).parent / "roles"
ASK_STEPS = 25


def load_role(name: Role) -> str:
    return (ROLES / f"{name}.md").read_text(encoding="utf-8")


@dataclass
class Answer:
    text: str
    tool_calls: list[str] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0


def ask(model: BaseChatModel, workspace: Path, question: str) -> Answer:
    agent = create_agent(model, tools=make_file_tools(workspace), system_prompt=load_role("ask"))
    state = agent.invoke(
        {"messages": [{"role": "user", "content": question}]},
        config={
            "recursion_limit": ASK_STEPS,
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


def preflight(workspace: Path) -> list[Gate]:
    dirty = changed_paths(workspace)
    if dirty:
        shown = ", ".join(dirty[:5]) + (", ..." if len(dirty) > 5 else "")
        raise RuntimeError(f"workspace has uncommitted changes, commit or undo them first: {shown}")
    return load_gates(workspace)


def run_task(model: BaseChatModel, workspace: Path, task: Task) -> Result:
    result = Result(task_id=task.task_id, status=Status.DONE)
    try:
        gates = preflight(workspace)
    except (RuntimeError, GatesError) as e:
        result.status, result.error = Status.ERROR, str(e)
        return result

    meter = Meter(task.budget)
    report = Report()
    max_attempts = task.budget.max_attempts
    try:
        with open_runner(workspace) as runner:
            meter.start()
            tools = [
                *make_file_tools(workspace, writable=True),
                make_shell_tool(runner),
                make_finish_tool(report),
            ]
            agent = create_agent(model, tools=tools, system_prompt=load_role("coder"))
            config: RunnableConfig = {
                "recursion_limit": task.budget.max_steps * 2 + 10,
                "run_name": "dude coder",
                "tags": ["dude", "coder"],
                "metadata": {"workspace": workspace.resolve().name, "task_id": task.task_id},
                "callbacks": [meter],
            }
            messages: list[Any] = [HumanMessage(task.prompt())]
            for attempt in range(1, max_attempts + 1):
                result.attempts = attempt
                report.called = False
                messages = agent.invoke({"messages": messages}, config=config)["messages"]
                if not report.called:
                    break
                if not changed_paths(workspace):
                    result.gates = []
                    break
                result.gates = run_gates(runner, gates)
                if all(gate.passed for gate in result.gates):
                    break
                if attempt < max_attempts:
                    messages.append(
                        HumanMessage(failure_message(result.gates, attempt, max_attempts))
                    )
    except BudgetExceeded as e:
        result.status, result.error = Status.BUDGET_EXCEEDED, str(e)
    except GraphRecursionError:
        result.status = Status.BUDGET_EXCEEDED
        result.error = f"step budget {task.budget.max_steps} reached"
    except Exception as e:
        result.status, result.error = Status.ERROR, f"{type(e).__name__}: {e}"

    failed = [gate.name for gate in result.gates if not gate.passed]
    if result.status is Status.DONE and not report.called:
        result.status, result.error = Status.GAVE_UP, "the agent stopped without calling finish"
    elif result.status is Status.DONE and failed:
        result.status = Status.GATES_FAILED
        result.error = f"checks still failing after {result.attempts} attempts: {', '.join(failed)}"
    result.summary, result.commit_message = report.summary, report.commit_message
    result.tool_calls = meter.tool_calls
    result.usage = Usage(
        model=task.model,
        steps=meter.steps,
        input_tokens=meter.input_tokens,
        output_tokens=meter.output_tokens,
        seconds=round(meter.seconds, 1),
    )

    try:
        result.files_changed = changed_paths(workspace)
    except RuntimeError as e:
        result.status, result.error = Status.ERROR, str(e)
        return result
    result.protected_changes = [p for p in result.files_changed if is_protected(p)]
    if result.protected_changes:
        result.status = Status.BLOCKED
        result.error = "the agent changed protected paths"
    elif result.status is Status.DONE and not result.files_changed:
        result.status = Status.NO_CHANGE
        result.error = "the agent finished without changing any files"
    return result
