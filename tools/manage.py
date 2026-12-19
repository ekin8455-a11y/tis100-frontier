import argparse
import json
import subprocess
import tempfile
from pathlib import Path

from .board import refresh
from .catalog import PUZZLES, ROOT
from .pages import render
from .sim import build, measure
from .storage import load, save
from .upstream import URL, sync


def reverify(board, puzzle=None):
    build()
    for e in board["entries"]:
        if not e["file"] or "disqualified" in e or (puzzle and e["puzzle"] != puzzle):
            continue
        result = measure(ROOT / e["file"], e["puzzle"])
        if result:
            e.update(result)
        else:
            e["disqualified"] = (
                "Failed fixed tests or strict parsing during reverification"
            )
    refresh(board)


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="cmd", required=True)
    for name in ("render", "reverify", "sync"):
        commands.add_parser(name)
    dq = commands.add_parser("disqualify")
    dq.add_argument("id", type=int)
    dq.add_argument("reason")
    reg = commands.add_parser("regression")
    reg.add_argument("puzzle", choices=PUZZLES)
    reg.add_argument("seed", type=int)
    args = parser.parse_args()
    if args.cmd == "regression":
        if PUZZLES[args.puzzle].get("fixed_output"):
            parser.error("Cannot add a Regression Seed to a Fixed-Output Puzzle")
        if not 1000 <= args.seed < 2**32:
            parser.error("Invalid seed: expected 1000 through 4294967295")
    board, saves = load()
    if args.cmd == "render":
        render(board)
        return
    if args.cmd == "sync":
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "upstream"
            subprocess.run(
                ["git", "clone", "--quiet", "--no-checkout", URL, repo], check=True
            )
            build()
            sync(board, saves, repo, Path(tmp))
    elif args.cmd == "disqualify":
        e = next(e for e in board["entries"] if e["id"] == args.id)
        if not args.reason.strip():
            parser.error("Give a reason")
        e["disqualified"] = args.reason
        refresh(board)
    elif args.cmd == "regression":
        file = ROOT / "regressions.json"
        suite = json.loads(file.read_text())
        seeds = suite.setdefault(args.puzzle, [])
        if args.seed in seeds:
            parser.error("Duplicate seed")
        seeds.append(args.seed)
        file.write_text(json.dumps(suite, indent=2) + "\n")
        reverify(board, args.puzzle)
    else:
        reverify(board)
    save(board, saves)


if __name__ == "__main__":
    main()
