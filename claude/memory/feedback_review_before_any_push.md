---
name: feedback_review_before_any_push
description: A review runs before any push, including pull request branches pushed to a fork for a third-party repo
metadata:
  type: feedback
---

Work is reviewed before it is pushed anywhere, and that includes branches pushed to a fork to open pull requests against a third-party project. The order is review, then commit and push, then open the pull request.

**Why:** on 2026-12-23 the plan offered was to push two pull-request branches to the user's fork first and run `/wrap-up` afterwards. The user stopped it: the wrap-up's review has to come before the push. Both branches were then reviewed with `review-auto`, which found and fixed real defects (a stray `.orig` backup that would have shipped, and a change that reached further than its description) before anything went out.

**How to apply:** when a reply would offer to push branches for a pull request, run `review-auto` on each branch first, in fix mode with the target project's own gate, and present its triage before asking for the push. A branch in a repo `/wrap-up` does not cover, such as a gitignored fork checkout, gets its own review run. Related: [[feedback_post_iteration_cleanup]].
