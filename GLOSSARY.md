# TIS-100 Frontier

Domain vocabulary for the TIS-100 Frontier leaderboard, puzzle catalog, and verification rules.

## Language

**Puzzle Set**:
A named collection of TIS-100 puzzles grouped together on the leaderboard, such as TIS-100 Segment Map, TIS-NET Directory, or Tournament 2018.
_Avoid_: group, campaign

**Built-in Puzzle**:
A puzzle defined by the base game and provided natively by the simulator.
_Avoid_: campaign puzzle, native puzzle

**Custom Puzzle**:
A puzzle defined by a **Lua Spec** rather than built into the base game.
_Avoid_: SPEC puzzle

**Lua Spec**:
A Lua script that defines a **Custom Puzzle**'s node layout, input and output streams, and base test seed.
_Avoid_: spec file, custom level

**Fixed-Output Puzzle**:
A puzzle whose target output does not vary with random seeds, so verification runs fixed tests only.
_Avoid_: static puzzle

**Regression Seed**:
A recorded counterexample seed that is always included when verifying solutions for its puzzle.
_Avoid_: witness seed, extra seed
