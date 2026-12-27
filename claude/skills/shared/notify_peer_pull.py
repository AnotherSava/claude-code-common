#!/usr/bin/env python3
"""Ask the session working on this repo on the OTHER machine to pull what was just pushed.

These repos are worked from two machines, and a clone left behind the remote is how work gets
rebuilt that already exists upstream, or a later commit there fails to push. So once a push has
moved the remote, the same project's session on the peer is asked to run `/pull`; a push git
reports as up to date sends nothing. Delivery, addressing and receipts are `peer_relay.py`'s; this
script only composes the request.

Every skill that pushes calls this, which is why it lives here rather than under one of them: a
release or a PR merge leaves the peer exactly as far behind as a commit does. The skill names itself
in the second argument, which the relay carries as the sender's label and the receiving session is
shown: a message from `/yolo` arrives there headed `Sender's own description: the /yolo skill,
after a push`.

Takes the upstream sha recorded before the push (`none` on a first push) to list what was pushed.
Prints one `peer-pull:` line per peer device, one saying the other machine was unmeasured, or
one saying the notice was not sent because the push moved nothing (the sha given is HEAD).

The repo's `PEER_CLONE` flag (`repo_flags.py`) says whether a refusal because nothing over there derives
the project is expected. It changes what is printed, never whether the request is sent: the flag is
committed, so a clone made later on the other machine carries the same `no`, and two clones that both
skipped the request would fall behind each other with nothing printed.
"""
from __future__ import annotations

import re
import subprocess
import sys

import repo_flags
from peer_relay import PeerUnmeasured, current_project, describe, is_unknown_project, send_to_project

FLAG = "PEER_CLONE"
# Refusals the receiving dashboard gives only after finding a directory for the project, beside every `start_*` one.
# `no_such_session` and `start_untrusted_directory` are also its answer when its project index cannot be read, which
# is why the line `_report` prints for these says the clone may exist.
CLONE_REASONS = ("no_such_session", "ambiguous_target", "no_inbox")


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def _compose(before: str) -> str:
    slug = re.sub(r"\.git$", "", re.sub(r"^.*github\.com[:/]", "", _git("remote", "get-url", "origin"))).rstrip("/")
    head = _git("rev-parse", "HEAD")
    commits = _git("log", "--format=- %h %s", f"{before}..{head}" if before != "none" else "-n20")
    return (
        f"I just pushed to {slug}, branch {_git('rev-parse', '--abbrev-ref', 'HEAD')}; the remote is now at {head}. "
        f"Commits in this push:\n{commits}\n\n"
        "Please invoke the `pull` skill (/pull) — it fetches, moves aside only the local edits that collide "
        "with the incoming files, fast-forwards, and restores them. Run it even when your clone already has "
        "these commits: its last step tells the dashboard this turn left nothing to come back to, and a "
        "fetch or log checked by hand leaves your session's row showing as holding work. No reply needed."
    )


def _peer_clone_flag() -> str:
    """The repo's `PEER_CLONE`, or "" when it is unset or the flags file is refused, which is printed.

    On stdout, since `push.py` reports this script's stdout alone.
    """
    try:
        return repo_flags.get(_git("rev-parse", "--show-toplevel"), FLAG)
    except repo_flags.FlagsError as exc:
        print(f"peer-pull: {FLAG} could not be read, so it counts as unset — {exc}")
        return ""


def _implies_clone(receipt: dict) -> bool:
    """Whether the answer means the other machine found a directory for this project."""
    reason = receipt.get("reason") or ""
    return receipt.get("outcome") in ("written", "duplicate") or reason in CLONE_REASONS or reason.startswith("start_")


def _record_step(value: str) -> str:
    """How to record `value` for the flag. The push has already gone out, so the edit waits for a later commit."""
    return (f"run `python ~/.claude/skills/shared/repo_flags.py set . {FLAG} {value}` from the repo root, and say that "
            f"{repo_flags.REL} is uncommitted and goes out with the next commit")


def _report(target: str, receipt: dict, flag: str) -> str:
    """The receipt as printed, read against what the repo says about a clone on the other machine."""
    if flag == "no" and is_unknown_project(receipt):
        return f"{target}: no clone there, as {FLAG}=no says — nothing to follow up"
    line = describe(target, receipt)
    if flag == "no" and _implies_clone(receipt):
        return f"{line}\n  {FLAG}=no, but this answer means a clone may exist there. If one does, {_record_step('yes')}."
    if not flag and is_unknown_project(receipt):
        return (f"{line}\n  {FLAG} is unset in {repo_flags.REL}. Where that machine holds no clone, ask the user whether "
                f"this repo stays on one machine on purpose, then {_record_step('<no|yes>')}. `no` stops this question "
                f"and the checks it follows.")
    return line


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: notify_peer_pull.py <upstream-sha-before-push | none> <skill-name>", file=sys.stderr)
        return 2
    sender = f"the /{sys.argv[2]} skill, after a push"
    # A push git reports as up to date moved nothing, so the peer has nothing to pull, and a notice listing no commits
    # would still send it a turn to spend checking that.
    if sys.argv[1] == _git("rev-parse", "HEAD"):
        print("peer-pull: not sent — the push moved nothing, so there is nothing to pull")
        return 0
    flag = _peer_clone_flag()
    try:
        for target, receipt in send_to_project(current_project(), _compose(sys.argv[1]), sender):
            print(f"peer-pull: {_report(target, receipt, flag)}")
    except PeerUnmeasured as exc:
        print(f"peer-pull: NOT SENT — {exc}, so the other machine is unmeasured")
    return 0


if __name__ == "__main__":
    sys.exit(main())
