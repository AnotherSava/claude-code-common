---
name: feedback_dropdown_over_dialog
description: A long dropdown list inside a dialog opens over it, fixed to the window and capped to it, instead of lengthening the dialog
metadata:
  type: feedback
---

A dropdown or combo list that can run long opens over the dialog it sits in. It is positioned against
the window, below its field or above it when there is more room there, and capped to the space left so
it never runs past the window edge. Laid out inside the dialog instead, it lengthens the dialog's own
scrolling box, and the dialog ends up with a scroll bar of its own beside the list's.

**Why:** on 2026-12-15 a name picker in a small edit dialog listed a convention's few hundred names.
As an absolutely positioned list inside the dialog it gave two scroll bars, one for the dialog and one
for the list, and the user called it poor.

**How to apply:** for any list whose length depends on data, place it with fixed positioning from the
field's bounding rectangle, keep it in place while the dialog scrolls or the window resizes, and give
it one scroll area. Related: [[feedback_help_text_keeps_its_height]].
