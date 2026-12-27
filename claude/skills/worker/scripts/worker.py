#!/usr/bin/env python3
"""Start a worker: a git worktree of the project on its own branch, its brief, and a session opened in it.

    worker <slug> [--request TEXT|-] [--project DIR] [--no-open]

Run from the project's main checkout or any worktree of it, or name the project with `--project`. The worktree is
`<parent>/<project folder>-<slug>` on branch `worker/<slug>`; the brief, rendered from `../brief.md`, goes into the
worktree's own git dir, where `claude/hooks/worker-brief.py` injects it at every session start in that folder. Hook
context starts no turn, so the session waits for a first message: the skill's start line, or the user's own after a
bare `worker` run.
The `worker` skill's start steps run this script; the rules it applies are the skill's, and a change to one changes
the other (`claude/skills/worker/SKILL.md`, **Starting a worker**).

Prints `key: value` lines (folder, branch, base, main checkout, main branch, session) and exits 0. A condition it
stops on is named on stderr with exit 1 and nothing created. Exit 1 with the `key: value` lines printed means the
worktree and brief exist and only the session did not start; its `session` line says why.
"""

from __future__ import annotations

import argparse
import os
import posixpath
import re
import subprocess
import sys

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(SKILL), "shared"))

import peer_relay  # noqa: E402 — needs the sys.path line above

BRIEF_TEMPLATE = os.path.join(SKILL, "brief.md")
# The name `claude/hooks/worker-brief.py` looks for in a linked worktree's git dir; change both together.
BRIEF_NAME = "worker-brief.md"


class Stop(Exception):
    """A condition the skill stops on; its message is what the user is told."""


def git(cwd: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", cwd, *args], capture_output=True, text=True, timeout=60)


def main_checkout(start: str) -> tuple[str, str]:
    """(main checkout path, main branch) of the repository `start` is in — the first `git worktree list` entry.

    Paths stay in the forward-slash form git prints, on Windows too: they go into the brief and the report as commands
    for Git Bash, where a backslash is an escape.
    """
    listed = git(start, "worktree", "list", "--porcelain")
    if listed.returncode != 0:
        raise Stop(f"{start} is not inside a git repository")
    first = listed.stdout.split("\n\n")[0].splitlines()
    path = next((line[len("worktree "):] for line in first if line.startswith("worktree ")), "")
    if "bare" in first:
        raise Stop(f"{path} is a bare repository, so there is no checkout to branch from")
    branch = next((line[len("branch refs/heads/"):] for line in first if line.startswith("branch refs/heads/")), "")
    if not branch:
        raise Stop(f"the main checkout {path} is on a detached HEAD, so there is no branch to merge the worker back into")
    if os.path.isfile(os.path.join(path, "claude", "hooks", "check-install.py")):
        raise Stop("this is the dotfiles repo: its install-links-present rule fails in any worktree of it, so the "
                   "worker's /wrap-up gate could never pass; do the request in the main session")
    return path, branch


def slug_of(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if not slug:
        raise Stop(f"{text!r} gives no slug; name the worker with letters or digits")
    return slug


def parent_folder(main: str) -> str:
    """The folder the worktree goes in: the main checkout's parent, climbing out of any repository that contains it.

    A folder inside another repository's working tree shows there as untracked work, which that repository's commits
    and builds pick up.
    """
    parent = os.path.dirname(main)
    while True:
        top = git(parent, "rev-parse", "--show-toplevel")
        if top.returncode != 0:
            return parent
        parent = os.path.dirname(top.stdout.strip())


def render_brief(**values: str) -> str:
    with open(BRIEF_TEMPLATE, encoding="utf-8") as handle:
        text = handle.read()
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    left = re.findall(r"\{\{[a-z_]+\}\}", text)
    if left:
        raise Stop(f"the brief template has placeholders this script does not fill: {', '.join(sorted(set(left)))}")
    return text


def memory_point(main: str, branch: str) -> str:
    if os.path.isdir(os.path.join(main, ".claude", "memory")):
        return ("A memory saved here is written into the main checkout's `.claude/memory/`, uncommitted, and the main "
                f"session commits it; never commit a memory file on `{branch}`.")
    return ("The project keeps no committed memory: a memory saved here stays in this machine's cache, and there is "
            "nothing to commit.")


def start(slug_text: str, request: str, project: str, open_it: bool) -> tuple[list[tuple[str, str]], bool]:
    """The report lines, and whether a session was started in the new worktree (True when none was asked for)."""
    main, main_branch = main_checkout(project)
    slug = slug_of(slug_text)
    main_folder = os.path.basename(main)
    folder = posixpath.join(parent_folder(main), f"{main_folder}-{slug}")
    branch = f"worker/{slug}"
    if os.path.lexists(folder):
        raise Stop(f"{folder} already exists; pick another slug")
    if git(main, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0:
        raise Stop(f"branch {branch} already exists; pick another slug")
    brief_values = dict(request=request or slug_text, folder=folder, branch=branch,
                        main_branch=main_branch, main_checkout=main, main_folder=main_folder,
                        memory=memory_point(main, branch))
    # Rendered before anything is created, so a broken template stops the run with nothing to clean up.
    render_brief(base="", **brief_values)

    added = git(main, "worktree", "add", "-b", branch, folder, "HEAD")
    if added.returncode != 0:
        raise Stop(f"git worktree add failed: {added.stderr.strip()}")
    base = git(folder, "rev-parse", "--short", "HEAD").stdout.strip()
    git_dir = git(folder, "rev-parse", "--path-format=absolute", "--git-dir").stdout.strip()
    with open(os.path.join(git_dir, BRIEF_NAME), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(render_brief(base=base, **brief_values))

    lines = [("folder", folder), ("branch", branch), ("base", base), ("main checkout", main),
             ("main branch", main_branch)]
    if not open_it:
        lines.append(("session", "not opened"))
        return lines, True
    try:
        answer = peer_relay.open_session(folder)
    except peer_relay.PeerUnmeasured as exc:
        lines.append(("session", f"not opened — {exc}; the worktree stays"))
        return lines, False
    lines.append(("session", peer_relay.describe(os.path.basename(folder), answer)))
    # `running` means a session was already in a folder this run just created, one this script did not start.
    return lines, answer.get("outcome") == "started"


def main() -> int:
    parser = argparse.ArgumentParser(description="Start a worker session for one request in its own git worktree.")
    parser.add_argument("slug", help="the worker's name: one to three words, kebab-cased into the folder and branch")
    parser.add_argument("--request", default="", help="the request in the user's words, or - to read it from stdin (default: the slug)")
    parser.add_argument("--project", default=os.getcwd(), help="any checkout of the project (default: this folder)")
    parser.add_argument("--no-open", action="store_true", help="create the worktree and brief, open no session")
    args = parser.parse_args()
    try:
        request = sys.stdin.read() if args.request == "-" else args.request
        lines, ok = start(args.slug, request.strip(), args.project, not args.no_open)
    except Stop as exc:
        print(f"worker: {exc}", file=sys.stderr)
        return 1
    for key, value in lines:
        print(f"{key}: {value}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
