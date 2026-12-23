"""Small opt-in tools. All model-directed work runs inside the existing executor."""
import shlex

import callers as references
import exact


def _command_tool(name, description):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": {"command": {"type": "string"}},
                       "required": ["command"], "additionalProperties": False}}}


SHELL = _command_tool("shell", "Run a bash command in the workspace. Returns exit status and combined output.")
CHECK = _command_tool("check", "Run a repeatable behavioral test in Bash with pipefail. "
                      "Assert the expected result and exit nonzero on mismatch. Use the same command after edits.")
RERUN = {"type": "function", "function": {
    "name": "rerun_check",
    "description": "Explicitly run the last failed check command again using its ID. Only for safe repeatable tests.",
    "parameters": {"type": "object", "properties": {"id": {"type": "integer"}},
                   "required": ["id"], "additionalProperties": False}}}
SERVICE = {"type": "function", "function": {
    "name": "start_service",
    "description": ("Launch a requested foreground service in its own session with stdio discarded. "
                    "Pass program and arguments as a list, without shell syntax. Verify in a later call."),
    "parameters": {"type": "object", "properties": {
        "argv": {"type": "array", "items": {"type": "string"}, "minItems": 1}},
        "required": ["argv"], "additionalProperties": False}}}

# This short launcher executes under the same sandbox and filtered environment as shell.
_LAUNCH = """import subprocess, sys
try:
    p = subprocess.Popen(sys.argv[1:], start_new_session=True, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
except OSError as exc:
    sys.exit("Service failed to start: " + exc.strerror)
try:
    code = p.wait(timeout=0.1)
except subprocess.TimeoutExpired:
    print("Started PID", p.pid, "Readiness unknown. Verify from a separate command.")
else:
    sys.exit("Service exited immediately with status %d. Inspect it in the foreground." % code)
"""


class Actions:
    def __init__(self, *, verify=False, edit=False, services=False, callers=False):
        self.tools = [SHELL]
        self.guidance = ""
        self.last_check = None
        self.last_code = None
        self.check_id = 0
        if callers:
            self.tools.append(references.TOOL)
            self.guidance += ("\nUse callers to find where a changed API is used. Inspect a real caller "
                              "and check its observable behavior. Matches are only leads.")
        if verify:
            self.tools.extend((CHECK, RERUN))
            self.guidance += (
                "\nFor a bug, reproduce it through a real caller with check before editing. "
                "Confirm it fails for the expected reason. After editing use rerun_check with the failed check ID if safe. "
                "For new behavior, exercise the public entry point. Test a neighboring case that must still work. "
                "If testing is blocked, report the gap.")
        if edit:
            self.tools.append(exact.TOOL)
            self.guidance += "\nRead before editing. Prefer edit for targeted replacements and inspect the changed text."
        if services:
            self.tools.append(SERVICE)
            self.guidance += ("\nOnly for a service the user needs left running, use start_service. "
                              "Test it as a client from a later command before reporting success.")

    def command(self, name, args):
        if not isinstance(args, dict) or not any(t["function"]["name"] == name for t in self.tools):
            raise ValueError("use an available tool with an object of arguments")
        if name == "callers":
            return references.command(args)
        if name == "rerun_check":
            if (not self.last_code or set(args) != {"id"} or type(args["id"]) is not int
                    or args["id"] != self.check_id):
                raise ValueError("use the current failed check ID or provide a new check")
            return self.last_check
        if name == "edit":
            return exact.command(args)
        if name == "start_service":
            argv = args.get("argv")
            if (set(args) != {"argv"} or not isinstance(argv, list) or not argv or not argv[0]
                    or any(not isinstance(a, str) or "\0" in a for a in argv)):
                raise ValueError("supply argv as a nonempty list of strings")
            cmd = shlex.join(["python3", "-IBS", "-c", _LAUNCH, *argv])
        else:
            cmd = args.get("command")
            if set(args) != {"command"} or not isinstance(cmd, str) or not cmd.strip() or "\0" in cmd:
                raise ValueError("supply a nonempty string argument named command")
            if name == "check":
                cmd = "set -o pipefail\n" + cmd
        if len(cmd.encode()) > 120000:
            raise ValueError("command too large, split into smaller steps")
        return cmd

    def observe(self, command, code, output):
        """Compare successive explicit checks, even with other tools in between."""
        if self.last_check == command:
            output += f"\nSame check command. Previous exit {self.last_code}, current exit {code}."
        self.check_id += 1
        self.last_check, self.last_code = command, code
        if code:
            output += f"\nFailed check ID {self.check_id}. If repeatable, use rerun_check after fixing."
        return output
