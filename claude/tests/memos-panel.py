#!/usr/bin/env python3
"""Pin the behaviour of claude/skills/memo/memos_panel.py against a stand-in agtermctl.

  the toggle      On the session it fired in: opens the memos page over the right split pane, splitting the session
                  or showing its hidden split first, or closes the memos page the right pane shows. Another page over
                  that pane is not the memos one and is not closed.
  the split       A split the toggle created is closed with the page, one it showed is hidden again, and one that was
                  already showing is left alone, even when a page closed by cmd+W left its record behind.
  the directory   The session's own, or its parent's for a companion with none, and the repo found from it.
  the messages    No directory, no repo, a repo not on the memo layout, and an empty backlog each say so in the page.
  the action      A memo marked ready offers only Start, and any other only Refine.
  the data block  A title holding `</script>` cannot end the page's data early, and the page names its session.
  a remote tab    One whose foreground is attach.sh, or a hand-run ssh to cc-session.sh, shows the backlog the other
                  machine sends through remote-session/mac/far-session.sh, marked remote for the page's typing gate,
                  and a failed or outdated far side says so in the page. `backlog` prints the view as JSON.

The page's own script, which drives agterm.request, is not run here: that needs a browser and the page bridge. The
remote cases stand an `ssh` in for the far machine, so they need remote-session/config.secret.env unlocked; in a
checkout where it is still ciphertext they print NOT COVERED.

Usage:  python claude/tests/memos-panel.py
Exit:   0 all cases behave, 1 at least one does not
"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import tempfile

import agterm_stub

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PANEL = os.path.join(REPO, "claude", "skills", "memo", "memos_panel.py")
REMOTE_CONFIG = os.path.join(REPO, "claude", "remote-session", "config.secret.env")
WINDOW, SESSION = "W1", "S1"

FAILURES = []


def check(name: str, got, want=True) -> None:
    if got != want:
        FAILURES.append(f"{name}\n    want: {want!r}\n    got:  {got!r}")


class Agterm:
    """A home directory and an agtermctl that logs each call and answers `tree` from a file the case writes."""

    def __init__(self, stack: contextlib.ExitStack) -> None:
        self.home = stack.enter_context(tempfile.TemporaryDirectory())
        self.bin = os.path.join(self.home, "bin")
        os.makedirs(self.bin)
        self.log = os.path.join(self.home, "calls.jsonl")
        self.tree_file = os.path.join(self.home, "tree.json")
        stub = os.path.join(self.bin, "agtermctl")
        with open(stub, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(f"#!{sys.executable}\nimport json, sys\n"
                     f"open({self.log!r}, 'a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
                     f"if sys.argv[1] == 'tree':\n    sys.stdout.write(open({self.tree_file!r}).read())\n")
        os.chmod(stub, 0o755)
        self.state = os.path.join(self.home, ".local", "state", "agterm", "memo-panel")
        self.page_path = os.path.join(self.state, f"{SESSION}.html")

    def far(self, stdout: str, status: int = 0, stderr: str = "") -> None:
        """An ssh that answers every call as the other machine would, logging its remote command."""
        path = os.path.join(self.bin, "ssh")
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(f"#!{sys.executable}\nimport sys\n"
                     f"open({os.path.join(self.home, 'ssh.log')!r}, 'a').write(sys.argv[-1] + '\\n')\n"
                     f"sys.stdout.write({stdout!r}); sys.stderr.write({stderr!r}); sys.exit({status})\n")
        os.chmod(path, 0o755)

    def far_commands(self) -> list[str]:
        path = os.path.join(self.home, "ssh.log")
        if not os.path.exists(path):
            return []
        with open(path, encoding="utf-8") as fh:
            return fh.read().splitlines()

    def tree(self, sessions: list) -> None:
        with open(self.tree_file, "w", encoding="utf-8") as fh:
            json.dump({"ok": True, "result": {"tree": {"workspaces": [{"sessions": sessions}]}}}, fh)

    def run(self) -> tuple[int, list, str]:
        if os.path.exists(self.log):
            os.remove(self.log)
        env = {**agterm_stub.outside(), "HOME": self.home, "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
               "AGT_WINDOW_ID": WINDOW, "AGT_SESSION_ID": SESSION}
        env.pop("AGT_SOCKET", None)
        proc = subprocess.run([sys.executable, PANEL, "toggle"], env=env, capture_output=True, text=True, encoding="utf-8")
        calls = []
        if os.path.exists(self.log):
            with open(self.log, encoding="utf-8") as fh:
                calls = [json.loads(line) for line in fh]
        return proc.returncode, [c for c in calls if c[0] != "tree"], proc.stderr

    def data(self) -> dict:
        with open(self.page_path, encoding="utf-8") as fh:
            page = fh.read()
        opening = '<script id="data" type="application/json">'
        start = page.index(opening) + len(opening)
        return json.loads(page[start:page.index("</script>", start)])

    def open_call(self) -> list:
        return ["session", "overlay", "open", "--html", self.page_path, "--js", "--chromeless", "--pane", "right",
                "--target", SESSION]

    def memos_page(self) -> list:
        return [{"pane": "right", "file": self.page_path, "state": "loaded"}]


def repo(stack: contextlib.ExitStack, memos: dict[str, str], adopted: bool = True) -> str:
    root = stack.enter_context(tempfile.TemporaryDirectory())
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    open_dir = os.path.join(root, ".claude", "memos")
    os.makedirs(open_dir)
    if adopted:
        with open(os.path.join(root, ".claude", "conventions"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("# Convention version this repo has adopted.\n1\n")
    for i, (slug, title) in enumerate(memos.items(), 1):
        with open(os.path.join(open_dir, f"{slug}.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(f"---\ncreated: 2026-09-0{i} 10:00:00\n---\n\n# {title}\n\nBody.\n")
    return os.path.realpath(root)


def session(cwd: str | None, **extra) -> dict:
    return {"id": SESSION, "name": "proj", "active": True, "cwd": cwd, **extra}


SPLIT_CLOSE = ["session", "split", "close", "--target", SESSION]
SPLIT_OFF = ["session", "split", "off", "--target", SESSION]
PAGE_CLOSE = ["session", "overlay", "close", "--pane", "right", "--target", SESSION]


def main() -> int:
    if agterm_stub.UNAVAILABLE:
        print(f"memos-panel tests: NOT COVERED: {agterm_stub.UNAVAILABLE}")
        return 0
    with contextlib.ExitStack() as stack:
        root = repo(stack, {"first": "First memo", "second": "Second memo"})
        # Marked as `memos.py ready` marks it, which is the one writer of the key.
        first = os.path.join(root, ".claude", "memos", "first.md")
        with open(first, encoding="utf-8") as fh:
            marked = fh.read().replace("---\n\n#", "detail: ready\n---\n\n#", 1)
        with open(first, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(marked)

        # --- a session with no split: created on open, closed with the page ---------------------------
        a = Agterm(stack)
        a.tree([{"id": "S0", "active": False, "cwd": "/"}, session(os.path.join(root, ".claude"), active=False)])
        rc, calls, _ = a.run()
        check("a session with no split is split, then the page opens over its right pane",
              (rc, calls), (0, [["session", "split", "on", "--axis", "vertical", "--target", SESSION], a.open_call()]))
        rows = a.data().get("rows", [])
        check("the page lists the session's repo, found from a subdirectory, newest first",
              [(r["number"], r["slug"]) for r in rows], [(1, "second"), (2, "first")])
        check("the page names the session it belongs to", a.data()["session"], SESSION)
        check("each row carries the memo's body for its title to expand", rows[0]["body"], "Body.")
        check("a memo not marked ready offers only Refine, its prompt with no Return, which the page sends itself",
              (rows[0]["action"], rows[0]["prompt"]), ("refine", "/refine second"))
        check("a memo marked ready offers only Start, one line that names the memo",
              (rows[1]["action"], rows[1]["prompt"].count("\n"), "first" in rows[1]["prompt"]), ("start", 0, True))

        a.tree([session(root, hasSplit=True, split=True, htmlOverlays=a.memos_page())])
        rc, calls, _ = a.run()
        check("toggling again closes the page and the split it created", (rc, calls), (0, [PAGE_CLOSE, SPLIT_CLOSE]))

        # --- a hidden split: shown on open, hidden again with the page -------------------------------
        a = Agterm(stack)
        a.tree([session(root, hasSplit=True, split=False)])
        rc, calls, _ = a.run()
        check("a hidden split is shown, then the page opens over it",
              (rc, calls), (0, [["session", "split", "on", "--target", SESSION], a.open_call()]))
        a.tree([session(root, hasSplit=True, split=True, htmlOverlays=a.memos_page())])
        rc, calls, _ = a.run()
        check("closing the page hides that split again", (rc, calls), (0, [PAGE_CLOSE, SPLIT_OFF]))

        # --- a split already showing: left as it was --------------------------------------------------
        a = Agterm(stack)
        a.tree([session(root, hasSplit=True, split=True)])
        rc, calls, _ = a.run()
        check("a split already showing just gets the page", (rc, calls), (0, [a.open_call()]))
        a.tree([session(root, hasSplit=True, split=True, htmlOverlays=a.memos_page())])
        rc, calls, _ = a.run()
        check("and closing the page leaves that split showing", (rc, calls), (0, [PAGE_CLOSE]))

        # --- a record left by a page closed some other way, such as cmd+W --------------------------------
        a = Agterm(stack)
        os.makedirs(a.state)
        with open(os.path.join(a.state, f"{SESSION}.split"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("created\n")
        a.tree([session(root, hasSplit=True, split=True)])
        a.run()
        a.tree([session(root, hasSplit=True, split=True, htmlOverlays=a.memos_page())])
        rc, calls, _ = a.run()
        check("a leftover record does not make the next close destroy a split the user kept",
              (rc, calls), (0, [PAGE_CLOSE]))

        # --- another page over the right pane is not the memos one ------------------------------------
        a = Agterm(stack)
        a.tree([session(root, hasSplit=True, split=True, htmlOverlays=[{"pane": "right", "file": "/elsewhere/diff.html"}])])
        rc, calls, _ = a.run()
        check("another page over the right pane is not closed; opening onto it is attempted",
              (rc, calls), (0, [a.open_call()]))
        a.tree([session(root, hasSplit=True, split=True, htmlOverlays=[{"file": a.page_path}])])
        rc, calls, _ = a.run()
        check("a memos page over the whole session is not the right-pane one", (rc, calls), (0, [a.open_call()]))

        # --- the directory and the messages ----------------------------------------------------------
        a = Agterm(stack)
        a.tree([{"id": "P", "active": False, "cwd": root}, session(None, parent="P", hasSplit=True, split=True)])
        a.run()
        check("a companion with no directory reads its parent's", len(a.data().get("rows", [])), 2)

        for name, cwd, message in (
                ("a session with no directory", None, "This session reports no working directory."),
                ("a session outside any repo", "/", "No backlog: / is not inside a git repository."),
                ("an empty backlog", repo(stack, {}), "No open memos in "),
                ("a repo that has not adopted the layout", repo(stack, {}, adopted=False),
                 "This repo has not adopted the memo backlog format")):
            a = Agterm(stack)
            a.tree([session(cwd, hasSplit=True, split=True)])
            rc, calls, _ = a.run()
            check(f"{name} says so in the page", (rc, a.data().get("message", "").startswith(message), "rows" in a.data()), (0, True, False))

        # --- the data block --------------------------------------------------------------------------
        a = Agterm(stack)
        a.tree([session(repo(stack, {"closing-tag": "Quote </script><b>x</b> safely"}), hasSplit=True, split=True)])
        a.run()
        check("a title holding </script> stays inside the data block", a.data()["rows"][0]["title"], "Quote </script><b>x</b> safely")

        # --- the backlog word ---------------------------------------------------------------------------
        proc = subprocess.run([sys.executable, PANEL, "backlog", root], capture_output=True, text=True, encoding="utf-8")
        check("`backlog` prints the view of the directory's repo as JSON",
              (proc.returncode, [r["slug"] for r in json.loads(proc.stdout).get("rows", [])]), (0, ["second", "first"]))

        # --- a remote tab ------------------------------------------------------------------------------
        with open(REMOTE_CONFIG, "rb") as fh:
            locked = fh.read(10).startswith(b"U2FsdGVkX1")
        if locked:
            print("memos-panel tests: NOT COVERED: remote tabs, since remote-session/config.secret.env is ciphertext")
        else:
            far_view = {"title": "Memos · far · 1 open", "rows": [{"number": 1, "slug": "far-one", "title": "Far memo",
                                                                    "action": "refine", "prompt": "/refine far-one"}]}
            attach = ["/bin/sh", "/x/claude/remote-session/mac/attach.sh", "far", "/tmp/token"]
            a = Agterm(stack)
            a.far(json.dumps(far_view))
            a.tree([session("/", foreground=attach, hasSplit=True, split=True)])
            rc, calls, _ = a.run()
            data = a.data()
            check("a remote tab shows the backlog its project has on the other machine, marked remote",
                  (rc, calls, data["title"], [r["slug"] for r in data["rows"]], data["remote"]),
                  (0, [a.open_call()], "Memos · far · 1 open", ["far-one"], True))
            far_commands = a.far_commands()
            check("the other machine is asked for that project's `memos` word",
                  len(far_commands) == 1 and far_commands[0].endswith("/cc-session.sh far mac resume memos"), True)

            a = Agterm(stack)
            a.far(json.dumps(far_view))
            hand = ["ssh", "-t", "host", "wsl -d D -- /r/claude/remote-session/wsl/cc-session.sh far mac"]
            a.tree([{"id": "P", "active": False, "cwd": "/", "foreground": hand},
                    session(None, parent="P", hasSplit=True, split=True)])
            a.run()
            check("a companion under a hand-run ssh tab reads that tab's far project",
                  (a.data()["remote"], len(a.far_commands())), (True, 1))

            a = Agterm(stack)
            a.far(json.dumps(far_view))
            a.tree([session(root, hasSplit=True, split=True)])
            a.run()
            check("a local tab is not marked remote and asks the other machine nothing",
                  (a.data()["remote"], a.far_commands()), (False, []))

            for name, status, stderr, message in (
                    ("an unreachable machine", 255, "ssh: connect to host x port 22: Operation timed out\n",
                     "Could not read the backlog from the other machine.\nssh: connect to host x"),
                    ("a far checkout without the `memos` word", 1,
                     "usage: cc-session.sh <project> <origin> [<start|resume> [check|...]]\n",
                     "Could not read the backlog from the other machine.\nThe other machine's checkout")):
                a = Agterm(stack)
                a.far("", status, stderr)
                a.tree([session("/", foreground=attach, hasSplit=True, split=True)])
                rc, _, _ = a.run()
                check(f"{name} says so in the page", (rc, a.data().get("message", "").startswith(message)), (0, True))

        # --- failures --------------------------------------------------------------------------------
        a = Agterm(stack)
        a.tree([{"id": "OTHER", "active": True, "cwd": root}])
        rc, calls, _ = a.run()
        with open(os.path.join(a.state, "panel.log"), encoding="utf-8") as fh:
            logged = "not in window" in fh.read()
        check("a session missing from the window exits 1, is logged, and is shown as a HUD on it",
              (rc, logged, [c[:2] for c in calls]), (1, True, [["session", "hud"]]))

    if FAILURES:
        print(f"memos-panel tests: {len(FAILURES)} case(s) failed\n")
        for failure in FAILURES:
            print(f"  {failure}\n")
        return 1
    print("memos-panel tests: all cases behave")
    return 0


if __name__ == "__main__":
    sys.exit(main())
