import os
import subprocess
import unittest
from unittest.mock import patch

from tools.sim import ROOT, measure, parse_score, simulator_command


class Score(unittest.TestCase):
    def test_achievement_is_not_a_category(self):
        self.assertEqual(parse_score("155/7/61/ah"), ([155, 7, 61], "h"))

    def test_verify_file(self):
        from pathlib import Path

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

    def test_fixed_output_puzzles_only_run_fixed_tests(self):
        for puzzle, score in (
            ("NEXUS.11.711.2", "2876-2-27"),
            ("NEXUS.12.534.4", "2289-2-17"),
            ("SPEC65521532", "1296-5-39"),
        ):
            with self.subTest(puzzle=puzzle):
                file = ROOT / f"tests/fixtures/{puzzle}.{score}.txt"
                receipt = measure(file, puzzle)["receipt"]
                self.assertEqual(receipt["ranges"], [])
                self.assertEqual(receipt["ran"], 0)

    def test_sandbox_mounts_numeric_lua_spec_read_only(self):
        file = ROOT / "tests/fixtures/SPEC26159035.177-6-43.txt"
        spec = ROOT / "specs/tournament-2018/26159035.lua"
        with (
            patch.dict(os.environ, FRONTIER_SANDBOX="1"),
            patch("subprocess.run") as run,
        ):
            run.return_value.returncode = 1
            measure(file, "SPEC26159035", fixed=True)
        command = run.call_args.args[0]
        self.assertEqual(command[:2], ["docker", "run"])
        self.assertIn(f"{spec}:/specs/26159035.lua:ro", command)
        self.assertEqual(command[command.index("-L") + 1], "/specs/26159035.lua")
        self.assertNotIn("-l", command)

    def test_exposure_mask_viewer_skips_invalid_seeds(self):
        file = next((ROOT / "solutions/52544").glob("*.txt"))
        with patch("secrets.randbelow", return_value=0):
            receipt = measure(file, "52544")["receipt"]
        self.assertEqual(receipt["ranges"][:2], ["0..999", "1000..5999"])
        # Of seeds 0 through 5999, 47 are invalid. Later Regression Seeds may be too.
        self.assertGreaterEqual(receipt["ran"], 5953)
        self.assertLessEqual(receipt["ran"], 5953 + len(receipt["ranges"][2:]))
