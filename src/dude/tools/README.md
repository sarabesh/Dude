# src/dude/tools: the agent's tools and guards

The code has no comments. This file explains every file in this folder. Read it before changing one, and update it in the same change. The rest of the package: [../README.md](../README.md).

## Files
| File | What it does | Section |
|---|---|---|
| `files.py` | `list_dir`, `read_file`, `grep`, `write_file`, `edit_file`, jailed to the workspace | [files.py](#filespy) |
| `policy.py` | protected paths the agent may never write | [policy.py](#policypy) |
| `shell.py` | the `bash` tool (coder mode): text checks, then hands the command to a runner | [shell.py](#shellpy) |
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
| `.env`, `.env.*` | secrets |
| `CHANGELOG.md`, `.release-please-manifest.json`, `release-please-config.json` | owned by release-please |

Limit: `bash` can still write these. The final check has to run on the `git diff` (planned, gates step).

## shell.py
`make_shell_tool(runner)` builds the `bash` tool (coder mode). It takes a `Runner` from `sandbox.py` ([../README.md](../README.md#sandboxpy)). The tool itself only checks the command text and formats the result; **where** the command runs is the runner's job (Docker sandbox by default, host with `DUDE_SANDBOX=none`).

### Checks before running (nudges, not walls)
- `DENY` (case-insensitive regex): `git push`, `curl`, `wget`, `ssh`, `scp`, `sudo`, `Invoke-WebRequest`, `rm -rf /` or `rm -rf ~`.
- `FILE_COMMANDS` (`cat`, `head`, `tail`, `less`, `more`, `grep`, `rg`, `find`, `ls`, `sed`, `awk`): if the command's **first word** is one of them, it returns `USE_FILE_TOOLS`, pointing the model to the file tools, which have the jail, protected paths and caps. Only the first word is checked, so `uv run pytest | tail -5` still works. Live runs showed models reaching for `cat`/`grep` out of habit.

Both are easy to get around (`python -c …`, `cd x && cat f`); they steer the model. The sandbox is the wall.

### Result
`runner.run(command, TIMEOUT_S)` (120 s) returns a `Ran`. Timed out: `error: timed out after 120s: …`. Otherwise `exit code N` plus the output, capped with `cap()`.

The tool description tells the model: no network, dependencies already installed, each call starts a fresh shell in the repository root.
