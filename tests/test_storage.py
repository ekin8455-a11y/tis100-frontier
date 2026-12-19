import hashlib
import unittest

from tools.board import frontier
from tools.catalog import PUZZLES, PUZZLE_SETS, ROOT
from tools.storage import load


class Inventory(unittest.TestCase):
    def test_manifest(self):
        board, saves = load()
        active = [e for e in board["entries"] if e["active"]]
        self.assertEqual(frontier(board["entries"]), active)
        ids = {e["puzzle"] for e in active}
        self.assertLessEqual(ids, PUZZLES.keys())
        for puzzle_set in PUZZLE_SETS:
            if "upstream" in puzzle_set:
                self.assertIn(puzzle_set["upstream"], board["upstream"]["trees"])
                self.assertLessEqual({p["id"] for p in puzzle_set["puzzles"]}, ids)
        self.assertEqual(
            len({e["file"] for e in board["entries"] if e["file"]}),
            sum(bool(e["file"]) for e in board["entries"]),
        )
        for e in board["entries"]:
            self.assertEqual(bool(e["file"]), bool(e["receipt"]))
            if e["file"]:
                self.assertIn(e["sha256"], saves)

    def test_active_receipts_match_catalog(self):
        board, _ = load()
        hashes = {
            p: hashlib.sha256((ROOT / puzzle["spec"]).read_bytes()).hexdigest()
            for p, puzzle in PUZZLES.items()
            if "spec" in puzzle
        }
        for e in board["entries"]:
            if not e["active"] or not e["file"]:
                continue
            with self.subTest(entry=e["id"]):
                p = e["puzzle"]
                receipt = e["receipt"]
                self.assertEqual(receipt.get("spec"), hashes.get(p))
                if PUZZLES[p].get("fixed_output"):
                    self.assertEqual(receipt["ran"], 0)
                    self.assertEqual(receipt["ranges"], [])

    def test_credit_schema(self):
        board, _ = load()
        self.assertEqual(board["schema_version"], 3)
        self.assertNotIn("tree", board["upstream"])
        for e in board["entries"]:
            self.assertTrue(e["credits"].strip())
            self.assertNotIn("author", e)
            if "pr" in e["source"]:
                self.assertTrue(e["source"]["submitter"])
            if "upstream_score" in e["source"]:
                self.assertNotIn("method", e)
            for ref in e.get("based_on", []):
                if isinstance(ref, int):
                    self.assertLess(ref, e["id"])
                    self.assertGreater(ref, 0)
