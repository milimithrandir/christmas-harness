import json
import tempfile
import unittest
from pathlib import Path

from atif import Trace


class TraceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "logs" / "agent" / "trajectory.json"
        self.trace = Trace(model="example/model", task="Read café.txt")

    def save(self):
        self.trace.save(self.path)
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_multiple_calls_and_final_reply(self):
        arguments = {"paths": ["café.txt"]}
        calls = [
            {"id": "a", "name": "read", "arguments": arguments, "output": "☕\n"},
            {"id": "b", "name": "status", "arguments": {}, "output": ""},
        ]
        self.trace.step("", calls, {
            "prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15,
            "prompt_tokens_details": {"cached_tokens": 4},
            "completion_tokens_details": {"reasoning_tokens": 2},
        })
        arguments["paths"].clear()
        self.trace.step("Done", [], {
            "prompt_tokens": 20, "completion_tokens": 3,
            "prompt_tokens_details": {"cached_tokens": 0},
        })
        data = self.save()
        self.assertEqual(data["schema_version"], "ATIF-v1.8")
        self.assertEqual(data["agent"], {
            "name": "christmas", "version": "0.3.1.dev1", "model_name": "example/model",
        })
        user, action, reply = data["steps"]
        self.assertEqual(user, {"step_id": 1, "source": "user", "message": "Read café.txt"})
        self.assertEqual([s["step_id"] for s in data["steps"]], [1, 2, 3])
        self.assertEqual(action["source"], "agent")
        self.assertEqual(action["message"], "")
        self.assertEqual(action["tool_calls"], [
            {"tool_call_id": "a", "function_name": "read", "arguments": {"paths": ["café.txt"]}},
            {"tool_call_id": "b", "function_name": "status", "arguments": {}},
        ])
        self.assertEqual(action["observation"]["results"], [
            {"source_call_id": "a", "content": "☕\n"},
            {"source_call_id": "b", "content": ""},
        ])
        self.assertEqual(action["metrics"], {
            "prompt_tokens": 10, "completion_tokens": 5, "cached_tokens": 4,
            "extra": {"reasoning_tokens": 2},
        })
        self.assertEqual(reply["source"], "agent")
        self.assertEqual(reply["message"], "Done")
        self.assertNotIn("tool_calls", reply)
        self.assertNotIn("observation", reply)
        self.assertEqual(data["final_metrics"], {
            "total_steps": 3, "total_prompt_tokens": 30,
            "total_completion_tokens": 8, "total_cached_tokens": 4,
        })

    def test_missing_usage_and_repeated_saves(self):
        self.trace.save(str(self.path))
        initial = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(initial["final_metrics"], {"total_steps": 1})
        self.trace.step("Finished", [], {})
        data = self.save()
        self.assertTrue(data["session_id"])
        self.assertEqual(data["session_id"], initial["session_id"])
        self.assertNotIn("metrics", data["steps"][1])
        self.assertEqual(data["final_metrics"], {"total_steps": 2})
        self.assertEqual(self.save(), data)

    def test_incomplete_counts_are_not_reported_as_totals(self):
        self.trace.step("Checking", [], {"prompt_tokens": 7, "completion_tokens": 3})
        self.trace.step("Done", [], {
            "prompt_tokens": 0, "prompt_tokens_details": None,
            "completion_tokens_details": None, "unknown": "ignored",
        })
        data = self.save()
        self.assertEqual(data["steps"][2]["metrics"], {"prompt_tokens": 0})
        self.assertEqual(data["final_metrics"], {"total_steps": 3, "total_prompt_tokens": 7})

    def test_invalid_json_does_not_destroy_previous_save(self):
        previous = self.save()
        self.trace.step("", [
            {"id": "a", "name": "tool", "arguments": {"x": float("nan")}, "output": ""},
        ], {})
        with self.assertRaises(ValueError):
            self.save()
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), previous)
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])


if __name__ == "__main__":
    unittest.main()
