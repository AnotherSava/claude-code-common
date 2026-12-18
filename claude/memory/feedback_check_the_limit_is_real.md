---
name: feedback_check_the_limit_is_real
description: An accurate report of a limitation is not the end of the work — check whether the system already holds the evidence you said it lacked, whether the general rule you are applying even has its premise here, whether a later step already owns the work you are offering to do, whether another of the user's projects already built it, whether the component performing the action already knows the fact, and, before designing a way to obtain data, whether the app already stores it or a plan in `docs/plans/` already decided it
metadata:
  type: feedback
---

**An accurate report of a limitation is not the end of the work.** Before settling
for describing a limit honestly — a ladder of weaker/stronger options, a "claim vs.
verified" distinction, a hedged label — check whether the limit is actually
removable. Ask specifically: **does the system ALREADY contain the evidence I said
it lacks?**

**Why:** seen 2026-08-30. Asked to design cross-machine sender identity, I correctly
established that a fleet-wide shared bearer token proves "a token-holder", not "which
machine", proposed an honest three-level attestation ladder, and stopped. Oleg asked
whether I had considered addressing it. I had not — and the answer was sitting
unused: the listener is tailnet-scoped, so WireGuard had **already** authenticated
the node, and the code was discarding that result to read a self-declared string. One
`tailscale whois` call turned a claim into a checked fact, with no new secret and no
rotation burden. The honest ladder was accurate and premature. Note the near miss on
the other side too: the first fix I reached for was per-device tokens — more
machinery, weaker result — because I was thinking about what to *add* rather than
what was already there and unread.

**How to apply:** the tell is proposing a *vocabulary* for a limitation (levels,
hedged labels, "unverified") instead of a fix. That is the moment to ask what already
authenticated, already validated, or already decided this upstream — a transport, a
kernel, a daemon, a prior gate. Distinguish a limit that is **inherent** (a raw
socket writer cannot observe delivery; no amount of design changes that) from one
that is **incidental** (we simply never asked the daemon). Say which kind it is, and
for an incidental one say what would remove it. See [[feedback_indicator_certainty]]
for the other half — once a limit genuinely is inherent, never dress it up as
certainty — and [[feedback_ship_the_ladder]], which is about decomposition rather
than about whether the ceiling is real.


## A second shape: a general limit whose premise does not hold here

**A rule that is true in general can be absent in your specific case, and reporting it as a blocker
makes it true.** Seen 2026-09-02. Twice in one session I declared documentation work blocked on
something external — "these three screenshots need a re-capture on a live game table", and "you need
two captures over known backdrops to separate a subject from its background" — and both were correct
general statements, misapplied. The two-backdrop solve exists because colour *and* coverage are
unknown at a boundary pixel; those subjects were rounded rectangles, so their **geometry** supplied
the coverage and a single existing capture was enough. Nothing was blocked. By then the blocker had
been written into a memo and a screenshot manifest as fact, and the proposed unblocking involved the
user setting up a table and editing site CSS — for work that needed neither.

The tell differs from the sender-identity case. There the question is *what already decided this upstream*;
here it is **does this general rule's premise actually hold for my subject?** A method's precondition
is a property of the method, not of the world, so check the subject against it before reporting the
subject as the obstacle. Both times the correction was the user asking nothing more than "why do you
need that?" — which is the question to ask yourself before writing a limitation down, because once
it is in a memo it stops being re-examined.

Reading primary source is where this bites hardest, because a correct read feels like the end of the
check. On 2026-09-16 three claims in one session came from reading Chromium correctly and then inferring
which branch applied: a redirect that only happens logged out, reported as "this star is required"; a
shortcut-cleanup path matching on exact URL equality, reported as "deleting the history takes the
shortcuts with it" when zero of 703 URLs matched; and a deletable-row rule stated without noticing the
row in front of me was bookmark-backed. Each time, one read of the user's own profile settled it in
seconds. Source gives you the rule; only the system tells you which branch ran.

## A third shape: already owned by a later step

**Check whether something you are about to hand the user is already owned by a step that runs
later.** Seen 2026-09-03. Closing out a session I reported the remote being three commits ahead
as an open decision and offered to work out the safe stash/fast-forward sequence, when `/commit`
step 1 already does exactly that, cites the learning for it, and had been read in that same
session an hour earlier.

The tell is offering to *do* something rather than reporting a limit, and the cost differs from
the first two shapes: not a false blocker, but redundant triage handed to the user, plus a second
and worse implementation of a procedure that already exists. Before flagging anything at a
handover point, ask which step owns it; if a later one does, say nothing and let it run. The
correction was "sync should be part of commit skill, isn't it there already?", which is the same
one-line question as in both cases above.

## A fourth shape: already built in another of the user's own projects

**Before proposing to build a mechanism, check whether one of these projects already implements it —
and is merely switched off.** Seen 2026-09-24. A turn died with "your computer went to sleep
mid-response", and I offered three fixes, all of them new machinery: wrap `claude` in `caffeinate`
from `.zshrc`, raise the battery idle-sleep timeout, or plug in. The correction was "discuss with the
dashboard agent — I want the laptop held awake only while an agent is working or waiting." The
dashboard already had `src-tauri/src/lid_awake.rs`: the sudoers grant installed two months earlier,
an `is_busy` predicate covering exactly working-or-waiting, and a mode key defaulting to off. It had
recorded the session as Working for eight minutes before the sleep and held nothing, because the
policy said not to.

The tell is offering to add a wrapper, a hook or a setting so that **the machine** behaves
differently. Sleep, notifications, the tray, the clipboard, cross-session state — each of those
surfaces already has an owner among these projects, and the gap is usually a default rather than a
missing feature. Ask which project owns the surface before designing anything, and message that
session on whichever machine it runs, as the `peer` skill describes. See
[[feedback_check_live_sibling_session]] and [[peer_messaging]].

## A fifth shape: the component that performs the action already holds the fact

**"Nothing records it" is a missing field, not a missing capability.** Seen 2026-10-01. Asked why a
relayed request to pull could not return a session to its CLEAN state, I reported that the dashboard
"cannot tell a relayed request from a typed one". Oleg's whole reply was one question: *"it is the
dashboard that relays message to remote maching in the first place, why can't it perform the test?"*
It does — the receiving dashboard writes the frame into that session's inbox itself and logs the write
against the receiving row, so at that instant it holds exactly the fact I had called unknowable.

What made it easy to get wrong is that two *narrower* sources each said something true. An audit
finding said nothing on the session row **records** that a relayed frame was written; a memo said the
dashboard "cannot **currently** tell it from a human prompt". Neither claimed the capability was
absent, and collapsing both into one flat sentence is what produced a false limitation — then
published it in a plan, with a design built around avoiding it.

The tell is narrower than the first shape's and worth holding separately: a claim shaped **"X cannot
know Y"** about a component that performs Y's cause. Whoever does the thing knows it happened;
whether anybody wrote it down is a different question with a different answer and a much cheaper fix.
So locate the action before describing the limit — and when a source says "nothing stores" or
"currently", carry that scope into the claim rather than rounding it up. See [[feedback_no_guessed_facts]]
for the general form of widening a supplied fact, and [[feedback_state_the_enforcement_reach]] for the
mirror case of concluding more broadly than the check you cite.

## A sixth shape: designing a way to obtain data the app already stores

Seen 2026-12-17. Asked to design how other members could enter their own source logins on a setup page, I
drafted an encrypted per-user credentials table, a token cache keyed by user, and the failure routing it needed.
Its only use was reading each member's tickets. Oleg asked: *"don't we have a list of all the participants of all
the events anyways?"* We did. The sync already stored every game's player names without any login. A plan in the
same repo's `docs/plans/` had already designed matching members against those names, six weeks earlier.

The tell is a design whose purpose is to **obtain** a fact: a new credential, a new API call, a new table. Before
drafting it, check two places. First, what the app already stores that answers the question (the database, the
last sync's output). Second, what the repo's own plans already decided about it. Grepping `docs/plans/` for the
feature's nouns takes seconds, and it would have turned the design question into "finish what the plan
started".
