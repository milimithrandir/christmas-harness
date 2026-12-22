import json
import unittest
from atif import Trace
from christmas import run
from test_christmas import response


def finish(cmd, summary="done"):
    result = response(raw=json.dumps({"command": cmd, "summary": summary}))
    result["choices"][0]["message"]["tool_calls"][0]["function"]["name"] = "finish"
    return result


class CandidateTest(unittest.TestCase):
    def play(self, stream, outputs=()):
        it = iter(stream)
        answers = iter(outputs)
        self.bodies = []
        self.commands = []

        def complete(body, timeout):
            self.bodies.append(body)
            return next(it)

        def execute(cmd, time_left):
            self.commands.append(cmd)
            return next(answers)
        return run("task", "test", complete, execute, Trace("test", "task"),
                   mode="candidate", turns=len(stream))

    def test_check_failure_keeps_context(self):
        result = self.play([response("create"), finish("verify"), response("fix"), finish("verify")],
                           [(0, "saved"), (1, "wrong order"), (0, "repaired"), (0, "matches")])
        self.assertTrue(result["check_passed"])
        self.assertEqual(len(self.commands), 4)
        self.assertIn("set -eo pipefail", self.commands[-1])
        self.assertIn("wrong order", str(self.bodies[-1]["messages"]))
        self.assertIn("saved", str(self.bodies[-1]["messages"]))

    def test_plain_claim_does_not_count(self):
        result = self.play([response(text="done"), response(text="still done")])
        self.assertEqual(result["status"], "unverified")
        self.assertFalse(result["check_passed"])

    def test_no_partial_execution(self):
        result = self.play([response("wrong", finish="length"), finish("check")], [(0, "ok")])
        self.assertEqual(result["turns"], 2)
        self.assertNotIn("wrong", self.commands)
        self.assertEqual(len(self.commands), 1)

    def test_finalization_requires_summary(self):
        result = self.play([finish("never", "")])
        self.assertEqual(result["status"], "turn_limit")
        self.assertEqual(self.commands, [])

    def test_finish_cannot_race_a_mutation(self):
        batch = finish("check")
        batch["choices"][0]["message"]["tool_calls"].extend(
            response("mutate")["choices"][0]["message"]["tool_calls"])
        result = self.play([batch], [(0,"changed")])
        self.assertEqual(self.commands, ["mutate"])
        self.assertNotEqual(result["status"], "finished")
