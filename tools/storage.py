import json

from .catalog import ROOT
from .pages import expected_pages, render
from .sim import digest

MANIFEST = ROOT / "leaderboard.json"


def manifest():
    return json.loads(MANIFEST.read_text())


def load():
    board = manifest()
    saves = {}
    for e in board["entries"]:
        if e["file"]:
            data = (ROOT / e["file"]).read_bytes()
            if digest(data) != e["sha256"]:
                raise ValueError(e["file"])
            saves[e["sha256"]] = data
    return board, saves


def verify_inventory(board=None):
    board = manifest() if board is None else board
    for e in board["entries"]:
        if e["file"]:
            data = (ROOT / e["file"]).read_bytes()
            if digest(data) != e["sha256"]:
                raise ValueError(e["file"])
    return board


def _affected_puzzles(old_board, board):
    old_by_id = {e["id"]: e for e in old_board["entries"]}
    new_by_id = {e["id"]: e for e in board["entries"]}
    changed_ids = {
        eid
        for eid in old_by_id.keys() | new_by_id.keys()
        if old_by_id.get(eid) != new_by_id.get(eid)
    }
    affected = {
        entry["puzzle"]
        for eid in changed_ids
        for entry in (old_by_id.get(eid), new_by_id.get(eid))
        if entry
    }
    linked_changed = {
        eid
        for eid in changed_ids
        if (old_by_id.get(eid) or {}).get("file")
        != (new_by_id.get(eid) or {}).get("file")
        or (old_by_id.get(eid) or {}).get("score")
        != (new_by_id.get(eid) or {}).get("score")
    }
    if linked_changed:
        for e in board["entries"]:
            if e["active"] and any(
                isinstance(ref, int) and ref in linked_changed
                for ref in e.get("based_on", ())
            ):
                affected.add(e["puzzle"])
    return affected


def save(board, saves=None):
    saves = {} if saves is None else saves
    old_board = manifest() if MANIFEST.exists() else None
    old_by_path = {}
    old_by_sha = {}
    if old_board is not None:
        for old in old_board["entries"]:
            if old["file"]:
                old_by_path[old["file"]] = old["sha256"]
                old_by_sha.setdefault(old["sha256"], old["file"])

    new_by_path = {}
    for e in board["entries"]:
        if e["file"]:
            if e["file"] in new_by_path and new_by_path[e["file"]] != e["sha256"]:
                raise ValueError("Conflicting save path")
            new_by_path[e["file"]] = e["sha256"]

    to_write = {}
    for rel, sha in new_by_path.items():
        dest = ROOT / rel
        if old_by_path.get(rel) == sha and dest.is_file():
            continue
        if sha in saves:
            data = saves[sha]
        elif sha in old_by_sha:
            data = (ROOT / old_by_sha[sha]).read_bytes()
        else:
            raise KeyError(sha)
        if digest(data) != sha:
            raise ValueError("Invalid hash")
        to_write[dest] = data

    for old_rel in old_by_path:
        if old_rel not in new_by_path:
            (ROOT / old_rel).unlink(missing_ok=True)
    for dest, data in to_write.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)

    MANIFEST.write_text(json.dumps(board, indent=2, ensure_ascii=False) + "\n")
    complete = old_board is not None and all(
        (ROOT / page).is_file() for page in expected_pages()
    )
    puzzles = _affected_puzzles(old_board, board) if complete else None
    render(board, puzzles=puzzles)
