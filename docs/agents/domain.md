# Domain docs

This repository uses one shared vocabulary and one set of architecture decision records (ADRs):

- `GLOSSARY.md` at the repo root defines domain terms used across the leaderboard and tooling.
- `docs/adr/` records architectural decisions and the trade-offs behind them.

Neither exists until we have agreed terms or decisions worth writing down. If they are missing, carry on without flagging their absence or creating empty placeholders.

## Using the glossary

Read `GLOSSARY.md` before digging into an unfamiliar area or drafting a design. Use its terms consistently across code, tests, issues, and explanations. Only use terms marked `_Avoid_` when quoting existing text or pointing out a mismatch. If a concept seems missing, check whether an existing term already covers it before introducing a new name.

## Working with ADRs

Read any ADRs in `docs/adr/` that touch the area you are changing. Only add an ADR when a decision involves a real trade-off, would be costly to reverse, and would confuse a future reader without context. If a proposal goes against an existing ADR, name the ADR number and explain why the earlier choice is worth revisiting rather than quietly overriding it.

When adding glossary terms or writing an ADR, use the `domain-modeling` skill if it is available.
