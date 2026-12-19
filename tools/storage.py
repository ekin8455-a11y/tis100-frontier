import json

from .catalog import ROOT
from .pages import render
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


def save(board, saves):
    paths = {}
    for e in board["entries"]:
        if e["file"]:
            data = saves[e["sha256"]]
            if digest(data) != e["sha256"]:
                raise ValueError("Invalid hash")
            paths[ROOT / e["file"]] = data
    if MANIFEST.exists():
        for old in manifest()["entries"]:
            if old["file"] and ROOT / old["file"] not in paths:
                (ROOT / old["file"]).unlink()
    for file, data in paths.items():
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(data)
    MANIFEST.write_text(json.dumps(board, indent=2, ensure_ascii=False) + "\n")
    render(board)
