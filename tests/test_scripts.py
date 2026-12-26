"""The helper scripts must refuse a badly pasted key without echoing it."""

import os
import pathlib
import subprocess
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
BAD_KEYS = {"curly quotes": "\u201cfake-key-value\u201d", "line break": "fake-key\nvalue"}


class BadKeyTest(unittest.TestCase):
    def test_scripts_explain_a_badly_pasted_key_without_printing_it(self):
        for script in ("check_key.py", "smoke_live.py"):
            for label, key in BAD_KEYS.items():
                with self.subTest(script=script, key=label):
                    done = subprocess.run(
                        [sys.executable, "-B", str(ROOT / "scripts" / script)],
                        env={**os.environ, "SARVAM_API_KEY": key},
                        capture_output=True,
                        encoding="utf-8",
                        errors="replace",
                        timeout=30,
                    )
                    output = done.stdout + done.stderr

                    self.assertEqual(done.returncode, 2, output)
                    self.assertIn("Paste it again", output)
                    self.assertNotIn("Traceback", output)
                    self.assertNotIn("fake-key", output)
