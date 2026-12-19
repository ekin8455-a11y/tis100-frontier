# Issue tracker

Feature requests, bug reports, specs, and score challenges live in GitHub Issues for `gregbartell/tis100-frontier`. Use the `gh` CLI to read and update them.

Before filing your first issue in a session, check the active repository with `gh repo view --json nameWithOwner`. In a fork, `gh` can point at the wrong repo; if it does not print `gregbartell/tis100-frontier`, confirm with the user before creating anything.

## Reading, commenting, and closing

A few `gh` behaviors are easy to trip over when running non-interactively:

- **Fetch full discussions with `--json`.** Outside a terminal, `gh issue view N --comments` drops the issue body. Use `gh issue view N --json number,title,body,labels,comments`, and pass the same `--json` fields to `gh issue list`.
- **Use `--body-file` for multiline text.** Write multiline descriptions and comments to a file rather than passing them inline on the command line.
- **Comment before closing.** Post any closing explanation with `gh issue comment N --body-file FILE`, then run `gh issue close N`. On an already-closed issue, `gh issue close --comment` can silently drop the comment and still exit 0.

## Sub-issues and blockers

Use GitHub's native parent and dependency links so relationships stay visible in the issue UI:

- When creating an issue, pass `--parent PARENT` or `--blocked-by BLOCKER`.
- On existing issues, use `gh issue edit PARENT --add-sub-issue CHILD` and `gh issue edit CHILD --add-blocked-by BLOCKER`.

An issue is unblocked once all of its blockers are closed. Because `gh issue view N --json blockedBy` also returns closed blockers, count only open ones:

```sh
gh issue view N --json blockedBy --jq '[.blockedBy.nodes[] | select(.state == "OPEN")] | length'
```

## Pull requests

Pull requests are not part of issue triage here. Most external PRs in this repository are TIS-100 solution submissions handled by the automated Frontier workflow (see [CONTRIBUTING.md](../../CONTRIBUTING.md)), not feature requests.

GitHub shares one numbering sequence across issues and PRs, so a bare reference like `#57` may be either. Check `gh pr view N` first and fall back to `gh issue view N`. When asked to inspect a specific PR, read the thread with `gh pr view N --json number,title,body,comments,reviews` and the diff with `gh pr diff N`.
