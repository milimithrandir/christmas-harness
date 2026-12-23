"""Offline recovery policy tests. Scripted replies, disposable files, no endpoint."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from atif import Trace
from christmas import PROMPT, RECOVERY_PROBE, TOOLS, recovery_probe, run, shell
from test_christmas import response


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "src/pkg").mkdir(parents=True)
        (self.root / "src/pkg/value").write_text("wrong\n")

    def play(self, stream, *, turns=8, execute=None, **options):
        self.bodies = []
        self.commands = []
        replies = iter(stream)

        def complete(body, left):
            self.bodies.append(body)
            return next(replies)

        def sandbox(command, left):
            self.commands.append(command)
            if execute:
                return execute(command, left)
            return shell(command, self.root, left)

        return run("Repair the package", "test", complete, sandbox, Trace("test", "repair"),
                   mode="recovery", turns=turns, **options)

    def test_preview_rescued_without_workspace(self):
        preview = response("cat src/pkg/value")
        preview["choices"][0]["message"]["reasoning_details"] = [{"data": "opaque"}]
        result = self.play([preview, response(text="done"),
                            response("echo fixed > src/pkg/value && grep -qx fixed src/pkg/value"),
                            response(text="repaired")], turns=4)
        self.assertEqual((self.root / "src/pkg/value").read_bytes(), b"fixed\n")
        self.assertEqual((result["answer"], result["last_exit"]), ("repaired", 0))
        self.assertEqual((result["turns"], result["calls"], result["nudges"], result["probes"]),
                         (4, 2, 1, 2))
        self.assertEqual(result["completion_tokens"], 4 * 7)
        history = self.bodies[2]["messages"]
        self.assertEqual([msg["role"] for msg in history],
                         ["system", "user", "assistant", "tool", "assistant", "user"])
        self.assertEqual(history[2]["reasoning_details"], [{"data": "opaque"}])
        self.assertIn("wrong", history[3]["content"])
        self.assertIn("No saved change", history[-1]["content"])
        self.assertNotIn(RECOVERY_PROBE, str(history))
        for body in self.bodies:
            self.assertEqual(body["tools"], TOOLS)
            self.assertEqual(body["messages"][0]["content"], PROMPT)

    def test_nested_edits_finish_immediately(self):
        result = self.play([response("echo value > src/pkg/value && echo ok > src/pkg/other"),
                            response("grep -qx ok src/pkg/other"), response(text="done")])
        self.assertEqual((result["turns"], result["nudges"], result["probes"]), (3, 0, 2))
        self.assertEqual(self.commands.count(RECOVERY_PROBE), 2)
        self.assertEqual((self.root / "src/pkg/value").read_text(), "value\n")

    @unittest.skipUnless(shutil.which("git"), "requires local Git")
    def test_git_status_and_tree_change_independently(self):
        # Use the index as a stand-in for HEAD in an unborn temporary repo.
        # Real Git computes both tree IDs and status without making commits.
        def execute(command, left):
            setup = """export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
git() {
    if [[ $1 == rev-parse ]]; then command git write-tree
    else command git "$@"; fi
}
"""
            return shell(setup + command, self.root, left)

        self.assertEqual(execute("git init -q --template= && git add src", 2), (0, ""))
        before = recovery_probe(execute, 30)
        self.assertTrue(before.startswith("git "))
        for suffix in ("", " && git add src"):
            with self.subTest(suffix=suffix):
                result = self.play([response("echo fixed > src/pkg/value" + suffix),
                                    response(text="done")], execute=execute)
                self.assertEqual((result["turns"], result["nudges"], result["probes"]), (2, 0, 2))
                after = recovery_probe(execute, 30)
                self.assertEqual(before.split()[1] == after.split()[1], not suffix)
                self.assertEqual(before.split()[2:] == after.split()[2:], bool(suffix))
                self.assertEqual(execute("git restore --worktree src", 2), (0, ""))

    def test_loop_feedback_once_keeps_failures_and_files(self):
        result = self.play([response("echo partial > src/pkg/value && echo diagnostic && false"),
                            response("false"), response("grep -qx partial src/pkg/value"),
                            response("false"), response("false"), response(text="blocked")])
        history = self.bodies[2]["messages"]
        self.assertIn("diagnostic", history[3]["content"])
        self.assertIn("different approach", history[-1]["content"])
        self.assertEqual(self.bodies[3]["messages"][-1]["content"], "exit=0\n")
        self.assertEqual((result["turns"], result["nudges"], result["probes"]), (6, 1, 1))

    def test_repeated_successful_command(self):
        result = self.play([response("pwd") for _ in range(3)] + [response(text="blocked")])
        self.assertIn("repeating", self.bodies[3]["messages"][-1]["content"])
        self.assertEqual((result["nudges"], result["turns"]), (1, 4))

    def test_no_action_and_insufficient_budget(self):
        result = self.play([response(text="done"), response(text="blocked")], turns=3)
        self.assertEqual((result["nudges"], result["probes"]), (1, 0))
        self.assertIn("No shell action", self.bodies[1]["messages"][-1]["content"])
        result = self.play([response("true"), response(text="done")], turns=3)
        self.assertEqual((result["nudges"], result["probes"]), (0, 0))

    def test_unknown_evidence_does_not_invent_a_missing_edit(self):
        for code, output in [(124, "Timed out"), (0, "bad format"), (0, "x" * 1000),
                             (0, "git " + "a" * 40 + " 123 8193")]:
            with self.subTest(code=code, length=len(output)):
                def execute(command, left):
                    return (code, output) if command == RECOVERY_PROBE else (0, "ok")

                result = self.play([response("true"), response(text="done")], execute=execute)
                self.assertEqual((result["nudges"], result["probes"], result["last_exit"]), (0, 1, 0))

    def test_final_probe_timeout_keeps_successful_shell_result(self):
        def execute(command, left):
            if command != RECOVERY_PROBE:
                return 0, "ok"
            if len(self.commands) == 1:
                return 0, "files " + "a" * 64
            raise TimeoutError

        result = self.play([response("true"), response(text="done")], execute=execute)
        self.assertEqual((result["nudges"], result["probes"], result["last_exit"]), (0, 2, 0))

    def test_plain_probe_ignores_symlinks_and_bounds_scan(self):
        def probe():
            return recovery_probe(lambda cmd, left: shell(cmd, self.root, left), 60)

        initial = probe()
        self.assertIsNotNone(initial)
        (self.root / "loop").symlink_to(self.root)
        self.assertEqual(probe(), initial)
        for i in range(4097):
            (self.root / str(i)).touch()
        self.assertIsNone(probe())

    def test_probes_and_recovery_share_one_deadline(self):
        clock = [0]
        limits = []

        def execute(command, left):
            limits.append(left)
            clock[0] += 1
            if command == RECOVERY_PROBE:
                return 0, "files " + "a" * 64
            return 0, "ok"

        with patch("christmas.time.monotonic", side_effect=lambda: clock[0]):
            result = self.play([response("preview"), response(text="done"), response("save"),
                                response(text="fixed")], turns=4, seconds=30, execute=execute)
        self.assertEqual(limits, [2, 29, 2, 27])
        self.assertEqual(result["turns"], 4)

    def test_deadline_during_batch_saves_completed_calls(self):
        clock = [0]
        batch = response("first")
        batch["choices"][0]["message"]["tool_calls"].extend(
            response("never")["choices"][0]["message"]["tool_calls"])
        path = self.root / "trace.json"

        def execute(cmd, left):
            clock[0] += 10
            return 0, "ok"

        with patch("christmas.time.monotonic", side_effect=lambda: clock[0]):
            result = self.play([batch], turns=2, seconds=5, execute=execute, checkpoint=path)
        self.assertEqual(self.commands, ["first"])
        self.assertEqual((result["status"], result["calls"]), ("time_limit", 1))
        saved = json.loads(path.read_text())
        self.assertEqual(saved["final_metrics"]["total_completion_tokens"], 7)
        self.assertNotIn("never", str(saved))

    def test_service_no_edit_reminder(self):
        launch = response(raw='{"argv":["example"]}')
        launch["choices"][0]["message"]["tool_calls"][0]["function"]["name"] = "start_service"
        result = self.play([launch, response("client"), response(text="running")],
                           services=True, execute=lambda cmd, _: (0, "files " + "a" * 64))
        self.assertEqual(result["nudges"], 0)


if __name__ == "__main__":
    unittest.main()
