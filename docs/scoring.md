# Scoring

Each puzzle has its own Pareto frontier. The same rules apply across all Puzzle Sets. Lower cycles, nodes and instructions are better. A solution stays on the frontier when no eligible competitor matches or beats it on every metric. For example, 100/4/20 and 100/8/10 can coexist. A program can qualify without holding any individual record.

## Categories

The [pinned simulator](../simulator.sha) must parse the save in strict mode and pass every fixed test. It scores cycles on those tests. Each random test gets up to five times the fixed score, capped at 150,000 cycles.

| Category | Random tests passed | Can displace |
|---|---|---|
| Normal | All | Any category |
| Cheat (/c) | Above 5% but below 100% | /c and /h |
| Hardcoded (/h) | At most 5% | /h |

The simulator assigns the category. Achievement flags have no effect. An equal score wins across categories in the order shown. Within a category, the first accepted score wins. A verified save may fill an identical score-only entry. The verified program carries its own credits and the original score remains in history.

Fixed-Output Puzzles run fixed tests only and qualify as Normal when they pass. These include Image Test Patterns 1 through 4 and Tournament 2018's Image Test Pattern: Hwair.

For other puzzles, we run seeds 0 through 999, 5,000 fresh consecutive seeds and the puzzle's [Regression Seeds](../regressions.json) together. Exposure Mask Viewer skips invalid seeds. Receipts give the actual counts. A sample cannot prove correctness on every input.

## Reading the tables

Each Puzzle Set has Normal, Cheat and Hardcoded summaries. Start at [TIS-100 Segment Map](../README.md), [TIS-NET Directory](../sets/tis-net/README.md) or [Tournament 2018](../sets/tournament-2018/README.md) and follow the category links. For each column, take all programs tied at the minimum. Show the winner for each remaining metric and the winner for their product, removing duplicates. For a product tie, use the earlier entry. Puzzle pages list the entire frontier.

## Challenges

Open an issue with the entry ID, puzzle and evidence. Include the failing seed when available. Maintainers review exceptional cases and can add a Regression Seed or disqualify an entry. Recomputing the frontier can restore previously displaced solutions.
