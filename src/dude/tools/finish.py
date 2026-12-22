import re
from dataclasses import dataclass

from langchain_core.tools import BaseTool, tool

CONVENTIONAL = re.compile(
    r"^(feat|fix|docs|style|refactor|perf|test|build|ci|chore|revert)(\([\w./-]+\))?!?: \S.{0,99}$"
)


@dataclass
class Report:
    called: bool = False
    summary: str = ""
    commit_message: str = ""


def make_finish_tool(report: Report) -> BaseTool:
    @tool
    def finish(summary: str, commit_message: str) -> str:
        """End the run. Call it once, after the change is made and the checks pass.
        `summary`: what you changed and why, in a few sentences.
        `commit_message`: one Conventional Commit line, e.g. `feat: reject tags over 30 characters`
        or `fix(tags): keep short tags valid`."""
        line = commit_message.strip()
        if "\n" in line or not CONVENTIONAL.match(line):
            return (
                "error: commit_message must be one line like `feat: ...` or `fix(scope): ...` "
                "(types: feat, fix, docs, style, refactor, perf, test, build, ci, chore, revert), "
                "at most about 100 characters. Call finish again."
            )
        if not summary.strip():
            return "error: summary is empty. Call finish again."
        report.called = True
        report.summary = summary.strip()
        report.commit_message = line
        return "finished: the run ends now. Do not call any more tools."

    return finish
