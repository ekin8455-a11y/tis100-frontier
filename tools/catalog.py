import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUZZLE_SETS = json.loads((ROOT / "puzzles.json").read_text())
PUZZLES = {p["id"]: p for puzzle_set in PUZZLE_SETS for p in puzzle_set["puzzles"]}
SEGMENT_MAP = next(s for s in PUZZLE_SETS if s["slug"] == "segment-map")
