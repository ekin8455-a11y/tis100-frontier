import hashlib
import json
import os
import re
import secrets
import subprocess
import sys

from .catalog import PUZZLES, ROOT

PIN = (ROOT / "simulator.sha").read_text().strip()
BIN = ROOT / ".cache" / PIN / "build/TIS-100-CXX"
MAX_SIZE = 65536


def parse_score(value):
    cycles, nodes, instructions, *flags = value.split("/")
    return [int(cycles), int(nodes), int(instructions)], "".join(flags).replace(
        "a", ""
    ) or "normal"


def build():
    subprocess.run(["sh", ROOT / "tools/build.sh"], stdout=sys.stderr, check=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def simulator_command(file, *args, spec=None):
    command = [str(BIN)]
    target = file.resolve()
    if os.getenv("FRONTIER_SANDBOX") == "1":
        command = [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--pids-limit=32",
            "--memory=512m",
            "--user=65534:65534",
            "-v",
            f"{BIN}:/sim:ro",
            "-v",
            f"{target}:/save.txt:ro",
        ]
        if spec is not None:
            mounted_spec = f"/specs/{spec.name}"
            command.extend(["-v", f"{spec.resolve()}:{mounted_spec}:ro"])
            spec = mounted_spec
        command.extend(["ubuntu:24.04", "/sim"])
        target = "/save.txt"
    if spec is not None:
        command.extend(["-L", spec])
    return [*command, *args, target]


def measure(file, puzzle, fixed=False):
    if file.stat().st_size > MAX_SIZE:
        raise ValueError("Save exceeds 64 KiB")
    metadata = PUZZLES[puzzle]
    spec = ROOT / metadata["spec"] if "spec" in metadata else None
    level = [] if spec else ["-l", puzzle]
    extra = json.loads((ROOT / "regressions.json").read_text()).get(puzzle, [])
    ranges = []
    args = ["-r", "0"]
    if not fixed and not metadata.get("fixed_output"):
        start = 1000 + secrets.randbelow(2**31 - 6000)
        ranges = ["0..999", f"{start}..{start + 4999}", *map(str, extra)]
        args = ["--seeds", ",".join(ranges)]
    result = subprocess.run(
        simulator_command(
            file,
            *level,
            "-j",
            "1",
            "--info",
            "-S",
            "--limit",
            "150000",
            "--total-limit",
            "1000000000",
            *args,
            spec=spec,
        ),
        capture_output=True,
        timeout=600,
    )
    if result.returncode in (1, 2):
        return None
    result.check_returncode()
    out = result.stdout.decode(errors="replace")
    match = re.search(
        r"^score: (\d+/\d+/\d+(?:/[ach]+)?)(?: PR: [\d.]+% \((\d+)/(\d+)\))?$",
        out,
        re.M,
    )
    if not match:
        raise RuntimeError("Unexpected simulator response")
    score, category = parse_score(match[1])
    passed, ran = int(match[2] or 0), int(match[3] or 0)
    if ranges and (
        not ran or (not metadata.get("skips_invalid_seeds") and ran != 6000 + len(extra))
    ):
        raise RuntimeError("Incomplete verification")
    failed = re.search(
        rb"Random test failed for seed: (\d+)", result.stderr + result.stdout
    )
    receipt = dict(
        simulator=PIN,
        ranges=ranges,
        regression=digest(json.dumps(extra).encode()),
        passed=passed,
        ran=ran,
        first_failure=int(failed[1]) if failed else None,
    )
    if spec:
        receipt["spec"] = digest(spec.read_bytes())
    return dict(
        puzzle=puzzle,
        score=score,
        category=category,
        sha256=digest(file.read_bytes()),
        receipt=receipt,
    )
