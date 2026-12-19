import unittest

from tools.board import frontier
from tools.catalog import PUZZLES, SEGMENT_MAP
from tools.storage import load


class Inventory(unittest.TestCase):
    def test_manifest(self):
        board, saves = load()
        active = [e for e in board["entries"] if e["active"]]
        self.assertEqual(frontier(board["entries"]), active)
        ids = {e["puzzle"] for e in active}
        self.assertLessEqual({p["id"] for p in SEGMENT_MAP["puzzles"]}, ids)
        self.assertLessEqual(ids, PUZZLES.keys())
        self.assertEqual(
            len({e["file"] for e in board["entries"] if e["file"]}),
            sum(bool(e["file"]) for e in board["entries"]),
        )
        for e in board["entries"]:
            self.assertEqual(bool(e["file"]), bool(e["receipt"]))
            if e["file"]:
                self.assertIn(e["sha256"], saves)

    def test_credit_schema(self):
        board, _ = load()
        self.assertEqual(board["schema_version"], 3)
        self.assertIn("TIS_100_SEGMENT_MAP", board["upstream"]["trees"])
        self.assertNotIn("tree", board["upstream"])
        for e in board["entries"]:
            self.assertTrue(e["credits"].strip())
            self.assertNotIn("author", e)
            if "pr" in e["source"]:
                self.assertTrue(e["source"]["submitter"])
            for ref in e.get("based_on", []):
                if isinstance(ref, int):
                    self.assertLess(ref, e["id"])
                    self.assertGreater(ref, 0)
