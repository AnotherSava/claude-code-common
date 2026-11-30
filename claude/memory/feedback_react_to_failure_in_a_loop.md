---
name: React to failure in a loop, don't re-verify every pass
description: In a polling loop, hold the handle and re-check the surroundings only after a call through it fails; verifying every precondition on every pass pays the cost each time for a state that rarely changes
type: feedback
---
In a loop that repeats an operation through a connection or handle, keep the handle between passes and fall back to the slow checks (is the process running, reconnect, re-identify) only when a call through it raises. Do not re-verify on every pass that everything is still in place.

**Why:** On 2026-11-29 a polling loop checked the process list and reconnected before every look at a device. The user asked: "can't you use error handling instead - to react if something goes wrong instead of checking if everything is right each time?" The process-list check alone was 564 ms of a 1.6 s pass, and the pass dropped to about 0.7 s once the checks ran only after a failure. The general rule is my reading of that one question.

**How to apply:**
- Make the calls through the handle raise a distinct error when the other side is gone, and catch that one error at the point that can rebuild the handle.
- Keep the slow checks as the recovery path, so the loop still works from a cold start and after the other side restarts.
- Test the recovery by breaking the connection on purpose, since the normal path never exercises it.
