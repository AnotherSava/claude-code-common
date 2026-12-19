#!/usr/bin/env python3
"""Pin the behaviour of claude/skills/memo/memos.py.

Two silent data-loss bugs shipped here within a day of each other, and neither announced itself:
a close that moved the wrong memo, and a write that landed on an existing file. Both exited 0 and
printed a plausible line. What they have in common is that the filesystem, not this code, decides
which names collide — so the cases worth pinning are the ones where a string comparison and a
directory entry disagree.

  numbering        A number indexes the live newest-first listing, so closing one renumbers the
                   rest. Every identifier in one command is resolved against a single snapshot
                   taken before anything moves; two separate commands are not, and cannot be.
  case folding     NTFS and APFS resolve `Case-Test.md`, `case-test.md` and `Case-Test.MD` to one
                   file. The slug test, the selector and the `.md` extension test all fold, or a
                   generated name reopens a memo that already exists.
  the undo hint    `_move` re-derives the slug against the destination, so the one a memo arrives
                   with is not always the one it ends up under. The hint must name the latter.
  the close date   Closing prefixes it onto the name and writes it nowhere else, so the name is
                   the only thing that can be wrong. Uniqueness is tested on the prefixed form,
                   the `-2` suffix stays behind the date, and reopening drops the prefix by
                   deriving from the title rather than by recognising a date.
  platform binding An optional `platform:` marks the memo a box cannot act on. It marks and never
                   filters, so a number still indexes what a listing showed; an unbound memo must
                   write the bytes it wrote before the field existed; and a value that reached the
                   file by hand renders rather than being read as "either machine".
  detail marks     `detail: ready` and `needs: user` are written only by `ready`, which refuses a
                   memo with no Verification section or with Open questions still in it. Both
                   render as tags, `unready` takes the first off and leaves the second, and a
                   memo that carries neither writes the bytes it always did.
  the page         `page` shows the backlog as rows a reader can set to start, refine or done, and
                   the answer can come back much later, pasted from a published page. So a row is
                   keyed by slug, an answer is matched exactly and whole before anything moves, and
                   a stale one moves nothing.
  the shell entry  Every `memo` wrapper runs `page-or-add`, which shows the page when given no text
                   and files all of it otherwise, so a memo opening on `add` or `count` keeps the word.

The extension case is the one a regression would reach first: `_move` builds its `taken` set from
the destination directory alone, which is only correct while `_load` can see every file in there.
Closing onto an existing mixed-case twin and expecting `-2` is what holds that together.

Memo files are written with explicit `created:` stamps rather than through `add`, because the
stored resolution is one second and the ordering cases would otherwise need a sleep between them.
Commands run as subprocesses against a throwaway git repo, which is how the helper resolves a root.

Pure Python plus `git init`. No network.

Usage:  python claude/tests/memos.py
Exit:   0 all cases behave, 1 at least one does not
"""

import contextlib
import datetime
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
from typing import Optional

import agterm_stub

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MEMOS_PATH = os.path.join(REPO, "claude", "skills", "memo", "memos.py")

# Loaded by path rather than through `sys.path`, as claude/tests/ingress-lint.py loads its target.
_spec = importlib.util.spec_from_file_location("memos", MEMOS_PATH)
memos = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(memos)

FAILURES = []

# What a memo must name to be actionable here, and the one it must name not to be. Read off the
# module rather than hard-coded, so the same assertions hold on the mac and on the Windows box.
HERE = memos.THIS_PLATFORM
OTHER = next(p for p in memos.PLATFORMS if p != HERE)

# The prefix a close writes today, formatted the way the module formats it rather than by a second
# copy of the pattern — a literal date would pass on the day it was written and never again.
TODAY = datetime.datetime.now().strftime(memos.DONE_DATE_FMT)


def check(name: str, got, want=True) -> None:
    if got != want:
        FAILURES.append(f"{name}\n    want: {want!r}\n    got:  {got!r}")


class Backlog:
    """A throwaway repo holding a `.claude/memos/` tree, driven through the real CLI."""

    def __init__(self, stack) -> None:
        self.root = stack.enter_context(tempfile.TemporaryDirectory())
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.open_dir = os.path.join(self.root, ".claude", "memos")
        self.done_dir = os.path.join(self.open_dir, "done")
        os.makedirs(self.done_dir)
        # `memos.py` refuses to touch a backlog in a repo that has not adopted the convention
        # version defining this layout, so the fixture records it — the same file `/adopt` would
        # write. Seeded here rather than bypassed with a flag: a test-only escape hatch in the
        # helper would be production surface existing solely for tests, and it would also stop
        # this suite from exercising the guard's happy path at all. v1 is `memos.py`'s
        # REQUIRES_VERSION; a higher number would claim migrations this tree never ran.
        with open(os.path.join(self.root, ".claude", "conventions"), "w",
                  encoding="utf-8", newline="\n") as fh:
            fh.write("# Convention version this repo has adopted.\n1\n")

    def write(self, name: str, title: str, created: str = "2026-09-01 10:00:00", done: bool = False,
              body: str = "PRECIOUS BODY", platform: str = "") -> None:
        """Place a memo file directly, so its stamp — and so the listing order — is chosen, not raced.

        The `platform` argument emits the extra frontmatter line only when set, so every case that
        predates the field still writes the exact bytes it did before — which is what makes those
        cases a regression guard rather than a rewrite.
        """
        path = os.path.join(self.done_dir if done else self.open_dir, name)
        binding = f"platform: {platform}\n" if platform else ""
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(f"---\ncreated: {created}\n{binding}---\n\n# {title}\n\n{body}\n")

    def fill(self, count: int, prefix: str = "Memo") -> None:
        """`count` memos, newest first when listed — number n is `<prefix> n`."""
        for i in range(1, count + 1):
            self.write(f"{prefix.lower()}-{i}.md", f"{prefix} {i}", created=f"2026-09-0{i} 10:00:00")

    def open_memos(self) -> list:
        """`memos.open_memos()` as it runs from inside this repo, with `_root`'s cache cleared either side."""
        cwd = os.getcwd()
        os.chdir(self.root)
        memos._root.cache_clear()
        try:
            return memos.open_memos()
        finally:
            os.chdir(cwd)
            memos._root.cache_clear()

    def run(self, *args: str, stdin: Optional[str] = None, env: Optional[dict[str, str]] = None) -> tuple[int, str, str]:
        proc = subprocess.run([sys.executable, "-S", MEMOS_PATH, *args], cwd=self.root, input=stdin, env=env,
                              capture_output=True, text=True, encoding="utf-8")
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()

    def answer(self, value: object) -> tuple[int, str, str]:
        """Hand `page` an answer the way a pasted one arrives: as a file of JSON."""
        path = os.path.join(self.root, "answer.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(value, fh)
        return self.run("page", "--answer", path)

    def names(self, done: bool = False) -> list[str]:
        directory = self.done_dir if done else self.open_dir
        return sorted(n for n in os.listdir(directory) if os.path.isfile(os.path.join(directory, n)))

    def titles(self, done: bool = False) -> list[str]:
        out = []
        for name in self.names(done):
            with open(os.path.join(self.done_dir if done else self.open_dir, name), encoding="utf-8") as fh:
                out.extend(line[2:].strip() for line in fh if line.startswith("# "))
        return sorted(out)

    def body(self, name: str, done: bool = False) -> str:
        with open(os.path.join(self.done_dir if done else self.open_dir, name), encoding="utf-8") as fh:
            return fh.read()


def main() -> int:
    with contextlib.ExitStack() as stack:
        # --- one snapshot per command: a close renumbers everything below it ---------------------------
        b = Backlog(stack)
        b.fill(5)
        rc, out, err = b.run("done", "2", "4")
        check("a batch closes what the listing showed", (rc, b.titles(done=True)), (0, ["Memo 2", "Memo 4"]))
        check("and leaves the rest open", b.titles(), ["Memo 1", "Memo 3", "Memo 5"])

        b = Backlog(stack)
        b.fill(5)
        b.run("done", "2")
        rc, out, err = b.run("done", "4")
        # Two commands cannot share a snapshot — pinned so the docs that say so stay honest.
        check("two separate commands resolve against different listings",
              b.titles(done=True), ["Memo 1", "Memo 4"])

        b = Backlog(stack)
        b.fill(3)
        rc, out, err = b.run("done", "1", "1")
        check("the same memo named twice is closed once", (rc, len(b.names(done=True))), (0, 1))
        b = Backlog(stack)
        b.fill(3)
        rc, out, err = b.run("done", "1", "memo-3")
        check("a number and its slug are one memo", (rc, len(b.names(done=True))), (0, 1))

        b = Backlog(stack)
        b.fill(3)
        rc, out, err = b.run("done", "1", "9")
        check("a bad identifier anywhere in a batch moves nothing", (rc, b.names(done=True)), (1, []))
        check("and says which", "no open memo 9" in err)

        # --- case folding: the filesystem decides what collides -----------------------------------------
        b = Backlog(stack)
        b.write("Case-Test.md", "Hand-made stem")
        rc, out, err = b.run("add", "--title", "Case test", "new body")
        check("a stem-case twin is not overwritten by add", "PRECIOUS BODY" in b.body("Case-Test.md"))
        check("the new memo took a free slug", b.names(), ["Case-Test.md", "case-test-2.md"])

        b = Backlog(stack)
        b.write("Case-Test.MD", "Hand-made extension")
        check("an uppercase extension is counted", b.run("count")[1], "1 open · 0 done")
        check("and listed", "Hand-made extension" in b.run("list")[1])
        check("and reachable by slug", "Hand-made extension" in b.run("show", "case-test")[1])
        rc, out, err = b.run("add", "--title", "Case test", "new body")
        check("an extension-case twin is not overwritten by add", "PRECIOUS BODY" in b.body("Case-Test.MD"))
        check("the new memo took a free slug", b.names(), ["Case-Test.MD", "case-test-2.md"])

        # `_move` derives `taken` from the destination only, so this is the case that holds the
        # `.md` extension test in `_load` in place: hide that file and `os.replace` lands on it.
        # The twin has to carry TODAY's prefix to be a twin at all — a close only ever collides
        # with something closed the same day, which is why the fixture is built from TODAY rather
        # than from a literal that would silently stop colliding tomorrow.
        b = Backlog(stack)
        b.write(f"{TODAY}-Case-Test.MD", "Case test", done=True)
        b.write("open-one.md", "Case test", body="the open one")
        rc, out, err = b.run("done", "1")
        check("closing onto a mixed-case twin in done/ does not overwrite it",
              (rc, "PRECIOUS BODY" in b.body(f"{TODAY}-Case-Test.MD", done=True)), (0, True))
        check("the closed memo took a free slug",
              b.names(done=True), [f"{TODAY}-Case-Test.MD", f"{TODAY}-case-test-2.md"])
        check("and the undo hint names that slug", out.splitlines()[1].endswith(f"{TODAY}-case-test-2"))

        # The disambiguating suffix goes after the slug, never after the date: a `-2` wedged into
        # the prefix would sort the second memo away from the day it was closed on, which is the
        # one thing the prefix exists to get right.
        check("the date stays at the front of the disambiguated name",
              [n.startswith(f"{TODAY}-") for n in b.names(done=True)], [True, True])

        # --- the selector: exact case, then folded, then substring --------------------------------------
        b = Backlog(stack)
        b.write("Alpha.md", "Upper alpha")
        b.write("beta.md", "Lower beta", created="2026-09-02 10:00:00")
        check("an exact-case slug resolves", b.run("path", "Alpha")[1].endswith("Alpha.md"))
        check("a folded slug reaches the same memo", b.run("path", "alpha")[1].endswith("Alpha.md"))
        check("an uppercase key reaches a lowercase slug", "Lower beta" in b.run("show", "BETA")[1])
        rc, out, err = b.run("show", "nothing-like-this")
        check("an unmatched key errors", (rc, "no open memo matching" in err), (1, True))

        # --- commands that act on one memo refuse extras rather than obeying half ------------------------
        b = Backlog(stack)
        b.fill(3)
        for cmd in ("show", "path"):
            rc, out, err = b.run(cmd, "1", "2")
            check(f"`{cmd}` refuses two identifiers", (rc, "not several" in err), (1, True))
        check("`show` still takes one", "Memo 3" in b.run("show", "1")[1])

        # --- drop and reopen take a batch through the same resolver -------------------------------------
        b = Backlog(stack)
        b.fill(5)
        rc, out, err = b.run("drop", "2", "4")
        check("a drop batch removes what the listing showed", b.titles(), ["Memo 1", "Memo 3", "Memo 5"])

        b = Backlog(stack)
        b.fill(3)
        b.run("done", "1", "2", "3")
        rc, out, err = b.run("reopen", "1", "3")
        check("a reopen batch restores two", (rc, len(b.names())), (0, 2))
        check("and prints the slug each landed under", out.count("slug:"), 2)

        # --- the undo hint names where the memo went, not where it came from ----------------------------
        b = Backlog(stack)
        b.write("fix-the-widget.md", "Fix the widget!")
        b.write("fix-the-widget-2.md", "Fix  the   WIDGET???", created="2026-09-02 10:00:00")
        rc, out, err = b.run("done", "1")
        closed, hint = out.splitlines()[0].removeprefix("done: "), out.splitlines()[1].rsplit(" ", 1)[-1]
        check("the printed undo reopens the memo that was closed",
              b.run("reopen", hint)[1].splitlines()[0], f"reopened: {closed}")

        b = Backlog(stack)
        b.write("original-title-here.md", "Completely different wording now")
        rc, out, err = b.run("done", "1")
        hint = out.splitlines()[1].rsplit(" ", 1)[-1]
        check("the undo survives a title edited in place after creation",
              b.run("reopen", hint)[0], 0)

        # --- the shapes the rest of the toolchain depends on --------------------------------------------
        b = Backlog(stack)
        check("an empty backlog says so", b.run("list")[1], "(no open memos)")
        check("count reads both directories", b.run("count")[1], "0 open · 0 done")
        rc, out, err = b.run("done")
        check("an identifier is required", (rc, "number or slug is required" in err), (1, True))

        # --- the close date rides in the name, and only in the name -------------------------------------
        b = Backlog(stack)
        b.fill(2)
        rc, out, err = b.run("done", "1")
        check("closing prefixes the close date onto the name",
              (rc, b.names(done=True)), (0, [f"{TODAY}-memo-2.md"]))
        check("and writes no date into the file, so nothing can disagree with the name",
              "closed" in b.body(f"{TODAY}-memo-2.md", done=True), False)
        check("the undo hint names the prefixed slug, not the one just listed",
              out.splitlines()[1].endswith(f"{TODAY}-memo-2"))
        rc, out, err = b.run("reopen", "1")
        check("reopening drops the prefix, because the slug comes from the title either way",
              (rc, b.names(done=True), "memo-2.md" in b.names()), (0, [], True))

        # Nothing deletes a done memo. The command that used to is gone rather than neutered, so the
        # skill step that offered it — the only caller it ever really had — fails loudly rather than
        # appearing to work. Almost nothing reaches this CLI by hand: the shell wrapper calls
        # `page-or-add`, and every other subcommand arrives through the skill.
        b = Backlog(stack)
        b.fill(2)
        b.run("done", "1")
        rc, out, err = b.run("prune")
        check("there is no prune", (rc, "usage: memos.py" in err, len(b.names(done=True))), (1, True, 1))

        b = Backlog(stack)
        b.write("visible.md", "Open one")
        b.write("hidden.MD", "Open two, uppercase extension", created="2026-09-02 10:00:00")
        b.write("closed.md", "Closed one", done=True)
        check("open_memos returns only the open half, newest first",
              [m.title for m in b.open_memos()],
              ["Open two, uppercase extension", "Open one"])

        # --- platform binding: a marker on the minority, and a filter on nothing ------------------------
        # Every assertion below is written against `memos.THIS_PLATFORM` rather than a literal, so
        # the suite means the same thing on the mac and on the Windows box.
        check("this machine's platform is one memos.py names, so the cases below mean what they say",
              HERE in memos.PLATFORMS)

        b = Backlog(stack)
        b.run("add", "--title", "Unbound", "no binding here")
        check("an unbound memo writes the frontmatter it always did",
              b.body("unbound.md").startswith("---\ncreated: "))
        check("and carries no platform line at all", "platform:" not in b.body("unbound.md"))
        check("and the count says nothing about platforms", b.run("count")[1], "1 open · 0 done")
        check("and the listing shows a bare title", " — Unbound" in b.run("list")[1])

        b = Backlog(stack)
        rc, out, err = b.run("add", "--platform", OTHER, "--title", "Bound", "needs the other box")
        check("add writes the binding it was given", (rc, f"platform: {OTHER}\n" in b.body("bound.md")), (0, True))
        check("and echoes the stored tag beside the title", out.splitlines()[0], f"[{OTHER}] Bound")
        check("show marks it", f"[{OTHER}] Bound" in b.run("show", "1")[1])
        check("list marks it after the stamp, not before", f" — [{OTHER}] Bound" in b.run("list")[1])
        check("count names how many this box cannot act on",
              b.run("count")[1], f"1 open · 0 done (1 not for {HERE})")

        b = Backlog(stack)
        b.run("add", "--platform", OTHER.upper(), "--title", "Folded", "x")
        check("a value is folded on the way in", f"platform: {OTHER}\n" in b.body("folded.md"))

        b = Backlog(stack)
        rc, out, err = b.run("add", "--platform", "freebsd", "--title", "Unknown", "x")
        check("an unknown platform is refused", (rc, "unknown platform" in err), (1, True))
        check("and nothing is written", b.names(), [])

        # A value that reached the file by hand is rendered, never silently treated as unbound —
        # a typo has to be visible somewhere, and the listing is where it gets read.
        b = Backlog(stack)
        b.write("typo.md", "Hand-edited", platform="windwos")
        check("an unrecognised value on disk still renders", "[windwos] Hand-edited" in b.run("list")[1])
        check("and counts against this box", f"(1 not for {HERE})" in b.run("count")[1])

        b = Backlog(stack)
        b.write("bound-one.md", "Bound one", platform=OTHER)
        b.run("done", "1")
        b.run("reopen", "1")
        check("the binding survives a close and a reopen",
              f"platform: {OTHER}\n" in b.body("bound-one.md"))

        # Nothing filters, so nothing can desync: the number a listing shows is the number `done`
        # resolves, whatever the tags say.
        b = Backlog(stack)
        b.write("plain-a.md", "Plain A", created="2026-09-01 10:00:00")
        b.write("tagged.md", "Tagged", created="2026-09-02 10:00:00", platform=OTHER)
        b.write("plain-b.md", "Plain B", created="2026-09-03 10:00:00")
        check("a bound memo is listed in place, not hidden", len(b.run("list")[1].splitlines()), 3)
        b.run("done", "2")
        check("and a number still indexes what was shown", b.titles(done=True), ["Tagged"])

        b = Backlog(stack)
        b.write("here.md", "Actionable here", platform=HERE)
        check("a memo bound to this box is not counted as elsewhere",
              b.run("count")[1], "1 open · 0 done")
        check("open_memos carries the binding through",
              [(m.platform, m.elsewhere) for m in b.open_memos()], [(HERE, False)])

        # --- detail marks: written by `ready` alone, refused until the interview has finished -------------
        b = Backlog(stack)
        b.write("idea.md", "An idea", body="Just a thought.")
        rc, out, err = b.run("ready", "1")
        check("a memo with no Verification section is not marked ready",
              (rc, "Verification" in err, "detail:" in b.body("idea.md")), (1, True, False))
        b.write("half.md", "Half done", created="2026-09-02 10:00:00",
                body="## Goal\n\nX.\n\n## Verification\n\nRun it.\n\n## Open questions\n\n- Which box?")
        rc, out, err = b.run("ready", "half")
        check("nor one still holding Open questions", (rc, "Open questions" in err), (1, True))
        b.write("empty.md", "Empty check", created="2026-09-03 10:00:00", body="## Verification\n\n## Out of scope\n\nY.")
        check("nor one whose Verification section is empty", b.run("ready", "empty")[0], 1)
        b.write("quoted.md", "Quotes a heading", created="2026-09-04 10:00:00",
                body="```markdown\n## Open questions\n```\n\n## Verification\n\nRun it.")
        check("a heading quoted inside a code fence is not a section", b.run("ready", "quoted")[0], 0)

        b = Backlog(stack)
        b.write("spec.md", "Specced", platform=OTHER, body="Original text.\n\n## Verification\n\nRun the suite.")
        rc, out, err = b.run("ready", "--needs", "user", "spec")
        check("a finished memo is marked ready and needing the user", rc, 0)
        check("both marks go in the frontmatter beside the others",
              b.body("spec.md").startswith(f"---\ncreated: 2026-09-01 10:00:00\nplatform: {OTHER}\ndetail: ready\nneeds: user\n---\n"))
        check("and the body is untouched", b.body("spec.md").endswith("Original text.\n\n## Verification\n\nRun the suite.\n"))
        check("list tags it after the platform", f" — [{OTHER}] [ready] [needs user] Specced" in b.run("list")[1])
        check("show tags it", f"[{OTHER}] [ready] [needs user] Specced" in b.run("show", "1")[1])
        check("count says how many are ready", b.run("count")[1], f"1 open · 0 done (1 ready, 1 not for {HERE})")
        row = memos._page_spec(b.open_memos(), True, "Memos")["blocks"][0]["rows"][0]
        check("the page row carries the tags", row["memo"], f"[{OTHER}] [ready] [needs user] Specced")
        b.run("ready", "spec")
        check("marking ready again without --needs drops that mark", "needs:" not in b.body("spec.md"))
        b.run("ready", "--needs", "user", "spec")
        rc, out, err = b.run("unready", "spec")
        check("unready takes the ready mark off and keeps the other",
              (rc, "detail:" in b.body("spec.md"), "needs: user" in b.body("spec.md")), (0, False, True))
        check("and the memo counts as an idea again", b.run("count")[1], f"1 open · 0 done (1 not for {HERE})")
        rc, out, err = b.run("ready", "--needs", "someone", "spec")
        check("an unknown --needs is refused", (rc, "unknown --needs" in err, "detail:" in b.body("spec.md")), (1, True, False))

        # --- a flag word inside a memo's own prose is not a flag ----------------------------------------
        b = Backlog(stack)
        b.run("add", "use", "--title", "to", "name", "a", "memo")
        check("a flag after the text is left in the memo",
              b.titles(), ["use --title to name a memo"])

        # --- the shell command's entry point: no text shows the page, and any text is the memo -----------
        # The bash and PowerShell functions and the macOS script hand their arguments to `page-or-add`
        # unread, so a first word naming a subcommand has to reach the memo with the rest of it.
        b = Backlog(stack)
        b.run("page-or-add", "add", "a", "debounce", "to", "the", "search", "box")
        b.run("page-or-add", "count", "rows", "before", "the", "import")
        b.run("page-or-add", "--width", "80", "list", "the", "ports")
        check("page-or-add files every word, a subcommand's name included",
              b.titles(), ["add a debounce to the search box", "count rows before the import", "list the ports"])
        b = Backlog(stack)
        rc, out, err = b.run("page-or-add", "--platform", OTHER, "Bound", "here")
        check("and hands add its own leading flags", (rc, f"platform: {OTHER}\n" in b.body("bound-here.md")), (0, True))
        # An empty backlog, because a page over one that holds memos is published on the tailnet for real.
        b = Backlog(stack)
        check("with no text it shows the backlog", b.run("page-or-add", "--width", "80")[1], "(no open memos)")

        # --- a leading flag nothing takes is refused, not filed ------------------------------------------
        b = Backlog(stack)
        check("add --help is refused", b.run("add", "--help")[0] != 0, True)
        check("a mistyped leading flag is refused", b.run("add", "--titel", "Typo", "body")[0] != 0, True)
        check("neither wrote a memo", b.titles(), [])

        # --- a clone's single-file backlog is refused, not counted as empty -------------------------------
        # The version check waves a clone of someone else's project through, since no record can say
        # what format it holds. Without the second check `count` answered `0 open` here while the
        # file beside it held items, and nothing refused.
        b = Backlog(stack)
        subprocess.run(["git", "remote", "add", "origin", "https://github.com/someone-else/thing.git"],
                       cwd=b.root, check=True)
        os.remove(os.path.join(b.root, ".claude", "conventions"))
        with open(os.path.join(b.root, ".claude", "memos.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("- [ ] an item written by hand\n")
        rc, out, err = b.run("count")
        check("count refuses in a clone holding .claude/memos.md", (rc != 0, "memos.md" in err), (True, True))
        check("and prints no count", out, "")
        os.remove(os.path.join(b.root, ".claude", "memos.md"))
        check("the same clone without that file is counted", b.run("count")[1], "0 open · 0 done")

        # The version check can also fail outright — here, a record that will not parse. memos.py then
        # notes it and carries on, and the single-file check has to run on that branch too.
        b = Backlog(stack)
        with open(os.path.join(b.root, ".claude", "conventions"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("banana\n")
        with open(os.path.join(b.root, ".claude", "memos.md"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write("- [ ] an item written by hand\n")
        rc, out, err = b.run("count")
        check("count refuses over .claude/memos.md when the version check itself fails",
              (rc != 0, "could not check" in err, "memos.md" in err), (True, True, True))

        # --- the page: rows keyed by slug, and an answer that is matched whole before anything moves ----
        b = Backlog(stack)
        b.fill(4)
        block = memos._page_spec(b.open_memos(), True, "Memos")["blocks"][0]
        check("a page row is keyed by slug and labelled with the listing's number",
              [(row["id"], row["label"]) for row in block["rows"]], [("memo-4", "1"), ("memo-3", "2"), ("memo-2", "3"), ("memo-1", "4")])
        check("every row is preset to change nothing, and start is held by one row at a time",
              ({row["choice"] for row in block["rows"]}, block["single"]), ({"leave"}, "start"))
        check("a row can be set to refine", block["rows"][0]["choices"], ["leave", "start", "refine", "done"])
        check("a memo's body is its row's detail, and its capture time the row's age",
              (block["rows"][0]["detail"], block["rows"][0]["captured"] > 0), ("PRECIOUS BODY", True))
        shown = memos._page_spec(b.open_memos(), False, "Memos")["blocks"][0]
        check("the page that only shows offers no choices", (shown["kind"], any("choices" in row for row in shown["rows"])), ("entries", False))

        rc, out, err = b.answer({"choices": {"memo-4": "leave", "memo-3": "start", "memo-2": "done", "memo-1": "done"},
                                 "notes": {"memo-3": "first half only"}, "flags": {}})
        check("an answer closes what it marks done", (rc, b.titles(done=True)), (0, ["Memo 1", "Memo 2"]))
        check("and prints the memo to start in full, under its note",
              "start: Memo 3\nslug: memo-3\nnote: first half only\n\nPRECIOUS BODY" in out)
        check("and leaves the rest open", b.titles(), ["Memo 3", "Memo 4"])

        rc, out, err = b.answer({"choices": {"memo-4": "start", "memo-3": "refine"}, "notes": {"memo-3": "ask about scope"}})
        check("a memo set to refine is named with its slug and note, before the one to start",
              (rc, out.startswith("refine: Memo 3\nslug: memo-3\nnote: ask about scope\nstart: Memo 4")), (0, True))
        check("and nothing set to refine or start moves", b.titles(), ["Memo 3", "Memo 4"])

        rc, out, err = b.answer({"choices": {"memo-4": "done", "memo-2": "done"}, "notes": {}})
        check("an answer naming a memo that is no longer open moves nothing",
              (rc, b.titles(), "memo-2" in err), (1, ["Memo 3", "Memo 4"], True))

        # `done fix-the-thing` reaches this memo by part of its slug. An answer must not, or one that
        # names a memo closed since the page was drawn would close its neighbour.
        b = Backlog(stack)
        b.write("fix-the-thing-2.md", "Fix the thing again")
        rc, out, err = b.answer({"choices": {"fix-the-thing": "done"}, "notes": {}})
        check("an answer does not match part of a slug", (rc, b.titles()), (1, ["Fix the thing again"]))
        rc, out, err = b.answer({"choices": {"fix-the-thing-2": "bury"}, "notes": {}})
        check("an unknown choice is refused", (rc, b.titles()), (1, ["Fix the thing again"]))
        rc, out, err = b.answer(["fix-the-thing-2"])
        check("an answer that is not an object is refused, not crashed on", (rc, "Traceback" in err), (1, False))
        rc, out, err = b.answer({"choices": {"fix-the-thing-2": "leave"}, "notes": {}})
        check("an untouched page changes nothing", (rc, "nothing picked" in out, b.titles()), (0, True, ["Fix the thing again"]))
        rc, out, err = b.run("page", "--answer", "-", stdin=json.dumps({"choices": {"fix-the-thing-2": "done"}, "notes": {}}))
        check("an answer is read from standard input too", (rc, b.titles(done=True)), (0, ["Fix the thing again"]))
        check("an empty backlog shows no page", b.run("page")[1], "(no open memos)")

        # Showing a page publishes it on the tailnet for real, which a test must not do from the commit gate.
        print("  NOT COVERED the listing and link `page` prints outside agterm")
        if agterm_stub.UNAVAILABLE:
            print(f"  NOT COVERED `page` over a session: {agterm_stub.UNAVAILABLE}")
        else:
            bin_dir = stack.enter_context(tempfile.TemporaryDirectory())
            inside = agterm_stub.inside(bin_dir)
            b = Backlog(stack)
            b.fill(2)
            agterm_stub.submitted(bin_dir, {"choices": {"memo-2": "start", "memo-1": "done"}, "notes": {}, "flags": {}})
            rc, out, err = b.run("page", "--pick", env=inside)
            check("a page answered over the session is acted on", (rc, b.titles(done=True), "start: Memo 2" in out), (0, ["Memo 1"], True))
            agterm_stub.dismissed(bin_dir)
            rc, out, err = b.run("page", "--pick", env=inside)
            check("a page closed without applying exits 2 and moves nothing", (rc, b.titles()), (2, ["Memo 2"]))
            rc, out, err = b.run("page", env=inside)
            check("a page that was only shown prints no listing under it", (rc, out), (0, ""))

    if FAILURES:
        print(f"memos tests: {len(FAILURES)} case(s) failed\n")
        for failure in FAILURES:
            print(f"  {failure}\n")
        return 1
    print("memos tests: all cases behave")
    return 0


if __name__ == "__main__":
    sys.exit(main())
