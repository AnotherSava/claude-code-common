---
name: feedback_measure_gaps_as_empty_space
description: A gap quoted from a screenshot is the blank space between the text's pixels, not row-to-row pitch
metadata:
  type: feedback
---

When reporting the gap between two lines of text in a screenshot, measure the empty space from the lowest
text pixel of the upper line to the highest of the lower one, and quote the ordinary row gap beside it for
scale. Do not quote the distance from one row's top to the next.

**Why:** on 2026-12-25 a tooltip gap was reported as "61px" (row pitch). The user read it as blank space,
asked for "40px instead", and then had to ask what the empty space actually was (37px against 16px between
ordinary rows) before the request made sense.

**How to apply:** measure ink-to-ink with a pixel scan of the image, and state which measure the number is.
