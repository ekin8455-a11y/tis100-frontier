CATEGORIES = ("normal", "c", "h")
_RANK = {c: i for i, c in enumerate(CATEGORIES)}


def dominates(a, b):
    return (
        a["puzzle"] == b["puzzle"]
        and _RANK[a["category"]] <= _RANK[b["category"]]
        and a["score"][0] <= b["score"][0]
        and a["score"][1] <= b["score"][1]
        and a["score"][2] <= b["score"][2]
    )


def fills_placeholder(item, old):
    return (
        old["sha256"] is None
        and item["sha256"] is not None
        and old["category"] == item["category"]
        and old["score"] == item["score"]
    )


def frontier(entries):
    by_puzzle = {}
    order = {}
    for idx, item in enumerate(entries):
        if "disqualified" in item:
            continue
        p = item["puzzle"]
        rank = _RANK[item["category"]]
        s0, s1, s2 = item["score"]
        sha = item["sha256"]
        group = by_puzzle.get(p)
        if not group:
            by_puzzle[p] = [(rank, s0, s1, s2, sha, item)]
            order[id(item)] = idx
            continue
        dominated = False
        for r, a0, a1, a2, old_sha, _ in group:
            if r <= rank and a0 <= s0 and a1 <= s1 and a2 <= s2:
                if not (
                    old_sha is None
                    and sha is not None
                    and r == rank
                    and a0 == s0
                    and a1 == s1
                    and a2 == s2
                ):
                    dominated = True
                    break
        if dominated:
            continue
        by_puzzle[p] = [
            entry
            for entry in group
            if not (
                rank <= entry[0]
                and s0 <= entry[1]
                and s1 <= entry[2]
                and s2 <= entry[3]
            )
        ]
        by_puzzle[p].append((rank, s0, s1, s2, sha, item))
        order[id(item)] = idx
    active = [entry[5] for group in by_puzzle.values() for entry in group]
    active.sort(key=lambda e: order[id(e)])
    return active


def refresh(board):
    active = {id(e) for e in frontier(board["entries"])}
    for i, e in enumerate(board["entries"], 1):
        e["id"] = i
        e["active"] = id(e) in active
        if not e["sha256"]:
            e["file"] = None
        elif e["active"]:
            p = e["puzzle"]
            suffix = "" if e["category"] == "normal" else "-" + e["category"]
            score = "-".join(map(str, e["score"]))
            e["file"] = f"solutions/{p}/{p}.{score}{suffix}.txt"
        else:
            e["file"] = f"archive/{i}.txt"


def accept(board, candidates):
    entries = board["entries"]
    banned = {(e["puzzle"], e["sha256"]) for e in entries if "disqualified" in e}
    eligible = [e for e in candidates if (e["puzzle"], e["sha256"]) not in banned]
    winners = {id(e) for e in frontier(entries + eligible)}
    accepted = [e for e in eligible if id(e) in winners]
    entries.extend(accepted)
    refresh(board)
    return accepted
