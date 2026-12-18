"""Tests for persistent --worker NDJSON RPC mode in dorwy.cli."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class TestCliWorkerMode(unittest.TestCase):
    def test_worker_handles_multiple_requests_on_single_process(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "library.db")
            with subprocess.Popen(
                [sys.executable, "-m", "dorwy.cli", "--worker"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                cwd=str(BACKEND_ROOT),
            ) as proc:
                assert proc.stdin is not None
                assert proc.stdout is not None
                assert proc.stderr is not None

                requests = [
                    {"id": 1, "command": "init_library", "args": {}, "db_path": db_path},
                    {"id": 2, "command": "set_setting", "args": {"key": "worker_test", "value": "warm"}, "db_path": db_path},
                    {"id": 3, "command": "get_setting", "args": {"key": "worker_test"}, "db_path": db_path},
                    {"id": 4, "command": "nonexistent_cmd", "args": {}, "db_path": db_path},
                    {"id": 5, "command": "get_version_info", "args": {}, "db_path": db_path},
                    {"id": 6, "command": "get_home_snapshot", "args": {"limit": 12}, "db_path": db_path},
                ]
                for req in requests:
                    proc.stdin.write(json.dumps(req) + "\n")
                proc.stdin.flush()
                proc.stdin.close()

                lines = [line.strip() for line in proc.stdout.readlines() if line.strip()]
                stderr_out = proc.stderr.read()
                proc.wait(timeout=10)

            self.assertEqual(proc.returncode, 0, stderr_out)
            self.assertEqual(len(lines), 6)

            responses = [json.loads(line) for line in lines]
            self.assertEqual([r["id"] for r in responses], [1, 2, 3, 4, 5, 6])
            self.assertTrue(responses[0]["ok"])
            self.assertTrue(responses[1]["ok"])
            self.assertTrue(responses[2]["ok"])
            self.assertEqual(responses[2]["data"], "warm")
            self.assertFalse(responses[3]["ok"])
            self.assertEqual(responses[3]["error_type"], "ValueError")
            self.assertTrue(responses[4]["ok"])
            self.assertTrue(responses[5]["ok"])
            snapshot = responses[5]["data"]
            for key in (
                "stats",
                "health",
                "continue_bookmarks",
                "pinned",
                "recently_added",
                "favorites",
                "anniversaries",
                "type_breakdown",
            ):
                self.assertIn(key, snapshot)


if __name__ == "__main__":
    unittest.main()
