import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from atif import Trace
from christmas import changes, command_for, compact, endpoint, run, shell, snapshot


def response(command=None, text="", *, raw=None, finish="stop"):
    msg = {"content": text}
    if command is not None or raw is not None:
        msg["tool_calls"] = [{"id": "test", "type": "function", "function": {
            "name": "shell", "arguments": raw or json.dumps({"command": command})}}]
    return {"choices": [{"message": msg, "finish_reason": finish}],
            "usage": {"prompt_tokens": 13, "completion_tokens": 7}}


class AgentTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.trace = Trace("test", "demo")

    def test_usage_and_trace(self):
        stream = iter([response("echo hi"), response("echo bye"), response(text="ok")])
        bodies = []
        def complete(body, timeout):
            bodies.append(body)
            return next(stream)
        path = self.root / "trace.json"
        result = run("demo", "test", complete, lambda c, t: shell(c, self.root, 1),
                     self.trace, checkpoint=path, effort="low")
        self.assertEqual(result["status"], "finished")
        self.assertEqual(result["prompt_tokens"], 39)
        self.assertEqual(result["calls"], 2)
        self.assertEqual(bodies[-1]["reasoning_effort"], "low")
        self.assertIn("bye", bodies[-1]["messages"][-1]["content"])
        self.assertEqual(json.loads(path.read_text())["final_metrics"]["total_completion_tokens"], 21)

    def test_provider_state_stays_in_memory(self):
        first = response("echo hello")
        blocks = [{"type": "reasoning.encrypted", "data": "opaque-test-marker"}]
        first["choices"][0]["message"].update(reasoning_details=blocks, reasoning="duplicate")
        path = self.root / "trace.json"

        def complete(body, timeout):
            if len(body["messages"]) == 2:
                return first
            previous = body["messages"][-2]
            self.assertEqual(previous["reasoning_details"], blocks)
            self.assertNotIn("reasoning", previous)
            return response(text="ok")

        run("demo", "test", complete, lambda *_: (0, "hello"), self.trace, checkpoint=path)
        self.assertNotIn("opaque-test-marker", path.read_text())

    def test_bad_arguments_are_feedback(self):
        stream = iter([response(raw="oops"), response(text="done")])
        def complete(body, timeout):
            if len(body["messages"]) > 2:
                self.assertIn("Invalid call", body["messages"][-1]["content"])
            return next(stream)
        result = run("demo", "test", complete, lambda *_: self.fail(), self.trace, turns=2)
        self.assertEqual(result["last_exit"], 2)

    def test_one_recovery(self):
        stream = iter([response(text="done"), response(text="actually stuck")])
        result = run("demo", "test", lambda *_: next(stream), lambda *_: self.fail(), self.trace, mode="focused")
        self.assertEqual(result["nudges"], 1)
        self.assertEqual(result["turns"], 2)

    def test_turn_cap(self):
        result = run("demo", "test", lambda *_: response("echo"), lambda *_: (1, "x"),
                     self.trace, turns=2)
        self.assertEqual(result["status"], "turn_limit")

    def test_no_truncated_execution(self):
        with self.assertRaises(RuntimeError):
            run("demo", "test", lambda *_: response("bad", finish="length"),
                lambda *_: self.fail(), self.trace)

    def test_shell_timeout_and_output(self):
        self.assertEqual(shell("sleep 1", self.root, .05)[0], 124)
        code, result = shell("printf 'HEAD%020000dTAIL' 0", self.root, 2, limit=200)
        self.assertEqual(code, 0)
        self.assertTrue(result.startswith("HEAD") and result.endswith("TAIL"))
        self.assertLess(len(result), 250)

    def test_key_not_in_child(self):
        with patch.dict(os.environ, {"CHRISTMAS_API_KEY": "dummy"}):
            self.assertEqual(shell('printf %s "$CHRISTMAS_API_KEY"', self.root, 1), (0, ""))

    def test_metadata_ignores_symlinks(self):
        before = snapshot(self.root)
        (self.root / "link").symlink_to(self.root / "missing")
        (self.root / "out").touch()
        self.assertEqual(changes(before, snapshot(self.root)), '"out" created (0 bytes)')

    def test_write_quoting(self):
        args = {"path": "a ' $(touch other)", "content": "$(touch nope)\n'hello'"}
        command = command_for("write_file", args, "focused")
        self.assertEqual(shell(command, self.root, 2), (0, ""))
        self.assertEqual(list(self.root.iterdir()), [self.root / args["path"]])
        self.assertEqual((self.root / args["path"]).read_text(), args["content"] + "\n")

    def test_invalid_calls(self):
        for path in ("/tmp/foo", "a/../etc", "", 0):
            with self.assertRaises(ValueError):
                command_for("write_file", dict(path=path, content="x"), "focused")
        with self.assertRaises(ValueError):
            command_for("shell", dict(command="hi", other="extra"), "baseline")

    def test_compaction_retains_complete_pairs(self):
        msgs = [{"role": role, "content": "ok"} for role in ["system", "user"]]
        for n in range(3):
            msgs.extend([{"role": "assistant", "content": str(n)},
                         {"role": "tool", "content": "a" * 800},
                         {"role": "tool", "content": "b" * 800}])
        clipped = compact(msgs, 1300)
        self.assertEqual([m["role"] for m in clipped], ["system", "user", "assistant", "tool", "tool"])
        self.assertEqual(clipped[2]["content"], "2")
        self.assertEqual(len(msgs[3]["content"]), 800)

    def test_transport(self):
        for url in ("http://example.org", "https://key@host", "file:///example", "https://host?a=b"):
            with self.assertRaises(ValueError):
                endpoint(url, None)


if __name__ == "__main__":
    unittest.main()
