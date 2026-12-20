# Submit a solution

1. Fork the repository and add one unmodified TIS-100 save as `submissions/solution.txt`. The file must be at most 64 KiB. Change nothing else.
2. Optionally run `python3 tools/verify.py submissions/solution.txt` from the repository root.
3. Open a pull request against `main`. Check the MIT license box if you have the right to license the solution under MIT.
4. Read the bot's comment. You can correct the file or edit the form on an open PR. For a closed rejection, reopen with an improved solution.

The bot tests one save across all three Puzzle Sets. TIS-100 Segment Map and TIS-NET Directory contain Built-in Puzzles. Tournament 2018 uses Custom Puzzles defined by [vendored Lua Specs](specs/tournament-2018). Submit only the save, even if it solves multiple puzzles.

The bot checks [every frontier the program qualifies for](docs/scoring.md). It commits accepted saves under canonical filenames, labels the PR **accepted**, and closes it. The submission branch stays separate from the leaderboard history.

## Give credit

Fill in **Credits** or **Model**. GitHub records the submitter separately. If you upload someone else's work, credit the people and models that created it.

- **Credits** lists contributors separated by `/`. Include yourself if you contributed to the solution. Use up to 500 characters.
- **Method** accepts `human`, `ai`, `hybrid`, or `other`.
- **Model** names the model or tool that produced this version in up to 100 characters. The leaderboard adds it to the credits.
- **Based on** links to predecessors. Enter comma-separated entry IDs from the puzzle page, including archived IDs if needed. The leaderboard carries their credits forward and removes duplicates. For an upstream save from any of these Puzzle Sets, paste its GitHub file URL pinned to a full commit and include its contributors in Credits. Keep the entire puzzle ID, including dots in IDs like `NEXUS.00.526.6`. Use up to 500 characters.
- **Ancestry** records external sources or unlisted intermediate versions not covered by Based on, in up to 200 characters. It appears directly in the puzzle page table. Leave it blank when Based on already covers the predecessors, and put technical explanations below `---`.

For example, if a model improved entry 361, enter `361` under Based on and the model name under Model. Leave Credits blank unless there are additional contributors. For an independent solution, leave Based on blank.

Keep each value on one line. The save itself should contain only game content.

## PR title and explanation

Start the PR title with `Submit:`, followed by the qualifying puzzle, score, and non-normal category when known (for example, `Submit: UNKNOWN (190/9/123, /c)` or `Submit: 61212 SIGNAL DIVIDER (1354/7/57)`).

Write the optional explanation below `---` for a reader who only sees this pull request. Keep it to one short paragraph or a few brief bullets in plain language:

- State what changed from the predecessor (or the core idea for an independent save) in plain puzzle terms, rather than scratch labels or unexplained node jargon.
- For `/c` and `/h` submissions, explain the shortcut, describe which inputs fail, and cite one or two representative failing seeds. The bot already posts the pass count and first failing seed.
- Put long seed lists or raw test dumps in a collapsed `<details>` block, or omit them.

## Local verification

Use Python 3.11 or later, Git, Make, CMake, a C compiler and a C++23 compiler on Linux. The first run builds the pinned simulator and LuaJIT from source. You do not need a system LuaJIT package. Set `CXX=g++-14` if your default compiler is older. Later runs reuse the executable.

Add `--json` for the measured scores, receipts and IDs of dominating entries in [the manifest](leaderboard.json). Exit 0 means at least one frontier would improve. Exit 1 means no improvement if verification completed. Fresh seeds or a concurrent submission can change the final result.

For multiple saves, run `python3 -m tools.submit DIRECTORY` to preview one branch per file. See `python3 -m tools.submit --help` before publishing.
