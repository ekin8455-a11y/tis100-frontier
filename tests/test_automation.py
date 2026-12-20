import base64
from contextlib import chdir
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from tools import automation
from tools.catalog import ROOT
from tools.submission import LICENSE


def _read_outputs(path):
    return dict(line.split("=", 1) for line in path.read_text().splitlines() if "=" in line)


def _zip_verified(payload):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("verified.json", json.dumps(payload))
    return buf.getvalue()


def _init_repo(root):
    def git(*args):
        return subprocess.check_output(
            ["git", *args], cwd=root, text=True
        ).strip()

    git("init", "-q", "-b", "main")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    git("init", "-q", "--bare", "-b", "main", "../remote")
    git("remote", "add", "origin", "../remote")
    shutil.copytree(ROOT / "docs", root / "docs")
    board = json.loads((ROOT / "leaderboard.json").read_text())
    board["entries"] = []
    (root / "leaderboard.json").write_text(json.dumps(board))
    git("add", "-A")
    git("commit", "-qm", "test: initialize empty board")
    git("push", "-q", "origin", "HEAD:main")
    return git, board


class Landing(unittest.TestCase):
    def test_verified_commit_and_closure(self):
        data = (ROOT / "tests/fixtures/10981.84-5-9.txt").read_bytes()
        calls = []
        get_calls = []

        def github(endpoint, method="GET", **fields):
            if method != "GET":
                calls.append((endpoint, fields))
                return
            get_calls.append(endpoint)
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
            if endpoint == "git/trees/head:submissions":
                return dict(
                    truncated=False,
                    tree=[
                        dict(
                            path="solution.txt",
                            mode="100644",
                            type="blob",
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
            verified_file = Path(tmp) / "verified.json"
            git, board = _init_repo(root)

            with patch.dict(
                os.environ,
                GITHUB_OUTPUT=str(output),
                VERIFIED_FILE=str(verified_file),
            ):
                automation.inspect(1)
            outputs = _read_outputs(output)
            verified = outputs["verified"]
            self.assertEqual(outputs["has_results"], "true")
            self.assertEqual(json.loads(verified_file.read_text()), json.loads(verified))
            get_calls.clear()

            env = {k: v for k, v in os.environ.items() if k != "GITHUB_RUN_ID"}
            env["VERIFIED"] = verified
            with (
                patch.dict(os.environ, env, clear=True),
                patch("tools.pages.ROOT", root),
                patch("tools.storage.ROOT", root),
                patch("tools.storage.MANIFEST", root / "leaderboard.json"),
            ):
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
            self.assertEqual(get_calls.count("git/trees/head:submissions"), 1)
            self.assertEqual(get_calls.count("git/blobs/blob"), 1)

    def test_batch_drain_handles_realistic_fork_runs_and_ignores_untrusted_artifacts(
        self,
    ):
        data_a = (ROOT / "tests/fixtures/10981.84-5-9.txt").read_bytes()
        data_b = (ROOT / "tests/fixtures/42656.155-7-61-h.txt").read_bytes()
        prs = {
            10: dict(
                state="open",
                base={"ref": "main"},
                head={"sha": "head10"},
                body=LICENSE.replace("[ ]", "[x]") + "\nCredits: Alice",
                user=dict(login="alice"),
                changed_files=1,
                blob="blob10",
                data=data_a,
            ),
            11: dict(
                state="open",
                base={"ref": "main"},
                head={"sha": "head11"},
                body=LICENSE.replace("[ ]", "[x]") + "\nCredits: Bob",
                user=dict(login="bob"),
                changed_files=1,
                blob="blob11",
                data=data_b,
            ),
            12: dict(
                state="open",
                base={"ref": "main"},
                head={"sha": "head12"},
                body=LICENSE.replace("[ ]", "[x]") + "\nCredits: Eve",
                user=dict(login="eve"),
                changed_files=1,
                blob="blob12",
                data=data_a,
            ),
        }
        artifacts_zip = {}
        calls = []

        def github(endpoint, method="GET", **fields):
            if method != "GET":
                calls.append((endpoint, method, fields))
                if endpoint.startswith("pulls/") and fields.get("state") == "closed":
                    prs[int(endpoint.split("/")[1])]["state"] = "closed"
                return
            if endpoint.startswith("pulls?state=open&base=main"):
                return [
                    {"number": n, "head": p["head"], "body": p["body"]}
                    for n, p in prs.items()
                    if p["state"] == "open"
                ]
            if endpoint == "actions/runs/500":
                return {"workflow_id": 77, "repository": {"id": 999}}
            if endpoint.startswith(
                "actions/workflows/77/runs?event=pull_request_target"
            ):
                # Realistic GitHub shape: head_branch is the PR branch and
                # head_repository is the contributor's fork, NOT main/base repo.
                return {
                    "workflow_runs": [
                        {
                            "id": 501,
                            "event": "pull_request_target",
                            "head_branch": "submit/fork-branch-11",
                            "head_sha": "head11",
                            "head_repository": {"full_name": "bob/tis100-frontier"},
                            "repository": {"id": 999, "full_name": automation.REPO},
                            "conclusion": None,
                        }
                    ]
                }
            if endpoint.startswith("actions/artifacts?per_page=100"):
                tag11 = automation.digest(prs[11]["body"].encode())[:16]
                tag12 = automation.digest(prs[12]["body"].encode())[:16]
                return {
                    "artifacts": [
                        {
                            "id": 9001,
                            "name": f"verified-pr-11-{tag11}-501",
                            "expired": False,
                            "workflow_run": {
                                "id": 501,
                                "head_branch": "submit/fork-branch-11",
                                "head_sha": "head11",
                                "repository_id": 999,
                            },
                        },
                        # Forged artifact from an untrusted workflow run
                        {
                            "id": 9002,
                            "name": f"verified-pr-12-{tag12}-999",
                            "expired": False,
                            "workflow_run": {
                                "id": 999,
                                "head_branch": "submit/evil",
                                "head_sha": "head12",
                                "repository_id": 999,
                            },
                        },
                    ]
                }
            for n, p in prs.items():
                if endpoint == f"pulls/{n}":
                    return {
                        k: p[k]
                        for k in ("state", "base", "head", "body", "user", "changed_files")
                    }
                if endpoint == f"pulls/{n}/files?per_page=100":
                    return [
                        dict(filename="submissions/solution.txt", status="added", sha=p["blob"])
                    ]
                if endpoint == f"git/trees/{p['head']['sha']}:submissions":
                    return dict(
                        truncated=False,
                        tree=[
                            dict(
                                path="solution.txt",
                                mode="100644",
                                type="blob",
                                sha=p["blob"],
                                size=len(p["data"]),
                            )
                        ],
                    )
                if endpoint == f"git/blobs/{p['blob']}":
                    return dict(content=base64.b64encode(p["data"]))
            raise AssertionError(endpoint)

        def download(endpoint, max_bytes=automation.MAX_ARTIFACT_BYTES):
            return artifacts_zip[endpoint]

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(automation, "gh", github),
            patch.object(automation, "gh_download", download),
        ):
            root = Path(tmp) / "repo"
            root.mkdir()
            git, _ = _init_repo(root)

            out10 = Path(tmp) / "out10"
            out11 = Path(tmp) / "out11"
            with patch.dict(os.environ, GITHUB_OUTPUT=str(out10)):
                automation.inspect(10)
            with patch.dict(os.environ, GITHUB_OUTPUT=str(out11)):
                automation.inspect(11)
            v10 = json.loads(_read_outputs(out10)["verified"])
            v11 = json.loads(_read_outputs(out11)["verified"])
            artifacts_zip["actions/artifacts/9001/zip"] = _zip_verified(v11)
            artifacts_zip["actions/artifacts/9002/zip"] = _zip_verified(dict(v10, pr=12))

            with (
                patch.dict(
                    os.environ,
                    VERIFIED=json.dumps(v10),
                    GITHUB_RUN_ID="500",
                ),
                patch("tools.pages.ROOT", root),
                patch("tools.storage.ROOT", root),
                patch("tools.storage.MANIFEST", root / "leaderboard.json"),
            ):
                with chdir(root):
                    automation.land(10)

            self.assertEqual(git("rev-parse", "origin/main"), git("rev-parse", "HEAD"))
            log = git("log", "--format=%s", "-n", "2").splitlines()
            self.assertEqual(
                log, ["feat: accept submission #11", "feat: accept submission #10"]
            )
            self.assertEqual(prs[10]["state"], "closed")
            self.assertEqual(prs[11]["state"], "closed")
            self.assertEqual(prs[12]["state"], "open")
            self.assertFalse(any("12" in ep for ep, _, _ in calls))

    def test_open_error_pr_deduplicates_only_bot_comments(self):
        comments = []

        def github(endpoint, method="GET", **fields):
            if endpoint == "pulls/5" and method == "GET":
                return dict(
                    state="open",
                    base={"ref": "main"},
                    head={"sha": "badhead"},
                    body="Credits: Pat",
                    user=dict(login="tester"),
                    changed_files=1,
                )
            if endpoint == "pulls/5/files?per_page=100":
                return [dict(filename="submissions/solution.txt", status="added", sha="b")]
            if endpoint.startswith("issues/5/comments") and method == "GET":
                return list(comments)
            if endpoint == "issues/5/comments" and method == "POST":
                comments.append(
                    {"user": {"login": automation.BOT_LOGIN}, "body": fields["body"]}
                )
                return
            raise AssertionError((endpoint, method))

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(automation, "gh", github),
        ):
            root = Path(tmp) / "repo"
            root.mkdir()
            _init_repo(root)
            out = Path(tmp) / "out"
            verified_file = Path(tmp) / "verified.json"
            with patch.dict(
                os.environ,
                GITHUB_OUTPUT=str(out),
                VERIFIED_FILE=str(verified_file),
            ):
                automation.inspect(5)
            outputs = _read_outputs(out)
            self.assertEqual(outputs["has_results"], "false")
            self.assertFalse(verified_file.exists())
            verified = outputs["verified"]
            payload = json.loads(verified)
            # A non-bot user attempting to spoof the marker must NOT suppress bot feedback.
            spoofed_marker = (
                f"<!-- frontier-checked:{payload['snapshot']['head']}:"
                f"{payload['snapshot']['body']}:{payload['inputs']} -->"
            )
            comments.append({"user": {"login": "attacker"}, "body": spoofed_marker})

            env = {k: v for k, v in os.environ.items() if k != "GITHUB_RUN_ID"}
            env["VERIFIED"] = verified
            with (
                patch.dict(os.environ, env, clear=True),
                patch("tools.pages.ROOT", root),
                patch("tools.storage.ROOT", root),
                patch("tools.storage.MANIFEST", root / "leaderboard.json"),
            ):
                with chdir(root):
                    automation.land(5)
                    automation.land(5)
            bot_comments = [
                c for c in comments if c["user"]["login"] == automation.BOT_LOGIN
            ]
            self.assertEqual(len(bot_comments), 1)
            self.assertIn("Check the MIT license box.", bot_comments[0]["body"])
            self.assertIn(spoofed_marker, bot_comments[0]["body"])

    def test_post_push_finalization_failure_recovers_idempotently(self):
        data = (ROOT / "tests/fixtures/10981.84-5-9.txt").read_bytes()
        pr_state = {"state": "open"}
        comments = []
        labels = []
        fail_comment_once = {"fail": True}

        def github(endpoint, method="GET", **fields):
            if endpoint == "pulls/1" and method == "GET":
                return dict(
                    state=pr_state["state"],
                    base={"ref": "main"},
                    head={"sha": "head"},
                    body=LICENSE.replace("[ ]", "[x]") + "\nCredits: Pat",
                    user=dict(login="tester"),
                    changed_files=1,
                )
            if endpoint == "pulls/1/files?per_page=100":
                return [dict(filename="submissions/solution.txt", status="added", sha="blob")]
            if endpoint == "git/trees/head:submissions":
                return dict(
                    truncated=False,
                    tree=[
                        dict(
                            path="solution.txt",
                            mode="100644",
                            type="blob",
                            sha="blob",
                            size=len(data),
                        )
                    ],
                )
            if endpoint == "git/blobs/blob":
                return dict(content=base64.b64encode(data))
            if endpoint == "issues/1/labels" and method == "POST":
                labels.extend(fields["labels"])
                return
            if endpoint.startswith("issues/1/comments") and method == "GET":
                return list(comments)
            if endpoint == "issues/1/comments" and method == "POST":
                if fail_comment_once["fail"]:
                    fail_comment_once["fail"] = False
                    raise automation.GitHubError(502, "bad gateway")
                comments.append(
                    {"user": {"login": automation.BOT_LOGIN}, "body": fields["body"]}
                )
                return
            if endpoint == "pulls/1" and method == "PATCH":
                pr_state["state"] = fields["state"]
                return
            raise AssertionError((endpoint, method))

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(automation, "gh", github),
        ):
            root = Path(tmp) / "repo"
            root.mkdir()
            git, _ = _init_repo(root)
            out = Path(tmp) / "out"
            with patch.dict(os.environ, GITHUB_OUTPUT=str(out)):
                automation.inspect(1)
            verified = _read_outputs(out)["verified"]
            env = {k: v for k, v in os.environ.items() if k != "GITHUB_RUN_ID"}
            env["VERIFIED"] = verified
            with (
                patch.dict(os.environ, env, clear=True),
                patch("tools.pages.ROOT", root),
                patch("tools.storage.ROOT", root),
                patch("tools.storage.MANIFEST", root / "leaderboard.json"),
            ):
                with chdir(root):
                    with self.assertRaises(automation.GitHubError):
                        automation.land(1)
                    pushed_sha = git("rev-parse", "origin/main")
                    # Recovery run must recognize entry already landed, not reject it.
                    automation.land(1)
            self.assertEqual(git("rev-parse", "origin/main"), pushed_sha)
            self.assertEqual(pr_state["state"], "closed")
            self.assertEqual(len(comments), 1)
            self.assertIn(f"Accepted in {automation.URL}/commit/{pushed_sha}", comments[0]["body"])
            self.assertNotIn("Rejected", comments[0]["body"])

    def test_inputs_change_on_push_conflict_aborts_follow_up_draining(self):
        data = (ROOT / "tests/fixtures/10981.84-5-9.txt").read_bytes()
        calls = []

        def github(endpoint, method="GET", **fields):
            if method != "GET":
                calls.append((endpoint, method, fields))
                return
            if endpoint == "pulls/1":
                return dict(
                    state="open",
                    base={"ref": "main"},
                    head={"sha": "head1"},
                    body=LICENSE.replace("[ ]", "[x]") + "\nCredits: Pat",
                    user=dict(login="tester"),
                    changed_files=1,
                )
            if endpoint.startswith("pulls/1/files"):
                return [dict(filename="submissions/solution.txt", status="added", sha="blob")]
            if endpoint == "git/trees/head1:submissions":
                return dict(
                    truncated=False,
                    tree=[dict(path="solution.txt", mode="100644", type="blob", sha="blob", size=len(data))],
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
            git, _ = _init_repo(root)
            out = Path(tmp) / "out"
            with patch.dict(os.environ, GITHUB_OUTPUT=str(out)):
                automation.inspect(1)
            v1 = json.loads(_read_outputs(out)["verified"])

            # Push a conflicting commit directly to remote so the first push fails.
            other = Path(tmp) / "other"
            subprocess.run(["git", "clone", "-q", str(Path(tmp) / "remote"), str(other)], check=True)
            subprocess.run(["git", "-C", str(other), "config", "user.name", "Maintainer"], check=True)
            subprocess.run(["git", "-C", str(other), "config", "user.email", "m@example.invalid"], check=True)
            (other / "note.txt").write_text("concurrent update\n")
            subprocess.run(["git", "-C", str(other), "add", "-A"], check=True)
            subprocess.run(["git", "-C", str(other), "commit", "-qm", "chore: update inputs"], check=True)
            subprocess.run(["git", "-C", str(other), "push", "-q", "origin", "HEAD:main"], check=True)

            hashes = iter([v1["inputs"], "changed-inputs-hash"])
            discover_calls = []

            def fake_discover(exclude, cache):
                discover_calls.append(set(exclude))
                return [], True

            with (
                patch.dict(os.environ, VERIFIED=json.dumps(v1), GITHUB_RUN_ID="500"),
                patch.object(automation, "inputs_hash", side_effect=lambda: next(hashes)),
                patch.object(automation, "_discover_drained", side_effect=fake_discover),
                patch("tools.pages.ROOT", root),
                patch("tools.storage.ROOT", root),
                patch("tools.storage.MANIFEST", root / "leaderboard.json"),
            ):
                with chdir(root):
                    automation.land(1)

            # Must abort immediately after detecting changed inputs: no follow-up drain,
            # no mutation API calls, and no commit pushed.
            self.assertEqual(len(discover_calls), 1)
            self.assertEqual(calls, [])

    def test_transient_error_on_triggering_pr_fails_publisher(self):
        data = (ROOT / "tests/fixtures/10981.84-5-9.txt").read_bytes()
        fail_reads = {"active": False}

        def github(endpoint, method="GET", **fields):
            if fail_reads["active"]:
                raise automation.GitHubError(503, "service unavailable")
            if endpoint == "pulls/1":
                return dict(
                    state="open",
                    base={"ref": "main"},
                    head={"sha": "head"},
                    body=LICENSE.replace("[ ]", "[x]") + "\nCredits: Pat",
                    user=dict(login="tester"),
                    changed_files=1,
                )
            if endpoint.startswith("pulls/1/files"):
                return [dict(filename="submissions/solution.txt", status="added", sha="blob")]
            if endpoint == "git/trees/head:submissions":
                return dict(
                    truncated=False,
                    tree=[dict(path="solution.txt", mode="100644", type="blob", sha="blob", size=len(data))],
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
            _init_repo(root)
            out = Path(tmp) / "out"
            with patch.dict(os.environ, GITHUB_OUTPUT=str(out)):
                automation.inspect(1)
            verified = _read_outputs(out)["verified"]
            fail_reads["active"] = True
            env = {k: v for k, v in os.environ.items() if k != "GITHUB_RUN_ID"}
            env["VERIFIED"] = verified
            with (
                patch.dict(os.environ, env, clear=True),
                patch("tools.pages.ROOT", root),
                patch("tools.storage.ROOT", root),
                patch("tools.storage.MANIFEST", root / "leaderboard.json"),
            ):
                with chdir(root):
                    with self.assertRaises(automation.GitHubError):
                        automation.land(1)

    def test_unrelated_open_pr_does_not_query_workflow_runs(self):
        seen = []

        def github(endpoint, method="GET", **fields):
            seen.append(endpoint)
            if endpoint.startswith("pulls?state=open&base=main"):
                return [{"number": 99, "head": {"sha": "unrelated"}}]
            if endpoint.startswith("actions/artifacts"):
                return {"artifacts": []}
            raise AssertionError(f"Unexpected API call: {endpoint}")

        with (
            patch.dict(os.environ, GITHUB_RUN_ID="500"),
            patch.object(automation, "gh", github),
        ):
            found, had_other = automation._discover_drained({10}, {})
        self.assertEqual(found, [])
        self.assertTrue(had_other)
        self.assertEqual(len(seen), 2)

    def test_rate_limit_delay_honors_required_wait_or_fails_cleanly(self):
        now = 1_700_000_000
        with patch.object(automation.time, "time", return_value=now):
            # 429 with exhausted primary quota reset 5 minutes away -> None.
            self.assertIsNone(
                automation._rate_limit_delay(
                    429,
                    {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(now + 300)},
                    b"",
                )
            )
            # Short Retry-After must NOT override a later exhausted-quota reset.
            self.assertEqual(
                automation._rate_limit_delay(
                    403,
                    {
                        "Retry-After": "10",
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(now + 100),
                    },
                    b"",
                ),
                101,
            )
            self.assertIsNone(
                automation._rate_limit_delay(
                    403,
                    {
                        "Retry-After": "10",
                        "X-RateLimit-Remaining": "0",
                        "X-RateLimit-Reset": str(now + 300),
                    },
                    b"",
                )
            )
            # Secondary limit with remaining primary quota ignores short primary reset.
            self.assertEqual(
                automation._rate_limit_delay(
                    429,
                    {"X-RateLimit-Remaining": "500", "X-RateLimit-Reset": str(now + 6)},
                    b"secondary rate limit",
                ),
                60,
            )
            # Retry-After > cap -> None (never sleep less than requested).
            self.assertIsNone(
                automation._rate_limit_delay(429, {"Retry-After": "180"}, b"")
            )
            # Retry-After within cap -> exact requested delay.
            self.assertEqual(
                automation._rate_limit_delay(429, {"Retry-After": "12"}, b""), 12
            )
            # Headerless secondary rate limit -> >= 60s per GitHub guidance.
            self.assertEqual(
                automation._rate_limit_delay(
                    403, {}, b"You have exceeded a secondary rate limit"
                ),
                60,
            )
            # Non-rate-limit 403 -> None (do not retry).
            self.assertIsNone(
                automation._rate_limit_delay(403, {}, b"Resource not accessible")
            )

    def test_malformed_blob_responses_fail_triggering_pr_instead_of_swallowing(self):
        data = (ROOT / "tests/fixtures/10981.84-5-9.txt").read_bytes()
        bad_modes = [
            ("json", json.JSONDecodeError),
            ("utf8", UnicodeDecodeError),
            ("b64", ValueError),
        ]
        for mode, expected_exc in bad_modes:
            with self.subTest(mode=mode):
                corrupt = {"active": False}

                def github(endpoint, method="GET", **fields):
                    if endpoint == "pulls/1":
                        return dict(
                            state="open",
                            base={"ref": "main"},
                            head={"sha": "head"},
                            body=LICENSE.replace("[ ]", "[x]") + "\nCredits: Pat",
                            user=dict(login="tester"),
                            changed_files=1,
                        )
                    if endpoint.startswith("pulls/1/files"):
                        return [
                            dict(filename="submissions/solution.txt", status="added", sha="blob")
                        ]
                    if endpoint == "git/trees/head:submissions":
                        return dict(
                            truncated=False,
                            tree=[
                                dict(
                                    path="solution.txt",
                                    mode="100644",
                                    type="blob",
                                    sha="blob",
                                    size=len(data),
                                )
                            ],
                        )
                    if endpoint == "git/blobs/blob":
                        if corrupt["active"]:
                            if mode == "json":
                                raise json.JSONDecodeError("bad json", "{", 1)
                            if mode == "utf8":
                                b"\xff".decode("utf-8")
                            return dict(content="not!valid!base64***")
                        return dict(content=base64.b64encode(data))
                    raise AssertionError(endpoint)

                with (
                    tempfile.TemporaryDirectory() as tmp,
                    patch.object(automation, "gh", github),
                ):
                    root = Path(tmp) / "repo"
                    root.mkdir()
                    _init_repo(root)
                    out = Path(tmp) / "out"
                    with patch.dict(os.environ, GITHUB_OUTPUT=str(out)):
                        automation.inspect(1)
                    verified = _read_outputs(out)["verified"]
                    corrupt["active"] = True
                    env = {k: v for k, v in os.environ.items() if k != "GITHUB_RUN_ID"}
                    env["VERIFIED"] = verified
                    with (
                        patch.dict(os.environ, env, clear=True),
                        patch("tools.pages.ROOT", root),
                        patch("tools.storage.ROOT", root),
                        patch("tools.storage.MANIFEST", root / "leaderboard.json"),
                    ):
                        with chdir(root):
                            with self.assertRaises(expected_exc):
                                automation.land(1)

    def test_edited_pr_body_invalidates_stale_artifact_without_downloads(self):
        old_tag = automation.digest(b"valid body")[:16]
        seen = []

        def github(endpoint, method="GET", **fields):
            seen.append(endpoint)
            if endpoint.startswith("pulls?state=open&base=main"):
                return [{"number": 30, "head": {"sha": "head30"}, "body": "edited invalid body"}]
            if endpoint.startswith("actions/artifacts"):
                return {
                    "artifacts": [
                        {
                            "id": 2001,
                            "name": f"verified-pr-30-{old_tag}-801",
                            "expired": False,
                            "workflow_run": {
                                "id": 801,
                                "head_sha": "head30",
                                "repository_id": 999,
                            },
                        }
                    ]
                }
            raise AssertionError(f"Unexpected API call: {endpoint}")

        with (
            patch.dict(os.environ, GITHUB_RUN_ID="500"),
            patch.object(automation, "gh", github),
        ):
            found, _ = automation._discover_drained({10}, {})
        self.assertEqual(found, [])
        self.assertEqual(len(seen), 2)

    def test_discovery_falls_back_to_direct_run_lookup_beyond_first_page(self):
        payload_ok = {"pr": 21, "results": [{"puzzle": "10981"}]}
        tag21 = automation.digest(b"body21")[:16]
        tag22 = automation.digest(b"body22")[:16]

        def github(endpoint, method="GET", **fields):
            if endpoint.startswith("pulls?state=open&base=main"):
                return [
                    {"number": 21, "head": {"sha": "head21"}, "body": "body21"},
                    {"number": 22, "head": {"sha": "head22"}, "body": "body22"},
                ]
            if endpoint.startswith("actions/artifacts"):
                return {
                    "artifacts": [
                        {
                            "id": 1001,
                            "name": f"verified-pr-21-{tag21}-701",
                            "expired": False,
                            "workflow_run": {
                                "id": 701,
                                "head_sha": "head21",
                                "repository_id": 999,
                            },
                        },
                        {
                            "id": 1002,
                            "name": f"verified-pr-22-{tag22}-702",
                            "expired": False,
                            "workflow_run": {
                                "id": 702,
                                "head_sha": "head22",
                                "repository_id": 999,
                            },
                        },
                    ]
                }
            if endpoint == "actions/runs/500":
                return {"workflow_id": 77, "repository": {"id": 999}}
            if endpoint.startswith("actions/workflows/77/runs"):
                # Return a full page of 100 newer runs so 701/702 are beyond page 1
                # (simulating >100 or >1,000 runs in the retention window).
                return {
                    "workflow_runs": [
                        {
                            "id": 1000 + i,
                            "workflow_id": 77,
                            "event": "pull_request_target",
                            "head_sha": f"other{i}",
                            "repository": {"id": 999, "full_name": automation.REPO},
                            "conclusion": "success",
                        }
                        for i in range(100)
                    ]
                }
            if endpoint == "actions/runs/701":
                return {
                    "id": 701,
                    "workflow_id": 77,
                    "event": "pull_request_target",
                    "head_sha": "head21",
                    "repository": {"id": 999, "full_name": automation.REPO},
                    "conclusion": "success",
                }
            if endpoint == "actions/runs/702":
                # Different workflow (e.g. ci.yml) must be rejected.
                return {
                    "id": 702,
                    "workflow_id": 88,
                    "event": "pull_request",
                    "head_sha": "head22",
                    "repository": {"id": 999, "full_name": automation.REPO},
                    "conclusion": "success",
                }
            raise AssertionError(endpoint)

        with (
            patch.dict(os.environ, GITHUB_RUN_ID="500"),
            patch.object(automation, "gh", github),
            patch.object(
                automation, "gh_download", return_value=_zip_verified(payload_ok)
            ),
        ):
            found, _ = automation._discover_drained({10}, {})
        self.assertEqual([(p, pl["pr"]) for p, pl, _ in found], [(21, 21)])

    def test_recovery_without_matching_commit_never_attributes_unrelated_head(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(automation, "gh", return_value=[]),
        ):
            root = Path(tmp) / "repo"
            root.mkdir()
            _init_repo(root)
            with chdir(root):
                sha = automation._find_landed_commit(
                    999, [{"file": "solutions/10981/10981.84-5-9.txt"}]
                )
            self.assertIsNone(sha)
