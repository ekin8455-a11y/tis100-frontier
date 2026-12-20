import hashlib
import json
import os
import re
import secrets
import signal
import subprocess
import sys

from .catalog import PUZZLES, ROOT

PIN = (ROOT / "simulator.sha").read_text().strip()
BIN = ROOT / ".cache" / PIN / "build/TIS-100-CXX"
RUNNER = ROOT / ".cache/probe-runner"
SANDBOX_IMAGE = "tis100-frontier-sandbox:scratch"
MAX_SIZE = 65536
PROBE_WORKERS = min(os.cpu_count() or 4, 4)

_sandbox_image_ready = False


def parse_score(value):
    cycles, nodes, instructions, *flags = value.split("/")
    return [int(cycles), int(nodes), int(instructions)], "".join(flags).replace(
        "a", ""
    ) or "normal"


def build():
    subprocess.run(["sh", ROOT / "tools/build.sh"], stdout=sys.stderr, check=True)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def ensure_sandbox_image():
    global _sandbox_image_ready
    if _sandbox_image_ready:
        return
    inspect = subprocess.run(
        ["docker", "image", "inspect", SANDBOX_IMAGE],
        capture_output=True,
    )
    if inspect.returncode != 0:
        subprocess.run(
            ["docker", "import", "-", SANDBOX_IMAGE],
            input=b"\0" * 1024,
            capture_output=True,
            check=True,
        )
    _sandbox_image_ready = True


def _sandbox_prefix():
    return [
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
    ]


def simulator_command(file, *args, spec=None):
    command = [str(BIN)]
    target = file.resolve()
    if os.getenv("FRONTIER_SANDBOX") == "1":
        command = [
            *_sandbox_prefix(),
            "-v",
            f"{BIN}:/sim:ro",
            "-v",
            f"{target}:/save.txt:ro",
        ]
        if spec is not None:
            mounted_spec = f"/specs/{spec.name}"
            command.extend(["-v", f"{spec.resolve()}:{mounted_spec}:ro"])
            spec = mounted_spec
        command.extend([SANDBOX_IMAGE, "/sim"])
        target = "/save.txt"
    if spec is not None:
        command.extend(["-L", spec])
    return [*command, *args, target]


def probe_fixed(file):
    if file.stat().st_size > MAX_SIZE:
        raise ValueError("Save exceeds 64 KiB")
    sandboxed = os.getenv("FRONTIER_SANDBOX") == "1"
    specs_root = (ROOT / "specs").resolve()
    lines = []
    for puzzle, metadata in PUZZLES.items():
        if "spec" in metadata:
            spec_path = (ROOT / metadata["spec"]).resolve()
            rel = spec_path.relative_to(specs_root).as_posix()
            mounted = f"/specs/{rel}" if sandboxed else str(spec_path)
            lines.append(f"L\t{puzzle}\t{mounted}")
        else:
            lines.append(f"B\t{puzzle}")
    payload = ("\n".join(lines) + "\n").encode()
    if sandboxed:
        ensure_sandbox_image()
        command = [
            *_sandbox_prefix(),
            "-i",
            "-v",
            f"{BIN}:/sim:ro",
            "-v",
            f"{RUNNER}:/runner:ro",
            "-v",
            f"{file.resolve()}:/save.txt:ro",
            "-v",
            f"{specs_root}:/specs:ro",
            SANDBOX_IMAGE,
            "/runner",
            str(PROBE_WORKERS),
            "/sim",
            "/save.txt",
        ]
    else:
        command = [str(RUNNER), str(PROBE_WORKERS), str(BIN), str(file.resolve())]
    if sandboxed:
        result = subprocess.run(
            command,
            input=payload,
            capture_output=True,
            timeout=600,
        )
        returncode, stdout, stderr = result.returncode, result.stdout, result.stderr
    else:
        proc = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            start_new_session=True,
        )
        try:
            stdout, stderr = proc.communicate(payload, timeout=600)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.communicate()
            raise
        returncode = proc.returncode
    if returncode != 0:
        detail = (stderr or stdout).decode(errors="replace").strip()
        raise RuntimeError(f"Probe runner failed ({returncode}): {detail}")
    seen = set()
    matched = set()
    for line in stdout.decode(errors="replace").splitlines():
        parts = line.split("\t")
        if len(parts) != 2 or parts[0] not in ("OK", "NO") or parts[1] not in PUZZLES:
            raise RuntimeError(f"Unexpected probe runner output: {line!r}")
        if parts[1] in seen:
            raise RuntimeError(f"Duplicate probe runner output for {parts[1]!r}")
        seen.add(parts[1])
        if parts[0] == "OK":
            matched.add(parts[1])
    if seen != set(PUZZLES):
        raise RuntimeError("Incomplete probe runner output")
    return [p for p in PUZZLES if p in matched]


def measure(file, puzzle, fixed=False):
    if file.stat().st_size > MAX_SIZE:
        raise ValueError("Save exceeds 64 KiB")
    if os.getenv("FRONTIER_SANDBOX") == "1":
        ensure_sandbox_image()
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
