# src/dude/tools: the agent's tools and guards

The code has no comments. This file explains every file in this folder. Read it before changing one, and update it in the same change. The rest of the package: [../README.md](../README.md).

## Files
| File | What it does | Section |
|---|---|---|
| `files.py` | `list_dir`, `read_file`, `grep`, `write_file`, `edit_file`, jailed to the workspace | [files.py](#filespy) |
| `policy.py` | protected paths the agent may never write, and the after-run check of what git says changed | [policy.py](#policypy) |
| `shell.py` | the `bash` tool (coder mode): text checks, then hands the command to a runner | [shell.py](#shellpy) |
| `finish.py` | the `finish` tool (coder mode): the agent's summary and commit message end the run | [finish.py](#finishpy) |
| `__init__.py` | empty package marker | |

## How a tool reaches the model
The model never sees the Python code. LangChain's `@tool` builds a description card from:
| Card field | Comes from |
|---|---|
| `name` | the function name |
| `description` | the **docstring** (part of the prompt, so it stays in the code) |
| `parameters` | type hints; arguments without a default are `required` |

## Rules for every tool
- Paths are relative to the workspace root; anything that resolves outside it is refused.
- A tool never raises into the agent: problems come back as `error: ...` text, so the model can read it and correct itself.
- Output is capped (`MAX_CHARS = 20_000`) so one big file can't flood the context window.

---

## files.py

### `resolve_in(root, path)`: the path jail
1. `root / path` joins the paths. Joining with an absolute path (`C:/x`, `/etc/passwd`) throws the left side away, which is why the check below is needed.
2. `.resolve()` gives the real path: collapses `..`, follows symlinks, makes it absolute.
3. `is_relative_to(root)`: still inside the workspace? If not, raise `OutsideWorkspace`.

Resolving first and checking after turns every trick (`..`, absolute paths, symlinks) into one real destination. A text check like "contains `..`" is easy to fool. `root` is resolved once in `make_file_tools`.

Limit: only the file tools use it. `bash` does not; that's what the sandbox is for (see `sandbox.py` in [../README.md](../README.md#sandboxpy)).

### `cap(text)`
Keeps the first 20,000 characters and appends `[truncated, N more characters]` so the model knows it hasn't seen everything. `shell.py` reuses it.

### `make_file_tools(workspace, writable=False)`
A factory: the tools are defined inside it, so they remember `root` (a closure). The model only passes `path`; the workspace is locked in by our code. `writable=False` returns the 3 read tools; `True` adds the 2 write tools (coder mode).

### `list_dir(path=".")`
- skips `HIDDEN` (`.git`, `.venv`, `__pycache__`, `.mypy_cache`, `.ruff_cache`, `.pytest_cache`): thousands of useless entries
- sorts with the key `(not p.is_dir(), p.name)`: tuples compare left to right and `False` sorts before `True`, so folders come first, then files, each A–Z
- folders end with `/`; an empty folder returns `(empty)` (an empty string is falsy, so `or` falls through)

### `read_file(path)`
`errors="replace"` turns undecodable bytes into replacement characters instead of crashing; output is capped.

### `grep(pattern, path=".")`
1. jail check and `re.compile` up front; a bad regex returns `error: bad pattern`
2. missing path returns `error: no such file or directory`
3. one file, or every file under the folder (`rglob("*")`), skipping any path with a `HIDDEN` part (`HIDDEN & set(parts)` is set intersection)
4. files that aren't UTF-8 text or can't be read are skipped
5. each hit: `file:line: text`, with `/` separators (`as_posix`) and leading whitespace stripped
6. stops at `MAX_MATCHES = 100` and asks the model to narrow the search; no hits returns `no matches`

Pure Python instead of ripgrep: no install, same on Windows and Linux, same jail.

### `writable_target(path)`
One gate for both write tools. Returns the resolved `Path`, or an `error: ...` string when the path is outside the workspace, is a directory (including the root), or is protected. The callers check `isinstance(target, str)`.

### `write_file(path, content)`
Creates missing parent folders and writes the whole file. For new files or full rewrites.

### `edit_file(path, old, new)`
Replaces the exact text `old`, which must appear **exactly once**:
| Situation | Result |
|---|---|
| found once | replaced, `edited <path>` |
| found 0 times | error: the model misremembered, re-read the file |
| found 2+ times | error: include more surrounding lines |
| `old` empty | error |
| file missing | error, pointing to `write_file` |

The file is unchanged on every error. Exact text stays correct after earlier edits move lines; line numbers would not.

## policy.py
`PROTECTED` patterns, matched with `fnmatch` on the workspace-relative path with `/` separators, **ignoring case** (Windows treats `.ENV` and `.env` as the same file):
| Pattern | Why |
|---|---|
| `.git/*` | git history |
| `.github/*` | CI workflows: the agent must not change its own checks |
| `.dude/*` | dude's gates (`.dude/gates.yml`): the same reason, for the checks dude runs itself |
| `.env`, `.env.*` | secrets |
| `CHANGELOG.md`, `.release-please-manifest.json`, `release-please-config.json` | owned by release-please |

`is_protected` is used by the file tools (via `writable_target`) during the run. `bash` can still write these paths, so there is a second check on the **result**:

### `changed_paths(workspace)`
1. Refuses a workspace without its own `.git` (`RuntimeError`). Otherwise git would find a parent repository and report paths relative to that one: pytest's temp folders sit inside the cda-agent repo, which is how this was found.
2. Runs `git -C <workspace> status --porcelain=v1 -z --untracked-files=all`: every modified, added, deleted, renamed and new file, including files inside new folders.
   - `--porcelain=v1`: a stable, machine-readable format: two status letters, a space, the path
   - `-z`: entries end with a NUL character instead of a newline, and paths are never quoted, so odd file names can't confuse the parsing
3. Keeps the path of each entry (`entry[3:]`). For a rename or copy (status letter `R` or `C`), the next entry is the old path, which is kept too: moving `old.yml` to `.github/ci.yml` must count.
4. A git error or timeout raises `RuntimeError`, so the caller fails closed instead of skipping the check.

`run_task` uses it twice (see the `agent.py` section of [../README.md](../README.md#agentpy)): before the run, as the "is this a git root?" check, and after the run, for `files_changed`; the ones matching `is_protected` are `protected_changes` and make the run `blocked`.

Limits:
- Files git ignores (often `.env`) don't appear in `git status`, so they aren't checked. Writing one is low risk: dude never reads the workspace's `.env`.
- `.git/` itself never appears in `git status`; inside the sandbox it is mounted read-only instead (see `mounts` in [../README.md](../README.md#sandboxpy)).
- A protected file already changed before the run is reported too; start from a clean workspace.

## shell.py
`make_shell_tool(runner)` builds the `bash` tool (coder mode). It takes a `Runner` from `sandbox.py` ([../README.md](../README.md#sandboxpy)). The tool itself only checks the command text and formats the result; **where** the command runs is the runner's job (Docker sandbox by default, host with `DUDE_SANDBOX=none`).

### Checks before running (nudges, not walls)
- `DENY` (case-insensitive regex): `git push`, `curl`, `wget`, `ssh`, `scp`, `sudo`, `Invoke-WebRequest`, `rm -rf /` or `rm -rf ~`.
- `FILE_COMMANDS` (`cat`, `head`, `tail`, `less`, `more`, `grep`, `rg`, `find`, `ls`, `sed`, `awk`): if the command's **first word** is one of them, it returns `USE_FILE_TOOLS`, pointing the model to the file tools, which have the jail, protected paths and caps. Only the first word is checked, so `uv run pytest | tail -5` still works. Live runs showed models reaching for `cat`/`grep` out of habit.

Both are easy to get around (`python -c …`, `cd x && cat f`); they steer the model. The sandbox is the wall.

### Result
`runner.run(command, TIMEOUT_S)` (120 s) returns a `Ran`. Timed out: `error: timed out after 120s: …`. Otherwise `exit code N` plus the output, capped with `cap()`.

The tool description tells the model: no network, dependencies already installed, each call starts a fresh shell in the repository root.

## finish.py
`make_finish_tool(report)` builds the `finish` tool. The agent calls it once, at the end, with `summary` and `commit_message`. It is how a run hands back structured output: parsing the last chat message would break whenever a model words its ending differently, while a tool call is structured by the model API itself and works with every model that can call tools.

`Report` is a small dataclass the tool fills in: `called`, `summary`, `commit_message`. `run_task` creates it, passes it to `make_finish_tool` (the tool keeps a reference through its closure, like the file tools keep `root`), and reads it after the run.

### Checks
| Input | Answer to the model |
|---|---|
| commit message not one Conventional Commit line | `error: …` with the allowed types; call again |
| empty summary | `error: summary is empty`; call again |
| both fine | stores them, `called = True`, `finished: the run ends now …` |

`CONVENTIONAL` accepts `type: text`, `type(scope): text` and `type!: text` (breaking change), with the types `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`, and up to about 100 characters after the colon. Errors go back as text, like every tool, so the model can fix its message instead of the run failing.

The tool doesn't stop the loop by itself: after `finished`, the model normally answers with plain text and LangChain's loop ends. A run that ends without a successful `finish` is `gave_up`.
