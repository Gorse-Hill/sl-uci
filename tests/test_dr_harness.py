"""Runs the duplicate-resolution harness (DR-01 to DR-15) as part of the suite."""
import os
import subprocess
import sys
import tempfile
import json
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestDRHarness(unittest.TestCase):
    def test_all_fifteen_scenarios_pass(self):
        out = tempfile.mkdtemp()
        p = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "dr", "harness.py"), "--out", out, "--seeds", "11"],
                           capture_output=True, text=True, cwd=ROOT)
        data = json.load(open(os.path.join(out, "dr_results.json")))
        failed = [r["id"] for r in data["results"] if r["result"] != "PASS"]
        self.assertEqual(failed, [], p.stdout[-800:])
        self.assertEqual(len(data["results"]), 15)


if __name__ == "__main__":
    unittest.main()
