import io
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from tools.manage import main


class Regression(unittest.TestCase):
    def assert_rejected_before_loading(self, puzzle, seed, message):
        with (
            patch.object(sys, "argv", ["manage", "regression", puzzle, str(seed)]),
            patch.object(
                Path, "read_text", side_effect=AssertionError("unexpected read")
            ),
            redirect_stderr(io.StringIO()) as error,
        ):
            with self.assertRaises(SystemExit) as raised:
                main()
            self.assertEqual(raised.exception.code, 2)
            self.assertIn(message, error.getvalue())

    def test_fixed_output_puzzles_reject_regression_seeds(self):
        for puzzle in (
            "50370",
            "51781",
            "NEXUS.11.711.2",
            "NEXUS.12.534.4",
            "SPEC65521532",
        ):
            with self.subTest(puzzle=puzzle):
                self.assert_rejected_before_loading(puzzle, 1234, "Fixed-Output Puzzle")

    def test_out_of_range_seeds_are_rejected(self):
        for seed in (999, 2**32):
            with self.subTest(seed=seed):
                self.assert_rejected_before_loading("10981", seed, "Invalid seed")
