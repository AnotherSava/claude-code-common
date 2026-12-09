---
name: feedback_drain_before_restart
description: Before restarting a long-running worker for a deploy, pause it so its running job goes back to the queue at a step boundary; never kill it mid-job
metadata:
  type: feedback
---

Before a deploy restarts a long-running worker (a bot, a job runner), pause it first, so the job it is running goes back to its queue at the end of the current step, then restart. Never kill it in the middle of a job.

On 2026-12-08 a restart cut a game bot's shop purchase off part-way: the shop readings it had taken were lost, and the rerun started from a stale reading and raised a false issue. Waiting for the whole task to finish was the first fix and still let a long task hold the deploy for up to 15 minutes or be killed after it. The user: "maybe restart in the middle of the task is not such a great idea? why don't you pause first - so that task would reschedule, and then restart".

**Why:** a job killed mid-step leaves its target in an unknown state and loses what it had gathered; one put back at a step boundary resumes cleanly after the restart.

**How to apply:** give the worker a pause that requeues the running job at its next step boundary, make the deploy send it and wait for the worker to report idle (with a cap), then restart.
