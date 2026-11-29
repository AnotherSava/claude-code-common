---
name: feedback_form_asks_only_what_source_lacks
description: A form asks only what the source cannot supply; derive and hide the rest, and offer a closed set as a preselected drop-down
metadata:
  type: feedback
---

A form asks the user only for what the app cannot read off its source. An input the app can derive is derived,
and its field is hidden rather than prefilled. An answer drawn from a closed set the app can list is offered as a
drop-down, preselected by a guarded match to the user, never as a text box to type a spelling into.

In the scheduler's add-event dialog that meant: the kind of sheet read from the sheet in place of a type
drop-down, the convention's days from the title's year, the weekday tabs and the crew's hotel stays, the zone from
a known venue, and the volunteer's name picked from the sheet's own names with theirs preselected.

**Why:** asked for on 2026-11-28, one field at a time, ending with "why does it ask for my name on the sheet, if
you already know my name". Offered prefilled-and-editable dates against hidden fields, the user chose hidden.

**How to apply:** before adding a form field, ask whether the source, the signed-in user or earlier records
already hold the answer. A preselection is a guess, so guard it: exact first, a near match only when unique, and
nothing preselected rather than a wrong one. Related: [[feedback_ask_only_what_changes_the_build]].
