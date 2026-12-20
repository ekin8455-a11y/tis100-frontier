import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.board import accept, frontier
from tools.catalog import PUZZLES, PUZZLE_SETS, ROOT
from tools.pages import render
from tools.sim import digest
from tools.storage import load, manifest, save, verify_inventory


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
        board = manifest()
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
        board = manifest()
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

    def test_incremental_save_moves_displaced_and_updates_based_on_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "docs", root / "docs")
            save_a = b"@0\nMOV UP, DOWN\n"
            save_b = b"@0\nMOV UP, ACC\nMOV ACC, DOWN\n"
            save_c = b"@0\nADD UP\n"
            sha_a, sha_b, sha_c = map(digest, (save_a, save_b, save_c))
            board = {"schema_version": 3, "upstream": {"revision": "", "trees": {}}, "entries": []}
            with (
                patch("tools.storage.ROOT", root),
                patch("tools.storage.MANIFEST", root / "leaderboard.json"),
                patch("tools.pages.ROOT", root),
            ):
                accept(
                    board,
                    [
                        dict(
                            puzzle="10981",
                            score=[100, 5, 10],
                            category="normal",
                            credits="A",
                            sha256=sha_a,
                            receipt={"ran": 0},
                            source={},
                        ),
                        dict(
                            puzzle="20176",
                            score=[200, 4, 12],
                            category="normal",
                            credits="B",
                            based_on=[1],
                            sha256=sha_b,
                            receipt={"ran": 0},
                            source={},
                        ),
                    ],
                )
                save(board, {sha_a: save_a, sha_b: save_b})
                untouched = root / "solutions/20176/20176.200-4-12.txt"
                untouched_page = root / "puzzles/00150.md"
                mtime_save = untouched.stat().st_mtime_ns
                mtime_page = untouched_page.stat().st_mtime_ns

                # Displace entry 1 on 10981 without loading existing saves into memory.
                accept(
                    board,
                    [
                        dict(
                            puzzle="10981",
                            score=[84, 5, 9],
                            category="normal",
                            credits="C",
                            sha256=sha_c,
                            receipt={"ran": 0},
                            source={},
                        )
                    ],
                )
                save(board, {sha_c: save_c})

                self.assertFalse((root / "solutions/10981/10981.100-5-10.txt").exists())
                self.assertEqual((root / "archive/1.txt").read_bytes(), save_a)
                self.assertEqual(
                    (root / "solutions/10981/10981.84-5-9.txt").read_bytes(), save_c
                )
                self.assertEqual(untouched.stat().st_mtime_ns, mtime_save)
                self.assertEqual(untouched_page.stat().st_mtime_ns, mtime_page)
                # Cross-puzzle based_on link to entry 1 must now point to archive/1.txt.
                self.assertIn("../archive/1.txt", (root / "puzzles/20176.md").read_text())

                # Verify incremental render matches a full render byte-for-byte.
                before = {
                    p.relative_to(root): p.read_text()
                    for p in root.rglob("*.md")
                    if p.parts[-2:] != ("docs", "overview.md")
                }
                render(board)
                after = {
                    p.relative_to(root): p.read_text()
                    for p in root.rglob("*.md")
                    if p.parts[-2:] != ("docs", "overview.md")
                }
                self.assertEqual(before, after)

                # Removing a generated page must trigger full regeneration on save().
                untouched_page.unlink()
                save(board, {})
                self.assertTrue(untouched_page.is_file())

                # Corrupted existing save must be rejected by verify_inventory().
                untouched.write_bytes(b"corrupted")
                with self.assertRaises(ValueError):
                    verify_inventory()
