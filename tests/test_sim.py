import os
import unittest
from unittest.mock import patch

from tools.catalog import PUZZLES, ROOT
from tools.sim import SANDBOX_IMAGE, measure, parse_score, probe_fixed
import tools.sim as sim_mod


class Score(unittest.TestCase):
    def test_achievement_is_not_a_category(self):
        self.assertEqual(parse_score("155/7/61/ah"), ([155, 7, 61], "h"))

    def test_verify_file(self):
        from pathlib import Path

        file = next(Path("tests/fixtures").glob("*.84-5-9.txt"))
        result = measure(file, "10981")
        self.assertEqual(result["score"], [84, 5, 9])
        self.assertGreaterEqual(result["receipt"]["passed"], 6000)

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
            patch.object(sim_mod, "_sandbox_image_ready", True),
            patch("subprocess.run") as run,
        ):
            run.return_value.returncode = 1
            measure(file, "SPEC26159035", fixed=True)
        command = run.call_args.args[0]
        self.assertEqual(command[:2], ["docker", "run"])
        self.assertIn(f"{spec}:/specs/26159035.lua:ro", command)
        self.assertIn(SANDBOX_IMAGE, command)
        self.assertEqual(command[command.index("-L") + 1], "/specs/26159035.lua")
        self.assertNotIn("-l", command)

    def test_sandbox_probe_fixed_uses_single_scratch_container(self):
        file = ROOT / "tests/fixtures/SPEC26159035.177-6-43.txt"
        stdout = "\n".join(
            f"{'OK' if p == 'SPEC26159035' else 'NO'}\t{p}" for p in PUZZLES
        ).encode()
        with (
            patch.dict(os.environ, FRONTIER_SANDBOX="1"),
            patch.object(sim_mod, "_sandbox_image_ready", True),
            patch("subprocess.run") as run,
        ):
            run.return_value.returncode = 0
            run.return_value.stdout = stdout
            run.return_value.stderr = b""
            matches = probe_fixed(file)
        self.assertEqual(matches, ["SPEC26159035"])
        self.assertEqual(run.call_count, 1)
        command = run.call_args.args[0]
        self.assertEqual(command[:2], ["docker", "run"])
        self.assertIn("-i", command)
        self.assertIn(f"{(ROOT / 'specs').resolve()}:/specs:ro", command)
        self.assertIn(SANDBOX_IMAGE, command)
        self.assertIn("/runner", command)
        payload = run.call_args.kwargs["input"].decode()
        self.assertIn("L\tSPEC26159035\t/specs/tournament-2018/26159035.lua", payload)
        self.assertIn("B\t10981", payload)

    def test_probe_fixed_rejects_duplicate_and_malformed_output(self):
        file = ROOT / "tests/fixtures/10981.84-5-9.txt"
        bad_outputs = [
            ("\n".join(f"NO\t{p}" for p in PUZZLES) + "\nOK\t10981\n").encode(),
            ("\n".join(f"NO\t{p}\textra" for p in PUZZLES)).encode(),
        ]
        for stdout in bad_outputs:
            with (
                patch.dict(os.environ, FRONTIER_SANDBOX="1"),
                patch.object(sim_mod, "_sandbox_image_ready", True),
                patch("subprocess.run") as run,
            ):
                run.return_value.returncode = 0
                run.return_value.stdout = stdout
                run.return_value.stderr = b""
                with self.assertRaises(RuntimeError):
                    probe_fixed(file)

    def test_exposure_mask_viewer_skips_invalid_seeds(self):
        file = next((ROOT / "solutions/52544").glob("*.txt"))
        with patch("secrets.randbelow", return_value=0):
            receipt = measure(file, "52544")["receipt"]
        self.assertEqual(receipt["ranges"][:2], ["0..999", "1000..5999"])
        # Of seeds 0 through 5999, 47 are invalid. Later Regression Seeds may be too.
        self.assertGreaterEqual(receipt["ran"], 5953)
        self.assertLessEqual(receipt["ran"], 5953 + len(receipt["ranges"][2:]))
