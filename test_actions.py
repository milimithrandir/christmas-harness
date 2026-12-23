"""Offline behavior checks with trusted scripts in disposable directories."""
import json
from pathlib import Path
import socket
import sys
import tempfile
import time
import unittest

from actions import Actions
from atif import Trace
from christmas import RECOVERY_PROBE, run, shell
from test_christmas import response


def call(name, **args):
    reply = response(raw=json.dumps(args))
    reply["choices"][0]["message"]["tool_calls"][0]["function"]["name"] = name
    return reply


class ActionTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def play(self, stream, **options):
        self.payloads, self.commands = [], []
        self.trace = Trace("synthetic", "repair")

        def complete(payload, left):
            self.payloads.append(payload)
            return stream[len(self.payloads)-1]

        def execute(cmd, left):
            if cmd == RECOVERY_PROBE:
                return 1, ""
            self.commands.append(cmd)
            return shell(cmd, self.root, min(left, 5))

        result = run("repair", "synthetic", complete, execute, self.trace, turns=len(stream), **options)
        path = self.root / "trace.json"
        self.trace.save(path)
        self.steps = json.loads(path.read_text())["steps"][1:]
        return result

    def test_check_public_caller_through_real_edit(self):
        (self.root / "mode.py").write_text("def turn(n): return n % 3\n")
        (self.root / "client.py").write_text(
            "from mode import turn\nassert turn(4) == 0\nassert turn(2) == 2\n")
        check = call("check", command="python3 -B client.py 2>&1 | tail -3")
        result = self.play([check, call("edit", path="mode.py", old="% 3", new="% 4"),
                            check, response(text="verified")], edit=True, verify=True)
        self.assertEqual(result["last_exit"], 0)
        self.assertEqual(result["calls"], 3)
        self.assertEqual(self.commands[0], self.commands[2])
        self.assertEqual([s["tool_calls"][0]["function_name"] for s in self.steps[:-1]],
                         ["check", "edit", "check"])
        obs = [s["observation"]["results"][0]["content"] for s in self.steps[:-1]]
        self.assertIn("exit=1", obs[0])
        self.assertIn("AssertionError", obs[0])
        self.assertIn("+ '% 4'", obs[1])
        self.assertIn("Previous exit 1, current exit 0", obs[2])
        self.assertNotIn("start_service", str(self.payloads[0]["tools"]))

    def test_no_automatic_replay_and_one_reminder(self):
        result = self.play([call("check", command="false"), response("echo changed"),
                            response(text="done"), response(text="blocked"), response("never")], verify=True)
        self.assertEqual(result["nudges"], 1)
        self.assertEqual(result["answer"], "blocked")
        self.assertIn("explicit check failed", self.payloads[3]["messages"][-1]["content"])
        self.assertEqual(len(self.commands), 2)

    def test_distinct_checks_and_unchanged_shell_semantics(self):
        self.play([response("false | cat"), call("check", command="false | cat"),
                   call("check", command="true"), response(text="ok")], verify=True)
        obs = [s["observation"]["results"][0]["content"] for s in self.steps[:-1]]
        self.assertEqual([obs[0], obs[2]], ["exit=0\n", "exit=0\n"])
        self.assertTrue(obs[1].startswith("exit=1\n"))
        self.assertIn("Failed check ID 1", obs[1])

    def test_disabled_tools_and_bad_arguments_never_execute(self):
        for tool in (call("edit", path="a", old="a", new="b"), call("check", command="echo bad"),
                     call("start_service", argv=["echo", "bad"]), call("shell", command="true", extra=0)):
            with self.subTest(tool=tool):
                self.play([tool, response(text="stop")])
                self.assertEqual(self.commands, [])
        for args in ([], [""], "true", [1], ["true", "\0"]):
            with self.assertRaises(ValueError):
                Actions(services=True).command("start_service", {"argv": args})

    def test_editor_rejection_reaches_model_without_writing(self):
        f = self.root / "target"
        f.write_text("aaa")
        self.play([call("edit", path="target", old="aa", new="Z"), response(text="stop")], edit=True)
        self.assertIn("overlapping", self.payloads[1]["messages"][-1]["content"])
        self.assertEqual(f.read_text(), "aaa")

    def test_only_the_current_failed_check_can_be_replayed(self):
        actions = Actions(verify=True)
        for args in ({"id": 0}, {"id": 1}, {}):
            with self.assertRaises(ValueError):
                actions.command("rerun_check", args)
        first = actions.command("check", {"command": "false"})
        actions.observe(first, 1, "")
        for args in ({"id": True}, {"id": "1"}, {"id": 1, "command": "anything"}):
            with self.assertRaises(ValueError):
                actions.command("rerun_check", args)
        self.assertEqual(first, actions.command("rerun_check", {"id": 1}))
        second = actions.command("check", {"command": "test -e saved"})
        actions.observe(second, 1, "")
        with self.assertRaises(ValueError):
            actions.command("rerun_check", {"id": 1})
        self.assertEqual(second, actions.command("rerun_check", {"id": 2}))
        actions.observe(second, 0, "")
        with self.assertRaises(ValueError):
            actions.command("rerun_check", {"id": 3})
        for name, args in (("rerun_check", {"id": 1}), ("callers", {"symbol": "run"})):
            with self.assertRaises(ValueError):
                Actions().command(name, args)

    def test_service_immediate_exit_is_not_success(self):
        command = Actions(services=True).command("start_service", {"argv": ["true"]})
        code, output = shell(command, self.root, 5)
        self.assertNotEqual(code, 0)
        self.assertIn("exited immediately", output)

    def test_service_remains_reachable_after_shell_return(self):
        fixture = """import socket, sys
assert sys.argv[1] == "$(touch injected)"
with socket.socket(socket.AF_UNIX) as s:
    s.bind("app.sock")
    s.listen()
    s.settimeout(5)
    c, _ = s.accept()
    with c:
        c.sendall(b"ok")
"""
        launch = call("start_service", argv=[sys.executable, "-IBS", "-c", fixture, "$(touch injected)"])
        result = self.play([launch, response(text="started")], services=True)
        self.assertEqual(result["last_exit"], 0)
        self.assertIn("Readiness unknown", self.payloads[1]["messages"][-1]["content"])
        self.assertFalse((self.root / "injected").exists())
        path = self.root / "app.sock"
        deadline = time.monotonic() + 3
        while not path.exists() and time.monotonic() < deadline:
            time.sleep(.01)
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(1)
            client.connect(str(path))
            self.assertEqual(client.recv(16), b"ok")

    def test_bad_arguments_cannot_break_checkpoint(self):
        for bad in ("\ud800", float("inf"), float("nan")):
            reply = call("edit", path="test", old="a", new=bad)
            result = self.play([reply, response(text="stop")], edit=True,
                               checkpoint=self.root / "checkpoint.json")
            self.assertEqual(self.commands, [])
            self.assertEqual(result["last_exit"], 2)
            self.assertEqual(self.steps[0]["tool_calls"][0]["arguments"], {})
            self.assertEqual(self.payloads[1]["messages"][-2]["tool_calls"][0]["function"]["arguments"], "{}")
