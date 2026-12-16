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

Render the list outside the dialog's box when the dialog or any ancestor has a `transform`, `filter`,
`perspective`, `contain: paint` or `will-change: transform`: each of those becomes the containing block
for fixed descendants, so the list is positioned and clipped against the dialog again (a dialog centred
with `translate(-50%, -50%)` is the common case). Portal it to `document.body`, except inside a native
`<dialog>` opened with `showModal()`, where content outside the dialog sits under the top layer and is
inert; there, give the list the `popover` attribute and open it with `showPopover()`, which moves it to
the top layer above the dialog (the attribute alone only hides it). The popover's default style centres it
with `inset: 0` and `margin: auto`, so set `inset: auto` and `margin: 0` before placing it from the field's
rectangle.
This is the behaviour the HTML and CSS specifications define, not measured in the case above.
