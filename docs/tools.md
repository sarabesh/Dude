# Tools and guards

Files: `src/dude/tools/files.py`, `src/dude/tools/policy.py`, `src/dude/tools/shell.py`.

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

## `files.py`

### `resolve_in(root, path)`: the path jail
1. `root / path` joins the paths. Joining with an absolute path (`C:/x`, `/etc/passwd`) throws the left side away, which is why the check below is needed.
2. `.resolve()` gives the real path: collapses `..`, follows symlinks, makes it absolute.
3. `is_relative_to(root)`: still inside the workspace? If not, raise `OutsideWorkspace`.

Resolving first and checking after turns every trick (`..`, absolute paths, symlinks) into one real destination. A text check like "contains `..`" is easy to fool. `root` is resolved once in `make_file_tools`.

Limit: only the file tools use it. `bash` does not; that's what the sandbox (A2.5) is for.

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

## `policy.py`
`PROTECTED` patterns, matched with `fnmatch` on the workspace-relative path with `/` separators, **ignoring case** (Windows treats `.ENV` and `.env` as the same file):
| Pattern | Why |
|---|---|
| `.git/*` | git history |
| `.github/*` | CI workflows: the agent must not change its own checks |
| `.env`, `.env.*` | secrets |
| `CHANGELOG.md`, `.release-please-manifest.json`, `release-please-config.json` | owned by release-please |

Limit: `bash` can still write these. The final check has to run on the `git diff` (planned, gates step).

## `shell.py`: the `bash` tool (coder mode)
A speed bump, not a sandbox: the denylist and clean environment stop accidents and obvious misuse. Real isolation comes from the container (A2.5/A5).

### `find_shell()`
1. `DUDE_SHELL` if set
2. Windows: Git Bash at `%ProgramFiles%\Git\bin\bash.exe`. Plain `bash` on PATH is usually WSL's (`C:\Windows\system32\bash.exe`).
3. elsewhere: `bash` on PATH

### Checks before running
- `DENY` (case-insensitive regex): `git push`, `curl`, `wget`, `ssh`, `scp`, `sudo`, `Invoke-WebRequest`, `rm -rf /` or `rm -rf ~`.
- `FILE_COMMANDS` (`cat`, `head`, `tail`, `less`, `more`, `grep`, `rg`, `find`, `ls`, `sed`, `awk`): if the command's **first word** is one of them, it returns `USE_FILE_TOOLS`, pointing the model to the file tools. The file tools have the jail, protected paths and caps; bash doesn't. Only the first word is checked, so `uv run pytest | tail -5` still works. Live runs showed models reaching for `cat`/`grep` out of habit.

### `clean_env()`
Only `KEEP_ENV` variables reach the command: `PATH`, `PATHEXT`, `SYSTEMROOT`, `SYSTEMDRIVE`, `WINDIR`, `COMSPEC` (Windows basics), `HOME`, `USERPROFILE`, `USER`, `USERNAME`, `TEMP`, `TMP`, `TMPDIR`, `APPDATA`, `LOCALAPPDATA`, `LANG`, `TERM`. API keys and tokens are not passed down. An allowlist blocks new secret variables automatically. `GIT_TERMINAL_PROMPT=0` makes git fail instead of waiting for a password.

### Running
`subprocess.run([shell, "-c", command], ...)`:
| Setting | Why |
|---|---|
| `cwd=root` | runs in the workspace |
| `env=clean_env()` | no secrets |
| `stdin=DEVNULL` | commands that wait for input fail fast instead of hanging |
| `stderr=STDOUT` | one stream, in the order things happened |
| `encoding="utf-8", errors="replace"` | odd output never crashes it |
| `timeout=TIMEOUT_S` (120) | returns `error: timed out after 120s` |

The result is `exit code N` plus the capped output. `subprocess.run` blocks until the command ends.

`# noqa: S603` on that call: ruff's security rule warns about running untrusted input. Running the model's command is this tool's job; the guards are listed above and the container is the wall.

Known limit: on timeout Python kills only the direct child (bash); grandchildren like `uv` or `pytest` can keep running. Planned fix in the sandbox: `timeout` inside the container and removing the container at the end of the run.
