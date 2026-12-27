---
name: yolo
description: >-
  Commit everything pending and push it to test now and review later; skips review, keeps the privacy
  scan, gate and signature.
  TRIGGER when: /yolo, or asked to push work as-is to test it.
  DO NOT TRIGGER when: closing out a piece of work (/wrap-up), or a commit without a push.
allowed-tools: Read, Edit, Grep, Glob, ListAgents, ToolSearch, SendMessage, Bash(bash ~/.claude/skills/shared/project_memory.sh), Bash(git status:*), Bash(git diff:*), Bash(git log:*), Bash(git fetch:*), Bash(git rev-list:*), Bash(git rev-parse:*), Bash(git show:*), Bash(git ls-files:*), Bash(gh run list:*), Bash(gh run watch:*), Bash(gh run view:*), Bash(python3 ~/.claude/skills/shared/commit.py:*), Bash(python ~/.claude/skills/shared/commit.py:*), Bash(python3 ~/.claude/skills/shared/push.py:*), Bash(python ~/.claude/skills/shared/push.py:*), Bash(python3 ~/.claude/skills/shared/gate_pushed_tree.py:*), Bash(python ~/.claude/skills/shared/gate_pushed_tree.py:*), Bash(python3 ~/.claude/scripts/review_scope.py:*), Bash(python ~/.claude/scripts/review_scope.py:*), Bash(python3 ~/.claude/skills/shared/peer_repo_changes.py:*), Bash(python ~/.claude/skills/shared/peer_repo_changes.py:*), Bash(python3 ~/.claude/skills/memo/memos.py:*), Bash(python ~/.claude/skills/memo/memos.py:*)
---

# Yolo

Commit what is pending and push it, so the work can be tested. The next `/wrap-up` reviews every commit pushed since
the last recorded review, this one's included; its `/clean-code` and `/docs-relevance` passes run over the scope
`change_scope.py` reads (README, its bullet under the shared steps), which leaves out what this run pushes. What never
waits is anything that
would publish something it should not: the privacy scan, the project gate, the message check and the signature all
run, through the same shared steps `/wrap-up` uses.

Read `~/.claude/skills/shared/bash-rules.md` for bash command constraints. Use `python` in place of `python3` on
Windows throughout.

## Context
- Repo root: !`git rev-parse --show-toplevel 2>/dev/null || pwd`
- Uncommitted changes: !`git status --short`
- Recent commits: !`git log --oneline -5`
- Project memory: !`bash ~/.claude/skills/shared/project_memory.sh`

## Hard stops

Before the push, the run asks nothing unless one of these happens. Each stops it before anything is pushed and
puts the specific question to the user:

- **A blocking privacy finding** from `commit.py`, of any class the docstring of
  `~/.claude/scripts/scan-commit-confidentiality.py` lists as blocking. Show the finding with the instruction the scanner prints under
  it, which says how to clear it, and put the choice that instruction offers to the user.
- **A failing gate.** Show its output.
- **A branch that has diverged from its upstream.** A rebase is the user's call.
- **A path another session may still be writing** (`shared/commit-grouping.md`, the busy-peer check).
- **A `review-auto` run or a `/wrap-up` still open in this session.** A commit made now sits under the commits that
  run will make, so the bookmark cannot move past them (`shared/commit-grouping.md`, under a recorded review). Put the
  change into that run's plan as a follow-up instead.

After the push, the run may ask only the two questions the shared steps name (`shared/sync-and-push.md`): the one
before starting another repo's session for files this session wrote there (**Other repos**), since that opens a
terminal window, and the one an unset flag leaves open (**An unset `PEER_CLONE`**), which only the user can answer.
The `peer_relay.py open` and `session` calls that follow a yes are not in this skill's `allowed-tools`, so they go
through the permission check; when it refuses them, name the repo and its files in the final report.

Anything else a step reports — a review finding from the scan, a debug print kept, junk left in place — goes in the
final report, not into a question.

## Process

1. **Sync** as `~/.claude/skills/shared/sync-and-push.md` describes. A diverged branch is a hard stop.

2. **Remove debug output added during the work** — `print()`, `console.log()`, `Debug.Log()` and the like, in the
   changed code only. Keep one only when this session needs it to read the result of the test it is pushing for, and
   name each one kept in the report. Nothing later removes it (see the `change_scope.py` scope this file opens with), so the session takes it out by
   hand once the test is read.

3. **Group the change set** as `~/.claude/skills/shared/commit-grouping.md` describes, `review_scope.py layout`
   included. Draft each message to a file under the repo's gitignored `tmp/`. Do not present the plan: the report
   after the push is where the user sees it.

4. **Gate the tree before committing:** `python3 ~/.claude/skills/shared/gate_pushed_tree.py --caller yolo --record`.
   A failure is a hard stop. A pass is recorded, so the push step's own gate run skips the identical tree.

5. **Commit each group:** `python3 ~/.claude/skills/shared/commit.py -F <message-file> [--reviewed] <paths…>`, one
   call per group, in order. Exit 1 is a refusal: a blocking privacy finding is a hard stop, and any other refusal
   (a message the checker rejects, a path with no change) is yours to fix and retry. Its review findings come with
   their own instruction in its output. Then run `python3 ~/.claude/scripts/review_scope.py advance`.

6. **Push:** `python3 ~/.claude/skills/shared/push.py --caller yolo`. It gates the published state (skipping a tree
   step 4 passed), forecasts where the review bookmark will stand, pushes, publishes the bookmark, asks the other
   machine to pull, lists CI runs when the repo has workflows, and ends on the bookmark's status line. Report both
   bookmark lines.

7. **Watch CI, hand off other repos and settle an unset `PEER_CLONE`** as the "After the push" section of
   `shared/sync-and-push.md` describes.

## Report

One short block: the commits made (hash and subject), anything left out of them and why, debug prints kept, review
findings from the scan with your one-line reading of each, and the push step's lines as it printed them, its status
line last.

## Out of scope

- Do NOT run review-auto, `/reflect`, `/clean-code`, `/docs-relevance` or `/screenshot-relevance`; that is `/wrap-up`.
- Do NOT run `git add`, `git commit` or `git push` directly; `commit.py` and `push.py` carry the checks.
- Do NOT move a finished plan, close a memo the change set does not deliver, or rebase a diverged branch.
