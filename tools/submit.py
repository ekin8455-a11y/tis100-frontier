import argparse
import os
import subprocess
import tempfile
from pathlib import Path

from .sim import MAX_SIZE, digest
from .storage import manifest
from .submission import metadata


def prepare(file, base):
    name = "submissions/solution.txt"
    with tempfile.TemporaryDirectory() as tmp:

        def git(*args, data=None):
            return (
                subprocess.check_output(
                    ["git", *args],
                    input=data,
                    env=dict(os.environ, GIT_INDEX_FILE=tmp + "/index"),
                )
                .decode()
                .strip()
            )

        git("read-tree", base)
        blob = git("hash-object", "-w", "--stdin", data=file.read_bytes())
        git("update-index", "--add", "--cacheinfo", f"100644,{blob},{name}")
        return git(
            "commit-tree",
            git("write-tree"),
            "-p",
            base,
            "-m",
            "feat: submit a TIS-100 solution",
        )


def main():
    parser = argparse.ArgumentParser(
        description="Preview one submission per .txt file. Run in a clone of your fork with a clean, current main checked out."
    )
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Push each branch to origin and open a PR against gregbartell/tis100-frontier.",
    )
    parser.add_argument(
        "--form",
        type=Path,
        help="Completed MIT-confirmed PR template shared by these saves. Required to publish.",
    )
    args = parser.parse_args()
    files = sorted(args.directory.glob("*.txt"))
    if not files or any(f.stat().st_size > MAX_SIZE for f in files):
        parser.error("Provide one or more saves of at most 64 KiB each.")
    if args.publish:
        if not args.form:
            parser.error("Supply --form to publish.")
        body = args.form.read_text()
        metadata(body, manifest()["entries"])
        owner = subprocess.check_output(
            ["gh", "api", "user", "--jq", ".login"], text=True
        ).strip()
    for file in files:
        branch = "submit/" + digest(file.read_bytes())[:16]
        print(file, branch, flush=True)
        if args.publish:
            commit = prepare(file, "HEAD")
            subprocess.run(
                ["git", "push", "origin", commit + ":refs/heads/" + branch], check=True
            )
            subprocess.run(
                [
                    "gh",
                    "pr",
                    "create",
                    "--repo",
                    "gregbartell/tis100-frontier",
                    "--base",
                    "main",
                    "--head",
                    owner + ":" + branch,
                    "--title",
                    "Submit: " + file.name,
                    "--body",
                    body,
                ],
                check=True,
            )


if __name__ == "__main__":
    main()
