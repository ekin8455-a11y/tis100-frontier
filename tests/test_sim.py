import subprocess
import unittest

from tools.sim import ROOT, parse_score, simulator_command


class Score(unittest.TestCase):
    def test_achievement_is_not_a_category(self):
        self.assertEqual(parse_score("155/7/61/ah"), ([155, 7, 61], "h"))

    def test_verify_file(self):
        from pathlib import Path

        from tools.sim import measure

        file = next(Path("tests/fixtures").glob("*.84-5-9.txt"))
        result = measure(file, "10981")
        self.assertEqual(result["score"], [84, 5, 9])
        self.assertGreaterEqual(result["receipt"]["passed"], 6000)

    def test_simulator_runs_custom_puzzle(self):
        fixtures = ROOT / "tests/fixtures"
        result = subprocess.run(
            simulator_command(
                fixtures / "echo.txt", "-r", "0", spec=fixtures / "1.lua"
            ),
            capture_output=True,
            text=True,
            timeout=10,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("score: 7/1/1", result.stdout)
