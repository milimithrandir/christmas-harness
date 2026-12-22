"""Check the exact UTF-8 byte budget and whole tool groups."""
from copy import deepcopy
import json
import unittest

from christmas import clip, compact


def size(messages):
    return len(json.dumps(messages, ensure_ascii=False).encode())


def group(*outputs):
    calls = [dict(id=str(n), type="function", function=dict(name="shell", arguments="{}"))
             for n in range(len(outputs))]
    return [dict(role="assistant", content="", tool_calls=calls),
            *(dict(role="tool", tool_call_id=call["id"], content=output)
              for call, output in zip(calls, outputs))]


class ContextBudget(unittest.TestCase):
    def setUp(self):
        self.opening = [dict(role="system", content="Edit"), dict(role="user", content="Café")]
        self.text = '漢🌲"\n\\' * 240

    def test_exact_fit_and_clipping_order(self):
        history = self.opening + group("x"*500, self.text, "y"*900)
        before = deepcopy(history)
        expected = deepcopy(history)
        expected[4]["content"] = clip(self.text, 500)
        self.assertEqual(compact(history, size(history)), history)
        self.assertEqual(compact(history, size(history)-1), expected)
        self.assertEqual(compact(history, size(expected)), expected)
        both = deepcopy(expected)
        both[5]["content"] = clip("y"*900, 500)
        self.assertEqual(compact(history, size(expected)-1), both)
        self.assertEqual(history, before)

    def test_complete_groups_and_reminder(self):
        reminder = dict(role="user", content="Check your edits")
        final = group("a", "b")
        history = self.opening + group(self.text, "second") + [reminder] + final
        retained = self.opening + [reminder] + final
        self.assertEqual(compact(history, size(retained)), retained)
        self.assertEqual(compact(history, size(retained)-1), self.opening + final)
        with self.assertRaisesRegex(ValueError, "latest turn"):
            compact(history, size(self.opening + final)-1)
