# Maintain the leaderboard

Work on a clean branch and review generated changes before merging. Run `sh tools/build.sh`, `python3 -m unittest discover` and `python3 -m tools.manage render`. Run `git diff --exit-code` after rendering to check that tracked pages are current.

## Generated pages

Edit [the overview template](overview.md) for the root README. Rendering writes Normal (`README.md`), Cheat (`c.md`) and Hardcoded (`h.md`) summaries at the root for TIS-100 Segment Map and under `sets/<slug>/` for each other Puzzle Set, such as `sets/tis-net/` or `sets/tournament-2018/`. Puzzle pages stay at `puzzles/<id>.md` and active saves at `solutions/<id>/` for every Puzzle Set.

## Imports

The daily Frontier workflow checks each Puzzle Set with an upstream directory in the [catalog](../puzzles.json). Use its sync dispatch for an immediate check or run `python3 -m tools.manage sync` locally. Schema version 3 tracks each directory independently in [`upstream.trees`](data.md#puzzle-sets-and-upstream-snapshots).

A missing tree triggers a full import for that Puzzle Set, even at the recorded revision. Unchanged trees are skipped. For changed trees, sync tests only new or changed saves and considers score-only rows from updated score lists. Only qualifying frontier entries are accepted. A verified save can fill an identical score-only entry. Source removals leave accepted scores intact. Later displaced saves are archived.

## Challenges and upgrades

- To add a Regression Seed, run `python3 -m tools.manage regression PUZZLE SEED`. Fixed-Output Puzzles cannot take Regression Seeds. Review reclassification of that puzzle, including archived entries.
- For a disqualification, run `python3 -m tools.manage disqualify ID "Reason and issue URL"`. Check the restored scores and archive.
- For a simulator or LuaJIT upgrade, update the relevant pin in [`simulator.sha`](../simulator.sha) or [`tools/build.sh`](../tools/build.sh) to a reviewed full commit and run `python3 -m tools.manage reverify`. Submit the pin, receipts and all frontier changes in one migration commit through a maintainer PR.

## GitHub setup

Enable Actions and the accepted label. The Frontier workflow runs read-only verification concurrently per PR using trusted code from main and a networkless scratch container with the static simulator, save and vendored Lua Specs mounted read-only. The publishing job serializes writes to main, drains any ready verified PRs from trusted Frontier runs, checks that verification inputs, PR metadata, file and head still match, and retries pushes on concurrent sync commits. If verification inputs changed on main, reopen or edit the PR to re-verify.

Keep force pushes and deletion disabled on main and allow the workflow to push canonical commits. `.github/workflows/frontier.yml` handles `submissions/**` PRs (plus scheduled and manual runs), while `.github/workflows/ci.yml` runs tests and render checks on all other PRs. Never check out a contributor branch in a privileged job.
