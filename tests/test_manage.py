import io
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from tools.manage import main


class Regression(unittest.TestCase):
    def test_fixed_output_puzzles_reject_regression_seeds(self):
        for puzzle in (
            "50370",
            "51781",
            "NEXUS.11.711.2",
            "NEXUS.12.534.4",
            "SPEC65521532",
        ):
            with (
                self.subTest(puzzle=puzzle),
                patch.object(sys, "argv", ["manage", "regression", puzzle, "1234"]),
                patch.object(
                    Path, "write_text", side_effect=AssertionError("unexpected write")
                ),
                redirect_stderr(io.StringIO()) as error,
            ):
                with self.assertRaises(SystemExit) as raised:
                    main()
                self.assertEqual(raised.exception.code, 2)
                self.assertIn("Fixed-Output Puzzle", error.getvalue())
