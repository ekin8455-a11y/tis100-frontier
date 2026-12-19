import re
import subprocess

from .board import accept
from .catalog import PUZZLE_SETS
from .sim import MAX_SIZE, digest, measure, parse_score

URL = "https://github.com/zachtronics-leaderboards/tis100-leaderboard"


def attribution(credits):
    result = dict(credits=credits)
    if re.search(r"\b(astra|gemini|sol|neon)\b", credits, re.I):
        result["method"] = "ai"
    return result


def sync(board, saves, repo, work, verify=measure):
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args])

    revision = git("rev-parse", "HEAD").decode().strip()
    previous = board.get("upstream", {}).get("trees", {})
    trees = {}
    candidates = []
    for puzzle_set in PUZZLE_SETS:
        directory = puzzle_set.get("upstream")
        if not directory:
            continue
        tree = git("rev-parse", f"{revision}:{directory}").decode().strip()
        trees[directory] = tree
        old = previous.get(directory)
        if tree == old:
            continue
        for p, raw, credits, name, data in changed_rows(git, puzzle_set, old, tree):
            if data is None:
                score, category = parse_score(raw)
                entry = dict(
                    puzzle=p, score=score, category=category, sha256=None, receipt=None
                )
            else:
                file = work / name
                file.write_bytes(data)
                entry = verify(file, p)
                if not entry:
                    continue
                saves[digest(data)] = data
            entry.update(
                attribution(credits), source=dict(revision=revision, upstream_score=raw)
            )
            candidates.append(entry)
    if trees != previous:
        accept(board, candidates)
        board["upstream"] = {"revision": revision, "trees": trees}


def changed_rows(git, puzzle_set, old, tree):
    changed = None
    if old:
        changed = set(
            git("diff", "--no-renames", "--name-only", old, tree).decode().splitlines()
        )
    for puzzle in puzzle_set["puzzles"]:
        p = puzzle["id"]
        scores = f"{p}/solutions.psv"
        if changed is not None and not any(
            path.startswith(p + "/") for path in changed
        ):
            continue
        for line in git("show", f"{tree}:{scores}").decode().splitlines():
            raw, credits, *_ = line.split("|")
            if (
                not re.fullmatch(r"\d+/\d+/\d+(?:/a?[ch]|/a)?", raw)
                or not credits.strip()
                or not credits.isprintable()
            ):
                raise ValueError("Invalid upstream row")
            name = p + "." + raw.replace("/", "-") + ".txt"
            path = f"{p}/{name}"
            if changed is not None and path not in changed and scores not in changed:
                continue
            info = git("ls-tree", tree, "--", path)
            if not info:
                yield p, raw, credits, name, None
                continue
            if changed is not None and path not in changed:
                continue
            blob = f"{tree}:{path}"
            if (
                info.startswith(b"100644 blob")
                and int(git("cat-file", "-s", blob)) <= MAX_SIZE
            ):
                yield p, raw, credits, name, git("show", blob)
