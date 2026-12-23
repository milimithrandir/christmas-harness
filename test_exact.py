import os
from pathlib import Path
import stat
import tempfile
import unittest

import exact
from christmas import shell


class ExactTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.file = self.root / "file"
        self.file.write_bytes(b"one\ntwo")
        self.args = dict(path="file", old="two", new="three")

    def edit(self, **args):
        return shell(exact.command({**self.args, **args}), self.root, 5)

    def rejected(self, message, **args):
        before = self.file.read_bytes()
        code, output = self.edit(**args)
        self.assertNotEqual(code, 0)
        self.assertIn(message, output)
        self.assertEqual(self.file.read_bytes(), before)
        self.assertLess(len(output), 300)

    def test_strict_arguments(self):
        invalid = [None, [], {}, {"path": "x", "old": "a"}]
        for path in (0, "", "/x", "./x", "a//b", "a/../b", "x/"):
            invalid.append(dict(self.args, path=path))
        for extra in ({"extra": 0}, {"all": 1}, {"all": "true"}, {"new": None}, {"old": ""},
                      {"new": "two"}, {"old": "a\0"}, {"new": "\ud800"},
                      {"new": "x" * 96001}, {"new": "\n" * 50000}):
            invalid.append({**self.args, **extra})
        for args in invalid:
            with self.assertRaises(ValueError):
                exact.command(args)

    def test_nested_literal_atomic_edit(self):
        folder = self.root / "folder"
        folder.mkdir()
        target = folder / "a ' $(touch oops)"
        target.write_bytes(b"one\r\ntwo\r\nend")
        target.chmod(0o751)
        replacement = "é\nPY\n$(touch oops)\n'\"\\"
        with target.open("rb") as before:
            code, output = self.edit(path=str(target.relative_to(self.root)), new=replacement)
            self.assertEqual(code, 0, output)
            self.assertEqual(before.read(), b"one\r\ntwo\r\nend")
        self.assertEqual(target.read_bytes(), b"one\r\n" + replacement.encode() + b"\r\nend")
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o751)
        self.assertIn("line 2", output)
        self.assertIn("- 'two'", output)
        self.assertIn("+ ", output)
        self.assertEqual(list(folder.iterdir()), [target])
        self.assertFalse((self.root / "oops").exists())

    def test_multiple_matches(self):
        self.file.write_bytes(b"ab ab abc")
        self.rejected("multiple", old="ab")
        code, output = self.edit(old="ab", new="", all=True)
        self.assertEqual(code, 0, output)
        self.assertIn("Replaced 3", output)
        self.assertEqual(self.file.read_bytes(), b"  c")
        for text in (b"ababa", b"aba ababa"):
            self.file.write_bytes(text)
            self.rejected("overlapping", old="aba", all=True)
        self.rejected("no exact match", old="ABC")

    def test_links_and_non_files(self):
        (self.root / "link").symlink_to(self.file)
        (self.root / "folder").symlink_to(self.root)
        os.mkfifo(self.root / "pipe")
        for path in ("link", "folder/file", "pipe", "missing"):
            self.rejected("edit:", path=path)
        os.link(self.file, self.root / "alias")
        self.rejected("links")

    def test_invalid_text_and_size(self):
        for data, reason in [(b"\x00two", "NUL"), (b"\xfftwo", "UTF-8"),
                             (b"two" + b"x" * (1 << 20), "file exceeds")]:
            self.file.write_bytes(data)
            self.rejected(reason)
        self.file.write_bytes(b"two" * 10000)
        self.rejected("result exceeds", all=True, new="é" * 60)
        code, output = self.edit(all=True, new=".")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.file.read_bytes(), b"." * 10000)
        code, output = self.edit(old="." * 10000, new="." * 9999 + "x" * 50000)
        self.assertEqual(code, 0, output)
        self.assertIn("xxx", output)
        self.assertLess(len(output), 500)


if __name__ == "__main__":
    unittest.main()
