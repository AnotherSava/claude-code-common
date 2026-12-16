---
name: feedback_do_it_dont_offer_a_memo
description: A concrete item settleable in this session gets done and reported, not closed with "Memo it?" — memos are for dropped ideas and work that cannot happen now
metadata:
  type: feedback
---

When something concrete turns up that I can settle in this session — a discrepancy, a misfiled
section, a count that disagrees — do it and report it; don't close with "Memo it?". Memos are for
ideas the user drops and for work that genuinely cannot happen now (another box with no live
session, a decision that is theirs to make).

**Why:** twice on 2026-09-26 an offered memo came back as "do it right away" and "why memo? if you
want to do something with it, do it now". Again on 2026-10-08, as "2 fix it now", and on 2026-10-09
as "why don't you fix it".

**How to apply:** before writing a park-it line, ask whether the fix is reachable now; if it is,
the line becomes the fix. See [[feedback_gap_in_a_gate_is_a_fix]].

**Reachable now is the whole test — do not add a second one about the KIND of fix.** A gap with no
existing gate to extend is not thereby a memo: that an adoption is new machinery says nothing about
whether it can be done today. The 2026-10-08 case was a repo with no CI at all, recommended as a
memo on exactly that reasoning while the adoption was one workflow file and a container rehearsal.
Having answered "yes, reachable", that is the answer.

**Reachable now includes reachable through the owning repo's live session.** A stale file in
another repo whose session is live gets a message to that session (the `peer` skill), then a read
of its diff against the evidence once it reports. On 2026-12-13 a reply about a learnings file
that research had just shown out of date closed with "Updating it belongs to the dotfiles repo's
session. Memo it?", and the answer was "reach out to it and make sure proper updates as performed".
See [[peer_messaging]].

**A step that forbids the fix defers it; it does not turn it into a report.** The since-removed `/commit` could change no
files outside its own sub-skills, so a sibling defect its `/docs-relevance` run found — the same race
in `cleanup-tauri.sh` that the change set had just fixed elsewhere — was carried as "still open"
through the end of `/wrap-up`. Once the fix is reachable, the blocking step ending is when it
happens; the report goes beside it, never instead of it.
