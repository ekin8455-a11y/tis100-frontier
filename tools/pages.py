import html
import re
from collections import defaultdict
from math import prod
from pathlib import Path

from .board import CATEGORIES
from .catalog import PUZZLE_SETS, ROOT, SEGMENT_MAP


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


def summary(puzzles, entries, prefix):
    if isinstance(entries, dict):
        by_puzzle = entries
    else:
        by_puzzle = defaultdict(list)
        for e in entries:
            by_puzzle[e["puzzle"]].append(e)
    lines = ["| Puzzle | Cycles | Nodes | Instructions |", "|---|---|---|---|"]
    for puzzle in puzzles:
        p, name = puzzle["id"], puzzle["name"]
        rows = by_puzzle.get(p, ())
        cells = [f"[{escape(name)}]({prefix}puzzles/{p}.md)"]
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
            score = ref.rsplit(".", 2)[1].replace("-", "/")
            links.append(f"[{score}]({ref})")
    return "<br>".join(links)


def submitted_by(entry):
    source = entry["source"]
    if "pr" not in source:
        return ""
    url = f"https://github.com/gregbartell/tis100-frontier/pull/{source['pr']}"
    return f"[{escape(source['submitter'])}]({url})"


TITLES = {"normal": "Normal", "c": "Cheat (/c)", "h": "Hardcoded (/h)"}
PAGES = {"normal": "README.md", "c": "c.md", "h": "h.md"}


def summary_directory(puzzle_set):
    return Path() if puzzle_set == SEGMENT_MAP else Path("sets") / puzzle_set["slug"]


def expected_pages():
    pages = []
    for puzzle_set in PUZZLE_SETS:
        directory = summary_directory(puzzle_set)
        for page in PAGES.values():
            pages.append(directory / page)
        for puzzle in puzzle_set["puzzles"]:
            pages.append(Path("puzzles") / f"{puzzle['id']}.md")
    return pages


def set_link(puzzle_set, prefix):
    readme = summary_directory(puzzle_set) / PAGES["normal"]
    return f"[{puzzle_set['name']}]({prefix}{readme})"


def write_if_changed(path, content):
    if path.is_file() and path.read_text() == content:
        return
    path.write_text(content)


def render_summaries(puzzle_set, by_category):
    relative = summary_directory(puzzle_set)
    prefix = "../" * len(relative.parts)
    directory = ROOT / relative
    directory.mkdir(parents=True, exist_ok=True)
    navigation = " · ".join(
        set_link(other, prefix) if other != puzzle_set else f"**{other['name']}**"
        for other in PUZZLE_SETS
    )
    for category, by_puzzle in by_category.items():
        categories = " · ".join(
            f"[{TITLES[cat]} records]({page})"
            for cat, page in PAGES.items()
            if cat != category
        )
        table = summary(puzzle_set["puzzles"], by_puzzle, prefix)
        if directory == ROOT and category == "normal":
            template = (ROOT / "docs/overview.md").read_text()
            content = (
                template.replace("<!-- sets -->", navigation)
                .replace("<!-- categories -->", categories)
                .replace("<!-- scores -->", table)
            )
        else:
            content = (
                f"# {puzzle_set['name']} · {TITLES[category]} records\n\n"
                f"{navigation}\n\n{categories}\n\n{table}\n"
            )
        write_if_changed(directory / PAGES[category], content)


def render_puzzle(puzzle_set, puzzle, by_category, by_id):
    links = ["[Leaderboard](../README.md)"]
    if puzzle_set != SEGMENT_MAP:
        links.append(set_link(puzzle_set, "../"))
    links.append("[Scoring](../docs/scoring.md)")
    p, name = puzzle["id"], puzzle["name"]
    lines = [
        f"# {p} {escape(name)}" if p != name else f"# {escape(name)}",
        "",
        " · ".join(links),
    ]
    for cat, by_puzzle in by_category.items():
        rows = sorted(by_puzzle.get(p, ()), key=lambda e: e["score"])
        if not rows:
            continue
        lines.extend(
            [
                "",
                f"## {TITLES[cat]}",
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
    write_if_changed(ROOT / f"puzzles/{p}.md", "\n".join(lines) + "\n")


def render(board, puzzles=None):
    selected = None if puzzles is None else set(puzzles)
    if selected is not None and not selected:
        return
    by_id = {e["id"]: e for e in board["entries"]}
    by_category = {k: defaultdict(list) for k in CATEGORIES}
    for e in board["entries"]:
        if e["active"]:
            by_category[e["category"]][e["puzzle"]].append(e)
    (ROOT / "puzzles").mkdir(exist_ok=True)
    for puzzle_set in PUZZLE_SETS:
        targets = (
            puzzle_set["puzzles"]
            if selected is None
            else [p for p in puzzle_set["puzzles"] if p["id"] in selected]
        )
        if not targets:
            continue
        render_summaries(puzzle_set, by_category)
        for puzzle in targets:
            render_puzzle(puzzle_set, puzzle, by_category, by_id)
