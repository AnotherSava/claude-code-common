---
created: 2026-12-29 15:49:51
---

# Run review-auto's polish in a sandbox so a take-back leaves nothing behind

Run review-auto's two polish passes in one sandbox, review the patch there, and write to the real tree only to apply that patch, so a take-back is the exact reverse of one patch. Design by the shepherd session, 2026-12-29, read against the code at 135f7dc and not run.

**The bug.** `takeBack` inside `polish()` (`claude/workflows/review-auto.js`) restores only the files the passes reported, lists what still differs, and runs no gate. In isekai-slow-life run wf_c4357c47-72e, clean-code renamed a function with a script and left tests/test_game_stats.py and tests/test_parts.py out of its report; after the revert both kept the new name and the project's tests failed. The bookmark was right, only the working tree broke. The cause is attribution: a revert in a shared tree must guess which edits were the polish's, reports are incomplete, and a tree diff also holds other sessions' writes.

**Design.**
1. Snapshot the real tree (`before`).
2. Create one sandbox for the whole polish with `claude/scripts/worktree-sandbox.py create`; clean-code runs in it, then docs-relevance in the same one.
3. Take the patch from it (`patch --binary`). Pass reports only describe triage rows; a patched file no report names is listed as an unreported edit.
4. Compute `after` without a checkout: scratch index seeded with `before`, `git apply --cached`, `git write-tree`.
5. Review `base..after`. A silent lens, an unverified finding or a confirmed defect: remove the sandbox and stop. The real tree was never written, so the bookmark can be recorded at the reviewed tree.
6. Passed: plain `git apply` to the real tree, never `--3way`. Refused means another session edited the same lines: drop the polish and report it.
7. Snapshot (`applied`) and run the gate in the real tree, since a sandbox's gate verdict is not the repo's.
8. Gate passed: keep, record `after`; anything in `applied` beyond it is another writer's, for the next review.
9. Gate failed: `git apply -R` the same patch and snapshot again. Equal to the tree before step 6 needs no second gate; a difference is another writer's, listed. A refused reverse leaves a gate-failing polish in place: no bookmark, and that leads the report with the patch path.

This reviews before the gate, the reverse of today; the price is review tokens on a polish whose gate then fails.

**Holds the earlier decisions.** The take-back stays whole, never per file (`.claude/memory/review-auto-revert-and-agent-type.md`). `review_scope.py revert` goes away, which narrows the open memo on the polish revert and the auto-mode classifier to one command, `git apply -R`; whether the classifier accepts it is not measured.

**Measure or settle first.**
- clean-code has never run in a sandbox: its scope detection in a detached worktree whose HEAD is the carried-in commit is unverified.
- `worktree-sandbox.py patch` omits files untracked in the sandbox unless `git add -N` runs first.
- The sandbox is built from the live tree, not from `before`, so a write in between breaks step 4. Building it from `before` (`git worktree add`, `git read-tree --reset -u <before>`, a commit) would close that; untested.

**Smaller step, if the sandbox work waits:** when the tree after a take-back differs from `before`, run the gate and lead the polish report with a failure. Not an agent deciding which leftover files were the polish's, which is attribution by judgement.
