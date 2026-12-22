# christmas

A small headless coding agent for disposable Linux sandboxes. It starts with one Bash tool. If the first approach stalls, it can switch to a file writer and a shorter set of instructions while retaining the workspace and the remaining budget.

[Download v0.2.0](https://github.com/milimithrandir/christmas-harness/releases/tag/v0.2.0) · [Evaluation manifest](community/christmas/manifest.json) · [MIT license](LICENSE)

## Build and test

Python 3.10+ and Bash are sufficient. No third-party Python packages are required.

```sh
python3 -m unittest -q
python3 build.py
python3 -I dist/christmas.pyz --version
```

The build produces a deterministic Python zip application. Check the printed SHA-256 against the release's SHA256SUMS before use.

## Run inside a disposable sandbox

**The model can execute arbitrary shell commands.** Supply an isolated task environment with no host mounts, Docker socket, personal data or production credentials. Apply network, resource and spending limits externally. The `--isolated` flag only acknowledges that you have done this. Use a short-lived inference proxy credential via `CHRISTMAS_API_KEY`. Treat everything in the sandbox as accessible to model-generated commands.

Provide a Chat Completions base URL with tool calling over HTTPS or loopback HTTP. The agent appends `/chat/completions`. This example reads the task from stdin and writes an ATIF-v1.8 trajectory.

```sh
python3 -I /opt/christmas.pyz --isolated --mode adaptive \
  --model "$MODEL" --base-url "$BASE_URL" --effort low \
  --context "$CONTEXT" --reply "$REPLY_ROOM" \
  --trace /logs/agent/trajectory.json - < "$TASK_FILE"
```

Omit `--effort` if unsupported. Defaults are 30 model turns, 600 seconds in total and 60 seconds per command. Check the JSON status on stdout. Only an external grader can establish correctness. Traces include the task, tool arguments, output and model replies. Review them before sharing.

## What changes between modes

- **adaptive** starts with Bash. Repeated errors or a stop without visible work can trigger a single fresh attempt in focused mode. The agent checks metadata for top-level files only, so nested edits and read-only tasks can cause unnecessary retries.
- **baseline** keeps the single Bash tool throughout.
- **focused** adds a whole-file writer and reports top-level file changes. The writer adds a missing final newline.
- **candidate** asks the model to supply an executable check with its final answer. A failed check returns evidence for another turn. It also offers one retry after a truncated response and warns when the budget is nearly exhausted. The model can choose a weak test, so this mode is experimental.

The agent carries provider reasoning state between tool calls in memory and omits the dedicated reasoning fields from the trajectory. When space runs low it clips old tool output and drops complete tool-call groups. The context estimate uses bytes and can be inaccurate.

## Evaluation status

Development included public Terminal-Bench tasks write-compressor and regex-log, with local checks including synthetic log examples. These checks cover only a small portion of benchmark behavior. No official score is claimed. The proposed evaluation uses adaptive mode.
