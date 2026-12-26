import shutil
from collections.abc import Generator
from pathlib import Path

import pytest

from dude.sandbox import (
    DEFAULT_IMAGE,
    DockerSandbox,
    LocalRunner,
    execute,
    mounts,
    open_runner,
    sandbox_user,
)


def docker_ready() -> bool:
    if shutil.which("docker") is None:
        return False
    return execute(["docker", "image", "inspect", DEFAULT_IMAGE], 20).code == 0


needs_docker = pytest.mark.skipif(
    not docker_ready(), reason=f"Docker not running or image {DEFAULT_IMAGE} not built"
)


def test_none_mode_runs_on_the_host(tmp_path: Path) -> None:
    with open_runner(tmp_path) as runner:
        assert isinstance(runner, LocalRunner)
        assert runner.run("echo hi", 10).output == "hi\n"


def test_unknown_mode_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DUDE_SANDBOX", "vm")
    with pytest.raises(ValueError, match="DUDE_SANDBOX"), open_runner(tmp_path):
        pass


def test_sandbox_user_defaults_and_can_be_set(monkeypatch: pytest.MonkeyPatch) -> None:
    assert sandbox_user() == "1000:1000"
    monkeypatch.setenv("DUDE_SANDBOX_USER", "1001:118")
    assert sandbox_user() == "1001:118"


@pytest.mark.parametrize("user", ["root", "0", "1000:1000 --privileged"])
def test_sandbox_user_must_be_numeric(monkeypatch: pytest.MonkeyPatch, user: str) -> None:
    monkeypatch.setenv("DUDE_SANDBOX_USER", user)
    with pytest.raises(ValueError, match="DUDE_SANDBOX_USER"):
        sandbox_user()


def test_mounts_use_the_workspace_itself_by_default(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    root = tmp_path.resolve()
    assert mounts(tmp_path) == [
        "--mount",
        f"type=bind,source={root},target=/work",
        "--mount",
        f"type=bind,source={root / '.git'},target=/work/.git,readonly",
    ]


def test_mounts_use_the_host_path_when_dude_runs_in_a_container(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / ".git").mkdir()
    monkeypatch.setenv("DUDE_HOST_WORKSPACE", "/home/runner/work/jotter")
    assert mounts(tmp_path) == [
        "--mount",
        "type=bind,source=/home/runner/work/jotter,target=/work",
        "--mount",
        "type=bind,source=/home/runner/work/jotter/.git,target=/work/.git,readonly",
    ]


def test_host_workspace_must_be_an_absolute_linux_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DUDE_HOST_WORKSPACE", "work/jotter")
    with pytest.raises(ValueError, match="DUDE_HOST_WORKSPACE"):
        mounts(tmp_path)


@pytest.fixture
def box(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[DockerSandbox, None, None]:
    monkeypatch.setenv("DUDE_SANDBOX", "docker")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-secret")
    (tmp_path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    assert execute(["git", "init", "-q", str(tmp_path)], 30).code == 0
    with open_runner(tmp_path) as runner:
        assert isinstance(runner, DockerSandbox)
        yield runner


@needs_docker
def test_sandbox_shares_only_the_workspace(box: DockerSandbox, tmp_path: Path) -> None:
    assert box.run("python app.py && touch made-inside.txt", 30).output == "hi\n"
    assert (tmp_path / "made-inside.txt").exists()
    assert "No such file" in box.run("ls /c /mnt/c", 30).output


@needs_docker
def test_sandbox_has_no_network_no_secrets_no_root(box: DockerSandbox) -> None:
    net = (
        "python -c \"import urllib.request; urllib.request.urlopen('https://pypi.org', timeout=5)\""
    )
    assert box.run(net, 30).code != 0
    assert box.run('echo "[${ANTHROPIC_API_KEY:-}]"', 30).output == "[]\n"
    assert box.run("id -u", 30).output == "1000\n"
    assert box.run("touch /etc/x", 30).code != 0


@needs_docker
def test_sandbox_git_folder_is_read_only(box: DockerSandbox, tmp_path: Path) -> None:
    assert box.run("git status --short", 30).code == 0
    assert box.run("echo evil > .git/hooks/pre-commit", 30).code != 0
    assert not (tmp_path / ".git" / "hooks" / "pre-commit").exists()
    assert box.run("touch still-writable.txt", 30).code == 0


@needs_docker
def test_sandbox_timeout_kills_the_command(box: DockerSandbox) -> None:
    assert box.run("sleep 30", 2).timed_out
