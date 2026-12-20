import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import zipfile

from .catalog import ROOT
from .sim import MAX_SIZE, digest
from .storage import manifest, save, verify_inventory
from .submission import metadata, submission_file
from .verify import evaluate, probe, report

REPO = os.getenv("GITHUB_REPOSITORY", "gregbartell/tis100-frontier")
URL = "https://github.com/" + REPO
BOT_LOGIN = "github-actions[bot]"
PROTOCOL_VERSION = b"frontier-verify-v1"
ARTIFACT_NAME = re.compile(r"^verified-pr-(\d+)-([0-9a-f]{16})-(\d+)$")
MAX_ARTIFACT_BYTES = 1024 * 1024
MAX_RATE_LIMIT_SLEEP = 120
SECONDARY_RATE_LIMIT_MIN_SLEEP = 60
ARTIFACT_MAX_AGE_HOURS = 25

_thread_local = threading.local()


class GitHubError(RuntimeError):
    def __init__(self, status, message):
        super().__init__(f"GitHub API {status}: {message}")
        self.status = status


class InputsChanged(RuntimeError):
    pass


def _token():
    return os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")


def _connection():
    conn = getattr(_thread_local, "conn", None)
    if conn is None:
        conn = http.client.HTTPSConnection("api.github.com", timeout=30)
        _thread_local.conn = conn
    return conn


def _reset_connection():
    conn = getattr(_thread_local, "conn", None)
    if conn is not None:
        try:
            conn.close()
        except OSError:
            pass
        _thread_local.conn = None


def _rate_limit_delay(status, headers, body, attempt=0):
    if status not in (403, 429):
        return None
    lower = {k.lower(): v for k, v in headers.items()}
    waits = []
    retry_after = lower.get("retry-after")
    if retry_after and retry_after.isdigit():
        waits.append(int(retry_after))
    if lower.get("x-ratelimit-remaining") == "0":
        reset = lower.get("x-ratelimit-reset")
        if reset and reset.isdigit():
            waits.append(max(1, int(reset) - int(time.time()) + 1))
        else:
            waits.append(SECONDARY_RATE_LIMIT_MIN_SLEEP * (2**attempt))
    elif not waits and (status == 429 or b"rate limit" in body.lower()):
        waits.append(SECONDARY_RATE_LIMIT_MIN_SLEEP * (2**attempt))
    if not waits:
        return None
    delay = max(waits)
    if delay > MAX_RATE_LIMIT_SLEEP:
        return None
    return delay


def _api_request(method, path, payload=None, extra_headers=None, max_bytes=None):
    token = _token()
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "tis100-frontier",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    if payload is not None:
        headers["Content-Type"] = "application/json"
    if extra_headers:
        headers.update(extra_headers)
    transport_retries = 1 if method == "GET" else 0
    rate_attempt = 0
    while True:
        conn = _connection()
        try:
            conn.request(method, path, body=payload, headers=headers)
            resp = conn.getresponse()
            if max_bytes is None:
                body = resp.read()
            else:
                body = resp.read(max_bytes + 1)
                if len(body) > max_bytes:
                    _reset_connection()
                    raise RuntimeError("Response exceeds size limit")
            resp_headers = dict(resp.getheaders())
        except (http.client.HTTPException, OSError):
            _reset_connection()
            if transport_retries > 0:
                transport_retries -= 1
                continue
            raise

        delay = _rate_limit_delay(resp.status, resp_headers, body, rate_attempt)
        if delay is not None and rate_attempt < 3:
            rate_attempt += 1
            time.sleep(delay)
            continue
        if (
            method == "GET"
            and resp.status in (502, 503, 504)
            and transport_retries > 0
        ):
            transport_retries -= 1
            time.sleep(1)
            continue
        return resp.status, resp_headers, body


def gh(endpoint, method="GET", **data):
    if not _token():
        raw = subprocess.check_output(
            [
                "gh",
                "api",
                "-X",
                method,
                "repos/" + REPO + "/" + endpoint,
                "--input",
                "-",
            ],
            input=json.dumps(data).encode() if data else b"",
        )
        return json.loads(raw) if raw else None

    payload = json.dumps(data).encode() if data else None
    status, _, body = _api_request(method, f"/repos/{REPO}/{endpoint}", payload)
    if status < 200 or status >= 300:
        raise GitHubError(status, body.decode(errors="replace")[:500])
    if status == 204 or not body:
        return None
    return json.loads(body)


def gh_download(endpoint, max_bytes=MAX_ARTIFACT_BYTES):
    if not _token():
        with tempfile.TemporaryFile() as err_file:
            proc = subprocess.Popen(
                ["gh", "api", "repos/" + REPO + "/" + endpoint],
                stdout=subprocess.PIPE,
                stderr=err_file,
            )
            try:
                assert proc.stdout is not None
                raw = proc.stdout.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    proc.kill()
                    proc.wait()
                    raise RuntimeError("Artifact exceeds size limit")
                code = proc.wait()
                if code != 0:
                    err_file.seek(0)
                    raise RuntimeError(
                        err_file.read(4096).decode(errors="replace").strip()
                    )
                return raw
            except BaseException:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                raise

    status, headers, body = _api_request(
        "GET", f"/repos/{REPO}/{endpoint}", max_bytes=max_bytes
    )
    if status in (301, 302, 307, 308):
        location = headers.get("Location") or headers.get("location")
        if not location:
            raise GitHubError(status, "Missing redirect location")
        parsed = urllib.parse.urlsplit(location)
        if parsed.scheme != "https" or not parsed.netloc:
            raise RuntimeError("Unexpected artifact redirect URL")
        target = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        conn = http.client.HTTPSConnection(parsed.netloc, timeout=30)
        try:
            conn.request("GET", target, headers={"User-Agent": "tis100-frontier"})
            resp = conn.getresponse()
            if resp.status < 200 or resp.status >= 300:
                raise GitHubError(resp.status, resp.read(500).decode(errors="replace"))
            body = resp.read(max_bytes + 1)
            if len(body) > max_bytes:
                raise RuntimeError("Artifact exceeds size limit")
            return body
        finally:
            conn.close()
    if status < 200 or status >= 300:
        raise GitHubError(status, body.decode(errors="replace")[:500])
    return body


def _paginate(endpoint, key=None, max_pages=None):
    sep = "&" if "?" in endpoint else "?"
    items = []
    page = 1
    while max_pages is None or page <= max_pages:
        resp = gh(f"{endpoint}{sep}per_page=100&page={page}")
        chunk = resp.get(key, []) if key else resp
        items.extend(chunk)
        if len(chunk) < 100:
            break
        page += 1
    return items


def inputs_hash(root=None):
    base = ROOT if root is None else Path(root)
    hasher = hashlib.sha256(PROTOCOL_VERSION + b"\0")
    paths = [
        base / "simulator.sha",
        base / "puzzles.json",
        base / "regressions.json",
        base / ".github/pull_request_template.md",
        base / ".github/workflows/frontier.yml",
        base / ".github/actions/build/action.yml",
    ]
    for folder in ("specs", "tools"):
        directory = base / folder
        if directory.is_dir():
            for path in sorted(directory.rglob("*")):
                if (
                    path.is_file()
                    and "__pycache__" not in path.parts
                    and path.suffix != ".pyc"
                ):
                    paths.append(path)
    for path in sorted(paths, key=lambda p: p.relative_to(base).as_posix()):
        rel = path.relative_to(base).as_posix().encode()
        data = path.read_bytes()
        hasher.update(rel + b"\0" + str(len(data)).encode() + b"\0" + data + b"\0")
    return hasher.hexdigest()


def read_pr(number, entries=None):
    path = f"pulls/{number}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        pr_future = pool.submit(gh, path)
        files_future = pool.submit(gh, path + "/files?per_page=100")
        pr = pr_future.result()
        files = files_future.result()
    if pr["state"] != "open" or pr["base"]["ref"] != "main":
        return None
    head = pr["head"]["sha"]
    if (
        not any(f["filename"].startswith("submissions/") for f in files)
        and pr["changed_files"] <= 100
    ):
        return None
    snapshot = dict(
        head=head,
        body=digest((pr["body"] or "").encode()),
        user=pr["user"]["login"],
    )
    board_entries = manifest()["entries"] if entries is None else entries
    try:
        if pr["changed_files"] != 1:
            raise ValueError("Submit one new save per PR.")
        f = submission_file(files)
        snapshot["metadata"] = metadata(pr["body"] or "", board_entries)
    except ValueError as error:
        snapshot["error"] = str(error)
        return snapshot, None

    try:
        tree = gh(f"git/trees/{head}:submissions")
    except GitHubError as error:
        if error.status in (404, 422):
            snapshot["error"] = "Submit a regular file up to 64 KiB."
            return snapshot, None
        raise
    name = f["filename"].removeprefix("submissions/")
    if tree["truncated"] or not any(
        e["path"] == name
        and e["mode"] == "100644"
        and e.get("type", "blob") == "blob"
        and e["sha"] == f["sha"]
        and e["size"] <= MAX_SIZE
        for e in tree["tree"]
    ):
        snapshot["error"] = "Submit a regular file up to 64 KiB."
        return snapshot, None
    raw_content = gh("git/blobs/" + f["sha"])["content"]
    if isinstance(raw_content, bytes):
        raw_content = raw_content.decode("ascii")
    compact = re.sub(r"\s+", "", raw_content)
    data = base64.b64decode(compact.encode("ascii"), validate=True)
    if len(data) > MAX_SIZE:
        snapshot["error"] = "Submit a regular file up to 64 KiB."
        return snapshot, None
    snapshot["sha256"] = digest(data)
    return snapshot, data


def pr_matches(number, snapshot):
    pr = gh(f"pulls/{number}")
    if pr["state"] != "open" or pr["base"]["ref"] != "main":
        return False
    if (
        pr["head"]["sha"] != snapshot["head"]
        or digest((pr["body"] or "").encode()) != snapshot["body"]
        or pr["user"]["login"] != snapshot["user"]
    ):
        return False
    return "error" in snapshot or pr["changed_files"] == 1


def inspect(number):
    current = read_pr(number)
    if not current:
        return
    snapshot, data = current
    results = []
    if data is not None:
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "solution.txt"
            file.write_bytes(data)
            results = probe(file)
    for result in results:
        print(json.dumps(result["receipt"]))
    payload = dict(
        pr=number, inputs=inputs_hash(), snapshot=snapshot, results=results
    )
    encoded = json.dumps(payload, ensure_ascii=True)
    if results and os.getenv("VERIFIED_FILE"):
        Path(os.environ["VERIFIED_FILE"]).write_text(encoded)
    with open(os.environ["GITHUB_OUTPUT"], "a") as output:
        print("verified=" + encoded, file=output)
        print(f"has_results={'true' if results else 'false'}", file=output)
        print(f"body_tag={snapshot['body'][:16]}", file=output)


def _download_verified_artifact(artifact_id, expected_pr):
    raw = gh_download(f"actions/artifacts/{artifact_id}/zip")
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        info = archive.getinfo("verified.json")
        if info.file_size > MAX_ARTIFACT_BYTES:
            raise RuntimeError("Verified artifact payload too large")
        payload = json.loads(archive.read(info))
    if payload.get("pr") != expected_pr:
        return None
    return payload


def _parse_iso(ts):
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _discover_drained(exclude_prs, run_meta_cache):
    run_id = os.getenv("GITHUB_RUN_ID")
    if not run_id:
        return [], False
    open_prs = _paginate("pulls?state=open&base=main")
    target_state = {
        pr["number"]: (
            pr["head"]["sha"],
            digest((pr.get("body") or "").encode())[:16],
        )
        for pr in open_prs
        if pr["number"] not in exclude_prs
    }
    if not target_state:
        return [], False

    cutoff = datetime.now(timezone.utc) - timedelta(hours=ARTIFACT_MAX_AGE_HOURS)
    # Scan recent non-expired artifacts first (newest first) so unrelated open
    # PRs or edited-to-invalid PRs with stale artifacts never trigger
    # workflow-run queries or artifact downloads.
    candidate_artifacts = []
    page = 1
    while True:
        resp = gh(f"actions/artifacts?per_page=100&page={page}")
        page_items = resp.get("artifacts", [])
        reached_old = False
        for art in page_items:
            created = _parse_iso(art.get("created_at"))
            if created is not None and created < cutoff:
                reached_old = True
                break
            if art.get("expired"):
                continue
            match = ARTIFACT_NAME.fullmatch(art.get("name", ""))
            if not match:
                continue
            pr_num, art_body_tag, art_run_id = int(match[1]), match[2], int(match[3])
            expected = target_state.get(pr_num)
            if expected is None:
                continue
            expected_head, expected_body_tag = expected
            if art_body_tag != expected_body_tag:
                continue
            wf_run = art.get("workflow_run") or {}
            if wf_run.get("id") != art_run_id or wf_run.get("head_sha") != expected_head:
                continue
            candidate_artifacts.append((pr_num, art_run_id, art))
        matched_prs = {pr_num for pr_num, _, _ in candidate_artifacts}
        if (
            len(page_items) < 100
            or reached_old
            or target_state.keys() <= matched_prs
        ):
            break
        page += 1

    if not candidate_artifacts:
        return [], True

    if "workflow_id" not in run_meta_cache:
        current_run = gh(f"actions/runs/{run_id}")
        run_meta_cache["workflow_id"] = current_run["workflow_id"]
        run_meta_cache["repo_id"] = current_run["repository"]["id"]
    workflow_id = run_meta_cache["workflow_id"]
    repo_id = run_meta_cache["repo_id"]

    # pull_request_target runs execute the base branch workflow (main) while
    # GitHub reports the PR's head_branch and head_repository on the run object.
    # Fetch the newest page of workflow runs first, then fall back to direct
    # per-run lookup for any remaining candidate run IDs (avoiding GitHub's
    # 1,000-result workflow-run listing cap).
    def is_trusted_run(r):
        return (
            r.get("workflow_id") == workflow_id
            and r.get("event") == "pull_request_target"
            and (r.get("repository") or {}).get("id") == repo_id
            and (r.get("repository") or {}).get("full_name", REPO) == REPO
            and r.get("conclusion") not in ("failure", "timed_out")
        )

    created_filter = urllib.parse.quote(
        ">" + cutoff.strftime("%Y-%m-%dT%H:%M:%SZ"), safe=""
    )
    first_runs = gh(
        f"actions/workflows/{workflow_id}/runs?event=pull_request_target&created={created_filter}&per_page=100&page=1"
    ).get("workflow_runs", [])
    trusted_runs = {
        r["id"]: r.get("head_sha")
        for r in first_runs
        if is_trusted_run(r) or (
            "workflow_id" not in r
            and r.get("event") == "pull_request_target"
            and (r.get("repository") or {}).get("id") == repo_id
            and (r.get("repository") or {}).get("full_name", REPO) == REPO
            and r.get("conclusion") not in ("failure", "timed_out")
        )
    }
    needed_run_ids = {
        art_run_id
        for _, art_run_id, art in candidate_artifacts
        if (art.get("workflow_run") or {}).get("repository_id") == repo_id
        and art_run_id not in trusted_runs
    }
    if needed_run_ids and len(first_runs) >= 100:
        seen_ids = {r["id"] for r in first_runs}
        missing = sorted(needed_run_ids - seen_ids)
        for missing_id in missing:
            try:
                run_obj = gh(f"actions/runs/{missing_id}")
            except (
                GitHubError,
                OSError,
                http.client.HTTPException,
                json.JSONDecodeError,
                KeyError,
                TypeError,
            ):
                continue
            if is_trusted_run(run_obj):
                trusted_runs[run_obj["id"]] = run_obj.get("head_sha")

    latest_by_pr = {}
    for pr_num, art_run_id, art in candidate_artifacts:
        wf_run = art.get("workflow_run") or {}
        if (
            art_run_id not in trusted_runs
            or wf_run.get("repository_id") != repo_id
            or trusted_runs[art_run_id] != target_state[pr_num][0]
        ):
            continue
        prev = latest_by_pr.get(pr_num)
        if prev is None or art["id"] > prev["id"]:
            latest_by_pr[pr_num] = art

    if not latest_by_pr:
        return [], True

    found = []
    with ThreadPoolExecutor(max_workers=min(8, len(latest_by_pr))) as pool:
        futures = {
            pool.submit(_download_verified_artifact, art["id"], pr_num): pr_num
            for pr_num, art in sorted(latest_by_pr.items())
        }
        for future, pr_num in futures.items():
            try:
                payload = future.result()
            except (
                GitHubError,
                RuntimeError,
                KeyError,
                TypeError,
                OSError,
                http.client.HTTPException,
                zipfile.BadZipFile,
                json.JSONDecodeError,
            ) as err:
                print(
                    f"Skipping artifact for PR #{pr_num}: {err}",
                    file=sys.stderr,
                )
                continue
            if payload is not None and payload.get("results"):
                found.append((pr_num, payload, True))
    return found, True


@dataclass
class Outcome:
    pr: int
    snapshot: dict
    accepted: bool
    sha: str | None
    message: str
    results: list
    drained: bool
    inputs: str
    already_landed: bool = False


def _has_bot_comment(number, needle):
    page = 1
    while True:
        comments = gh(f"issues/{number}/comments?per_page=100&page={page}")
        for comment in comments:
            if (comment.get("user") or {}).get("login") == BOT_LOGIN and needle in (
                comment.get("body") or ""
            ):
                return True
        if len(comments) < 100:
            break
        page += 1
    return False


def _find_landed_commit(pr_num, entries):
    title = f"feat: accept submission #{pr_num}"
    sha = subprocess.check_output(
        [
            "git",
            "log",
            "-n",
            "1",
            f"--grep=^{title}$",
            "--format=%H",
        ],
        text=True,
    ).strip()
    if sha:
        return sha
    paths = [e["file"] for e in entries if e.get("file")]
    for path in paths:
        try:
            encoded = urllib.parse.quote(path, safe="/")
            for commit in gh(f"commits?sha=main&path={encoded}&per_page=20"):
                msg = (commit.get("commit") or {}).get("message", "")
                if msg.splitlines()[:1] == [title]:
                    return commit["sha"]
        except (
            GitHubError,
            OSError,
            http.client.HTTPException,
            json.JSONDecodeError,
            KeyError,
            TypeError,
        ):
            pass
    try:
        for commit in _paginate("commits?sha=main", max_pages=5):
            msg = (commit.get("commit") or {}).get("message", "")
            if msg.splitlines()[:1] == [title]:
                return commit["sha"]
    except (
        GitHubError,
        OSError,
        http.client.HTTPException,
        json.JSONDecodeError,
        KeyError,
        TypeError,
    ):
        pass
    return None


def _finalize_pr(outcome):
    if outcome.accepted:
        marker = (
            f"<!-- frontier-accepted:{outcome.pr}:"
            f"{outcome.snapshot['head']}:{outcome.snapshot.get('sha256', '')} -->"
        )
        prefix = f"Accepted in {URL}/commit/{outcome.sha}" if outcome.sha else None
        body = f"{prefix}\n\n{outcome.message}" if prefix else outcome.message
        body = f"{body}\n\n{marker}"
        gh(f"issues/{outcome.pr}/labels", "POST", labels=["accepted"])
        already_commented = outcome.already_landed and (
            _has_bot_comment(outcome.pr, marker)
            or (prefix is not None and _has_bot_comment(outcome.pr, prefix))
        )
        if not already_commented:
            gh(f"issues/{outcome.pr}/comments", "POST", body=body)
        if outcome.results and pr_matches(outcome.pr, outcome.snapshot):
            gh(f"pulls/{outcome.pr}", "PATCH", state="closed")
        return

    if outcome.results:
        if not pr_matches(outcome.pr, outcome.snapshot):
            return
        gh(f"issues/{outcome.pr}/comments", "POST", body=outcome.message)
        if pr_matches(outcome.pr, outcome.snapshot):
            gh(f"pulls/{outcome.pr}", "PATCH", state="closed")
        return

    marker = (
        f"<!-- frontier-checked:{outcome.snapshot['head']}:"
        f"{outcome.snapshot['body']}:{outcome.inputs} -->"
    )
    if _has_bot_comment(outcome.pr, marker):
        return
    if not pr_matches(outcome.pr, outcome.snapshot):
        return
    gh(
        f"issues/{outcome.pr}/comments",
        "POST",
        body=outcome.message + "\n\n" + marker,
    )


def _existing_submission_entries(board, pr_num, snapshot):
    sha = snapshot.get("sha256")
    if not sha:
        return []
    return [
        e
        for e in board["entries"]
        if (e.get("source") or {}).get("pr") == pr_num
        and (e.get("source") or {}).get("head") == snapshot["head"]
        and e.get("sha256") == sha
    ]


def _apply_batch(valid_items, current_inputs):
    board = manifest()
    saves = {}
    outcomes = []
    for pr_num, snapshot, data, raw_results, drained in valid_items:
        existing = _existing_submission_entries(board, pr_num, snapshot)
        if existing:
            sha = _find_landed_commit(pr_num, existing)
            decisions = [
                dict(result=e, accepted=True, dominated_by=[], competitors=[])
                for e in existing
            ]
            message = report(decisions, URL + "/blob/main/")
            outcomes.append(
                Outcome(
                    pr=pr_num,
                    snapshot=snapshot,
                    accepted=True,
                    sha=sha,
                    message=message,
                    results=existing,
                    drained=drained,
                    inputs=current_inputs,
                    already_landed=True,
                )
            )
            continue

        run_results = []
        for entry in raw_results:
            if entry["sha256"] != snapshot["sha256"]:
                raise ValueError("Save changed")
            copy = dict(entry)
            copy.update(
                snapshot["metadata"],
                source=dict(
                    pr=pr_num, head=snapshot["head"], submitter=snapshot["user"]
                ),
            )
            run_results.append(copy)
        decisions = evaluate(board, run_results)
        message = snapshot.get("error") or report(decisions, URL + "/blob/main/")
        accepted = any(d["accepted"] for d in decisions)
        sha = None
        if accepted:
            saves[digest(data)] = data
            save(board, saves)
            title = f"feat: accept submission #{pr_num}"
            subprocess.run(["git", "add", "-A"], check=True)
            subprocess.run(["git", "commit", "-m", title], check=True)
            sha = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True
            ).strip()
        outcomes.append(
            Outcome(
                pr=pr_num,
                snapshot=snapshot,
                accepted=accepted,
                sha=sha,
                message=message,
                results=run_results,
                drained=drained,
                inputs=current_inputs,
            )
        )
    return outcomes


def _process_batch(candidates):
    current_inputs = inputs_hash()
    board_entries = manifest()["entries"]
    completed_prs = set()
    compatible = []
    for pr_num, payload, drained in sorted(candidates, key=lambda c: c[0]):
        if payload.get("inputs") != current_inputs:
            completed_prs.add(pr_num)
            continue
        compatible.append((pr_num, payload, drained))
    if not compatible:
        return [], completed_prs

    def load_candidate(item):
        pr_num, payload, drained = item
        try:
            current = read_pr(pr_num, entries=board_entries)
        except (
            GitHubError,
            OSError,
            http.client.HTTPException,
            ValueError,
            KeyError,
            TypeError,
        ) as err:
            print(f"Skipping PR #{pr_num} on read failure: {err}", file=sys.stderr)
            return ("error", (pr_num, drained, err))
        if not current or current[0] != payload["snapshot"]:
            return ("skip", pr_num)
        return ("ok", (pr_num, current[0], current[1], payload["results"], drained))

    with ThreadPoolExecutor(max_workers=min(8, len(compatible))) as pool:
        loaded = list(pool.map(load_candidate, compatible))
    valid_items = []
    trigger_error = None
    for status, value in loaded:
        if status == "ok":
            valid_items.append(value)
        elif status == "skip":
            completed_prs.add(value)
        elif status == "error":
            _, drained, err = value
            if not drained and trigger_error is None:
                trigger_error = err
    if not valid_items:
        if trigger_error is not None:
            raise trigger_error
        return [], completed_prs

    base_head = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    outcomes = []
    push_attempts = 0
    while True:
        if not valid_items:
            if trigger_error is not None:
                raise trigger_error
            return [], completed_prs
        outcomes = _apply_batch(valid_items, current_inputs)
        to_push = [o for o in outcomes if o.accepted and not o.already_landed]
        if not to_push:
            break
        stale_prs = set()
        for o in to_push:
            try:
                if not pr_matches(o.pr, o.snapshot):
                    stale_prs.add(o.pr)
            except (
                GitHubError,
                OSError,
                http.client.HTTPException,
                json.JSONDecodeError,
                KeyError,
                TypeError,
            ) as err:
                print(
                    f"Skipping PR #{o.pr} on freshness check failure: {err}",
                    file=sys.stderr,
                )
                stale_prs.add(o.pr)
                if not o.drained and trigger_error is None:
                    trigger_error = err
        if stale_prs:
            subprocess.run(["git", "reset", "--hard", base_head], check=True)
            subprocess.run(
                ["git", "clean", "-fd", "--", "solutions", "archive", "puzzles", "sets"],
                check=True,
            )
            valid_items = [item for item in valid_items if item[0] not in stale_prs]
            continue

        push = subprocess.run(["git", "push", "origin", "HEAD:main"])
        if push.returncode == 0:
            break
        push_attempts += 1
        if push_attempts >= 3:
            raise RuntimeError("Failed to push accepted submissions after retries")
        subprocess.run(["git", "fetch", "origin", "main"], check=True)
        subprocess.run(["git", "reset", "--hard", "origin/main"], check=True)
        subprocess.run(
            ["git", "clean", "-fd", "--", "solutions", "archive", "puzzles", "sets"],
            check=True,
        )
        verify_inventory()
        if inputs_hash() != current_inputs:
            raise InputsChanged("Verification inputs changed on main")
        base_head = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip()

    # Finalize PRs serially over the keep-alive connection to stay well inside
    # GitHub secondary rate limits and isolate per-PR mutation errors.
    errors = []
    for outcome in outcomes:
        try:
            _finalize_pr(outcome)
            completed_prs.add(outcome.pr)
        except (
            GitHubError,
            OSError,
            http.client.HTTPException,
            ValueError,
            KeyError,
            TypeError,
        ) as err:
            errors.append((outcome.pr, err))
            print(f"Finalization failed for PR #{outcome.pr}: {err}", file=sys.stderr)
    if errors:
        raise errors[0][1]
    if trigger_error is not None:
        raise trigger_error
    return outcomes, completed_prs


def land(number):
    verified = json.loads(os.environ["VERIFIED"])
    verify_inventory()
    handled = set()
    run_meta_cache = {}

    try:
        drained, had_other_open = _discover_drained({number}, run_meta_cache)
    except (
        GitHubError,
        OSError,
        http.client.HTTPException,
        RuntimeError,
        json.JSONDecodeError,
        KeyError,
        TypeError,
    ) as err:
        print(
            f"Batch discovery failed; landing PR #{number} alone: {err}",
            file=sys.stderr,
        )
        drained, had_other_open = [], False

    candidates = [(number, verified, False), *drained]
    try:
        _, done = _process_batch(candidates)
    except InputsChanged:
        return
    handled.update(done)

    if not had_other_open:
        return

    for _ in range(4):
        try:
            more, _ = _discover_drained(handled, run_meta_cache)
        except (
            GitHubError,
            OSError,
            http.client.HTTPException,
            RuntimeError,
            json.JSONDecodeError,
            KeyError,
            TypeError,
        ) as err:
            print(f"Follow-up batch discovery failed: {err}", file=sys.stderr)
            break
        if not more:
            break
        try:
            _, done = _process_batch(more)
        except InputsChanged:
            return
        handled.update(done)
        if not done:
            break


if __name__ == "__main__":
    {"inspect": inspect, "land": land}[sys.argv[1]](int(sys.argv[2]))
