"""Truncated model responses in the public recovery loop."""
import json
from pathlib import Path
import tempfile
import unittest

from atif import Trace
from christmas import RECOVERY_PROBE, run
from test_christmas import response


class TruncationTest(unittest.TestCase):
    def play(self, replies):
        with tempfile.TemporaryDirectory() as tmp:
            checkpoint = Path(tmp) / "trace.json"
            bodies, commands = [], []

            def complete(body, left):
                if bodies:
                    saved = json.loads(checkpoint.read_bytes())
                    self.assertEqual(len(saved["steps"]), len(bodies) + 1)
                bodies.append(body)
                return replies[len(bodies) - 1]

            def execute(cmd, left):
                if cmd == RECOVERY_PROBE:
                    return 1, ""
                commands.append(cmd)
                return 0, "ok"

            result = run("task", "fixture", complete, execute, Trace("fixture", "task"),
                         turns=len(replies), mode="recovery", checkpoint=checkpoint)
            return result, json.loads(checkpoint.read_bytes()), bodies, commands

    def test_skip_complete_and_partial_calls_together(self):
        cut = response("never-run", finish="length")
        message = cut["choices"][0]["message"]
        message["reasoning_content"] = "never-replay"
        message["tool_calls"].extend(response(raw='{"command":')['choices'][0]['message']['tool_calls'])
        result, trace, bodies, commands = self.play([cut, response("verify"), response(text="ok")])
        self.assertEqual(commands, ["verify"])
        self.assertEqual((result["status"], result["turns"], result["calls"]), ("finished", 3, 1))
        self.assertEqual(trace["final_metrics"]["total_completion_tokens"], 21)
        step = trace["steps"][1]
        self.assertIn("truncated", step["message"])
        self.assertNotIn("tool_calls", step)
        self.assertNotIn("never-", json.dumps([bodies, trace]))
        self.assertIn("smaller step", bodies[1]["messages"][-1]["content"])

    def test_final_or_repeated_truncation_stops(self):
        cut = response("never-run", finish="length")
        for replies, count in [([cut], 1), ([cut, cut, response("never-run")], 2)]:
            with self.subTest(count=count):
                result, trace, bodies, commands = self.play(replies)
                self.assertEqual(result["status"], "truncated")
                self.assertEqual(commands, [])
                self.assertEqual(len(bodies), count)
                self.assertEqual(trace["final_metrics"]["total_prompt_tokens"], count * 13)
