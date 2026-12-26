---
name: feedback_uncontrolled_anomaly_not_evidence
description: an anomaly seen once in an uncontrolled run is no evidence against an option that measured fine; run a control first
metadata:
  type: feedback
---

An anomaly seen once in an uncontrolled run (a live desktop, a shared machine) is not evidence against an option that otherwise measured fine. Before citing it, run a control that separates the pipeline from the environment, such as the same input through both options at once. Until then, call it unexplained and give it no weight.

**Why:** on 2026-12-23 a session kept software video encoding over hardware, citing one mostly black hardware clip it could not reproduce. The user pointed out that the desktop was in use by other programs, so a black area could be real screen content. Recording the same region with both encoders at once then gave matching frames.

**How to apply:** when one unreproduced result tips a decision, build the control first, or present the options as equal and let the user choose. The capture-side method is in `learnings/windows-screen-region-recording.md`.
