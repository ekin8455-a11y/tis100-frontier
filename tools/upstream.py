import re
import subprocess

from .board import accept
from .catalog import SEGMENT_MAP
from .sim import MAX_SIZE, digest, measure, parse_score

MAP = SEGMENT_MAP["upstream"]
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
    tree = git("rev-parse", "HEAD:" + MAP).decode().strip()
    previous = board.get("upstream", {})
    if tree == previous.get("tree"):
        return
    changed = None
    if previous:
        changed = set(
            git("diff", "--name-only", previous["revision"], revision, "--", MAP)
            .decode()
            .splitlines()
        )
    candidates = []
    for puzzle in SEGMENT_MAP["puzzles"]:
        p = puzzle["id"]
        base = f"{MAP}/{p}/"
        for line in git("show", "HEAD:" + base + "solutions.psv").decode().splitlines():
            raw, credits, *_ = line.split("|")
            if (
                not re.fullmatch(r"\d+/\d+/\d+(?:/a?[ch]|/a)?", raw)
                or not credits.strip()
                or not credits.isprintable()
            ):
                raise ValueError("Invalid upstream row")
            name = p + "." + raw.replace("/", "-") + ".txt"
            path = base + name
            info = git("ls-tree", "HEAD", "--", path)
            if (
                changed is not None
                and path not in changed
                and (info or base + "solutions.psv" not in changed)
            ):
                continue
            score, category = parse_score(raw)
            if info:
                if (
                    not info.startswith(b"100644 blob")
                    or int(git("cat-file", "-s", "HEAD:" + path)) > MAX_SIZE
                ):
                    continue
                file = work / name
                data = git("show", "HEAD:" + path)
                file.write_bytes(data)
                entry = verify(file, p)
                if not entry:
                    continue
                saves[digest(data)] = data
            else:
                entry = dict(
                    puzzle=p, score=score, category=category, sha256=None, receipt=None
                )
            entry.update(
                attribution(credits), source=dict(revision=revision, upstream_score=raw)
            )
            candidates.append(entry)
    accept(board, candidates)
    board["upstream"] = dict(revision=revision, tree=tree)
