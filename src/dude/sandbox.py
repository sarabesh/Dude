import os
import re
import shutil
import subprocess
from abc import ABC, abstractmethod
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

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
DEFAULT_IMAGE = "dude-sandbox"
DEFAULT_USER = "1000:1000"
INSTALL_TIMEOUT_S = 600
USER_PATTERN = re.compile(r"\d+:\d+")
HARDENING = (
    "--cap-drop",
    "ALL",
    "--security-opt",
    "no-new-privileges",
    "--read-only",
    "--tmpfs",
    "/tmp:rw,exec,nosuid,size=1g",  # noqa: S108
    "--memory",
    "2g",
    "--cpus",
    "2",
    "--pids-limit",
    "256",
)


@dataclass
class Ran:
    code: int
    output: str
    timed_out: bool = False


class Runner(ABC):
    @abstractmethod
    def run(self, command: str, timeout: int) -> Ran: ...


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


def execute(
    argv: list[str], timeout: int, cwd: Path | None = None, env: dict[str, str] | None = None
) -> Ran:
    try:
        result = subprocess.run(  # noqa: S603
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return Ran(code=-1, output="", timed_out=True)
    return Ran(code=result.returncode, output=result.stdout)


class LocalRunner(Runner):
    def __init__(self, workspace: Path) -> None:
        self.root = workspace.resolve()
        self.shell = find_shell()

    def run(self, command: str, timeout: int) -> Ran:
        return execute([self.shell, "-c", command], timeout, cwd=self.root, env=clean_env())


def docker(*args: str, timeout: int = 120) -> str:
    ran = execute(["docker", *args], timeout)
    if ran.timed_out or ran.code != 0:
        raise RuntimeError(f"docker {args[0]} failed: {ran.output.strip() or 'timed out'}")
    return ran.output.strip()


def sandbox_user() -> str:
    user = os.getenv("DUDE_SANDBOX_USER") or DEFAULT_USER
    if not USER_PATTERN.fullmatch(user):
        raise ValueError(f"DUDE_SANDBOX_USER must look like 1000:1000, not {user!r}")
    return user


def host_workspace(workspace: Path) -> Path | PurePosixPath:
    host = os.getenv("DUDE_HOST_WORKSPACE")
    if not host:
        return workspace.resolve()
    if not host.startswith("/"):
        raise ValueError(f"DUDE_HOST_WORKSPACE must be an absolute Linux path, not {host!r}")
    return PurePosixPath(host)


def mounts(workspace: Path) -> list[str]:
    source = host_workspace(workspace)
    args = ["--mount", f"type=bind,source={source},target=/work"]
    if (workspace / ".git").exists():
        args += ["--mount", f"type=bind,source={source / '.git'},target=/work/.git,readonly"]
    return args


class DockerSandbox(Runner):
    def __init__(self, container: str) -> None:
        self.container = container

    @classmethod
    def start(cls, workspace: Path) -> "DockerSandbox":
        if shutil.which("docker") is None:
            raise RuntimeError("docker not found: install Docker Desktop or set DUDE_SANDBOX=none")
        image = os.getenv("DUDE_SANDBOX_IMAGE", DEFAULT_IMAGE)
        try:
            docker("image", "inspect", image)
        except RuntimeError as e:
            raise RuntimeError(
                f"sandbox image '{image}' not available (is Docker running?). "
                f"Build it with: docker build -t {image} sandbox"
            ) from e
        container = docker(
            "run",
            "--detach",
            "--label",
            "dude.sandbox=1",
            "--user",
            sandbox_user(),
            *HARDENING,
            *mounts(workspace),
            "--workdir",
            "/work",
            image,
        )
        sandbox = cls(container)
        try:
            sandbox.install(workspace)
            docker("network", "disconnect", "bridge", container)
        except Exception:
            sandbox.stop()
            raise
        return sandbox

    def install(self, workspace: Path) -> None:
        if not (workspace / "pyproject.toml").is_file():
            return
        command = "uv sync --locked" if (workspace / "uv.lock").is_file() else "uv sync"
        ran = execute(["docker", "exec", self.container, "bash", "-c", command], INSTALL_TIMEOUT_S)
        if ran.timed_out or ran.code != 0:
            raise RuntimeError(f"sandbox setup `{command}` failed:\n{ran.output[-2000:]}")

    def run(self, command: str, timeout: int) -> Ran:
        argv = ["docker", "exec", "--env", "UV_OFFLINE=1", self.container]
        argv += ["timeout", "--kill-after=5", str(timeout), "bash", "-c", command]
        ran = execute(argv, timeout + 30)
        if ran.code == 124:
            ran.timed_out = True
        return ran

    def stop(self) -> None:
        execute(["docker", "rm", "--force", self.container], 60)


@contextmanager
def open_runner(workspace: Path) -> Generator[Runner, None, None]:
    mode = os.getenv("DUDE_SANDBOX", "docker").strip().lower()
    if mode == "none":
        yield LocalRunner(workspace)
        return
    if mode != "docker":
        raise ValueError(f"DUDE_SANDBOX must be 'docker' or 'none', not {mode!r}")
    sandbox = DockerSandbox.start(workspace)
    try:
        yield sandbox
    finally:
        sandbox.stop()
