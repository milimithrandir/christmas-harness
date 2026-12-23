# Using Christmas

[Back to the project](../README.md)

## Build and test

Use Python 3.10 or later, Bash and Git. The build uses only Python's standard
library. Run these commands from the extracted source directory.

```sh
python3 -B -m unittest -q
python3 -B build.py
python3 -I dist/christmas.pyz --version
```

When building from the v0.3.0 tag, the expected archive SHA-256 is
`e3271e1e2e34445ca98df6c18d125331c37694e3f6f63689a82c51b720e76c34`.

## Run in a disposable sandbox

**The model can execute arbitrary shell commands.** Run it only inside a
disposable task environment with no host mounts, Docker socket, personal data
or production credentials. Apply network, spending and resource limits outside
the sandbox. The isolation flag acknowledges this preparation. It does not
create a sandbox. Use a short-lived, task-scoped proxy credential when
authentication is required. Treat all sandbox data as accessible to generated
commands. Protect logs, which contain task text, tool arguments and output.

Supply an OpenAI-compatible Chat Completions endpoint with tool support via
HTTPS or loopback HTTP. The CLI appends `/chat/completions`. If needed, set
`CHRISTMAS_API_KEY` through the sandbox's secret mechanism. Supply the actual
context and reply token limits for the chosen model.

```sh
python3 -I /opt/christmas.pyz --isolated --mode recovery \
  --model "$MODEL" --base-url "$BASE_URL" --effort low \
  --context "$CONTEXT" --reply "$REPLY_ROOM" \
  --trace /logs/agent/trajectory.json - < "$TASK_FILE"
```

The CLI runs recovery mode. It permits up to 180 model turns,
2,700 seconds overall and 60 seconds per command. Lower external limits
still apply. Each shell call starts in the task directory. The agent can
supply one reminder after repeated failures or a premature answer. At the
context limit, it abbreviates tool results and can remove older groups.

For tasks explicitly requiring a Git commit, add `--require-commit` before
the final dash. This enables a reminder if the committed tree is unchanged
and local status has changed. It shares the one-reminder budget. It cannot
force a commit. Without the flag, a task can finish with uncommitted changes.
Independently grade the delivered work, even after a successful exit.

## Development version

Build from source for 0.4.0.dev1. The default CLI retains the recovery policy and shell tool. The Python-only baseline, adaptive, focused and candidate branches were retired from the public build. Code importing the old runner directly should stay on its original revision or move to the recovery CLI.

Enable these flags separately or together before the task argument. All tools share the same turn limit, command timeout and task deadline. The model decides when to use a tool. A zero exit or final answer does not prove that the patch satisfies the task.

- `--verify` offers `check`. The prompt asks for a real caller that reproduces the defect and a neighboring case that should still work. Check commands enable Bash pipefail so piping test output to tail does not normally mask a failure. The tool compares successive identical check commands even with other actions between them. The agent must request each execution. An unresolved last check can use the existing single reminder. Changed files, skipped tests and a different check can all make this evidence incomplete.
- `--edit` offers single-file `edit` through Python 3 in the sandbox. It requires a unique literal match unless the caller explicitly requests all occurrences. Overlaps fail. Successful replacements report the count, first changed line and a bounded preview. Use regular single-link UTF-8 files up to 1 MiB with relative paths and no symlinks. Atomic replacement preserves ordinary permissions and unchanged bytes. Use a single writer. Ownership, ACLs and extended attributes may change.
- `--services` offers `start_service`. Enable only when the task needs a service after agent exit and the sandbox owner enforces final teardown of **all** processes, resource limits and isolation. The launcher uses Python 3, a literal argument list, a new session and disconnected standard streams. Run a foreground executable. Immediate exits are errors. Otherwise the agent gets a PID and must verify readiness separately. A service can remain alive after a later command fails or the agent deadline expires. Ordinary shell cleanup is unchanged. For responses to survive grading the service and client must share a running sandbox.

When the task deadline expires between actions, completed calls remain in the trace and the CLI returns `time_limit`. A transport timeout still propagates. Rejected tool calls record empty arguments and a diagnostic.

If the model reports that a reply hit its output limit, Christmas skips
the entire tool batch and records the usage with a truncation notice in
the trace. On the first occurrence it asks for a smaller step if a turn
remains. This can spend another model call within the existing time and
turn limits. A second truncation or one on the final turn ends the run
with status `truncated` and exit code 2. This applies to explicit
`finish_reason: length` responses received before the deadline. Transport
errors do not trigger this recovery.

The development build measures the full message history once per request.
If it exceeds the context budget, the agent tracks the byte changes from
clipping tool outputs and dropping old turns. The clipping order, message
budget and tool pairing rules are unchanged. This reduces local CPU work on
long histories. The evaluation manifest still installs the tagged v0.3.0 build.

## Changes in v0.3.0

This release replaces adaptive mode with recovery mode. Scripts that pass
`--mode adaptive` must switch to `--mode recovery` or omit the flag.
The default limits are now 180 model turns and 2,700 seconds. Set `--turns`
and `--seconds` to choose smaller limits. The output includes an ATIF-v1.8
trajectory when at least one model step completes.
