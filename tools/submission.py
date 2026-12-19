import re

from .catalog import ROOT
from .credits import attribution

LICENSE = (ROOT / ".github/pull_request_template.md").read_text().splitlines()[0]


def metadata(body, entries):
    fields = {}
    confirmed = False
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        if line == "---":
            break
        if (
            line in (LICENSE.replace("[ ]", "[x]"), LICENSE.replace("[ ]", "[X]"))
            and not confirmed
        ):
            confirmed = True
            continue
        key, sep, value = line.partition(":")
        key = key.lower()
        value = value.strip()
        if (
            not sep
            or key not in ("credits", "method", "model", "based on", "ancestry")
            or key in fields
        ):
            raise ValueError("Unexpected or duplicate field. Use the PR template.")
        limit = {"credits": 500, "based on": 500, "ancestry": 200}.get(key, 100)
        if not value.isprintable() or len(value) > limit:
            raise ValueError("Invalid or oversized " + key)
        fields[key] = value
    if not confirmed:
        raise ValueError("Check the MIT license box.")
    if fields.get("method") not in (None, "", "human", "ai", "hybrid", "other"):
        raise ValueError("Use human, ai, hybrid or other for Method.")
    return attribution({k: v for k, v in fields.items() if v}, entries)


def submission_file(files):
    if (
        len(files) != 1
        or files[0]["status"] != "added"
        or not re.fullmatch(
            r"submissions/[A-Za-z0-9][A-Za-z0-9._-]{0,119}\.txt", files[0]["filename"]
        )
    ):
        raise ValueError(
            "Add exactly one .txt save under submissions/ and change nothing else."
        )
    return files[0]
