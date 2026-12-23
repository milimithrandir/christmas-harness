"""christmas: a small headless coding agent. Run only inside a disposable sandbox."""
from __future__ import annotations

import argparse
import selectors
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import time
from urllib import error, parse, request
import uuid

PROMPT = """You are a coding agent in a disposable workspace. Solve the user's task by using the shell.
Inspect the relevant files first. Each command runs in a fresh bash process in the starting directory.
Make the smallest correct change. Verify it by running a relevant check and inspecting the result.
When done, briefly report the change, evidence, and any uncertainty. Do not just describe proposed commands.
Never look up task solutions, reference patches or hidden tests. Do not change the grader or use another model."""
TOOLS = [{"type": "function", "function": {
    "name": "shell",
    "description": "Run a bash command in the workspace. Returns exit status and combined output.",
    "parameters": {"type": "object", "properties": {"command": {"type": "string"}},
                   "required": ["command"], "additionalProperties": False}
}}]


WRITE = {"type": "function", "function": {
    "name": "write_file",
    "description": "Save a complete text file. Adds a missing final newline.",
    "parameters": {"type": "object", "properties": {
        "path": {"type": "string"}, "content": {"type": "string"}},
        "required": ["path", "content"], "additionalProperties": False}
}}
DIRECT = """Solve the task in the workspace with tools. Follow these steps:
1. Read the actual input file with shell: cat filename
2. Use write_file to save the complete correct text to disk. End each line with a newline.
3. Check the saved result using shell. Then reply briefly with the result.
Never access hidden tests, graders, answer keys, external fixes or other models."""
CANDIDATE = """Solve the requested task in the current workspace. Use the shell to make real changes.
Each command starts in the same directory. Check installed tools and the actual inputs early.
Get a small working version on disk first. Measure it against the requirements, then improve it.
Prefer experiments over long speculation. When stuck, test a different hypothesis. Keep the best working result.
Use a relevant, executable check with finish. Test actual behavior and edge cases, not just file existence.
If a check fails, diagnose it and retry. If completion is impossible, report the specific blocker honestly.
Do not access hidden tests, graders, reference answers, external fixes or other models."""
FINISH = {"type": "function", "function": {
    "name": "finish",
    "description": ("Run a final independent Bash check of the saved work. A zero exit code ends the run. "
                    "Use real assertions. On failure you receive the output and can continue. Call alone."),
    "parameters": {"type": "object", "properties": {
        "command": {"type": "string", "description": "Check the actual result. Exit nonzero on any mismatch."},
        "summary": {"type": "string", "description": "Brief description of the change and any limitations."}},
        "required": ["command", "summary"], "additionalProperties": False}
}}
MODES = {"baseline": PROMPT, "focused": DIRECT, "adaptive": PROMPT, "candidate": CANDIDATE,
         "recovery": PROMPT}


def command_for(name, args, mode):
    if mode == "candidate" and name == "finish" and set(args) == {"command", "summary"}:
        if not isinstance(args["summary"], str) or not args["summary"].strip():
            raise ValueError("missing summary")
        check = command_for("shell", {"command": args["command"]}, mode)
        return "set -eo pipefail\n" + check
    if name == "shell" and set(args) == {"command"}:
        command = args["command"]
        if isinstance(command, str) and command.strip() and "\x00" not in command:
            return command
    if mode == "focused" and name == "write_file" and set(args) == {"path", "content"}:
        path, text = args["path"], args["content"]
        if (isinstance(path, str) and path and not Path(path).is_absolute()
                and ".." not in Path(path).parts and isinstance(text, str)
                and "\x00" not in path + text and len(text.encode()) < 95000):
            if text and not text.endswith("\n"):
                text += "\n"
            return "printf '%s' " + shlex.quote(text) + " > " + shlex.quote("./" + path)
    raise ValueError("invalid tool arguments")


def clip(text, size):
    if len(text) <= size:
        return text
    half = (size - 60) // 2
    return text[:half] + f"\n... [{len(text) - 2*half} chars omitted] ...\n" + text[-half:]


def shell(command, cwd, timeout, prefix=(), env=None, limit=12000):
    """Bound retained output in memory. The caller must isolate the filesystem and network."""
    env = env if env is not None else {k: os.environ[k] for k in
        ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "VIRTUAL_ENV", "PYTHONPATH") if k in os.environ}
    deadline = time.monotonic() + timeout
    with subprocess.Popen([*prefix, "/bin/bash", "--noprofile", "--norc", "-c", command],
                          cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, start_new_session=True) as p:
        head, tail, total = bytearray(), bytearray(), 0
        timed_out = False
        with selectors.DefaultSelector() as selector:
            selector.register(p.stdout, selectors.EVENT_READ)
            try:
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise subprocess.TimeoutExpired(command, timeout)
                    data = os.read(p.stdout.fileno(), 65536)
                    if not data:
                        break
                    total += len(data)
                    take = min(len(data), limit // 2 - len(head))
                    head.extend(data[:take])
                    tail.extend(data[take:])
                    del tail[:max(0, len(tail) - limit // 2)]
                p.wait(timeout=max(0, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                timed_out = True
            finally:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                p.wait()
        omitted = total - len(head) - len(tail)
        marker = f"\n... [{omitted} bytes omitted] ...\n".encode() if omitted else b""
        output = (head + marker + tail).decode("utf-8", "replace")
        return (124, "Timed out.\n" + output) if timed_out else (p.returncode, output)


class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def validate_credential(key):
    if key is not None and (not key or not key.isascii() or not key.isprintable()
                            or any(c.isspace() for c in key) or len(key) > 4096):
        raise ValueError("invalid credential format")


def endpoint(base, key):
    validate_credential(key)
    url = parse.urlsplit(base)
    if not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError("use a base URL without credentials, query or fragment")
    if url.scheme != "https" and not (url.scheme == "http" and url.hostname in ("localhost", "127.0.0.1", "::1")):
        raise ValueError("use HTTPS or a loopback HTTP endpoint")
    opener = request.build_opener(NoRedirect())
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"

    def complete(payload, timeout):
        req = request.Request(base.rstrip("/") + "/chat/completions",
                              json.dumps(payload).encode(), headers, method="POST")
        try:
            with opener.open(req, timeout=timeout) as response:
                return json.load(response)
        except error.HTTPError as exc:
            raise RuntimeError(f"model endpoint returned HTTP {exc.code}") from None
    return complete


def _json_bytes(value):
    return len(json.dumps(value, ensure_ascii=False).encode())


def compact(messages, capacity):
    """Keep the original clipping order and discard only whole old turns."""
    current = list(messages)
    size = _json_bytes(current)
    if size <= capacity:
        return current

    # Only the content value changes. Count its JSON escapes and UTF-8 bytes.
    for i, msg in enumerate(current):
        if msg["role"] == "tool" and len(msg["content"]) > 500:
            text = msg["content"]
            clipped = clip(text, 500)
            current[i] = dict(msg, content=clipped)
            size += _json_bytes(clipped) - _json_bytes(text)
            if size <= capacity:
                return current

    # [ ... ] costs exactly as much as the extra ", " separator between a
    # nonempty group and its retained neighbors. Measure each removed group
    # once, and move the surviving list tail only once.
    start = 2
    while size > capacity and start + 1 < len(current):
        stop = start + 1
        while stop < len(current) and current[stop]["role"] == "tool":
            stop += 1
        if stop == len(current):
            break
        size -= _json_bytes(current[start:stop])
        start = stop
    if size > capacity:
        raise ValueError("task or latest turn exceeds context budget")
    del current[2:start]
    return current


def snapshot(root):
    """Bounded top-level metadata only. Never read or follow model-created files."""
    if callable(root):
        return root()
    entries = {}
    with os.scandir(root) as files:
        for i, entry in enumerate(files):
            if i >= 256:
                return None
            if entry.name.startswith(".") or not entry.is_file(follow_symlinks=False):
                continue
            try:
                meta = entry.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            entries[entry.name] = (meta.st_size, meta.st_mtime_ns, meta.st_ino)
    return entries


def changes(before, after):
    if before is None or after is None:
        return ""
    events = []
    for path in sorted(before.keys() | after.keys()):
        if before.get(path) == after.get(path):
            continue
        label = "updated" if path in before else "created"
        detail = f"{label} ({after[path][0]} bytes)" if path in after else "removed"
        events.append(f"{json.dumps(path)} {detail}")
    return clip(", ".join(events), 600) if events else "no top-level file changes"


# Run inside the target sandbox only. Keep paths and probe output out of model
# messages and traces. A tree ID survives a clean status after a real commit.
RECOVERY_PROBE = r"""set -eo pipefail
if tree=$(git rev-parse --verify 'HEAD^{tree}' 2>/dev/null); then
    printf 'git %s ' "$tree"
    git --no-optional-locks -c core.fsmonitor=false status --porcelain=v1 -z \
        --untracked-files=all --ignore-submodules=all -- . | head -c 8193 | cksum
else
    python3 -IS - <<'PY'
import hashlib, os
pending, files = [b'.'], []
limit = 4096
while pending:
    with os.scandir(pending.pop()) as entries:
        for entry in entries:
            limit -= 1
            if limit < 0:
                raise SystemExit(1)
            if entry.name in (b'.git', b'__pycache__', b'.pytest_cache', b'node_modules', b'.venv'):
                continue
            if entry.is_dir(follow_symlinks=False):
                pending.append(entry.path)
            elif entry.is_file(follow_symlinks=False):
                s = entry.stat(follow_symlinks=False)
                files.append((entry.path, s.st_size, s.st_mtime_ns, s.st_ino, s.st_mode))
print('files', hashlib.sha256(repr(sorted(files)).encode()).hexdigest())
PY
fi"""


def recovery_probe(execute, left):
    """Missing tools, failed probes and incomplete snapshots mean unknown."""
    try:
        code, output = execute(RECOVERY_PROBE, min(2, left / 10))
    except (TimeoutError, subprocess.TimeoutExpired):
        return None
    if code or len(output) > 128:
        return None
    value = output.strip()
    if re.fullmatch(r"files [0-9a-f]{64}", value):
        return value
    match = re.fullmatch(r"git (?:[0-9a-f]{40}|[0-9a-f]{64}) [0-9]+ ([0-9]+)", value)
    if match and int(match[1]) <= 8192:
        return value
    return None


class AgentDeadline(TimeoutError):
    """The local time limit elapsed between actions, with no request outstanding."""


def run(task, model, complete, execute, trace, *, turns=30, seconds=600,
        context=32768, reply=2048, effort=None, mode="adaptive", workspace=None, checkpoint=None, require_commit=False):
    if not task.strip() or turns < 1 or seconds <= 0 or reply < 1 or context <= reply + 512:
        raise ValueError("invalid task, limits or context window")
    candidate = mode == "candidate"
    adaptive = mode == "adaptive"
    recovery = mode == "recovery"
    if adaptive:
        mode = "baseline"
    prompt = MODES[mode]
    guard = mode == "focused" or candidate
    watch = workspace is not None and mode == "focused"
    initial = snapshot(workspace) if adaptive and workspace is not None else None
    modified = False
    history = [{"role": "system", "content": prompt},
               {"role": "user", "content": task}]
    deadline = time.monotonic() + seconds
    totals = {"turns": 0, "calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "nudges": 0}
    if recovery:
        totals["probes"] = 0
    last_code = None
    previous = None
    repeats = 0
    failures = 0
    truncated = False
    def remaining():
        left = deadline - time.monotonic()
        if left <= 0:
            raise AgentDeadline("agent time limit")
        return left

    for _ in range(turns):
        body = {"model": model, "tools": TOOLS + ([WRITE] if mode == "focused" else []), "max_tokens": reply,
                "messages": compact(history, (context - reply - 512) * 2)}
        if candidate:
            body["tools"] = TOOLS + [FINISH]
        if mode == "focused":
            body["parallel_tool_calls"] = False
        if effort:
            body["reasoning_effort"] = effort
        response = complete(body, remaining())
        choice = response["choices"][0]
        recovery_length = recovery and choice.get("finish_reason") == "length"
        msg = None if recovery_length else choice["message"]
        usage = response.get("usage") or {}
        totals["turns"] += 1
        turns_left = turns - totals["turns"]
        for field in ("prompt_tokens", "completion_tokens"):
            totals[field] += usage.get(field) or 0
        if time.monotonic() >= deadline:
            return dict(totals, status="time_limit", last_exit=last_code, answer="")
        if recovery_length:
            trace.step("[Reply truncated before execution]", [], usage)
            if checkpoint is not None:
                trace.save(checkpoint)
            if truncated or not turns_left:
                return dict(totals, status="truncated", last_exit=last_code, answer="")
            truncated = True
            history.append({"role": "user", "content":
                "Reply truncated. No action was taken. Please take a smaller step."})
            continue
        content = msg.get("content") or ""
        calls = msg.get("tool_calls") or []
        if choice.get("finish_reason") == "length":
            if candidate and not truncated and totals["turns"] < turns:
                truncated = True
                notice = "Response truncated. No action was executed. Take a small concrete step now."
                trace.step("[Reply truncated before execution]", [], usage)
                if checkpoint:
                    trace.save(checkpoint)
                history.append({"role": "user", "content": notice})
                continue
            raise RuntimeError("model reply truncated; increase reply budget")
        assistant = {"role": "assistant", "content": content}
        # Round-trip provider state in memory only. Do not copy it into public traces.
        for field in ("reasoning_details", "reasoning_content", "reasoning"):
            if msg.get(field):
                assistant[field] = msg[field]
                break
        if calls:
            assistant["tool_calls"] = calls
        history.append(assistant)
        records = []
        verified = None
        for call in calls:
            call_id = call.get("id") or "call_" + uuid.uuid4().hex[:16]
            call["id"] = call_id
            fn = call.get("function") or {}
            args = {}
            try:
                raw = fn.get("arguments", "{}")
                parsed = json.loads(raw) if isinstance(raw, str) else raw
                if not isinstance(parsed, dict):
                    raise ValueError
                args = parsed
                if fn.get("name") == "finish" and len(calls) != 1:
                    raise ValueError("finish must run alone")
                command = command_for(fn.get("name"), args, mode)
            except (ValueError, TypeError):
                last_code, result = 2, "Invalid call. Use shell with a nonempty string argument named command."
                if candidate and fn.get("name") == "finish":
                    result = "Call finish alone with two nonempty strings: command and summary."
                if mode == "focused" and fn.get("name") == "write_file":
                    result = "Invalid write_file. Supply path (relative) and content (complete text) as strings."
            else:
                before = snapshot(workspace) if watch else None
                if recovery and not totals["probes"] and not totals["nudges"] and turns_left >= 3:
                    initial = recovery_probe(execute, remaining())
                    totals["probes"] += 1
                last_code, result = execute(command, remaining())
                if recovery:
                    repeats = repeats + 1 if previous == (command, last_code) else 1
                if candidate and fn.get("name") == "finish":
                    if last_code == 0:
                        verified = args["summary"]
                    else:
                        result += "\nCheck failed. Inspect the mismatch and repair the saved work before finishing."
                if watch:
                    after = snapshot(workspace)
                    delta = changes(before, after)
                    if delta:
                        modified |= before != after
                        result += f"\nWorkspace: {delta}."
                        if not modified:
                            result += "\nUse the data above. Write the requested file with write_file. Task: " + clip(task, 1000)
                        elif before != after:
                            result += "\nCheck the saved result with shell."
                if guard and last_code and previous == (command, last_code):
                    result += "\nRepeated failure. Inspect the cause and try a different approach."
                previous = (command, last_code)
            failures = failures + 1 if last_code else 0
            if candidate and verified is None:
                if 0 < turns_left <= 4 or 0 < deadline - time.monotonic() < 60:
                    result += f"\nRemaining: {turns_left} model turns and about {max(0,int(deadline-time.monotonic()))}s. Save and check the best result now."
                elif failures == 3:
                    result += "\nSeveral commands failed. Inspect the environment and change approach."
            output = f"exit={last_code}\n{result}"
            records.append(dict(id=call_id, name=fn.get("name") or "invalid", arguments=args, output=output))
            history.append({"role": "tool", "tool_call_id": call_id, "content": output})
            totals["calls"] += 1
        if not content and not records:
            raise RuntimeError("empty assistant turn")
        trace.step(content, records, usage)
        if checkpoint:
            trace.save(checkpoint)
        if verified is not None:
            return dict(totals, status="finished", last_exit=0, answer=verified, check_passed=True)
        if recovery and not totals["nudges"] and turns_left >= 2:
            feedback = None
            if failures >= 2 or (not calls and last_code not in (0, None)):
                feedback = ("The last shell command failed. Inspect its output and exit semantics. "
                            "Try a different approach if needed and run a focused check.")
            elif not calls and last_code is None:
                feedback = "No shell action yet. Inspect the relevant files, make the requested change and test it."
            elif calls and repeats >= 3:
                feedback = ("The same command keeps repeating. Use its output to test a different "
                            "hypothesis or report the verified result.")
            elif not calls and initial is not None:
                left = deadline - time.monotonic()
                current = recovery_probe(execute, left) if left > 0 else None
                totals["probes"] += int(left > 0)
                if (require_commit and current and initial.startswith("git ") and current.startswith("git ")
                        and current.split()[1] == initial.split()[1] and current != initial):
                    feedback = ("The Git tree at HEAD is unchanged, but local files changed. "
                                "Inspect git status and commit the intended changes as requested.")
                elif current == initial:
                    feedback = ("No saved change detected. Inspect the actual files or git diff. "
                                "If a change is needed, apply it now and run a focused check.")
            if feedback:
                history.append({"role": "user", "content": feedback + " If blocked, explain why."})
                totals["nudges"] += 1
                continue
        if candidate and not calls:
            if not totals["nudges"] and totals["turns"] < turns:
                history.append({"role": "user", "content":
                    "Use finish with an executable check of the saved work. If blocked, explain the blocker."})
                totals["nudges"] += 1
                continue
            return dict(totals, status="unverified", last_exit=last_code, answer=content, check_passed=False)
        if adaptive and mode == "baseline" and (not calls or failures >= 2) and turns - totals["turns"] >= 2:
            current = snapshot(workspace) if initial is not None else None
            if last_code != 0 or (current is not None and current == initial):
                # Discard the failed strategy, retain the actual filesystem and the shared budget.
                mode = "focused"
                guard = True
                watch = workspace is not None
                history = [{"role": "system", "content": DIRECT}, {"role": "user", "content": task}]
                totals["nudges"] += 1
                continue
        if not calls:
            needs_check = last_code != 0 or totals["calls"] < 2 or (watch and not modified)
            if guard and needs_check and not totals["nudges"] and totals["turns"] < turns:
                if watch:
                    feedback = "Check your work. " if modified else "No top-level file change observed. "
                    history.append({"role": "user", "content": feedback + "Finish this request using the shell: " + task})
                else:
                    history.append({"role": "user", "content":
                        "Confirm the requested artifact exists on disk. Use a shell call to check it, correct any failure, and verify before finishing."})
                totals["nudges"] += 1
                continue
            return dict(totals, status="finished", last_exit=last_code, answer=content)
    return dict(totals, status="turn_limit", last_exit=last_code, answer="")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version="christmas 0.3.1.dev1")
    parser.add_argument("task", help="task text, or - to read from stdin")
    parser.add_argument("--model", required=True)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--context", type=int, default=32768)
    parser.add_argument("--reply", type=int, default=2048)
    parser.add_argument("--effort")
    parser.add_argument("--turns", type=int, default=180)
    parser.add_argument("--seconds", type=float, default=2700)
    parser.add_argument("--command-seconds", type=float, default=60)
    parser.add_argument("--trace", type=Path, required=True)
    parser.add_argument("--mode", choices=("recovery",), default="recovery")
    parser.add_argument("--require-commit", action="store_true",
                        help="Enable the recovery reminder for uncommitted repository changes.")
    parser.add_argument("--isolated", required=True, action="store_true",
                        help="confirm this is a disposable sandbox; this program executes arbitrary shell commands")
    args = parser.parse_args()
    if args.task == "-":
        args.task = sys.stdin.read()
    from atif import Trace
    complete = endpoint(args.base_url, os.environ.pop("CHRISTMAS_API_KEY", None))
    result = run(args.task, args.model, complete,
                 lambda cmd, left: shell(cmd, Path.cwd(), min(args.command_seconds, left)),
                 Trace(args.model, args.task), turns=args.turns, seconds=args.seconds,
                 context=args.context, reply=args.reply, effort=args.effort,
                 mode=args.mode, require_commit=args.require_commit, workspace=Path.cwd(), checkpoint=args.trace)
    print(json.dumps(result))
    return 0 if result["status"] == "finished" else 2


if __name__ == "__main__":
    sys.exit(main())
