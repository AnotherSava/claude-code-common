---
name: feedback_scope_by_location_glob
description: Extending a check or config to newly found files means location globs that also catch future files of that kind, never a list of the files found today
metadata:
  type: feedback
---

When a check, lint scope or config is extended to files found outside its current reach, write the
extension as a glob over the location those files live in (`models/**/*.py`, `.claude/**/*.py`),
not as an enumerated list of the files that happen to exist now.

**Why:** the user, asked to widen a repo's ruff gate to eight Python files outside `src/` and
`tests/`, said "not for those exact files - use some wildcards to cover future files with similar
locations too" (build123d-models, 2026-11-27). A list of today's files leaves the next file in the
same place unchecked, which reopens the gap the extension closed.

**How to apply:** group the found files by the directory pattern they share and cover each pattern.
Where a rule must be relaxed for one kind of file, scope the exemption by glob too
(`"models/**/dimensioned_drafts/*.py" = ["E402"]`) and say why beside it. Related:
[[feedback_gap_in_a_gate_is_a_fix]], [[feedback_fix_the_class_not_the_instance]].
