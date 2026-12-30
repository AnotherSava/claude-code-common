#!/usr/bin/env python3
"""
review-scope.py — widen every `review-auto` run to the commits pushed since the last review.

A PreToolUse hook on the Workflow tool. When the call names the saved `review-auto` workflow, it reads the
repo's review bookmark (`claude/scripts/review_scope.py`), appends the unreviewed commits to `args.scope`, and
passes `args.review_bookmark` — the base, the tree at launch and the scope as called — so the workflow's last
step can record what it covered. The rewrite goes back as `updatedInput`, so the model writing the call cannot
leave the range out.

The repo is `args.repo` when the call names one, else the project directory. A non-git directory, an unreadable
args object, any other workflow, and a call already carrying this hook's rewrite, with args as an object, pass through
untouched. When no base can be trusted (origin unreadable, history rewritten past the bookmark) the scope says so
and no `review_bookmark` is passed, so that review can never be recorded as covering a range it did not see. A
snapshot of the working tree that fails or outlasts `BUDGET` passes none either, and leaves the scope as called. The
script never raises and exits 0 on every path.
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))

import review_scope  # noqa: E402 — needs the sys.path line above

# Seconds from the start of the run by which the snapshot has to end. Below this hook's `timeout` in
# claude/settings.json, since a hook killed there says nothing and the review starts unrecorded without a word.
BUDGET = 50


def main() -> int:
    started = time.monotonic()
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    tool_input = payload.get("tool_input") if isinstance(payload, dict) else None
    if not isinstance(tool_input, dict) or tool_input.get("name") != review_scope.WORKFLOW:
        return 0
    args = tool_input.get("args")
    as_string = isinstance(args, str)
    if as_string:
        try:
            args = json.loads(args)
        except ValueError:
            return 0
    if not isinstance(args, dict) or not isinstance(args.get("scope"), str):
        return 0

    start = args.get("repo") if isinstance(args.get("repo"), str) else (os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd())
    repo = review_scope.toplevel(start)
    if repo is None:
        return 0
    # A failure here must not pass silently: the review would run on the model's scope alone and look widened.
    try:
        found = review_scope.plan(repo)
        tree = review_scope.worktree_tree(repo, max(BUDGET - (time.monotonic() - started), 1)) if found["base"] else None
    except Exception as error:
        # The rewrite still goes back, without a bookmark: one the caller wrote would let this unwidened review be recorded.
        unrecorded = {key: value for key, value in args.items() if key != "review_bookmark"}
        sys.stdout.write(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": {**tool_input, "args": unrecorded}, "additionalContext": (
            f"The review-scope hook failed ({error}), so this review covers only the scope its call names and will not be "
            f"recorded. Commits pushed since the last review are not in it; tell the user.")}}))
        return 0
    # A call auto mode's classifier decides, which is one no allow rule admits, gets no verdict once this hook has
    # rewritten it, and the model is told to send the rewrite back as written. That resend has to come through
    # unchanged for the review to cover what runs, so a scope already ending in this text keeps one copy of it, and a
    # call carrying everything this hook would write is let be. Args sent as a JSON string are always rewritten as an
    # object, since review-auto.js `requireArgs` throws on a string and the run would die with zero agents.
    text = review_scope.scope_text(found)
    called = args["scope"].removesuffix(text)
    widened = {**args, "scope": called + text}
    widened.pop("review_bookmark", None)
    if tree:
        # `called` is the scope before widening, which review-auto.js quotes in a fix-diff round: there the appended
        # commit list would read as an instruction to re-review the whole range.
        widened["review_bookmark"] = {"repo": repo, "base": found["base"], "tree": tree, "called": called}
    if widened == args and not as_string:
        return 0
    note = (f"The review-scope hook widened this review: {len(found['commits'])} commit(s) since the last review were added to its scope."
            if found["commits"] else None)
    if found["problem"]:
        note = f"The review-scope hook could not widen this review. {found['problem']} Tell the user, and ask which base to review from."
    output: dict = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "updatedInput": {**tool_input, "args": widened}}}
    if note:
        output["hookSpecificOutput"]["additionalContext"] = note
    sys.stdout.write(json.dumps(output))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        sys.exit(0)
