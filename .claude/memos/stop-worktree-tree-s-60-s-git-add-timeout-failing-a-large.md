---
created: 2026-11-27 16:16:14
---

# Stop worktree_tree's 60 s git add timeout failing a large change set and leaving a stale lock

Measured 2026-11-27 on the Windows box during a /wrap-up over a 200-file change set. gate_pushed_tree.py --record calls worktree_tree in claude/scripts/review_scope.py, which runs git add -A into a scratch index with timeout=60. It timed out (subprocess.TimeoutExpired, exit 1, traceback), so the gate never ran, and the killed git left .git/review-scope-index.lock behind. Every later snapshot would then fail on the lock until it was removed by hand. Timed by hand right after: 41.6 s for the same git add -A, and 13.1 s once git status had refreshed the real index's stat cache, which the scratch index is copied from. Next step: refresh the real index before copying it (git update-index -q --refresh, or the stat refresh git status does), raise or drop the timeout for the add, and remove the scratch index lock in the finally block when the add is killed. Then report a timeout as the gate not running, never as a traceback.
