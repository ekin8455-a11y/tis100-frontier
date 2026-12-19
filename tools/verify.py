import argparse
import json
import sys
from pathlib import Path

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.board import accept, dominates
from tools.catalog import PUZZLES
from tools.sim import build, measure
from tools.storage import load


def probe(file):
    build()
    matches = [p for p in PUZZLES if measure(file, p, fixed=True)]
    return [measure(file, p) for p in matches]


def evaluate(board, results):
    active = [e for e in board["entries"] if e["active"]]
    accepted = accept(board, results)
    decisions = []
    for result in results:
        won = result in accepted
        rivals = [] if won else [e for e in active if dominates(e, result)]
        decisions.append(
            dict(
                result=result,
                accepted=won,
                dominated_by=[e["id"] for e in rivals],
                competitors=[
                    {key: e[key] for key in ("score", "file", "category")}
                    for e in rivals
                ],
            )
        )
    return decisions


def report(decisions, url=""):
    lines = []
    for item in decisions:
        e = item["result"]
        r = e["receipt"]
        outcome = "Qualifies" if item["accepted"] else "Rejected"
        lines.append(
            f"{outcome} · [{e['puzzle']}]({url}puzzles/{e['puzzle']}.md) · {'/'.join(map(str, e['score']))} · {e['category']}"
        )
        if r["ran"]:
            lines.append(
                f"Passed {r['passed']}/{r['ran']} random tests. Seeds {', '.join(r['ranges'])}."
            )
        if r["first_failure"] is not None:
            lines.append(f"First failing seed {r['first_failure']}.")
        if item["dominated_by"]:
            lines.append("Dominated or tied by")
            for number, other in zip(item["dominated_by"], item["competitors"]):
                score = "/".join(map(str, other["score"]))
                label = (
                    f"[{score}]({url}{other['file']})"
                    if other["file"]
                    else score + " (score only)"
                )
                lines.append(f"- {label} · {other['category']} · ID {number}")
        elif not item["accepted"]:
            lines.append("Previously disqualified.")
    return (
        "\n\n".join(lines)
        or "No puzzle passed fixed tests. Check syntax, layout and output."
    )


def main():
    parser = argparse.ArgumentParser(
        description="Preview a TIS-100 Frontier submission."
    )
    parser.add_argument("file", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    board, _ = load()
    decisions = evaluate(board, probe(args.file))
    print(json.dumps(decisions) if args.json else report(decisions))
    return 0 if any(item["accepted"] for item in decisions) else 1


if __name__ == "__main__":
    sys.exit(main())
