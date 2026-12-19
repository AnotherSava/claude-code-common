# Resolving conflicts in the middle of a rebase

Two things behave differently while `git rebase` is stopped on a conflict, and both fail quietly.

## `@{upstream}` stops resolving

A stopped rebase leaves HEAD detached, so `@{upstream}` (and `@{u}`) has no branch to read from:

```
$ git show @{upstream}:scripts/README.md
fatal: HEAD does not point to a branch
```

Redirected into a file, that failure leaves the file empty, since the shell creates it before git runs. A script that then reads the file
and appends to it writes a truncated result, which commits cleanly. Measured 2026-11-03: a merged
README came out holding only the appended section, and only a re-read before `rebase --continue`
caught it. Name the ref outright for the whole rebase (`upstream/master`, `origin/main`), and make any
script that edits a file it read check what it read (`assert s.startswith(...)`) before writing back.

## `--ours` and `--theirs` are swapped

A rebase replays your commits onto the target, so during it:

- `--ours` is the branch being rebased **onto**: upstream's version.
- `--theirs` is the commit being replayed: your local version.

`git checkout --ours -- <path>` therefore takes upstream's copy, which is what you want when the local
commit's change to that file has become redundant. In a merge the two words mean the opposite.

## Two sides adding the same mechanism

If upstream independently builds what a local commit added (the same directory, script hook or cache
key), the conflict is `AA` (both added) on the shared files. Take upstream's copy of everything the two
sides share. Then reduce the local commit to what upstream lacks, renamed or renumbered to fit
upstream's layout, instead of hand-merging two implementations of the same thing.

## Upstream deleted the block the local commit sits in

When upstream prunes a file (a test suite cut down, a page rewritten in new markup) and a local commit added
lines inside what it removed, the conflict shows HEAD empty or rewritten and the local side as the whole old
block, context included. Merging the two brings the deleted code back. Take upstream's copy with
`git checkout --ours`, then re-add only the local commit's own hunk, read from `git show <commit> -- <file>`:
in upstream's new shape, or in a file of its own so later syncs do not conflict there again. Later local
commits that edit those lines conflict the same way, and the same resolution applies, carried into the new
place. Measured 2026-12-19 rebasing a fork onto a release that pruned a dispatcher test file to a fraction
of its size: the fork's three tests moved to their own suite, and a docs page rewritten in class-based markup
got the fork's entries rewritten in that markup.
