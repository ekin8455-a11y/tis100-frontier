import html
import re
from math import prod

from .board import CATEGORIES
from .catalog import ROOT, SEGMENT_MAP


def escape(text):
    return re.sub(r"([\\|\[\]*_`~])", r"\\\1", html.escape(text)).replace("@", "&#64;")


def link(e, prefix, axes):
    values = [f"**{n}**" if i in axes else str(n) for i, n in enumerate(e["score"])]
    label = "/".join(values) + " " + escape(e["credits"])
    if not e["file"]:
        return label + " (score only)"
    return f"[📄 {label}]({prefix}{e['file']})"


def highlights(rows, axis):
    if not rows:
        return []
    best = min(e["score"][axis] for e in rows)
    tied = [e for e in rows if e["score"][axis] == best]
    keys = [lambda e, i=i: e["score"][i] for i in range(3) if i != axis]
    keys.append(lambda e: prod(e["score"]))
    result = []
    for key in keys:
        winner = min(tied, key=key)
        if winner not in result:
            result.append(winner)
    return result


def summary(entries, prefix):
    lines = ["| Puzzle | Cycles | Nodes | Instructions |", "|---|---|---|---|"]
    for puzzle in SEGMENT_MAP["puzzles"]:
        p, name = puzzle["id"], puzzle["name"]
        rows = [e for e in entries if e["puzzle"] == p]
        cells = [f"[{name}]({prefix}puzzles/{p}.md)"]
        for i in range(3):
            cells.append("<br>".join(link(e, prefix, {i}) for e in highlights(rows, i)))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def base_links(entry, by_id):
    links = []
    for ref in entry.get("based_on", []):
        if isinstance(ref, int):
            base = by_id[ref]
            score = "/".join(map(str, base["score"]))
            if base["file"]:
                links.append(f"[{score}](../{base['file']})")
            else:
                links.append(f"{score} (score only)")
        else:
            score = ref.rsplit("/", 1)[1].split(".")[1].replace("-", "/")
            links.append(f"[{score}]({ref})")
    return "<br>".join(links)


def submitted_by(entry):
    source = entry["source"]
    if "pr" not in source:
        return ""
    url = f"https://github.com/gregbartell/tis100-frontier/pull/{source['pr']}"
    return f"[{escape(source['submitter'])}]({url})"


def render(board):
    by_id = {e["id"]: e for e in board["entries"]}
    active = [e for e in board["entries"] if e["active"]]
    groups = {k: [e for e in active if e["category"] == k] for k in CATEGORIES}
    titles = {"normal": "Normal", "c": "Cheat (/c)", "h": "Hardcoded (/h)"}
    for category, rows in groups.items():
        if category == "normal":
            template = (ROOT / "docs/overview.md").read_text()
            (ROOT / "README.md").write_text(
                template.replace("<!-- scores -->", summary(rows, ""))
            )
        else:
            (ROOT / f"{category}.md").write_text(
                f"# {titles[category]}\n\n[Leaderboard](README.md)\n\n"
                + summary(rows, "")
                + "\n"
            )
    (ROOT / "puzzles").mkdir(exist_ok=True)
    for puzzle in SEGMENT_MAP["puzzles"]:
        p, name = puzzle["id"], puzzle["name"]
        lines = [
            f"# {p} {name}" if p != name else "# UNKNOWN",
            "",
            "[Leaderboard](../README.md) · [Scoring](../docs/scoring.md)",
        ]
        for cat, entries in groups.items():
            rows = sorted(
                (e for e in entries if e["puzzle"] == p), key=lambda e: e["score"]
            )
            if not rows:
                continue
            lines.extend(
                [
                    "",
                    f"## {titles[cat]}",
                    "",
                    "| Cycles / nodes / instructions and credits | Method | Model | Based on | Ancestry | Submitted by | ID |",
                    "|---|---|---|---|---|---|---|",
                ]
            )
            minima = [min(e["score"][i] for e in rows) for i in range(3)]
            for e in rows:
                axes = {i for i, n in enumerate(e["score"]) if n == minima[i]}
                cells = [
                    link(e, "../", axes),
                    escape(e.get("method", "")),
                    escape(e.get("model", "")),
                    base_links(e, by_id),
                    escape(e.get("ancestry", "")),
                    submitted_by(e),
                    str(e["id"]),
                ]
                lines.append("| " + " | ".join(cells) + " |")
        (ROOT / f"puzzles/{p}.md").write_text("\n".join(lines) + "\n")
