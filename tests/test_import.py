import subprocess
import tempfile
import unittest
from pathlib import Path

from tools.catalog import PUZZLE_SETS, ROOT
from tools.upstream import sync


class Sync(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.repo = self.work / "upstream.git"
        self.source = self.work / "source"
        self.source.mkdir()
        subprocess.run(["git", "init", "--bare", "-q", self.repo], check=True)
        for puzzle_set in PUZZLE_SETS:
            if "upstream" not in puzzle_set:
                continue
            for puzzle in puzzle_set["puzzles"]:
                folder = self.source / puzzle_set["upstream"] / puzzle["id"]
                folder.mkdir(parents=True)
                (folder / "solutions.psv").touch()
        self.segment = self.source / "TIS_100_SEGMENT_MAP/10981"
        self.directory = self.source / "TIS_NET_DIRECTORY/NEXUS.07.050.0"
        self.tournament = self.source / "TOURNAMENT_2018/SPEC26159035"

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-C", self.repo, f"--work-tree={self.source}", *args], text=True
        ).strip()

    def commit(self):
        self.git("add", "-A")
        self.git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "Update upstream",
        )
        return self.git("rev-parse", "HEAD")

    def publish(self, folder, score, credits="Pat"):
        (folder / "solutions.psv").write_text(f"{score}|{credits}\n")
        name = f"{folder.name}.{score.replace('/', '-')}.txt"
        (folder / name).write_bytes((ROOT / "tests/fixtures" / name).read_bytes())

    def test_sync_preserves_credits_without_inferring_method(self):
        self.publish(self.segment, "84/5/9", credits="Astra-6.2")
        score_only_credits = [
            "Community (Sol 6.1)",
            "wincon (gemini-4-argon)",
            "A/Neon",
            "Bob/gpt-6-astra",
            "opus-5-5",
            "Solo",
        ]
        rows = [
            f"{100 + i}/{10 - i}/10|{credits}\n"
            for i, credits in enumerate(score_only_credits)
        ]
        (self.directory / "solutions.psv").write_text("".join(rows))
        self.commit()
        board = {"entries": []}
        saves = {}
        sync(board, saves, self.repo, self.work)
        self.assertEqual(
            [e["credits"] for e in board["entries"]],
            ["Astra-6.2", *score_only_credits],
        )
        for entry in board["entries"]:
            with self.subTest(credits=entry["credits"]):
                self.assertNotIn("method", entry)

    def test_new_sets_import_in_full_at_the_same_revision(self):
        self.publish(self.segment, "84/5/9")
        self.publish(self.directory, "336/11/65")
        self.publish(self.tournament, "177/6/43")
        revision = self.commit()
        trees = {
            "TIS_100_SEGMENT_MAP": self.git("rev-parse", "HEAD:TIS_100_SEGMENT_MAP")
        }
        board = {
            "entries": [],
            "upstream": {"revision": revision, "trees": trees},
        }
        saves = {}
        sync(board, saves, self.repo, self.work)
        self.assertEqual(
            [e["puzzle"] for e in board["entries"]], ["NEXUS.07.050.0", "SPEC26159035"]
        )
        self.assertEqual(len(saves), 2)
        self.assertEqual(board["upstream"]["revision"], revision)
        self.assertEqual(
            board["upstream"]["trees"],
            {
                name: self.git("rev-parse", "HEAD:" + name)
                for name in (
                    "TIS_100_SEGMENT_MAP",
                    "TIS_NET_DIRECTORY",
                    "TOURNAMENT_2018",
                )
            },
        )

    def test_incremental_sync_fills_only_frontier_placeholders(self):
        self.publish(self.tournament, "177/6/43")
        self.publish(self.segment, "84/5/9")
        board = {"entries": []}
        saves = {}
        self.commit()
        sync(board, saves, self.repo, self.work)

        (self.directory / "solutions.psv").write_text("336/11/65|Lee\n337/11/65|Pat\n")
        # A changed row alone must not trigger verification of an unchanged save.
        (self.segment / "solutions.psv").write_text("84/5/9|Sam\n")
        self.commit()
        sync(board, saves, self.repo, self.work, verify=self.fail_verification)
        self.assertEqual(len(board["entries"]), 3)
        placeholder = board["entries"][-1]
        self.assertEqual(placeholder["score"], [336, 11, 65])
        self.assertTrue(placeholder["active"])
        self.assertIsNone(placeholder["file"])

        name = "NEXUS.07.050.0.336-11-65.txt"
        (self.directory / name).write_bytes(
            (ROOT / "tests/fixtures" / name).read_bytes()
        )
        revision = self.commit()
        sync(board, saves, self.repo, self.work)
        self.assertFalse(placeholder["active"])
        self.assertEqual(
            board["entries"][-1]["file"], f"solutions/NEXUS.07.050.0/{name}"
        )
        self.assertEqual(board["upstream"]["revision"], revision)

        (self.source / "README.md").touch()
        self.commit()
        sync(board, saves, self.repo, self.work, verify=self.fail_verification)
        self.assertEqual(board["upstream"]["revision"], revision)

    def fail_verification(self, file, puzzle):
        self.fail(f"Unexpected verification of {file.name}")
