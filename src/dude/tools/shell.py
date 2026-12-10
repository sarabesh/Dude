"""`bash` tool: run a command in the workspace (coder mode).

A speed bump, not a sandbox: the denylist and clean environment stop accidents and
obvious misuse. Real isolation comes from the container (A5).
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

from langchain_core.tools import BaseTool, tool

from dude.tools.files import cap

TIMEOUT_S = 120
DENY = re.compile(
    r"\bgit\s+push\b|\b(curl|wget|ssh|scp|sudo|Invoke-WebRequest)\b|\brm\s+-rf\s+[/~](\s|$)",
    re.IGNORECASE,
)
# Commands that work on files directly: the file tools do this with the workspace jail,
# protected paths and output caps, so bash refuses them. Pipes like `... | tail` still work,
# because only the first word of the command is checked.
FILE_COMMANDS = {"cat", "head", "tail", "less", "more", "grep", "rg", "find", "ls", "sed", "awk"}
USE_FILE_TOOLS = (
    "error: use the file tools for files (list_dir, grep, read_file, edit_file, write_file); "
    "bash is only for running programs such as tests, linters and git"
)
# Only these environment variables reach the command: no API keys or tokens.
KEEP_ENV = {
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC",  # Windows basics
    "HOME", "USERPROFILE", "USER", "USERNAME", "TEMP", "TMP", "TMPDIR",
    "APPDATA", "LOCALAPPDATA", "LANG", "TERM",
}  # fmt: skip


def find_shell() -> str:
    """DUDE_SHELL if set. On Windows, Git Bash (plain `bash` there is often WSL's).
    Elsewhere, bash on PATH."""
    if shell := os.getenv("DUDE_SHELL"):
        return shell
    if os.name == "nt":
        git_bash = Path(os.getenv("ProgramFiles", r"C:\Program Files")) / "Git" / "bin" / "bash.exe"
        if git_bash.is_file():
            return str(git_bash)
        raise RuntimeError("Git Bash not found: install Git for Windows or set DUDE_SHELL")
    if shell := shutil.which("bash"):
        return shell
    raise RuntimeError("bash not found: set DUDE_SHELL")


def clean_env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k.upper() in KEEP_ENV}
    env["GIT_TERMINAL_PROMPT"] = "0"  # never wait for a password prompt
    return env


def make_shell_tool(workspace: Path) -> BaseTool:
    root, shell = workspace.resolve(), find_shell()

    @tool
    def bash(command: str) -> str:
        """Run a program in the repository root: tests, linters, git (e.g. `uv run pytest -q`,
        `git diff`). Returns the exit code and output; 120 second timeout, no network tools.
        Do not use it to read, search, list or edit files: use the file tools for that."""
        if DENY.search(command):
            return f"error: command not allowed: {command}"
        first_word = command.strip().split(maxsplit=1)[0] if command.strip() else ""
        if first_word in FILE_COMMANDS:
            return USE_FILE_TOOLS
        try:
            result = subprocess.run(  # noqa: S603 - running the model's command is the point
                [shell, "-c", command],
                cwd=root,
                env=clean_env(),
                stdin=subprocess.DEVNULL,  # no interactive input: prompts fail instead of hang
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,  # one stream, in the order things happened
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=TIMEOUT_S,
            )
        except subprocess.TimeoutExpired:
            return f"error: timed out after {TIMEOUT_S}s: {command}"
        return cap(f"exit code {result.returncode}\n{result.stdout}")

    return bash
