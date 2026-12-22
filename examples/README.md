# examples: sample task files

Task files you can hand to `dude code --task`. The format is explained in the `task.py` section of [../src/dude/README.md](../src/dude/README.md#taskpy). Update this file when you add an example.

## Files
| File | What it does |
|---|---|
| `task.json` | a Jotter task: reject tags longer than 30 characters, with acceptance criteria and a budget |

## Try it
From the repo root, with `workspaces/jotter` cloned and the sandbox image built:
```powershell
uv run dude code --task examples/task.json
```
The result is written to `out/result.json`; the exit code is the status (see the `result.py` section).
