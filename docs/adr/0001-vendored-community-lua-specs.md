# Vendor community Lua Specs with numeric filenames

We vendor the Tournament 2018 **Lua Specs** in this repository from `zachtronics-leaderboards/zachtronics-leaderboard-bot` (commit `2a35d9d478b4079686ea74fee52cc7e92607d61b`) and preserve each file's numeric filename stem (such as `26159035.lua`) both in git and when mounting into the verification sandbox. Vendoring keeps verification self-contained and auditable, adopting the community bot's specs includes the author-approved Numeral Amalgamator (`SPEC49083185`) input-range fix so scores stay aligned with `tis100-leaderboard`, and preserving numeric filename stems is required because `TIS-100-CXX` parses `base_seed` from the filename stem (falling back to `0` for non-numeric names like `spec.lua`).

## Considered Options

- **Use the unpatched 2018 tournament archive:** Diverges from the community leaderboard on `SPEC49083185` (Numeral Amalgamator), where inputs could previously emit out-of-range values `809` and `890` before the author-approved fix.
- **Fetch Lua Specs at build or verification time:** Introduces an external mutable dependency into verification and breaks offline or reproducible replay from a git checkout.
- **Mount specs under a generic sandbox path (such as `/spec.lua`):** Silently sets `base_seed = 0` in `TIS-100-CXX`, generating the wrong fixed tests and invalid cycle scores.

## Consequences

- Changing any vendored **Lua Spec** changes the puzzle's test suite and requires reverifying affected **Custom Puzzle** entries (detectable via the spec hash recorded in verification receipts).
- Future **Custom Puzzle** sets added to the repository must likewise keep the exact filename stem expected by `TIS-100-CXX`.
