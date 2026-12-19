import re

from .catalog import PUZZLE_SETS
from .upstream import URL

UPSTREAM_PATHS = "|".join(
    re.escape(f"{puzzle_set['upstream']}/{p['id']}/{p['id']}")
    for puzzle_set in PUZZLE_SETS
    if "upstream" in puzzle_set
    for p in puzzle_set["puzzles"]
)
UPSTREAM_SAVE = re.compile(
    re.escape(URL)
    + r"/blob/[a-f0-9]{40}/"
    + f"(?:{UPSTREAM_PATHS})"
    + r"\.\d+-\d+-\d+(?:-[ach]+)?\.txt"
)


def model_name(name):
    match = re.fullmatch(r"gpt-(\d+(?:\.\d+)?)-(astra|sol|neon)", name, re.I)
    if match:
        return f"{match[2].title()} {match[1]}"
    return name


def credit_key(name):
    key = model_name(name).casefold()
    return re.sub(r"^(astra|sol|neon|gemini)-(?=\d)", r"\1 ", key)


def attribution(fields, entries):
    names = {}
    bases = []
    by_id = {entry["id"]: entry for entry in entries}

    def add(text):
        for name in text.split("/"):
            name = name.strip()
            if name:
                names.setdefault(credit_key(name), name)

    if not fields.get("credits") and not fields.get("model"):
        raise ValueError(
            "Supply Credits or Model. The submitter is recorded separately."
        )

    for raw in fields.pop("based on", "").split(","):
        ref = raw.strip()
        if not ref:
            continue
        if ref.isascii() and ref.isdigit() and int(ref) in by_id:
            ref = int(ref)
            add(by_id[ref]["credits"])
        elif not UPSTREAM_SAVE.fullmatch(ref):
            raise ValueError(
                "Based on requires existing entry IDs or pinned upstream save links."
            )
        if ref not in bases:
            bases.append(ref)

    add(fields.get("credits", ""))
    if fields.get("model"):
        add(model_name(fields["model"]))
    if not names:
        raise ValueError("Credits must include a name.")
    fields["credits"] = " / ".join(names.values())
    if bases:
        fields["based_on"] = bases
    return fields
