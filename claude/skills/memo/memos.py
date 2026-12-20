#!/usr/bin/env python3
"""Deterministic backlog helper for the /memo skill.

One memo is one file, so a memo can be as long as the idea needs without any of
it being squeezed onto a checklist line. Open and done are directories, not a
marker inside a file, so listing the backlog never parses a status:

    <repo>/.claude/memos/<slug>.md                  an open memo
    <repo>/.claude/memos/done/<date>-<slug>.md      one that has been addressed

Each file is a frontmatter block, an `# H1` title, and an optional body. The
frontmatter carries `created:`, and optionally a `platform:` binding the memo to
the box that can act on it — absent means either machine, which almost all are.
Two more optional keys record how far a memo has been worked out. `detail: ready`
says an interview (the /refine skill) has written down enough for a session to
implement it without asking; absent, the memo is an idea, which is how every
memo is captured. `needs: user` on a ready memo says carrying it out needs the
user present — a screenshot, a credential, a window that must open:

    ---
    created: 2026-09-12 05:17:22
    platform: windows
    ---

    # Improve memos by storing in separate files

    Body prose, as long as it needs to be.

An open memo's filename is a slug and nothing else: frontmatter carries its sort
key, so a future ordering (priority, area) is a new field rather than a rename of
every file on disk.

Closing prefixes the close date onto the name, which is the one place that rule
is deliberately inverted. `done/` is append-only and no command lists it — `list`
and `show` both resolve against the open backlog — so its only reader is a file
browser, `ls` or `git status`, and a name is the only thing those sort by. The
cost is the usual one and is accepted here: a second ordering over done memos
would mean renaming them all. Nothing reads the date back, so it is stored once,
in the name, rather than also in a field that could disagree with it.

  memos.py add [--title T] [--platform P] "<text>"
                                      write a new open memo; title derived if absent
  memos.py list [--width N]           numbered, newest-first, wrapped + aligned titles;
                                      width also accepted via MEMO_WIDTH, else detected
  memos.py show <n|slug>              one memo in full, title and body
  memos.py path <n|slug>              its absolute path, for editing it directly
  memos.py done <n|slug> [<n|slug>…]  move them into done/, resolved before any move
  memos.py reopen <n|slug> […]        move them back out of done/ (n indexes done/)
  memos.py drop <n|slug> […]          delete open memos outright
  memos.py ready [--needs user] <n|slug>
                                      mark a memo ready, refused unless its body has a
                                      Verification section and no Open questions one
  memos.py unready <n|slug>           take the ready mark off, back to an idea
  memos.py count                      "<open> open · <done> done", plus how many open ones
                                      are ready and how many this machine cannot act on
  memos.py page [--pick] [--width N]  the open backlog as a page: an overlay inside agterm,
                                      else the listing and a tailnet link; --pick adds a
                                      start, a refine and a done choice to each row and
                                      acts on them
  memos.py page --answer <file|->     act on an answer copied from a published page
  memos.py page-or-add [--width N] [<text>…]
                                      what the `memo` shell command runs: `page` with no text,
                                      else `add` with every word of it

The root is the git toplevel, else the current directory.
"""
from __future__ import annotations

import datetime
import functools
import json
import os
import re
import subprocess
import sys
import textwrap
import unicodedata
from typing import NamedTuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "shared"))

from terminal_width import terminal_columns  # noqa: E402 — needs the sys.path line above

# Emit UTF-8 regardless of the platform console codepage, so the em-dash survives (Windows defaults
# stdout to cp1252, which would mangle it).
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# The convention version that defines the layout every command here reads. Bump it in the same
# commit as a version that moves the format again — changing the stored format means editing the
# code below regardless, so the constant is in the file someone is already in. `_refuse_if_behind`
# is what enforces it.
REQUIRES_VERSION = 1

# Seconds are stored but never shown: several memos captured in one minute (a /wrap-up disposing
# of a batch) would otherwise tie, and the tie-break would order them by slug, not capture order.
TS_FMT = "%Y-%m-%d %H:%M:%S"  # local timezone, 24-hour
STAMP_LEN = len("2026-09-12 21:51")
# The close date a memo takes on its way into done/. Date and not a timestamp: the name exists to
# make a directory listing read in order, and several memos closed in one `done 2 4` share a day
# anyway — the within-day order is what `_slug`'s `-2` suffix settles, not something to encode.
DONE_DATE_FMT = "%Y-%m-%d"


def _key_re(key: str) -> re.Pattern:
    """The pattern for one frontmatter line, `key: value`. `_parse` reads a key through it and
    `_set_fields` rewrites the lines it matches, so the two agree on which line holds the key."""
    return re.compile(rf"^{key}:[ \t]*(.+?)[ \t]*$", re.M)


CREATED_RE = _key_re("created")
# A memo may name the platform that can act on it, for the minority whose work simply cannot be
# done from the other box. Absence means either machine, so an unbound backlog — which is most of
# it — writes and renders byte-identical to before. `os_label()` in the github-status skill maps
# the same two boxes and is deliberately not shared: that one returns a display label for a report
# ("macOS"), this one a stored token that goes in a committed file.
#
# A platform names a platform, not a box: the day a second mac exists, `macos` means either of
# them. That is over-broad and visible in the listing rather than silently wrong, and the fix is
# one entry here plus a separate `host:` field — which stays free precisely because this key is
# named for what it holds.
PLATFORMS = ("macos", "windows")
THIS_PLATFORM = {"darwin": "macos", "win32": "windows"}.get(sys.platform, sys.platform)
PLATFORM_RE = _key_re("platform")
# How far a memo has been worked out. Only `ready` and `user` are written, by `cmd_ready`, which is
# the one writer: /refine runs it at the end of an interview, after a cold read found nothing left
# to ask. A value that reached a file by hand renders verbatim, as an unknown platform does. The
# shepherd's herd brief reads both keys by these names, to run ready memos first and skip the ones
# that need the user, so a rename here is a rename there.
DETAIL_RE = _key_re("detail")
NEEDS_RE = _key_re("needs")
READY = "ready"
NEEDS = ("user",)
# The body sections a ready memo must and must not hold, as `## ` headings. /refine writes them;
# `cmd_ready` is what refuses a memo whose interview has not finished.
VERIFICATION, OPEN_QUESTIONS = "verification", "open questions"
TITLE_MAX = 90
# A title ends at the first spaced en/em dash, or where a sentence closes and a new one opens.
# The lookbehind requires a word character before the period so `hosts/<host>/.env — X` and
# `v1.2 of the thing` are not mistaken for sentence ends. A line break is handled separately.
BREAK_RE = re.compile(r"[ \t]+[–—][ \t]+|(?<=[\w)\"'][.!?])[ \t]+(?=[A-Z(\"'])")
# Windows refuses these as filenames whatever the extension.
RESERVED = {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(1, 10)} | {f"lpt{i}" for i in range(1, 10)}
# The page of rows that `page` shows the backlog on, and what a row of it can be set to. The first is every row's
# preset, so an untouched page changes nothing.
PICKER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "scripts", "review_picker.py")
PICKS = ("leave", "start", "refine", "done")


class Memo(NamedTuple):
    path: str
    slug: str
    created: str
    title: str
    body: str
    done: bool
    platform: str
    detail: str = ""
    needs: str = ""

    @property
    def stamp(self) -> str:
        """The capture time as shown to a reader — seconds are for sorting only."""
        return self.created[:STAMP_LEN]

    @property
    def tag(self) -> str:
        """The markers a listing puts in front of the title, empty for an unbound idea."""
        marks = [self.platform, self.detail, f"needs {self.needs}" if self.needs else ""]
        return "".join(f"[{mark}] " for mark in marks if mark)

    @property
    def elsewhere(self) -> bool:
        """Bound to a platform that is not the one running — the work cannot finish here."""
        return bool(self.platform) and self.platform != THIS_PLATFORM


def git_root(directory: str) -> str:
    """The top of the git repository holding `directory`, or `""` when it is in none."""
    try:
        out = subprocess.run(["git", "-C", directory, "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    except OSError:
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


@functools.lru_cache(maxsize=1)
def _root() -> str:
    cwd = os.getcwd()
    return git_root(cwd) or cwd


def dirs(root: str | None = None) -> tuple[str, str]:
    """The open and done directories of `root`, by default this process's repo."""
    base = os.path.join(root or _root(), ".claude", "memos")
    return base, os.path.join(base, "done")


def _field(block: str, pattern: re.Pattern) -> str:
    """One frontmatter value, or `""` when the key is absent. Keys are read individually rather
    than through a general parser, so an unrecognised one stays on disk and out of the model."""
    match = pattern.search(block)
    return match.group(1) if match else ""


def _frontmatter(raw: str) -> tuple[str, str] | None:
    """A memo file split into its frontmatter block and the text after it, or None when it has none."""
    end = raw.find("\n---\n", 3) if raw.startswith("---\n") else -1
    return (raw[4:end], raw[end + 5:]) if end != -1 else None


def _parse(path: str, done: bool) -> Memo:
    with open(path, encoding="utf-8") as fh:
        raw = fh.read()
    created, platform, detail, needs, rest = "", "", "", "", raw
    split = _frontmatter(raw)
    if split:
        block, rest = split
        created = _field(block, CREATED_RE)
        # Folded on the way in, so a hand-edited `platform: Windows` reads as the same binding
        # `add` would have written. An unknown value is kept verbatim rather than dropped: it
        # renders in every listing, which is how a typo gets noticed instead of silently
        # meaning "either machine".
        platform = _field(block, PLATFORM_RE).casefold()
        detail = _field(block, DETAIL_RE).casefold()
        needs = _field(block, NEEDS_RE).casefold()
    lines = rest.lstrip("\n").splitlines()
    head = lines[0] if lines else ""
    title = head[2:].strip() if head.startswith("# ") else head.strip()
    body = "\n".join(lines[1:]).strip("\n")
    return Memo(path, os.path.splitext(os.path.basename(path))[0], created, title, body, done, platform, detail, needs)


def _load(root: str | None = None) -> list[Memo]:
    memos = []
    for directory, done in zip(dirs(root), (False, True)):
        try:
            names = os.listdir(directory)
        except OSError:
            continue
        for name in sorted(names):
            path = os.path.join(directory, name)
            # The extension is folded for the same reason `_slug` folds the stem: a hand-made
            # `Case-Test.MD` that this test skipped stayed out of the `taken` set, and
            # `_move`'s `os.replace` — which has no exclusive mode to fall back on — then
            # overwrote it. Measured on NTFS, exit 0, the memo gone.
            if name.lower().endswith(".md") and os.path.isfile(path):
                memos.append(_parse(path, done))
    return memos


def _newest_first(memos: list[Memo]) -> list[Memo]:
    # Newest `created` first, ties broken by slug ascending. Two memos can only tie when
    # captured in the same second — a batch — where their relative order carries no meaning.
    # An unparseable `created` sorts oldest rather than crashing the listing.
    return sorted(sorted(memos, key=lambda m: m.slug), key=lambda m: m.created, reverse=True)


def open_memos(root: str | None = None) -> list[Memo]:
    """The open backlog of `root`, by default this process's repo, newest first — the numbering every caller shows
    the user."""
    return _newest_first([m for m in _load(root) if not m.done])


def _slug(title: str, taken: set[str], prefix: str = "") -> str:
    """The filename stem for `title`, unique against `taken`, behind an optional `prefix`.

    The prefix is part of what uniqueness is tested on, never something a caller bolts on
    afterwards: `taken` holds whole stems, so testing the bare slug against them would find
    no clash at all and hand back a name `os.replace` then writes over. Two memos with the
    same title closed on different days do not collide, which is the point of testing the
    prefixed form rather than deduplicating titles across the whole of done/.
    """
    plain = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    base = ""
    for word in re.findall(r"[a-z0-9]+", plain.lower()):
        if base and len(base) + 1 + len(word) > 60:
            break
        base = f"{base}-{word}" if base else word
    base = base or "memo"
    if base in RESERVED:
        base = f"{base}-memo"
    # Fold the case before testing membership. APFS and NTFS resolve filenames
    # case-insensitively, so a case-sensitive test hands back a slug the filesystem
    # then opens onto an existing memo — measured, and it destroyed the file it hit.
    folded = {s.casefold() for s in taken}
    slug, n = f"{prefix}{base}", 2
    while slug.casefold() in folded:
        slug, n = f"{prefix}{base}-{n}", n + 1
    return slug


def _split_title(text: str) -> tuple[str, str]:
    """Derive a one-line title, never losing a character of `text`.

    A natural break makes the head the title and the tail the body. Without one,
    a short memo is all title, and a long one keeps its full text in the body so
    the elided words stay readable.
    """
    text = text.strip()
    # A line break is the author saying where the first thought ends, so it wins at any length.
    if "\n" in text:
        head, tail = text.split("\n", 1)
        if head.strip():
            return " ".join(head.split()), tail.strip()
    match = BREAK_RE.search(text, 0, TITLE_MAX + 40)
    if match and match.start() >= 12:
        return " ".join(text[:match.start()].split()), text[match.end():].strip()
    if len(text) <= TITLE_MAX:
        return " ".join(text.split()), ""
    cut = text.rfind(" ", 0, TITLE_MAX)
    return " ".join(text[:cut if cut > 0 else TITLE_MAX].split()) + "…", text


def _write_memo(slug: str, created: str, title: str, body: str, platform: str = "") -> str:
    """Write one memo file into the open backlog — a memo is only ever created open."""
    memo_dir, _ = dirs()
    os.makedirs(memo_dir, exist_ok=True)
    path = os.path.join(memo_dir, f"{slug}.md")
    # "x" rather than "w": every caller arrives with a slug that is supposed to be free, so
    # an existing file means the slug logic was wrong and writing would destroy a memo. The
    # backstop matters because the filesystem, not this code, decides what counts as a clash.
    # newline="\n" keeps the committed file LF on Windows too, so the two machines
    # sharing these repos never see a whole-file line-ending diff.
    try:
        with open(path, "x", encoding="utf-8", newline="\n") as fh:
            # The platform line is written only when set, so an unbound memo is byte-identical to
            # one written before this field existed.
            fh.write(f"---\ncreated: {created}\n")
            if platform:
                fh.write(f"platform: {platform}\n")
            fh.write(f"---\n\n# {title}\n")
            if body:
                fh.write(f"\n{body}\n")
    except FileExistsError:
        sys.exit(f"refusing to overwrite {os.path.basename(path)} — a memo already holds that slug")
    return path


def add(text: str, title: str | None = None, platform: str = "") -> Memo:
    """Create one open memo — the single writer, shared by the CLI and by anything importing this."""
    body = text.strip()
    if not title:
        title, body = _split_title(text)
    if not title:
        sys.exit("memo text required")
    # Validated here rather than in `cmd_add` because this is the single writer: an importer gets
    # the same refusal, and a mistyped token never reaches a file every reader would then render
    # verbatim for months. Refusing before `_write_memo` leaves nothing behind to clean up.
    platform = platform.casefold()
    if platform and platform not in PLATFORMS:
        sys.exit(f"unknown platform {platform!r} — one of: {', '.join(PLATFORMS)}")
    slug = _slug(title, {m.slug for m in _load()})
    created = datetime.datetime.now().strftime(TS_FMT)
    return Memo(_write_memo(slug, created, title, body, platform), slug, created, title, body, False, platform)


def _take_flag(args: list[str], name: str) -> str | None:
    """Remove a leading `--name value` pair from args in place and return the value.

    Only the opening run of `--flag value` pairs is searched. Scanning the whole list took the
    flag word out of a memo's own prose along with the word after it — `memo use --title to name
    a thing` lost two words, silently — and every flag added widened that. Callers put their
    flags first, which both shell wrappers and every `add` call site in the skills already do.
    """
    i = 0
    while i + 1 < len(args) and args[i].startswith("--"):
        if args[i] == name:
            value = args[i + 1]
            del args[i:i + 2]
            return value
        i += 2
    return None


def _resolve(key: str, memos: list[Memo], noun: str) -> Memo:
    if key.isdigit():
        n = int(key)
        if not 1 <= n <= len(memos):
            sys.exit(f"no {noun} memo {n} ({len(memos)} {noun})")
        return memos[n - 1]
    # Exact case, then folded, then as a substring. The middle rung reaches a memo whose file
    # differs only in case from the name a listing handed back; the first keeps two such memos
    # separately addressable where the filesystem does distinguish them.
    key_low = key.lower()
    hits = ([m for m in memos if m.slug == key]
            or [m for m in memos if m.slug.lower() == key_low]
            or [m for m in memos if key_low in m.slug.lower()])
    if not hits:
        sys.exit(f"no {noun} memo matching {key!r}")
    if len(hits) > 1:
        sys.exit("ambiguous, matches: " + ", ".join(m.slug for m in hits))
    return hits[0]


def _select_all(args: list[str], done: bool = False) -> list[Memo]:
    """Resolve every number or slug against ONE listing, before any of them moves.

    Numbers index the same newest-first order the caller just printed, so they only mean
    anything within one turn — and only until the first memo moves, since closing one
    renumbers the rest. Taking the whole batch against a single snapshot is what makes
    `done 2 4` act on what it names. A slug is stable either way, and is what the undo
    hints hand back.
    """
    if not args:
        sys.exit("a memo number or slug is required")
    noun = "done" if done else "open"
    memos = _newest_first([m for m in _load() if m.done]) if done else open_memos()
    picked: list[Memo] = []
    for key in args:
        memo = _resolve(key, memos, noun)
        # One memo named twice (as a number and as its slug) is one memo — and skipping the
        # repeat keeps the second reference off a file the first has already moved.
        if memo.path not in {m.path for m in picked}:
            picked.append(memo)
    return picked


def _select(args: list[str]) -> Memo:
    """Resolve a single number or slug, for the commands that act on one memo.

    Extras are refused rather than dropped: their siblings take a list now, so obeying the
    first half of `show 2 4` would be the reading a caller cannot check.
    """
    if len(args) > 1:
        sys.exit("one memo number or slug, not several")
    return _select_all(args)[0]


def _move(memo: Memo, directory: str, prefix: str = "") -> str:
    """Move a memo between open and done, returning the slug it now has.

    The slug is re-derived from the title against the destination, so it can differ from the
    one the memo arrived with — which is why the caller must print this rather than
    `memo.slug`. Re-deriving is also what strips a close-date prefix on the way back out:
    reopening starts from the title again, so nothing has to recognise or remove the date.
    """
    os.makedirs(directory, exist_ok=True)
    slug = _slug(memo.title, {m.slug for m in _load() if m.done != memo.done}, prefix)
    os.replace(memo.path, os.path.join(directory, f"{slug}.md"))
    return slug


def cmd_add(args: list[str]) -> None:
    title = _take_flag(args, "--title")
    platform = _take_flag(args, "--platform") or ""
    # A leading flag left over is a mistyped or unknown option, refused rather than filed as prose:
    # `add --help` would otherwise save a memo titled "--help".
    if args and re.fullmatch(r"-h|--[A-Za-z][\w-]*", args[0]):
        sys.exit(f"unknown option {args[0]!r} — usage: memos.py add [--title T] [--platform P] \"<text>\"")
    # Joined but never `.split()` — collapsing whitespace here once turned a memo quoting
    # `tr -d '\n'` into `tr -d ' '`, silently (see learnings/unicode-escapes-in-tool-input.md).
    memo = add(" ".join(args), title=title, platform=platform)
    # Echo the stored title and tag: they are the parts that get normalised, so this is the last
    # moment a mangled shell fragment or escape is still visible.
    print(f"{memo.tag}{memo.title}\n{os.path.relpath(memo.path, _root())}")
    cmd_count([])


def _width(args: list[str]) -> int:
    """Render width: `--width`, else MEMO_WIDTH, else the detected terminal, else 100.

    MEMO_WIDTH is the escape hatch for the two cases detection cannot serve — Windows,
    where a console is not a pty, and a `!` shell, whose output Claude Code indents further
    than the gutter `terminal_columns` subtracts. It mirrors GHS_WIDTH in `github-status`.
    """
    if "--width" in args:
        i = args.index("--width")
        try:
            return int(args[i + 1])
        except (IndexError, ValueError):
            pass
    pinned = os.environ.get("MEMO_WIDTH", "")
    if pinned.isdigit():
        return int(pinned)
    # stdout is almost always piped here (the skill's `!` capture, or the Bash tool), so every
    # in-process probe answers its own default — terminal_columns asks the pty upstream instead.
    return terminal_columns(100)


def cmd_list(args: list[str]) -> None:
    width, memos = _width(args), open_memos()
    if not memos:
        print("(no open memos)")
        return
    numw = len(str(len(memos)))
    for i, memo in enumerate(memos, 1):
        prefix = f"{str(i).rjust(numw)}. {memo.stamp} — "
        # `…` means "there is more to read than this line", and `show` prints it. A title that
        # had to be elided already ends in one, so don't append a second and make both meaningless.
        label = memo.title if not memo.body or memo.title.endswith("…") else f"{memo.title} …"
        # The tag heads the label rather than the prefix, so the stamp column stays flush and the
        # indent arithmetic below is untouched. A leading bracketed token also looks nothing like
        # the trailing ` …` that already means "more to read" — two markers, two shapes.
        # subsequent_indent matches the prefix's character width, so continuation lines
        # line up under the title on the first line (textwrap counts the em-dash as 1).
        print(textwrap.fill(f"{memo.tag}{label}", width=width, initial_indent=prefix, subsequent_indent=" " * len(prefix)))


def cmd_show(args: list[str]) -> None:
    memo = _select(args)
    print(f"{memo.stamp} — {memo.tag}{memo.title}")
    if memo.body:
        print(f"\n{memo.body}")


def cmd_path(args: list[str]) -> None:
    print(_select(args).path)


def _close(memos: list[Memo]) -> None:
    """Move memos into done/, printing each one's title and the command that brings it back."""
    done_dir = dirs()[1]
    # One date for the whole batch, read once: `done 2 4` closes both memos in the same act, and
    # a per-memo read could straddle midnight and file them under two different days.
    prefix = f"{datetime.datetime.now().strftime(DONE_DATE_FMT)}-"
    for memo in memos:
        # Name the undo at the one moment it might be wanted, using the slug the memo has
        # NOW: a number indexes the open list it has just left, and its slug gains the close
        # date on the way into done/ — so the name to reopen by is never the one just listed.
        print(f"done: {memo.title}\nundo: memos.py reopen {_move(memo, done_dir, prefix)}")


def cmd_done(args: list[str]) -> None:
    _close(_select_all(args))
    cmd_count([])


def cmd_reopen(args: list[str]) -> None:
    open_dir = dirs()[0]
    for memo in _select_all(args, done=True):
        print(f"reopened: {memo.title}\nslug: {_move(memo, open_dir)}")
    cmd_count([])


def cmd_drop(args: list[str]) -> None:
    for memo in _select_all(args):
        os.remove(memo.path)
        print(f"dropped: {memo.title}")
    cmd_count([])


def _set_fields(memo: Memo, fields: dict[str, str | None]) -> None:
    """Rewrite named frontmatter keys of one memo in place: a value replaces or appends the line, None removes it.

    Only the named lines change, so a key this module does not read survives, as it does in `_parse`.
    """
    with open(memo.path, encoding="utf-8") as fh:
        raw = fh.read()
    split = _frontmatter(raw)
    if not split:
        sys.exit(f"{os.path.basename(memo.path)} has no frontmatter block to mark")
    block, rest = split
    lines = block.split("\n")
    for key, value in fields.items():
        pattern = _key_re(key)
        at = [i for i, line in enumerate(lines) if pattern.match(line)]
        for i in reversed(at):
            del lines[i]
        if value is not None:
            lines.insert(at[0] if at else len(lines), f"{key}: {value}")
    with open(memo.path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("---\n" + "\n".join(lines) + "\n---\n" + rest)


def _sections(body: str) -> dict[str, str]:
    """The body's `## ` sections, keyed by folded heading, each holding the text under it."""
    found: dict[str, list[str]] = {}
    current: list[str] | None = None
    fenced = False
    for line in body.splitlines():
        # A `## ` line inside a code fence is quoted text, not a heading: a memo quoting
        # `## Open questions` in a snippet would otherwise be refused by `cmd_ready`.
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
        if line.startswith("## ") and not fenced:
            current = found.setdefault(line[3:].strip().casefold(), [])
        elif current is not None:
            current.append(line)
    return {heading: "\n".join(text).strip() for heading, text in found.items()}


def cmd_ready(args: list[str]) -> None:
    """Mark a memo ready, setting `needs:` to exactly what this call names.

    The refusals are the interview's exit conditions held in code: a memo with no way to prove it
    done, or with questions still written down as open, is an idea however much detail it holds.
    """
    flag = _take_flag(args, "--needs")
    needs = flag.casefold() if flag is not None else None
    if needs is not None and needs not in NEEDS:
        sys.exit(f"unknown --needs {flag!r} — one of: {', '.join(NEEDS)}")
    memo = _select(args)
    sections = _sections(memo.body)
    if not sections.get(VERIFICATION):
        sys.exit(f"not marked ready: {memo.title!r} has no Verification section saying how it is proven done")
    if OPEN_QUESTIONS in sections:
        sys.exit(f"not marked ready: {memo.title!r} still has an Open questions section")
    _set_fields(memo, {"detail": READY, "needs": needs})
    print(f"ready: {memo.title}" + (f" (needs {needs})" if needs else ""))
    cmd_count([])


def cmd_unready(args: list[str]) -> None:
    memo = _select(args)
    _set_fields(memo, {"detail": None})
    print(f"back to an idea: {memo.title}")
    cmd_count([])


def epoch(created: str) -> float:
    """A stored `created:` stamp as epoch seconds, or 0 where it does not parse, which a page draws as no age."""
    for layout in (TS_FMT, TS_FMT[:-3]):
        try:
            return datetime.datetime.strptime(created, layout).timestamp()
        except ValueError:
            pass
    return 0


def _page_spec(memos: list[Memo], pick: bool, title: str) -> dict:
    """The open backlog as a page for `claude/scripts/review_picker.py`: one row per memo, in listing order.

    A row is keyed by the memo's slug and only labelled with its number. An answer can arrive long after the page
    was drawn, pasted back from a published page, and a capture made in between renumbers the listing, so a number
    in an answer would close whichever memo took its place.
    """
    rows = []
    for number, memo in enumerate(memos, 1):
        row: dict = {"id": memo.slug, "label": str(number), "memo": f"{memo.tag}{memo.title}", "captured": epoch(memo.created)}
        if memo.body:
            row["detail"] = memo.body
        if pick:
            row.update(choices=list(PICKS), choice=PICKS[0])
        rows.append(row)
    block: dict = {"kind": "choices" if pick else "entries", "rows": rows,
                   "columns": [{"key": "memo", "label": "Memo"}, {"key": "captured", "label": "Captured", "age": True}]}
    if pick:
        # Starting a memo begins a task, so one row at a time can hold it.
        block["single"] = "start"
    return {"title": title, "blocks": [block]}


def _apply_answer(answer: object) -> None:
    """Carry out a page's answer: close each memo set to `done`, name each set to `refine`, and print the one set to
    `start` in full.

    Every slug is matched exactly against the open backlog, and before anything moves. `_resolve` also accepts part
    of a slug, which suits a name typed by hand and is wrong here: an answer naming a memo that has since been closed
    would land on whichever open memo's slug contains it.
    """
    choices = answer.get("choices") if isinstance(answer, dict) else None
    notes = (answer.get("notes") or {}) if isinstance(answer, dict) else None
    if not isinstance(choices, dict) or not isinstance(notes, dict):
        sys.exit("not a page's answer: expected an object holding choices and notes")
    unknown = sorted({str(choice) for choice in choices.values()} - set(PICKS))
    if unknown:
        sys.exit(f"not a memo page's answer: unknown choice {', '.join(unknown)}")
    memos = open_memos()
    by_slug = {memo.slug: memo for memo in memos}
    gone = sorted(({slug for slug, choice in choices.items() if choice != PICKS[0]} | set(notes)) - set(by_slug))
    if gone:
        sys.exit(f"nothing was changed, because these are no longer open: {', '.join(gone)}")
    done = [memo for memo in memos if choices.get(memo.slug) == "done"]
    start = [memo for memo in memos if choices.get(memo.slug) == "start"]
    refine = [memo for memo in memos if choices.get(memo.slug) == "refine"]
    def named(pick: str, memo: Memo) -> str:
        return f"{pick}: {memo.tag}{memo.title}\nslug: {memo.slug}" + (f"\nnote: {notes[memo.slug]}" if notes.get(memo.slug) else "")

    _close(done)
    for memo in done:
        if notes.get(memo.slug):
            print(f"note on the closed {memo.title!r}: {notes[memo.slug]}")
    # Before `start`, which begins a task: the interviews are done first, while the user is at the page.
    for memo in refine:
        print(named("refine", memo))
    for memo in start:
        print(named("start", memo) + (f"\n\n{memo.body}\n" if memo.body else ""))
    for memo in memos:
        if notes.get(memo.slug) and choices.get(memo.slug) not in ("done", "start", "refine"):
            print(f"note on {memo.title!r} ({memo.slug}), left open: {notes[memo.slug]}")
    if not (done or start or refine or notes):
        print("nothing picked")
    cmd_count([])


def cmd_page(args: list[str]) -> None:
    """Show the open backlog as a page, or with `--answer` act on an answer copied from one.

    The page script decides where the page goes and reports it in its exit status, so nothing here asks whether
    this is agterm: 0 is an answer, 2 a page shown and closed, 4 a page published with its URL printed, 3 or 1 a
    page that could not be shown, and 5 a spec the page script refused; 3, 1 and 5 carry the reason on stderr.
    """
    if "--answer" in args:
        at = args.index("--answer") + 1
        source = args[at] if at < len(args) else "-"
        try:
            if source == "-":
                raw = sys.stdin.read()
            else:
                with open(source, encoding="utf-8") as fh:
                    raw = fh.read()
            answer = json.loads(raw)
        except (OSError, ValueError) as error:
            sys.exit(f"cannot read the answer: {error}")
        _apply_answer(answer)
        return
    pick, memos = "--pick" in args, open_memos()
    if not memos:
        print("(no open memos)")
        return
    root = _root()
    os.makedirs(os.path.join(root, "tmp"), exist_ok=True)
    spec = os.path.join(root, "tmp", "memos.json")
    with open(spec, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(_page_spec(memos, pick, f"Memos · {os.path.basename(root)}"), fh)
    shown = subprocess.run([sys.executable, PICKER, spec], capture_output=True, text=True, encoding="utf-8")
    if pick:
        if shown.returncode == 0:
            _apply_answer(json.loads(shown.stdout))
            return
        sys.stdout.write(shown.stdout)
        sys.stderr.write(shown.stderr)
        sys.exit(shown.returncode)
    if shown.returncode in (0, 2):
        return
    # No page over the session, so the listing is what answers a glance, with the page's link under it.
    cmd_list(args)
    if shown.returncode == 4:
        print(f"\n{json.loads(shown.stdout)['url']}")
    else:
        print(f"\nno page: {shown.stderr.strip() or 'the page script exited ' + str(shown.returncode)}", file=sys.stderr)


def cmd_page_or_add(args: list[str]) -> None:
    """What the `memo` shell command runs: `page` when it is handed no memo text, else `add` with all of it.

    The bash and PowerShell functions and the macOS script in learnings/shell-environment.md hand their arguments
    here unread, so how a typed `memo` is understood is decided in this one place. Every word reaches `add`, a first
    word naming a subcommand included: memos are written as imperatives, and routing a first `add` to the subcommand
    files `memo add participants to trips` as "participants to trips". A leading `--width N` is the wrapper's, for
    the page; whatever follows it is the memo, `add`'s own leading flags with it.
    """
    width = args[:2] if args[:1] == ["--width"] else []
    text = args[len(width):]
    if text:
        cmd_add(text)
    else:
        cmd_page(width)


def cmd_count(args: list[str]) -> None:
    memos = _load()
    # Subsets of the open count, not filters of it — nothing anywhere hides a memo bound
    # elsewhere or one still an idea. They are said here because `count` is printed alone as
    # the /memo skill's Context line and after every mutating command, where no listing is on
    # screen to carry the tags.
    elsewhere = sum(1 for m in memos if not m.done and m.elsewhere)
    ready = sum(1 for m in memos if not m.done and m.detail == READY)
    parts = [part for part in (f"{ready} ready" if ready else "", f"{elsewhere} not for {THIS_PLATFORM}" if elsewhere else "") if part]
    note = f" ({', '.join(parts)})" if parts else ""
    print(f"{sum(1 for m in memos if not m.done)} open · {sum(1 for m in memos if m.done)} done{note}")


def refuse_if_format_unadopted(root: str | None = None) -> None:
    """Stop before touching a backlog whose format this repo has not adopted yet.

    This layout is defined by a convention in the dotfiles repo, and every command here reads it
    as though it were already true. In a repo still on the format a convention version replaces,
    that is wrong in both directions: `list` and `count` report an empty backlog while the old
    file holds items, and `add` writes a memo beside it, producing the half-migrated state the
    migration then refuses to resolve on its own. Measured against a copy of one repo's real
    backlog: one `memo` call put eleven items on the wrong side of a migration that had not
    happened.

    The question asked is the version, not the artifact — `is this repo at REQUIRES_VERSION or
    above?` rather than `does memos.md still exist?`. The second answers for one migration and has
    to be rewritten for the next. The constant sits beside the code that reads the layout, so a
    version that moves the format again is edited in the same file, in the same pass.

    It never blocks on its own failure. A conventions engine that is missing, moved or unreadable
    makes the answer unknown, not bad, and a backlog helper that refuses to run because a sibling
    tool is broken is worse than one that writes a memo in a repo that turned out to be behind —
    so that path says so on stderr and continues. Being behind is also already reported once per
    session by `conventions-check.py`, so a session learns of it without running a command.
    """
    # Through realpath, because this file is reached as a symlink under ~/.claude and the engine
    # it needs sits in the dotfiles checkout the link points into, not beside the link.
    dotfiles = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    sys.path.insert(0, os.path.join(dotfiles, "conventions"))
    try:
        import engine
        behind = engine.behind(root or _root(), REQUIRES_VERSION)
    except BaseException as exc:
        print(f"note: could not check whether this repo has adopted the memo format ({exc})", file=sys.stderr)
        _refuse_if_single_file_backlog(root)
        return
    if behind is None:
        _refuse_if_single_file_backlog(root)
        return
    adopted, title = behind
    sys.exit(f"This repo has not adopted the memo backlog format: it is at v{adopted}, and v{REQUIRES_VERSION} "
             f"({title}) is what defines the layout every command here reads.\n"
             f"Run /adopt first — writing a memo now would leave the backlog half migrated.")


def _refuse_if_single_file_backlog(root: str | None = None) -> None:
    """Stop where the single-file backlog is still on disk, in a repo the version check waved through.

    `behind` answers "go ahead" for a repo the conventions do not govern — a clone of someone
    else's project above all — because no record can ever say what format it is in. Such a clone
    can still hold a `.claude/memos.md` written by hand, and this module reads only the directory
    layout, so `count` would answer `0 open` beside a file holding items. This is the artifact
    check `refuse_if_format_unadopted` declines to make, and it stays a second line rather than a
    replacement: in a governed repo the version decides, and the file turning up here as well means
    the split never reached it.
    """
    legacy = os.path.join(root or _root(), ".claude", "memos.md")
    if os.path.isfile(legacy):
        sys.exit("This repo keeps its backlog in .claude/memos.md, the single-file format this tool does not "
                 "read, so any listing here would leave those items out.\n"
                 "In a repo that adopts conventions, /adopt splits it into .claude/memos/. Anywhere else — a "
                 "clone of someone else's project, an exempt repo, a directory outside git — read and append "
                 "to that file by hand.")


def main() -> None:
    cmd, *rest = (sys.argv[1:] or ["list"])
    handlers = {"add": cmd_add, "list": cmd_list, "show": cmd_show, "path": cmd_path, "page": cmd_page,
                "page-or-add": cmd_page_or_add, "done": cmd_done, "reopen": cmd_reopen, "drop": cmd_drop, "ready": cmd_ready,
                "unready": cmd_unready, "count": cmd_count}
    handler = handlers.get(cmd)
    if not handler:
        sys.exit(f"usage: memos.py {{{'|'.join(handlers)}}}")
    refuse_if_format_unadopted()
    handler(rest)


if __name__ == "__main__":
    main()
