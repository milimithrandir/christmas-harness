"""Exercise the actual zipapp with scripted loopback replies and disposable inputs."""
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

from build import build
from test_actions import call
from test_christmas import response


class PackagedCLI(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)

    def play(self, replies, flags=()):
        requests = []

        class FakeModel(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                if self.path != "/chat/completions" or len(requests) >= len(replies):
                    self.send_error(400)
                    return
                result = json.dumps(replies[len(requests)]).encode()
                requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(result)

        app = self.root / "agent.pyz"
        build(app)
        (self.root / "value").write_text("wrong")
        with HTTPServer(("127.0.0.1", 0), FakeModel) as server:
            thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            thread.start()
            try:
                result = subprocess.run(
                    [sys.executable, "-I", str(app), "--isolated", "--model", "mock",
                     "--base-url", f"http://127.0.0.1:{server.server_port}", "--trace", "trace.json",
                     "--turns", str(len(replies)), "--seconds", "20", *flags, "Fix the result"],
                    cwd=self.root, env={"PATH": os.environ["PATH"], "HOME": str(self.root)},
                    capture_output=True, timeout=25)
            finally:
                server.shutdown()
                thread.join()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["status"], "finished")
        self.assertEqual(len(requests), len(replies))
        trace = json.loads((self.root / "trace.json").read_text())
        self.assertEqual(trace["final_metrics"]["total_completion_tokens"], 7 * len(replies))
        return requests

    def test_default_is_shell_only(self):
        requests = self.play([response("echo right > value"), response(text="done")])
        self.assertEqual([x["function"]["name"] for x in requests[0]["tools"]], ["shell"])

    def test_explicit_checks_and_edit(self):
        check = call("check", command="grep -qx right value | cat")
        requests = self.play([check, call("edit", path="value", old="wrong", new="right"),
                              check, response(text="corrected")], ["--verify", "--edit"])
        self.assertIn("exit=1", requests[1]["messages"][-1]["content"])
        self.assertIn("+ 'right'", requests[2]["messages"][-1]["content"])
        self.assertIn("Previous exit 1, current exit 0", requests[3]["messages"][-1]["content"])
        self.assertEqual((self.root / "value").read_bytes(), b"right")

    def test_find_caller_then_replay_failed_check_across_edit(self):
        (self.root / "library.py").write_text("def adjust(n): return n - 1\n")
        (self.root / "client.py").write_text(
            "from library import adjust\nassert adjust(3) == 4\n")
        requests = self.play([call("callers", symbol="adjust"),
                              call("check", command="python3 -B client.py | tail -1"),
                              call("edit", path="library.py", old="n - 1", new="n + 1"),
                              call("rerun_check", id=1), response(text="verified")],
                             ["--callers", "--verify", "--edit"])
        outputs = [req["messages"][-1]["content"] for req in requests[1:]]
        self.assertIn("client.py", outputs[0])
        self.assertIn("Failed check ID 1", outputs[1])
        self.assertIn("Previous exit 1, current exit 0", outputs[3])

    def test_service_after_agent_exit(self):
        source = """import socket
with socket.socket(socket.AF_UNIX) as s:
    s.bind("app.sock")
    s.listen()
    s.settimeout(8)
    c, _ = s.accept()
    with c:
        c.sendall(b"ok")
"""
        requests = self.play([call("start_service", argv=[sys.executable, "-IBS", "-c", source]),
                              response(text="started")], ["--services"])
        self.assertIn("Readiness unknown", requests[1]["messages"][-1]["content"])
        path = self.root / "app.sock"
        end = time.monotonic() + 3
        while not path.exists() and time.monotonic() < end:
            time.sleep(.01)
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(1)
            client.connect(str(path))
            self.assertEqual(client.recv(16), b"ok")
