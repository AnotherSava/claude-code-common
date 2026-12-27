---
name: feedback_memory_over_run_time
description: On the Windows machine memory is scarcer than run time; pick the option that uses less memory and accept a slower run
metadata:
  type: feedback
---

On the Windows machine, memory is the scarcest resource, scarcer than execution time. When choosing how many processes
to run, how many workers to start or how much to cache, take the option that uses less memory and accept a slower run.

**Why:** the user said so on 2026-12-26 about a test suite split over several processes.

**How to apply:** measure peak memory beside the time before settling a process count, and report both. That suite went
from three processes to two: 15 seconds slower, 1.45 GB reserved at the peak where three took 1.9 GB. Look first for
memory reserved and never used, such as the per-thread buffers in
`~/.claude/learnings/python-native-libraries-size-by-core-count.md`.
