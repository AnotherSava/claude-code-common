# Syncing before a commit run, and what follows the push

The steps either side of committing that `/yolo` and `/wrap-up` both take. Each skill links here rather than
restating them, and says only how it raises a diverged branch to the user. `/pr-merge` and `/release` take only the
**An unset `PEER_CLONE`** bullet, at the end of their run.

## Sync

Run `git fetch` and `git rev-list --left-right --count @{upstream}...HEAD`, then act on what they say:

- **Behind only:** bring the branch up to date by following the `pull` skill's procedure
  (`~/.claude/skills/pull/SKILL.md`), which moves aside only the local edits the incoming files collide with.
- **Both sides non-zero:** the branch has diverged, and a rebase is the user's call. The calling skill says how it
  puts that to them.
- **No upstream** (`rev-list` cannot resolve `@{upstream}`): continue; `push.py` sets one up on the first push.
- **A fetch failure:** say so in the report and continue, since the push itself refuses a stale branch.

## After the push

A push that cannot go through `push.py`, such as a rebased branch that needs `--force-with-lease`, still owes every
step `push.py` would have taken around it: `review_scope.py forecast --publish` before it, and after it
`review_scope.py push`, `notify_peer_pull.py`, `review_scope.py status` as `review-bookmark-status.md` describes,
and the **CI** watch, querying with `gh run list --repo <url of the remote pushed to> --commit <sha>` and
re-querying until every workflow a push triggers has a run. A single query made before the list catches up reads as "no CI" while a run fails.

- **CI.** For each `ci:` line `push.py` printed, make one `run_in_background` Bash call with the command it names,
  exactly as printed: no redirect, no pipe and no `; echo` after it, since the task's exit code is then whatever ran
  last. When it arrives, read the run's conclusion with `gh run view <id> --repo <url> --json conclusion` before
  reporting, never the notification's exit code alone, and name that conclusion in the report. Measured 2026-12-01: a
  watch wrapped as `… > tmp/ci-build.log 2>&1; echo "build exit $?"` finished as exit 0 while its log said
  `build exit 1`, and a failed Build was reported as passed (`learnings/gh-cli.md`). A `ci:` line saying no run is listed yet, or fewer runs than workflow files,
  means re-query with the `gh run list --repo … --commit <sha>` command it names until every workflow a push triggers appears, then watch the new runs
  too: the list can answer with a subset, and a run missing from it is a result nobody reads.
- **Other repos.** Run `python3 ~/.claude/skills/shared/peer_repo_changes.py`. For each repo with a `session: <name>`
  line, send that session one message naming the files this session wrote there and asking it to commit them under
  its own review. For `session: none`, start that repo's session and send it the same message, as the `peer` skill's
  **Find the session** section describes, ask included. When no session can be reached that way — a declined start,
  a refused open, a directory two sessions share, or `UNMEASURED` — name the repo and its files in the report
  instead. Print nothing for `peer-repos: none`.
- **An unset `PEER_CLONE`.** A `peer-pull:` line saying the flag is unset names the checks to run and the question to
  ask when they find no clone on the other machine. Run the checks, then ask that question once the steps above are
  done, and record the answer as the line says. A skill that offers a publish or a release after the push asks it
  after those offers instead, once every accepted run has ended: recording leaves `.claude/repo-flags` uncommitted,
  and a release, like a publish in most repos, refuses a dirty tree. The correction a line names under
  `PEER_CLONE=no` waits the same way.
