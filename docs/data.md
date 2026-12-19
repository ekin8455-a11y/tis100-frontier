# Leaderboard data

[leaderboard.json](../leaderboard.json) is the source of truth. Schema version 3 uses an append-only list of entries in acceptance order. Breaking changes require a new schema version.

## Puzzle Sets and upstream snapshots

The [catalog](../puzzles.json) orders Puzzle Sets and their puzzles. Each Puzzle Set has a display name and a slug. Its optional `upstream` directory enables synchronization. Built-in Puzzles use simulator IDs directly. Each Custom Puzzle has a `spec` path to its vendored Lua Spec. The flags `fixed_output` and `skips_invalid_seeds` control random testing.

In schema version 3, `upstream.revision` is the upstream commit used for the last sync that changed the tracked trees. The workflow uses it in commit messages. The former `upstream.tree` becomes `upstream.trees`, a map from each synced upstream directory (such as `TIS_100_SEGMENT_MAP`) to its Git tree hash. An absent directory means the Puzzle Set still needs its initial import.

## Entries

Filter by `active` for current scores. Each entry has a stable numeric ID, [puzzle ID](../puzzles.json), category (`normal`, `c`, `h`), score array in cycles/nodes/instructions order, credits, source, and optional method, model and ancestry. Imported credits retain the exact upstream spelling and formatting. Upstream imports omit `method` because upstream `solutions.psv` does not record structured method metadata. Only Frontier submissions record a declared `method`.

For submissions, `source.submitter` is the GitHub account that opened `source.pr`. The optional `based_on` array contains numeric entry IDs or pinned community save URLs. Resolve IDs against the full list, including archived entries. Each submission stores the combined credits at acceptance, while program links follow later moves into the archive.

The repository-relative file path and SHA-256 identify a save. Both are null for score-only entries, which have no verification receipt. Inactive saves live under `archive/`. A disqualification reason excludes an entry from restoration.

## Replaying a receipt

The receipt records the simulator commit, inclusive seed ranges, passed and executed random test counts, and first reported failure. `receipt.regression` is the SHA-256 of the puzzle's Regression Seed list encoded with Python's `json.dumps(seeds).encode()`. For Custom Puzzles, `receipt.spec` is the SHA-256 of the Lua Spec bytes. Built-in Puzzle receipts omit it.

Use the checkout that produced the receipt to match the simulator pin, Lua Spec hash and LuaJIT revision. The [build script](../tools/build.sh) pins LuaJIT separately. Build with `sh tools/build.sh`.

Set `FILE` to the save path and `RANGES` to the strings in `receipt.ranges` joined with commas in order. For a Built-in Puzzle, set `PUZZLE` to its ID and run

```sh
sim=".cache/$(cat simulator.sha)/build/TIS-100-CXX"
"$sim" -l "$PUZZLE" -j 1 --info -S --limit 150000 --total-limit 1000000000 --seeds "$RANGES" "$FILE"
```

For a Custom Puzzle, use `-L` with the catalog's Lua Spec path. Keep the numeric filename because it determines the fixed tests' base seed. For example, replay `SPEC26159035` with

```sh
sim=".cache/$(cat simulator.sha)/build/TIS-100-CXX"
"$sim" -L specs/tournament-2018/26159035.lua -j 1 --info -S --limit 150000 --total-limit 1000000000 --seeds "$RANGES" "$FILE"
```

For a Fixed-Output Puzzle, the ranges are empty. Replace `--seeds "$RANGES"` with `-r 0`. Git history preserves previous receipts.
