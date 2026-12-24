# examples: sample task and gates files

Files you can hand to `dude code --task`, or copy into a target repository. The formats are explained in the `task.py` and `gates.py` sections of [../src/dude/README.md](../src/dude/README.md#taskpy). Update this file when you add an example.

## Files
| File | What it does |
|---|---|
| `task.json` | a Jotter task: reject tags longer than 30 characters, with acceptance criteria and a budget |
| `gates.yml` | Jotter's checks as dude gates, the same commands as Jotter's `pr-gates.yml` CI: ruff check, ruff format, mypy, pytest with 90% coverage |

## Try it
From the repo root, with `workspaces/jotter` cloned and the sandbox image built:
1. The workspace must have no uncommitted changes, or dude refuses to start. Undo an earlier run:
   ```powershell
   git -C workspaces/jotter checkout . ; git -C workspaces/jotter clean -fd
   ```
2. Optional: use Jotter's full checks instead of the default `pytest` + `ruff check`. Copy `gates.yml` to `workspaces/jotter/.dude/gates.yml` and commit it there (a gates file belongs to the target repository, and the tree must be clean). Put a `run:` command in single quotes when it contains `: `, ` #` or `{`, or YAML misreads it and dude stops with `invalid gates file`:
   ```yaml
   - name: fail-once
     run: 'test -f /tmp/gate-seen || { touch /tmp/gate-seen; echo "demo: fails on the first run"; exit 1; }'
   ```
3. Run:
   ```powershell
   uv run dude code --task examples/task.json
   ```
The result is written to `out/result.json`, with one entry per gate; the exit code is the status (see the `result.py` section).
