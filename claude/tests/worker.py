#!/usr/bin/env python3
"""Cases for `claude/skills/worker/scripts/worker.py` and the hook that hands its brief over, `claude/hooks/worker-brief.py`.

Every case runs with `--no-open`, since opening a session raises a window. What they pin: the worktree lands beside
the project and outside any repository containing it, the brief reaches the session in that worktree and no other,
and a stop leaves nothing behind.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

from git_scratch import check, commit, report, seal, sh

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "claude", "skills", "worker", "scripts", "worker.py")
HOOK = os.path.join(ROOT, "claude", "hooks", "worker-brief.py")
SUITE = "worker tests"


def same(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


def worker(cwd: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, SCRIPT, *args, "--no-open"], cwd=cwd, capture_output=True, text=True)


def fields(out: str) -> dict[str, str]:
    return dict(line.split(": ", 1) for line in out.splitlines() if ": " in line)


def hook(folder: str) -> str:
    env = {k: v for k, v in os.environ.items() if k != "CLAUDE_PROJECT_DIR"}
    done = subprocess.run([sys.executable, "-S", HOOK], input=json.dumps({"cwd": folder}), capture_output=True,
                          text=True, env=env)
    check(f"hook exits 0 in {os.path.basename(folder)}", done.returncode, 0)
    if not done.stdout.strip():
        return ""
    return json.loads(done.stdout)["hookSpecificOutput"]["additionalContext"]


def new_repo(path: str) -> None:
    os.makedirs(path)
    sh(path, "init", "-q", "-b", "main", ".")
    commit(path, "README.md", "base\n")


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="worker-test-") as work:
        seal(work)
        repo = os.path.join(work, "proj")
        new_repo(repo)
        with open(os.path.join(repo, "README.md"), "a", encoding="utf-8", newline="\n") as handle:
            handle.write("dirty\n")

        made = worker(repo, "Chat Filter", "--request", "Filter the chat by sender")
        check("start exits 0", (made.returncode, made.stderr), (0, ""))
        got = fields(made.stdout)
        folder = got.get("folder", "")
        check("folder sits beside the project", same(folder), same(os.path.join(work, "proj-chat-filter")))
        check("branch is worker/<slug>", got.get("branch"), "worker/chat-filter")
        check("worktree is on that branch", sh(folder, "branch", "--show-current").strip() if os.path.isdir(folder) else "", "worker/chat-filter")
        check("main branch read off the main checkout", got.get("main branch"), "main")
        check("no session was opened", got.get("session"), "not opened")
        check("the dirty file stayed out of the worktree",
              open(os.path.join(folder, "README.md"), encoding="utf-8").read() if os.path.isdir(folder) else "", "base\n")

        brief = hook(folder)
        check("brief opens with the identity line", brief.splitlines()[0] if brief else "",
              "You are a worker session for one request in proj, on branch `worker/chat-filter`. The request, in the "
              "user's words:")
        check("brief carries the request once", brief.count("Filter the chat by sender"), 1)
        check("brief carries the base", f"at `{got.get('base')}`" in brief, True)
        check("brief has no unfilled placeholder", "{{" in brief, False)
        check("brief gives the status command for the dirty files", f"git -C {got.get('main checkout')} status --short" in brief, True)
        check("brief says the project keeps no committed memory", "keeps no committed memory" in brief, True)
        check("the worktree's status stays clean", sh(folder, "status", "--short") if os.path.isdir(folder) else "?", "")
        check("no brief in the main checkout", hook(repo), "")
        check("no brief in a folder outside git", hook(work), "")

        again = worker(repo, "chat-filter")
        check("a taken slug stops", again.returncode, 1)
        check("and says the folder exists", "already exists" in again.stderr, True)

        from_worktree = worker(folder, "second")
        check("start from inside a worktree uses the main checkout",
              same(fields(from_worktree.stdout).get("folder", "")), same(os.path.join(work, "proj-second")))

        sh(repo, "checkout", "-q", "--detach")
        detached = worker(repo, "loose")
        check("a detached main checkout stops", (detached.returncode, "detached HEAD" in detached.stderr), (1, True))
        check("and creates nothing", os.path.exists(os.path.join(work, "proj-loose")), False)
        sh(repo, "checkout", "-q", "main")

        outer = os.path.join(work, "outer")
        new_repo(outer)
        inner = os.path.join(outer, "libs", "inner")
        new_repo(inner)
        nested = worker(inner, "fix")
        check("a nested repo's worker goes outside the outer repo",
              same(fields(nested.stdout).get("folder", "")), same(os.path.join(work, "inner-fix")))

        dotfiles = os.path.join(work, "dots")
        new_repo(dotfiles)
        commit(dotfiles, "claude/hooks/check-install.py", "")
        check("the dotfiles repo stops", worker(dotfiles, "x").returncode, 1)

    raise SystemExit(report(SUITE))


if __name__ == "__main__":
    main()
