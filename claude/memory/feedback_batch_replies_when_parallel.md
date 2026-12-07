---
name: feedback_batch_replies_when_parallel
description: With several requests in flight at once, finish or block every one of them, then answer them all in one reply
metadata:
  type: feedback
---

When the user has stacked several requests while I am working, and more arrive mid-turn, do not reply to each as it finishes. Carry every item until it is done or blocked on something only the user can give, then send one reply that covers all of them. A watch still running (a scheduled run, a background job) counts as unfinished: say once that the reply waits on it, rather than reporting the items around it piecemeal.

**Why:** the user said so outright while six or seven items were open in one session: "since we are working on several items at the same time, wait for all of them to finish or get blocked, then answer on all at once". A reply per item buried the ones that needed them under the ones that did not.

**How to apply:** keep a running list of the open items; when one finishes, move to the next instead of writing it up. The single reply groups items as done, blocked (with the one question each needs), and still being watched. A question the user must answer to unblock an item is asked once, together with the others, not in its own turn.
