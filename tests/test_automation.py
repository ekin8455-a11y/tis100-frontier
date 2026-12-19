import base64
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import automation
from tools.catalog import ROOT
from tools.submission import LICENSE


class Landing(unittest.TestCase):
    def test_verified_commit_and_closure(self):
        data = (ROOT / "tests/fixtures/10981.84-5-9.txt").read_bytes()
        calls = []

        def github(endpoint, method="GET", **fields):
            if method != "GET":
                calls.append((endpoint, fields))
                return
            if endpoint == "pulls/1":
                return dict(
                    state="open",
                    base={"ref": "main"},
                    head={"sha": "head"},
                    body=LICENSE.replace("[ ]", "[x]") + "\nCredits: Pat",
                    user=dict(login="tester", id=1),
                    changed_files=1,
                )
            if endpoint.startswith("pulls/1/files"):
                return [
                    dict(
                        filename="submissions/solution.txt", status="added", sha="blob"
                    )
                ]
            if endpoint.startswith("git/trees/"):
                return dict(
                    truncated=False,
                    tree=[
                        dict(
                            path="submissions/solution.txt",
                            mode="100644",
                            sha="blob",
                            size=len(data),
                        )
                    ],
                )
            if endpoint == "git/blobs/blob":
                return dict(content=base64.b64encode(data))
            raise AssertionError(endpoint)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(automation, "gh", github),
        ):
            root = Path(tmp) / "repo"
            root.mkdir()
            output = Path(tmp) / "output"

            def git(*args):
                return subprocess.check_output(
                    ["git", *args], cwd=root, text=True
                ).strip()

            git("init", "-q", "-b", "main")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.invalid")
            git("init", "-q", "--bare", "../remote")
            git("remote", "add", "origin", "../remote")
            shutil.copytree(ROOT / "docs", root / "docs")
            board = json.loads((ROOT / "leaderboard.json").read_text())
            board["entries"] = []
            (root / "leaderboard.json").write_text(json.dumps(board))
            git("add", "-A")
            git("commit", "-qm", "test: initialize empty board")
            with patch.dict(os.environ, GITHUB_OUTPUT=str(output)):
                automation.inspect(1)
            verified = output.read_text().split("=", 1)[1]
            with (
                patch.dict(os.environ, VERIFIED=verified),
                patch("tools.pages.ROOT", root),
                patch("tools.storage.ROOT", root),
                patch("tools.storage.MANIFEST", root / "leaderboard.json"),
            ):
                from contextlib import chdir

                with chdir(root):
                    automation.land(1)
            self.assertEqual(git("rev-parse", "origin/main"), git("rev-parse", "HEAD"))
            landed = json.loads(git("show", "origin/main:leaderboard.json"))
            self.assertEqual(landed["schema_version"], 3)
            self.assertEqual(landed["upstream"], board["upstream"])
            entry = landed["entries"][0]
            self.assertEqual((root / entry["file"]).read_bytes(), data)
            self.assertEqual(entry["credits"], "Pat")
            self.assertEqual(entry["source"]["submitter"], "tester")
            self.assertNotIn("Co-authored-by", git("log", "-1", "--format=%B"))
            self.assertEqual(calls[-1], ("pulls/1", dict(state="closed")))
