import re

from langchain_core.tools import BaseTool, tool

from dude.sandbox import Runner
from dude.tools.files import cap

TIMEOUT_S = 120
DENY = re.compile(
    r"\bgit\s+push\b|\b(curl|wget|ssh|scp|sudo|Invoke-WebRequest)\b|\brm\s+-rf\s+[/~](\s|$)",
    re.IGNORECASE,
)
FILE_COMMANDS = {"cat", "head", "tail", "less", "more", "grep", "rg", "find", "ls", "sed", "awk"}
USE_FILE_TOOLS = (
    "error: use the file tools for files (list_dir, grep, read_file, edit_file, write_file); "
    "bash is only for running programs such as tests, linters and git"
)


def make_shell_tool(runner: Runner) -> BaseTool:
    @tool
    def bash(command: str) -> str:
        """Run a program in the repository root: tests, linters, git (e.g. `uv run pytest -q`,
        `git diff`). Returns the exit code and output; 120 second timeout, no network.
        Dependencies are already installed. Each call starts a fresh shell in the repository root.
        Do not use it to read, search, list or edit files: use the file tools for that."""
        if DENY.search(command):
            return f"error: command not allowed: {command}"
        first_word = command.strip().split(maxsplit=1)[0] if command.strip() else ""
        if first_word in FILE_COMMANDS:
            return USE_FILE_TOOLS
        ran = runner.run(command, TIMEOUT_S)
        if ran.timed_out:
            return f"error: timed out after {TIMEOUT_S}s: {command}"
        return cap(f"exit code {ran.code}\n{ran.output}")

    return bash
