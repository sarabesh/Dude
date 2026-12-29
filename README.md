# dude

**D**esperate **U**nemployed **D**eveloper's **E**ngine: an AI coding agent that works inside a DevSecOps pipeline.

dude is the coding agent: my own agent loop (Python + LangChain), built step by step to learn how
coding agents work and how to run one safely in CI. Give it a task, and it reads the code, makes the
change, runs the project's tests in a Docker sandbox, and fixes what fails. This repo also holds the
pipeline that runs dude on GitHub issues.

## How dude works
![Inside dude: the agent loop](docs/images/agent-loop.svg)

The model only acts through tools, and the code, not the model, decides when the work is done:
`finish` is only accepted after the project's own gates pass.

## What works today
| Piece | Status |
|---|---|
| `dude ask "…"` | answers questions about a repository (read-only tools) |
| `dude code "…"` / `--task task.json` | reads and edits files, runs commands in a Docker sandbox, runs the project's tests and linters (gates), retries with the failures (up to 3 attempts), writes `result.json` with a status and exit code |
| Images | `ghcr.io/sarabesh/dude` and `ghcr.io/sarabesh/dude-sandbox`, built and smoke-tested by `images.yml` |
| Issue → PR | `.github/workflows/agent-solve.yml`, a reusable workflow: jobs **prepare → code → publish**. Used by [Jotter](https://github.com/sarabesh/Jotter) |
| Target app | [Jotter](https://github.com/sarabesh/Jotter), a small FastAPI ideas app with PR gates, release-please, a signed image on GHCR and GitOps deploys through [Jotter-deploy](https://github.com/sarabesh/Jotter-deploy): staging automatically, prod through a reviewed promote PR (Argo CD + Kyverno on a local kind cluster) |
| Observability | OpenTelemetry traces of every model and tool call: a file, local Phoenix, or LangSmith |

## Safety
An agent that reads issue text is reading **untrusted input**. No single check is trusted alone:

![Safety layers from issue to running app](docs/images/safety-layers.svg)

## The whole flow: issue to production
Open a GitHub issue in Jotter and add the label `agent:run`. A GitHub Actions pipeline gives the
issue to dude, dude writes and tests the change, and the pipeline checks it and opens a pull
request. That PR then goes through the same path as any human's: security gates, a human review, a
signed release, staging, and a reviewed promotion to prod.

![From a GitHub issue to production](docs/images/pipeline.svg)

## Tools used
| Area | Tools |
|---|---|
| Agent | Python 3.12, uv, LangChain (`create_agent`), Claude (Anthropic) or Ollama, pydantic, Typer |
| Sandbox | Docker: a separate image, no network after install, no keys, non-root, read-only root |
| CI/CD | GitHub Actions (reusable workflow), a GitHub App (cda-bot), release-please |
| Security | gitleaks, semgrep, pip-audit, Trivy + SBOM, cosign keyless signing, Kyverno, a branch ruleset |
| Deploy | GHCR, Kustomize, Argo CD, kind |
| Observability | OpenTelemetry, Arize Phoenix, LangSmith (optional) |

## To do
| Next | What |
|---|---|
| Finish the pipeline | a `protected-paths` job in Jotter's `pr-gates` as a required check; release-please PRs through the bot token |
| Multiple engines | the same pipeline with other coding engines: Claude Code (headless), and more, side by side with dude's own loop |
| Multiple models | compare models and providers on the same issues: success rate, attempts, tokens, time |
| Different environments | other test environments and repos: other languages and build tools, other runners (self-hosted, Kubernetes) |
| Smarter loops | more complex decision loops at different levels: planning before coding, a reviewer step, splitting a big issue into smaller tasks, choosing when to ask a human |

## The code
```
src/dude/
├── cli.py           `dude ask "..."` / `dude code "..." | --task file`: load .env, tracing, run, print
├── task.py          the task contract: fields, budget ceilings, text cleaning, the fenced prompt
├── result.py        the result contract: status, exit code, out/result.json
├── model.py         "provider:model" -> LangChain chat model (Anthropic and Ollama installed)
├── agent.py         the turn loop: ask() answers, run_task() turns a Task into a Result
├── budget.py        Meter: counts steps, tokens, time; stops the run over budget
├── gates.py         checks after finish (.dude/gates.yml or pytest + ruff), the retry message
├── tools/files.py   list_dir, read_file, grep (+ write_file, edit_file in coder mode), locked to the workspace
├── tools/policy.py  protected paths (.github, .dude, .env, CHANGELOG, ...) and what git says changed
├── tools/shell.py   bash tool (coder mode): text checks, then hands the command to a runner
├── tools/finish.py  finish tool: summary + Conventional Commit message end the run
├── sandbox.py       runners: Docker sandbox (default) or host (DUDE_SANDBOX=none)
├── roles/*.md       system prompts: ask.md (read-only), coder.md (changes code)
└── tracing.py       OpenTelemetry traces -> out/traces.jsonl and/or Phoenix
sandbox/Dockerfile   the sandbox image        examples/   a sample task + Jotter's gates
Dockerfile           dude's own image (for CI) .github/workflows/   ci.yml, images.yml, agent-solve.yml
```
How each file works, in detail: the `README.md` in its folder (the code itself has no comments):
[src/dude](src/dude/README.md), [src/dude/tools](src/dude/tools/README.md), [sandbox](sandbox/README.md),
[examples](examples/README.md), [tests](tests/README.md), [observability](observability/README.md).

## Develop
```bash
uv sync
uv run pytest --basetemp=.pytest-tmp && uv run ruff check . && uv run ruff format --check . && uv run mypy
```

## Try the agent
1. Keys: copy `.env.example` to `.env` (git-ignored) and fill in `ANTHROPIC_API_KEY`.
   dude reads `./.env` from the folder you run it in; variables set in your shell win.
2. A throwaway repo to explore: `git clone https://github.com/sarabesh/Jotter workspaces/jotter`
3. Ask (read-only): `uv run dude ask "What does parse_tags do?"` (add `--model ollama:qwen3-coder` for Ollama)
4. Sandbox for `dude code` (Docker Desktop running; once, and after Dockerfile changes):
   `docker build -t dude-sandbox sandbox`. Its commands then run in a locked-down container
   (only the workspace, no network, no keys). `DUDE_SANDBOX=none` runs them on the host instead.
5. Code (changes files in the workspace, runs its tests), from text or a task file. The
   workspace must have no uncommitted changes (undo an earlier run first, see below):
   `uv run dude code "Reject tags longer than 30 characters, with a test"`
   `uv run dude code --task examples/task.json`
   Read `out/result.json` (status, summary, commit message, files, gates, attempts, tokens); the
   exit code is the status (0 done, 1 error, 2 gave up, 3 over budget, 4 blocked by a protected
   path, 5 gates still failing, 6 no change needed).
   Then look: `git -C workspaces/jotter diff`. Undo everything:
   `git -C workspaces/jotter checkout . ; git -C workspaces/jotter clean -fd`

### Tracing, local (OpenTelemetry)
`DUDE_TRACING=file` (in `.env`) writes every model call and tool call as **standard OTLP JSON**
to `out/traces.jsonl`, one span per line, one trace per run (root span `dude ask` or `dude coder`). The file
stays on your PC and any OpenTelemetry tool can read it.

To **see it as a graph**, run Phoenix (local web UI) with its data in a folder of yours:
```powershell
docker run -d --name phoenix -p 6006:6006 -v Z:\projects\cda-traces:/data -e PHOENIX_WORKING_DIR=/data -e PHOENIX_ENABLE_AUTH=false arizephoenix/phoenix
```
(Current Phoenix images turn login on by default, which also blocks trace uploads with 401.
For a local, single-user viewer we switch it off; the port is only on your PC.)
- Live: `DUDE_TRACING=file,otlp` + `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT=http://localhost:6006/v1/traces`
- Saved files (also ones downloaded from CI): replay with the Collector config in
  [`observability/replay-collector.yaml`](observability/replay-collector.yaml), then open
  http://localhost:6006.

### Tracing with LangSmith (cloud, optional)
Set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` in `.env` (key from smith.langchain.com).
Every run then shows up in project `dude-dev` as a tree: model calls (full prompt, answer,
tool calls, tokens) and tool calls (input, output). Runs are named `dude ask` or `dude coder`,
tagged `dude` plus `ask` or `coder`. In CI the project is `dude-ci`. **This sends prompts and file contents to LangSmith's cloud.** Tests never trace:
`tests/conftest.py` clears the tracing variables and ignores your `.env`.

## dude as a Docker image (CI)
On your PC, run dude with `uv run dude` as above. In CI it runs from its own image,
`ghcr.io/sarabesh/dude:<version>`, next to the sandbox image `ghcr.io/sarabesh/dude-sandbox:<version>`.
dude still starts the sandbox for every run, so its container gets the host's Docker socket:
```
GitHub runner VM (throwaway)
 ├── dude container: loop + LLM key + file tools + docker CLI + /var/run/docker.sock
 │      └── docker run / docker exec  ──► via the socket, to the VM's Docker
 └── sandbox container (sibling, not inside dude's): bash only, no key, no socket, no network
```
The socket is root-level power over the VM. It's acceptable here because the job's own steps
already have Docker and `sudo` on that VM, only dude's code holds it (the agent's `bash` runs in the
sandbox, which never gets it), dude builds every `docker` argument itself (never from the task or the
model), and the VM is deleted after the job. **Don't mount the socket on your PC**, where it
would be root on your own machine.

How CI runs it (shortened; the full command is in the code job below):
```bash
docker run --rm \
  -v /var/run/docker.sock:/var/run/docker.sock --group-add "$(stat -c %g /var/run/docker.sock)" \
  --user "$(id -u):$(id -g)" -e DUDE_SANDBOX_USER="$(id -u):$(id -g)" \
  -v "$PWD/repo:/workspace" -e DUDE_HOST_WORKSPACE="$PWD/repo" -v "$PWD/job:/job" \
  -e DUDE_SANDBOX_IMAGE=ghcr.io/sarabesh/dude-sandbox:<version> -e ANTHROPIC_API_KEY \
  ghcr.io/sarabesh/dude:<version> code --task /job/task.json --workspace . --result /job/out/result.json
```
| Flag | Why |
|---|---|
| `-v /var/run/docker.sock:…` | dude can start and use the sandbox |
| `--group-add <socket's group>` | dude's non-root user may open the socket without being root |
| `--user` and `DUDE_SANDBOX_USER` = the runner's own uid:gid | on Linux, file owners are real: dude (file tools) and the sandbox (`bash`) must both be able to write the checkout, which belongs to the runner user |
| `DUDE_HOST_WORKSPACE` | dude sees the workspace as `/workspace`, but the Docker daemon mounts paths **of the host**: this tells dude the host path to give the sandbox (see `mounts()` in [src/dude/README.md](src/dude/README.md#sandboxpy)) |
| `DUDE_SANDBOX_IMAGE` | the published sandbox image, same version as dude |

Try the image on your PC (Docker Desktop running, from the repo root): `docker build -t dude:test .`
then `docker run --rm dude:test --version`.

### `Dockerfile`
| Line | Why |
|---|---|
| `FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS build` | a build stage with uv; nothing of it ends up in the final image except the venv |
| `UV_COMPILE_BYTECODE=1` | compile `.pyc` files at build time, so dude starts faster and never writes them at run time |
| `uv sync --locked --no-dev --no-install-project`, then `COPY src` + `uv sync --locked --no-dev --no-editable` | dependencies first (exactly `uv.lock`, no test tools), so Docker reuses that layer when only `src/` changes; then dude itself, installed as a normal package, not a link to `src/` |
| `FROM docker:29-cli AS docker-cli` | a stage only to copy the docker **CLI** from; no Docker daemon goes into the image |
| `FROM python:3.12-slim-bookworm` | the runtime: same Debian and Python as the build stage, without uv |
| `apt-get install git` | dude asks git what changed (protected paths, `no_change`) |
| `git config --system --add safe.directory '*'` | the mounted repo belongs to another user, which git otherwise refuses |
| `useradd --uid 10001 dude` + `USER dude` | dude never runs as root; CI may also pass `--user` |
| `COPY --from=… docker`, `COPY --from=build /app/.venv` | only the CLI binary and the venv are taken over |
| `PATH=/app/.venv/bin:$PATH` | `dude` and `python` come from the venv |
| `HOME=/tmp`, `PYTHONUNBUFFERED=1`, `GIT_TERMINAL_PROMPT=0` | a home that works for any `--user`; logs appear at once; git never waits for a password |
| `WORKDIR /workspace`, `ENTRYPOINT ["dude"]`, `CMD ["--help"]` | the checkout is mounted at `/workspace`; `docker run image code …` runs `dude code …`, no arguments shows the help |

### `.dockerignore`
It ignores everything (`*`) and lets in only `pyproject.toml`, `uv.lock`, `README.md` (the package
metadata points to it) and `src/`. An allowlist means `.env`, `workspaces/`, `out/` and `.venv`
can never end up in the image, even when new files appear.

### `.github/workflows/images.yml`
| Job | When | Does | Permissions |
|---|---|---|---|
| `build` | every PR to main, every `v*` tag, by hand | builds `dude` (context `.`) and `dude-sandbox` (context `sandbox`), loads each and runs a smoke test (`--version`; `git` and `uv` in the sandbox) | `contents: read` only |
| `publish` | only `v*` tags, after `build` | builds again from the build cache, logs in to GHCR with `GITHUB_TOKEN`, pushes `<version>` and `<major>.<minor>` tags (from `docker/metadata-action`) | `packages: write`, only in this job |

`publish` is a separate job because a PR's Dockerfile `RUN` lines are code from the PR: the job
that builds PRs must not hold a token that can push packages. Release: push a tag, e.g. `git tag v0.1.0`
then `git push origin v0.1.0`. Both images are public with the repo (check the package's visibility once,
under the repo's Packages, after the first publish).

## The pipeline: issue → PR (`.github/workflows/agent-solve.yml`)
A **reusable workflow** (`on: workflow_call`): a recipe that other repos run with `uses:`. Jotter's
`.github/workflows/agent.yml` calls it when an issue gets the `agent:run` label. The run then
**belongs to Jotter**: it shows in Jotter's Actions tab, `actions/checkout` checks out Jotter,
`github.event` is Jotter's issue, and `github.token` can only touch Jotter. Only the recipe file
comes from this repo; dude itself comes from the image on GHCR.
```
Jotter: issue + agent:run ─► agent.yml ─uses─► this file:  prepare ─► code ─► publish ─► PR in Jotter ─► pr-gates
```
All three jobs are built: **prepare**, **code** and **publish**.

### Inputs and secrets (`on.workflow_call`)
| Name | Kind | Default | Use |
|---|---|---|---|
| `model` | input | `anthropic:claude-haiku-5-5` | written into `task.json`; a caller can pick another model |
| `dude-version` | input | `0.1.0` | which `ghcr.io/sarabesh/dude` and `dude-sandbox` image tags the code job pulls |
| `ANTHROPIC_API_KEY` | secret, required | — | the code job (dude's model calls) |
| `DOODBOT_APP_ID`, `DOODBOT_PRIVATE_KEY` | secrets, required | — | the publish job: a 1-hour cda-bot token to push the branch and open the PR |
| `LANGSMITH_API_KEY` | secret, optional | — | when set, the code job also sends the trace to LangSmith (project `dude-ci`); when missing, LangSmith stays off |

The caller passes each secret by name (not `secrets: inherit`), so this recipe sees only these
of Jotter's secrets.

### Job `prepare`
| Line | Why |
|---|---|
| `if: github.event_name == 'issues' && …label.name == 'agent:run' && …sender.login == github.repository_owner` | runs only for the `agent:run` label, and only when the **repo owner** added it, so nobody else can spend the LLM budget or steer the agent. The check is here, not only in the caller, so it holds whatever a caller writes |
| `permissions: issues: write` | may label and comment on the issue, nothing else; no `contents: write` |
| `env: GH_TOKEN`, `GH_REPO` | the `gh` CLI (preinstalled on runners) uses the job's own token, against the caller's repo |
| `build task.json`: `env:` `TITLE`, `BODY` … then `jq -n --arg …` | the issue text goes in through **environment variables**, never pasted into the script with `${{ }}`. Pasted text would become shell code (*script injection*: a title like `"; curl … #`). `jq --arg` writes it as a JSON string, escaped |
| `task_id` = `<repo>#<number>` (e.g. `Jotter#12`) | the same form as `examples/task.json`; it ends up in `result.json` |
| no cleaning here | dude cleans and checks the file when the code job loads it (`load_task`: unknown fields refused, HTML comments and hidden characters removed, length caps, the `<issue>` fence); see [src/dude/README.md](src/dude/README.md) |
| `cat task.json` | the task shows in the log (the issue is public anyway) |
| `upload-artifact` `task` | each job runs on a new, empty VM; the artifact hands `task.json` to the code job. Kept 14 days |
| `gh label create agent:working --force` | creates the label if the repo doesn't have it yet (and updates it if it does) |
| `gh issue edit … --add-label agent:working --remove-label agent:run` | shows the issue is being worked on; removing `agent:run` means adding it again starts a new run |
| `gh issue comment … $RUN_URL` | a link from the issue to this run's logs |

The caller (Jotter's `agent.yml`) sets `concurrency` per issue and label, so one issue never has
two runs at once, and other labels on the same issue don't queue behind it.

### Job `code`
Runs dude on a fresh VM against a fresh checkout of the caller's repo, and saves what changed.
```
VM:  repo/     (checkout, the workspace)        job/   (outside the workspace)
       ▲ mounted at /workspace                     task.json        ◄─ artifact task
       │                                           out/result.json  ─► artifact result
  dude container ──socket──► sandbox container     out/patch.diff   ─►
  (key, no socket for       (no key, no network,   out/traces.jsonl ─►
   the sandbox)              runs tests and gates)
```
| Line | Why |
|---|---|
| `needs: prepare` | waits for `task.json`; skipped when prepare was skipped |
| `permissions: contents: read` | the job token can read the repo, never push |
| `checkout` `path: repo`, `persist-credentials: false` | the caller's repo (the run is the caller's) goes into the folder `repo/`, next to `job/` and not containing it. No token is left in `repo/.git/config`, so nothing dude runs can push with it |
| `download-artifact` `task` → `job/` | `task.json` lands **outside** the workspace: dude refuses to start on a workspace with uncommitted files |
| `docker pull` both images | public on GHCR, no login. The tag comes from `dude-version` |
| `env: ANTHROPIC_API_KEY` on the `run dude` step only | the key exists only in this step and is passed into the dude container with `-e`. The sandbox is started without it |
| `docker run` flags | the socket, `--group-add`, `--user`, `DUDE_SANDBOX_USER`, `DUDE_HOST_WORKSPACE`: see "dude as a Docker image (CI)" above. On a runner the Docker daemon is the VM itself, so `$PWD/repo` is the right host path |
| `-v "$PWD/job:/job"`, `--result /job/out/result.json`, `DUDE_TRACE_FILE=/job/out/traces.jsonl` | every output goes to `job/out/`, so nothing of dude's ends up in the patch |
| `LANGSMITH_TRACING` (set to `true` only when `LANGSMITH_API_KEY` is not empty), `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT=dude-ci` | LangSmith, live in the cloud at smith.langchain.com, project `dude-ci` (the laptop uses `dude-dev`). Nothing to install: the `langsmith` package comes with langchain-core and reads these variables. **Sends prompts and file contents to LangSmith.** Free plan: 1 seat, 5,000 traces a month (about one per run), kept 14 days |
| `OTEL_ATTRIBUTE_COUNT_LIMIT=4096` | OpenTelemetry keeps only 128 attributes per span by default; the LangChain instrumentation stores each message as attributes, so long runs lost detail (log: `Attributes dict is full`). See the trace: download the `result` artifact into `out/`, then replay it (Tracing, above) |
| step exit code | dude exits 0 only for `done` (1–6 for the other statuses), so the step and job go red otherwise. The next steps have `if: always()` and still run |
| `make patch.diff`: `git add -A` then `git diff --cached --binary` | every change including new files, as one patch. `--binary` keeps binary files whole, so publish can see and refuse them |
| `summary` | `jq` turns `result.json` into the run's summary page: status, commit message, files, gates, tokens |
| `upload-artifact` `result` | `result.json`, `patch.diff` and `traces.jsonl` for the publish job (and for you to download) |

No `.dude/gates.yml` in the repo → dude runs its default gates (`uv run pytest -q`, `uv run ruff check .`).

### Job `publish`
Turns `patch.diff` into a PR, or hands the issue to a human. It is the **only** job with a token that
can push, and it never runs the agent: it checks the patch the agent made, then commits it itself.
```
result artifact ─► check the result ─✘─────────────────────────────┐
                      │ ✔ (patch applied to a fresh checkout)       │
                   cda-bot token (1 hour)                           │
                      │                                             ▼
                   commit ─► gitleaks ─✘──────────────────► hand over to a human
                      │ ✔                                    comment + agent:needs-human
                   push agent/issue-N ─► PR "Closes #N" + agent:review ─► pr-gates
```
| Line | Why |
|---|---|
| `needs: [prepare, code]`, `if: always() && needs.prepare.result == 'success'` | runs also when code went red (`gave_up`, `gates_failed` …), so the issue always hears what happened. Skipped when prepare was skipped (not `agent:run`, not the owner) |
| `permissions: contents: read, issues: write` | the job token can only comment and label; pushing needs the bot token |
| `env: MAX_PATCH_BYTES` 200000, `MAX_FILES` 30 | limits for one agent PR; a bigger change is a sign something went wrong |
| `checkout` `path: repo`, `persist-credentials: false` | a **fresh** checkout of the same commit the code job used; nothing from the code job's VM except the artifact |
| `download-artifact` `result`, `continue-on-error` | when the code job died before uploading, the next step reports that instead of the job just failing |
| `check the result`: `fail()` | writes the reason to `$RUNNER_TEMP/reason.txt` and stops; the last step puts it in the issue comment. A file, because each step is a new shell; `RUNNER_TEMP` is the runner's temp folder, outside `repo/`. (A job-level `env:` can't use `${{ runner.temp }}`: the `runner` context exists only inside steps) |
| status must be `done` | any other status: the comment says which, with dude's `error` |
| `git apply --index` | the patch must apply cleanly on the fresh checkout and is staged, so the next checks look at real git state, not at the text of the patch |
| `--numstat` line starting with `-` | git shows binary files as `-  -`; refused (can't be reviewed) |
| `--raw` modes `120000`, `160000` | a symlink (could point outside the repo, e.g. `/etc/passwd`) or a submodule; refused |
| protected paths, `${path,,}` + `case` | the same list as dude's `PROTECTED` (`src/dude/tools/policy.py`) plus `.gitmodules`, lower-cased. Checked **again** here because the patch is untrusted output; `--no-renames` so a file moved into `.dude/` shows its new path |
| commit message | one line, at most 100 characters, Conventional Commit (`feat: …`, `fix(web): …`). It becomes the PR title, which Jotter squash-merges and release-please reads |
| `create-github-app-token@v3` with `permission-*` | the token is minted only **after** the checks passed, for this repo only, with just contents, pull requests and issues write. Revoked when the job ends. `app-id` is deprecated in v3 in favour of `client-id` (warning only) |
| `commit`: `<slug>[bot]` name and `<id>+<slug>[bot]@users.noreply.github.com` | the commit shows as cda-bot's on GitHub. Body `Refs #N` |
| `scan for secrets`: `gitleaks git --log-opts=-1` | scans the new commit **before** the push, so a leaked key never reaches GitHub. `--redact` keeps it out of the log too. Jotter's pr-gates runs gitleaks again on the PR |
| `push --force` to `agent/issue-N` | a new run for the same issue replaces the branch; an open PR for it is updated (`gh pr edit`) instead of opening a second one |
| `gh pr create` with the **bot** token | a PR from a GitHub App triggers `pr-gates` (one made with `github.token` would not), and you are not its author, so you can approve it |
| PR body from `result.json` via `jq` | summary, `Closes #N` (merging closes the issue), files, gates, tokens, run link |
| issue: `--remove-label agent:working` + comment with the PR link | the issue points to the PR; the PR carries `agent:review` |
| `hand over to a human`, `if: failure()` | any failed step above: comment with the reason (or "see the run log"), label `agent:needs-human`, remove `agent:working`. Uses `github.token`, so it works even when the bot token failed |

cda-bot must be installed on the repo with **Contents**, **Pull requests** and **Issues**: read and
write. No **Workflows** permission, so even a patch that slipped past the checks could not change
`.github/workflows/`.

### Try it
1. Jotter's `agent.yml` must be on Jotter's **default branch**: GitHub only runs `issues` workflows
   from there. It calls this file at `@main`, so every caller gets updates at once; the images
   stay pinned by the `dude-version` input.
2. Open an issue in Jotter and add the label `agent:run` (as the repo owner).
3. Jotter → Actions → **agent**: jobs `solve / prepare`, `solve / code`, `solve / publish`. The
   issue gets `agent:working` and a comment. The run's summary shows dude's status; the artifacts
   are `task` (`task.json`) and `result` (`result.json`, `patch.diff`, `traces.jsonl`).
4. Done: a PR from cda-bot on `agent/issue-N` with `agent:review`, and a comment on the issue
   linking it. Anything else: a comment with the reason and `agent:needs-human`.
