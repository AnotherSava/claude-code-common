---
name: feedback_do_it_dont_offer_a_memo
description: A concrete item settleable now is not closed with "Memo it?" — on the surface being changed it gets done and reported, on another it is offered as a fix; memos are for dropped ideas and work that cannot happen now
metadata:
  type: feedback
---

When something concrete turns up that I can settle now — a discrepancy, a misfiled section, a
count that disagrees — don't close with "Memo it?". On the surface I am changing, do it and report
it. On a different surface, offer the fix and make it once the user accepts that offer: CLAUDE.md
sends anything wider than the code being edited to an offer, and every answer below is an answer to
one. The offer's wording is in the Length section of `../output-styles/action-first.md`; it depends
on whether the reply has another ask, and a yes to that other ask does not accept it.
Memos are for ideas the user drops and for work that genuinely cannot happen now (another box with
no live session, a decision that is theirs to make).

**Why:** twice on 2026-09-26 an offered memo came back as "do it right away" and "why memo? if you
want to do something with it, do it now". Again on 2026-10-08, as "2 fix it now", and on 2026-10-09
as "why don't you fix it". On 2026-12-19 two "Noticed elsewhere: … Memo it?" lines in a game bot's
session, one on a shop read saved under a junk name and one on a visit that left the game mid-screen,
were both answered "fix". The action-first output style's own park-it line had prescribed the offer.

**How to apply:** before writing a park-it line, ask whether the fix is reachable now; if it is,
the line offers the fix in place of the memo. See [[feedback_gap_in_a_gate_is_a_fix]]. The
off-surface sentence in the Length section of `../output-styles/action-first.md` restates this
test, since the style is the text read when the line is written; a change to what counts as
reachable now changes both.

**Reachable now is the whole test — do not add a second one about the KIND of fix.** A gap with no
existing gate to extend is not thereby a memo: that an adoption is new machinery says nothing about
whether it can be done today. The 2026-10-08 case was a repo with no CI at all, recommended as a
memo on exactly that reasoning while the adoption was one workflow file and a container rehearsal.
Having answered "yes, reachable", that is the answer.

**Reachable now includes reachable through the owning repo's live session.** A stale file in
another repo whose session is live is offered as a fix; accepting it sends a message to that session
(the `peer` skill), then a read of its diff against the evidence once it reports. On 2026-12-13 a reply about a learnings file
that research had just shown out of date closed with "Updating it belongs to the dotfiles repo's
session. Memo it?", and the answer was "reach out to it and make sure proper updates as performed".
See [[peer_messaging]].

**A step that forbids the fix defers it; it does not turn it into a report.** The since-removed `/commit` could change no
files outside its own sub-skills, so a sibling defect its `/docs-relevance` run found — the same race
in `cleanup-tauri.sh` that the change set had just fixed elsewhere — was carried as "still open"
through the end of `/wrap-up`. Once the fix is reachable, the blocking step ending is when it
happens; the report goes beside it, never instead of it.
