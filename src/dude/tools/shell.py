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
FILE_COMMANDS = {"cat", "head", "tail", "less", "more", "grep", "rg", "find", "ls", "sed", "awk"}
USE_FILE_TOOLS = (
    "error: use the file tools for files (list_dir, grep, read_file, edit_file, write_file); "
    "bash is only for running programs such as tests, linters and git"
)
KEEP_ENV = {
    "PATH",
    "PATHEXT",
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "COMSPEC",
    "HOME",
    "USERPROFILE",
    "USER",
    "USERNAME",
    "TEMP",
    "TMP",
    "TMPDIR",
    "APPDATA",
    "LOCALAPPDATA",
    "LANG",
    "TERM",
}


def find_shell() -> str:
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
    env["GIT_TERMINAL_PROMPT"] = "0"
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
            result = subprocess.run(  # noqa: S603
                [shell, "-c", command],
                cwd=root,
                env=clean_env(),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=TIMEOUT_S,
            )
        except subprocess.TimeoutExpired:
            return f"error: timed out after {TIMEOUT_S}s: {command}"
        return cap(f"exit code {result.returncode}\n{result.stdout}")

    return bash
