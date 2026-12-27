#!/usr/bin/env python3
"""Hand a worker session its brief at every start: startup, resume, `/clear` and compaction alike.

    python -S ~/.claude/hooks/worker-brief.py     # SessionStart hook, silent outside a worker's worktree

`claude/skills/worker/scripts/worker.py` writes the brief into the new worktree's own git dir, named by
`BRIEF_NAME` there, so nothing tracks it and `git worktree remove` deletes it with the worktree. This hook adds it
as context, which starts no turn: the worker waits for a first message, the `worker` skill's start line or, after a
bare `worker` run, the user's own.

Every session on the machine runs this, so it starts no git process. A linked worktree is the one place `.git` is a
file; in an ordinary checkout it is a directory and the check ends at one stat. A submodule's `.git` is a file too,
and its git dir holds no brief, so it ends one read later.
"""

from __future__ import annotations

import json
import os
import sys

BRIEF_NAME = "worker-brief.md"


def project_dir() -> str:
    try:
        payload = json.load(sys.stdin)
    except BaseException:
        payload = {}
    return os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()


def brief_path(folder: str) -> str | None:
    """The brief in `folder`'s git dir when `folder` is the top of a linked worktree, else None."""
    dot_git = os.path.join(folder, ".git")
    if not os.path.isfile(dot_git):
        return None
    with open(dot_git, encoding="utf-8") as handle:
        first = handle.readline().strip()
    if not first.startswith("gitdir:"):
        return None
    git_dir = first[len("gitdir:"):].strip()
    path = os.path.join(folder, git_dir, BRIEF_NAME)
    return path if os.path.isfile(path) else None


def main() -> int:
    path = brief_path(project_dir())
    if path is None:
        return 0
    with open(path, encoding="utf-8") as handle:
        brief = handle.read()
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": brief}}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except BaseException:
        # Never disrupt Claude Code, whatever went wrong here.
        raise SystemExit(0)
