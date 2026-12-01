# GitHub issue tracker

Issues, specs, and implementation tickets live in GitHub Issues for `unimib-datAI/mammotab`. Run `export GH_REPO=unimib-datAI/mammotab` before using the commands below so that `gh` targets this repository.

## Working with issues

- **Create** an issue with `gh issue create --title "..." --body-file <file>`. This also applies when a skill asks you to publish to the issue tracker.
- **Read** an issue with `gh issue view <number> --json number,title,body,labels,comments`.
- **List** issues with `gh issue list --state open --json number,title,body,labels,comments`. Add `--label` and adjust `--state` as needed.
- **Link a sub-issue** with `gh issue create --parent <parent> ...` or `gh issue edit <parent> --add-sub-issue <child>`. If native sub-issues are unavailable, write `Part of #<parent>` at the top of the child issue.
- **Record blockers** with `gh issue create --blocked-by <n>,<n> ...` or `gh issue edit <child> --add-blocked-by <blocker>`. If native dependencies are unavailable, write `Blocked by: #<n>, #<n>` at the top of the issue. Start a ticket after every blocker is closed.
- **Count open blockers** with `gh api repos/{owner}/{repo}/issues/<n> --jq .issue_dependencies_summary.blocked_by`. If using `gh issue view <n> --json blockedBy`, count only blockers whose state is `OPEN`.
- **Comment** with `gh issue comment <number> --body-file <file>`.
- **Apply or remove a label** with `gh issue edit <number> --add-label "<label>"` or `--remove-label "<label>"`.
- **Close** an issue after posting the reason as a comment, then run `gh issue close <number>`.

Before the first issue write in a session, verify the target with `gh repo view --json nameWithOwner`.

## Pull requests as a triage surface

**PRs as a request surface: no.**

When this flag is set to `yes`, apply the same triage states to external pull requests using `gh pr view`, `gh pr diff`, `gh pr edit`, `gh pr comment`, and `gh pr close`. External requests have an author association other than `OWNER`, `MEMBER`, or `COLLABORATOR`. GitHub shares issue and pull request numbers. For an ambiguous reference, check `gh pr view <number>` first, then `gh issue view <number>`.

## Wayfinding

- Use an issue labeled `wayfinder:map` for the map. Its body records notes, decisions, and open questions.
- Link tickets as sub-issues. Use `wayfinder:<type>` for their labels (`research`, `prototype`, `grilling`, or `task`). If sub-issues are unavailable, link tickets in a checklist in the map.
- Find tickets that are open, unassigned, and have no open blockers. List sub-issues with `gh api --paginate 'repos/{owner}/{repo}/issues/<map>/sub_issues'`. With a checklist, look up each listed issue and its blockers.
- Claim an unassigned ticket with `gh issue edit <number> --add-assignee @me`.
- To resolve a ticket, post the answer, close the issue, and link the relevant context from the map.
