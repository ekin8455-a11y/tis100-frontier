import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.catalog import ROOT
from tools.pages import render


class Pages(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(ROOT / "docs", self.root / "docs")
        self.enterContext(patch("tools.pages.ROOT", self.root))

    def read(self, path):
        return (self.root / path).read_text()

    def test_summary_navigation_and_relative_save_links(self):
        save = "solutions/NEXUS.00.526.6/NEXUS.00.526.6.123-4-56-c.txt"
        row = {
            "id": 1,
            "active": True,
            "puzzle": "NEXUS.00.526.6",
            "category": "c",
            "score": [123, 4, 56],
            "credits": "Pat",
            "file": save,
            "source": {},
        }
        render({"entries": [row]})

        self.assertFalse((self.root / "tis-net").exists())
        self.assertFalse((self.root / "tournament-2018").exists())
        root = self.read("README.md")
        self.assertIn("[SIGNAL AMPLIFIER](puzzles/10981.md)", root)
        self.assertIn("[Cheat (/c) records](c.md) · [Hardcoded (/h) records](h.md)", root)
        self.assertNotIn("SEQUENCE MERGER", root)
        self.assertIn("[TIS-NET Directory](sets/tis-net/README.md)", root)
        self.assertIn("[Tournament 2018](sets/tournament-2018/README.md)", root)
        for page in ("README.md", "c.md", "h.md"):
            self.assertIn("SIGNAL AMPLIFIER", self.read(page))
            directory = self.read("sets/tis-net/" + page)
            self.assertIn(
                "[SEQUENCE MERGER](../../puzzles/NEXUS.00.526.6.md)", directory
            )
            self.assertIn("](../../README.md)", directory)
            self.assertIn("](../../sets/tournament-2018/README.md)", directory)
            self.assertEqual(f"](../../{save})" in directory, page == "c.md")
            tournament = self.read("sets/tournament-2018/" + page)
            self.assertIn("](../../sets/tis-net/README.md)", tournament)
            self.assertNotIn("SEQUENCE MERGER", tournament)
        for category in ("c", "h"):
            self.assertIn(f"]({category}.md)", self.read("sets/tis-net/README.md"))
        puzzle = self.read("puzzles/NEXUS.00.526.6.md")
        self.assertIn(
            "[Leaderboard](../README.md) · [TIS-NET Directory](../sets/tis-net/README.md)"
            " · [Scoring](../docs/scoring.md)",
            puzzle.splitlines(),
        )
        self.assertIn(f"](../{save})", puzzle)
        self.assertIn(
            "[Leaderboard](../README.md) · [Scoring](../docs/scoring.md)",
            self.read("puzzles/10981.md").splitlines(),
        )

    def test_tournament_titles_render_literally_in_round_order(self):
        render({"entries": []})
        title = r"ERROR: 8 \`+.$\_ - 79324720"
        table = self.read("sets/tournament-2018/README.md")
        self.assertIn(f"[{title}](../../puzzles/SPEC79324720.md)", table)
        self.assertLess(table.index("NUMERAL AMALGAMATOR"), table.index(title))
        self.assertIn(f"# SPEC79324720 {title}\n", self.read("puzzles/SPEC79324720.md"))
