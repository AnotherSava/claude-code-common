---
name: feedback_upstream_report_stays_on_topic
description: An upstream issue or PR carries only findings about the problem it reports; side experiments stay out even when measured
metadata:
  type: feedback
---

An issue or PR filed in someone else's repo reports one problem and the evidence for it. Measurements from experiments that turned out not to explain that problem stay out of it, even when they are true and look useful to the maintainer.

**Why:** on 2026-12-24 a draft upstream issue about slow route planning carried a second section on a memory-cap experiment that had been ruled out as the cause in game. The user asked to drop it as unrelated.

**How to apply:** before showing a draft, cut every section whose finding does not bear on the reported problem. A separate finding worth reporting gets its own draft, offered separately.
