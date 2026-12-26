# sandbox: the image `bash` commands run in

This folder holds the Docker image for the sandbox. How dude starts and uses it (`DockerSandbox`, the hardening flags, the lifecycle) is in the `sandbox.py` section of [../src/dude/README.md](../src/dude/README.md#sandboxpy). Update this file when you change the Dockerfile.

## Files
| File | What it does |
|---|---|
| `Dockerfile` | builds the `dude-sandbox` image |

## Build
Once, and after every change to the Dockerfile (Docker Desktop running, from the repo root):
```powershell
docker build -t dude-sandbox sandbox
```
`DUDE_SANDBOX_IMAGE` makes dude use another image name. CI doesn't build it on the runner: `.github/workflows/images.yml` publishes it as `ghcr.io/sarabesh/dude-sandbox:<version>` on every `v*` tag (see the [root README](../README.md#githubworkflowsimagesyml)).

## Dockerfile
| Line | Why |
|---|---|
| `FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim` | Debian slim with Python 3.12, uv and bash |
| `apt-get install git`, then delete the apt lists | the agent runs `git diff` / `git status`; the lists are only needed while installing |
| `git config --system --add safe.directory /work` | the mounted repo is owned by another user than `agent`, which git otherwise refuses |
| `useradd --uid 1000 agent` + `USER agent` | commands never run as root; dude's default `--user 1000:1000` matches it. With `DUDE_SANDBOX_USER` (CI) the uid has no name in the image, which is fine: `HOME` is `/tmp` |
| `HOME=/tmp` | the root filesystem is read-only, `/tmp` is the only writable place besides `/work` |
| `UV_PROJECT_ENVIRONMENT=/tmp/venv` | the venv lives in the container, so the workspace's own Windows `.venv` is never touched |
| `UV_CACHE_DIR=/tmp/uv-cache` | uv's download cache, also in the writable scratch space |
| `UV_PYTHON_PREFERENCE=only-system` | use the image's Python; never download one |
| `UV_LINK_MODE=copy` | copy packages from the cache instead of hard-linking |
| `GIT_TERMINAL_PROMPT=0` | git fails instead of waiting for a password |
| `WORKDIR /work` | where the workspace is mounted; every command starts here |
| `CMD ["sleep", "infinity"]` | the container does nothing by itself; it stays alive so dude can `docker exec` commands into it |

## Check it
```powershell
uv run pytest tests/test_sandbox.py -v --basetemp=.pytest-tmp
```
The Docker tests are skipped when Docker isn't running or the image isn't built.
