#!/usr/bin/env bash
# What /yolo and /wrap-up run before they commit here. This repo commits straight to main and has
# no CI, so nothing else reads a change on its way in.
#
# What makes a defect here expensive is reach rather than severity: everything under `claude/` is
# symlinked into `~/.claude/` on both machines, so a broken hook fires at every session start
# everywhere, and a broken convention reaches every other repo on the machine — its migration editing their
# files, its rule standing in front of their commits.
# Three suites already existed to catch exactly that and nothing ran any of them.
#
# Deliberately absent: a linter. There is no lint config in this repo and adopting one is its own
# decision with its own baseline to triage, not something to smuggle in behind a commit gate.
# The ~/.claude symlinks are asserted here without a line of their own: the "Conventions — this repo"
# run below includes the universal rule install-links-present, which imports `check-install.py`'s
# LINKS, so every link listed there is checked at every commit, as it is at session start.
#
# Prerequisite is `python3` on PATH. Its absence fails rather than skips: a check that cannot tell
# "passed" from "never ran" turns an open problem into a closed-looking one.
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 2

status=0

# Buffer each suite and print its detail only when it fails. The authoring gate alone prints a line
# per assertion, and a wall of `ok` at every commit is how a gate stops being read — but a silent
# pass is the other failure, so the tally line always shows.
run() {
  local label="$1" out
  shift
  out="$(mktemp)"
  if "$@" >"$out" 2>&1; then
    echo "==> $label — $(tail -n 1 "$out")"
  else
    echo "==> $label — FAILED"
    cat "$out"
    status=1
  fi
  rm -f "$out"
}

# The authoring gate for the conventions. Its failure is the one here that reaches other people's
# repositories: a version whose README is missing a section is one `/adopt` walks everywhere, a rule
# named by no version or a version naming a rule with no file, and above all a rule that returns a
# clean list for a tree it should have refused — each of those ships from here into every repo's
# commit gate. Every rule is exercised against a conforming and a violating tree the test builds
# itself, which is why it is worth the seconds it takes.
run "Conventions — authoring gate" python3 claude/conventions/tests.py

# The checker every repo's commit gate runs, pointed at this one. A repo that authors the rules is
# also a repo they apply to, and exempting it would be the one place a rule could ship that its own
# author's tree fails. Which rules run here is read off this repo's adopted number, exactly as it is
# anywhere else.
run "Conventions — this repo" python3 claude/conventions/check.py .

# Two silent data-loss bugs shipped in memos.py within a day of each other, both exiting 0 with a
# plausible line. That suite pins the cases where a string comparison and a directory entry
# disagree, which is the class neither bug announced.
run "memos.py" python3 claude/tests/memos.py

# The memos page opens and closes split panes in the user's sessions from a keymap command. That suite pins
# that it closes only its own page, and puts back only a split it created or showed.
run "memos_panel.py" python3 claude/tests/memos-panel.py

# The install blocks in README.md against check-install.py's lists. Measured 2026-09-16: the
# `~/.claude/conventions` link was in both blocks and in neither list, so it existed on neither
# machine and the session-start check called the install clean on both — every documented
# conventions command failed while nothing anywhere said why. Three copies of one contract, paired
# by hand until this ran.
run "install links" python3 claude/tests/install-links.py

# The scanner `shared/commit.py` runs before every commit, against its own controls. It replaced prose
# that each run reimplemented, and both failures the prose warns about recurred on 2026-10-08: a
# scan reading no files and reporting "none", and a candidate set of English words whose 1083
# matches buried every real hit. A control that cannot fail loudly is the one thing this scanner
# must not ship, so its self-test asserts each one fires rather than that a clean tree is clean.
run "confidentiality scan" python3 claude/scripts/scan-commit-confidentiality.py --self-test

# Every .py here against the oldest interpreter a caller can hand it. macOS ships 3.9 as
# /usr/bin/python3, and a non-interactive ssh resolves to it rather than to the Homebrew 3.14 the
# same machine uses interactively — so nine `tuple[...] | None` annotations under
# claude/conventions/ left the engine unimportable over there: fifteen repos reported as having
# nothing to adopt, no repo's gate able to run, every one of those files correct on 3.10 and up.
run "python baseline" python3 claude/tests/python-baseline.py

# The co-tenancy linter three project repos call from this one copy. A regression here is silent in
# the worst way the fleet knows: the arrangement it guards already cost 41 hours of a commercial
# site serving a neighbour's application with every conventional check green.
run "ingress-lint.py" python3 claude/tests/ingress-lint.py

# The port allocator, and the registry it hands out from. Two claims on one number is a port given to two
# projects, and the registry is edited by hand as often as by the allocator — so the committed file is run
# through its own checker here, not only the code that writes it. The suite stubs the live probe; the
# `check` below is what reads this machine.
run "ports.py" python3 claude/tests/ports.py
run "ports registry" python3 claude/skills/ports/scripts/ports.py check

# The shim those dev servers start through, driven for real on both its branches against a scratch registry.
# The suite above writes its filename into fixtures and never calls it, so until this ran, the one piece of
# the ports skill no check executed was the piece every launch goes through. Its Windows half is where that
# costs: an argv array under `shell: true` is concatenated unescaped, cmd.exe re-splits every argument at its
# spaces, and a checkout under `C:\Users\First Last\` then cannot start — reporting a missing file rather
# than anything about a port.
run "dev-port.mjs" node claude/tests/dev-port.mjs

# The dev-server deploy, run for real against a stand-in server, a scratch registry and no tailnet. A server
# that inherits the caller's output stream hangs anything reading the deploy to EOF while the script itself
# exits 0, so no other check notices, and a tool that waits only for the process to exit never shows it.
run "deploy dev server" python3 claude/tests/deploy-dev-server.py

# How every deploy target and the cleanup script read their settings, and which target `deploy` reaches. Both
# run in every project on both machines, so a precedence or dispatch slip here mis-deploys all of them at once.
run "deploy config" python3 claude/tests/deploy-config.py

# The repo-root resolver those two share. One function now answers "which directory is this project" for every
# deploy and publish target plus wrap-up's wrapper reporter, where two near-identical copies and an inline
# git-top-level lookup stood before — so a defect in it reaches every one of them at once, and the anchor being
# an argument makes a caller passing the wrong one a failure the separate copies could not have. The deploy
# suite above covers one caller from the root; the subdirectory walk, the anchor isolation and both fallbacks
# are only pinned here.
run "repo-root.sh" python3 claude/tests/repo-root.py

# The message checker the pre-push hook below calls in every repo that has adopted these
# conventions, so a false positive there stops real work while a false negative is the hole the
# checker exists to close.
run "commit messages" python3 claude/tests/check-commit-message.py

# The gate run before every push from `shared/push.py` (behind /yolo, /wrap-up, /release and /pr-merge)
# and /pr-create. It skips a run whose tree the pre-commit run already passed, and nothing after it
# measures the push, so a wrong skip publishes a tree no gate passed; the cases try to make it skip when it must not.
run "gate pushed tree" python3 claude/tests/gate-pushed-tree.py

# The one place a commit is made, for every skill that commits. A commit holding a path someone else staged, a
# blocking privacy finding or content the review never read is in history by the time anyone looks.
run "shared commit" python3 claude/tests/commit.py

# The one push every pushing skill makes. A push over a failing gate, or a report missing the bookmark's state, is
# what each case tries to produce.
run "shared push" python3 claude/tests/push.py

# Only shared/commit.py commits. A skill granted `git commit`, or a script running it, makes commits that skip the
# exact staged set, the message check, the privacy scan and the signature.
run "no raw commits" python3 claude/tests/no-raw-commits.py

# The sandbox a sub-skill reviews instead of the user's tree. A change set it fails to carry in is a
# review that reports success over files it never saw.
run "worktree sandbox" python3 claude/tests/worktree-sandbox.py

# The worktree a worker starts in and the brief the SessionStart hook hands it. A brief that reaches a session outside
# its worktree, or a worktree made inside another repository, is wrong in every repo on both machines at once.
run "worker" python3 claude/tests/worker.py

# The relay subcommands that type into another session, the check on who sent a relayed brief, and the
# pull request sent after a push. A receipt reading as success when nothing was typed leaves a peer
# believing a session was cleared or ended.
run "peer relay clear" python3 claude/tests/peer-relay.py

# The global pre-push hook, which every push on both machines runs and which nothing else tests. A
# review of one change to it found three defects, each of which let a push through that it existed
# to stop or stopped one it had no reason to. Most cases are a real push to a bare repo on disk, and
# the whole run is sealed from this machine's git config and signing key.
run "pre-push hook" bash claude/tests/pre-push-hook.sh

# The global pre-commit hook, the last thing between a transcrypt secret and a plaintext commit. The
# case it most needs to cover is a clone not yet unlocked, where git ignores the crypt filter and a
# secret rewritten there stages as it reads — which a check gated on transcrypt being set up misses.
# Each case runs in a sealed scratch repo, and a refusal counts only when it carries the refusing
# check's own words.
run "pre-commit hook" bash claude/tests/pre-commit-hook.sh

# The hook that files an approved plan into the repo, unattended at every approval on both machines.
# Both of its failures are quiet: a plan filed into a fork or someone else's clone sits among their
# design docs until a commit carries it upstream, and a plan moved rather than copied is gone once
# that working tree is cleaned.
run "plan archive" python3 claude/tests/plan-archive.py

# The saved workflow automated review loops run through. What it guarantees is decided in plain code — which
# verified findings get code, that a quiet round ends the loop, that it never passes its round cap — and a loop
# without it coded 125 findings in one day, 85 of them rated low. Needs node; its absence fails rather than skips.
run "review-auto workflow" node claude/tests/review-auto.mjs

# The table /review-manual shows so the user picks what gets fixed. Its exit status is the whole answer: a closed page
# read as "fix nothing" would drop every finding the user meant to keep.
run "review picker" python3 claude/tests/review-picker.py

# The interval formatter in both its languages, the reference every project ports. A page writes the Python text and
# its script replaces it on load, so a boundary where the two disagree changes what the reader sees without an error.
run "live_time.py" python3 claude/tests/live-time.py

# Where /wrap-up's transcript review starts: a window clipped in the wrong place re-raises settled items or misses
# new ones, and nothing else reads it.
run "session scan" python3 claude/tests/session-scan.py

# The review bookmark and the hook that widens every review to the commits pushed since the last one. Its one costly
# failure is moving past code no review saw, which then never gets reviewed; most cases try to make it do exactly that.
run "review scope" python3 claude/tests/review-scope.py

# The verdict /wrap-up reads before its clean-up passes, which skips them over a tree review-auto already polished. A
# wrong skip sends code no clean-up pass saw into a commit and nothing later notices, so the cases press on the skips.
run "change scope" python3 claude/tests/change-scope.py

# The per-repo flags every skill reads through one parser. A flag misread as unset brings back the offer the repo
# turned off and says nothing, so the refusals and the release check's reading of RELEASES are pinned here.
run "repo flags" python3 claude/tests/repo-flags.py

# The backstop that warns when an inline workflow fixes findings without rating realism, or reviews code without the
# saved workflow and so misses the review bookmark. Too quiet and the next such run goes unnoticed; too loud on
# workflows that review documents or papers and the warning stops being read.
run "workflow realism hook" python3 claude/tests/workflow-realism.py

# The hook that hands the model a local-time reading of every UTC stamp a tool returns. Too quiet and the model quotes
# the stored zone again; converting a stamp that is already local, or a digit run only shaped like a date, injects a
# time that is wrong.
run "local time hook" python3 claude/tests/local-time.py

# The Stop hook that sends back a reply handing the user a localhost or file:// link. Too quiet and a link that opens
# on one machine reaches the user; firing on an address inside code or on a tailnet link costs a follow-up turn.
run "link guard hook" python3 claude/tests/link-guard.py

# The PreToolUse guards that read Bash commands, and the shared module that finds command position
# for them. A guard that refuses too little leaks a secret into the transcript; one that refuses too
# much blocks writing about the thing it guards, which is how the Doppler guard's first version
# failed three times in twenty minutes.
run "bash guards" python3 claude/tests/bash-guards.py

# The skills the push rule in settings.json clears to push, against the notice each one owes the other
# machine. The permission gate already refuses a push from a skill that list does not name, so the hole
# is a skill added to the list with no notice wired — which is how `/release` pushed a version bump to
# `tauri-dashboard`'s main for a release with nothing sent, leaving the Windows clone behind and nothing
# reporting it.
run "push notifies peer" python3 claude/tests/push-notifies-peer.py

# The global memory index. `claude/memory/MEMORY.md` is authored; CLAUDE.md's list is generated from
# it, and CLAUDE.md is injected into every session on both machines. Hand-maintaining the two is what
# this replaced: they had drifted to 68 entries against 141, sharing 16, and nothing said so. The
# check also asserts coverage both ways, because a memory indexed nowhere is one nothing can surface
# and an entry whose file is gone is a link to nothing — neither shows up in `git status`.
run "memory index" python3 claude/scripts/render-memory-index.py --check

# Every session and every workflow subagent loads claude/CLAUDE.md before its first turn, so its size is paid
# once per agent: at 97 KB it was about a third of each review-auto agent's context. A topic-specific rule
# belongs in the learning or skill that fires for that topic; the ceiling makes adding one here a decision.
claude_md_size() {
  local size ceiling=32768
  size=$(wc -c < claude/CLAUDE.md | tr -d ' ')
  [ "$size" -le "$ceiling" ] || { echo "claude/CLAUDE.md is $size bytes, over the $ceiling-byte ceiling"; return 1; }
  echo "claude/CLAUDE.md: $size of $ceiling bytes"
}
run "CLAUDE.md size" claude_md_size

# A saved `model` or `modelSettings` key changes the default on both machines once this file syncs; the
# model is pinned by ANTHROPIC_MODEL, and a saved modelSettings entry would override each model's effort
# default. The PostModelSwitch hook claude/hooks/model-default-guard.py removes them after a switch, but a write it
# never saw went out in a commit on 2026-11-29, so the gate checks the file itself. The key list is the
# hook's GUARDED, loaded from it, so the two cannot drift.
settings_saved_defaults() {
  python3 - <<'EOF'
import importlib.util, json, sys
sys.path.insert(0, "claude/hooks")  # the hook imports its sibling _hooklog, as it does run as a script
spec = importlib.util.spec_from_file_location("model_default_guard", "claude/hooks/model-default-guard.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
settings = json.load(open("claude/settings.json", encoding="utf-8"))
keys = [k for k in guard.GUARDED if k in settings]
if keys:
    print(f"claude/settings.json carries {', '.join(keys)}; take it out (git diff claude/settings.json)")
    sys.exit(1)
print(f"claude/settings.json: none of {', '.join(guard.GUARDED)}")
EOF
}
run "settings defaults" settings_saved_defaults

# Reported, never fatal. A skill git is ignoring is a real problem — the only copy stays on the
# machine that made it — but it is a state of the repo rather than a defect in the change set, and
# blocking an unrelated commit on it would train the gate away.
echo "==> Skill tracking (report only)"
bash claude/scripts/audit-skill-tracking.sh || true

exit "$status"
