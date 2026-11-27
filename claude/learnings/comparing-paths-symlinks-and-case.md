# Two strings that name the same file, and compare unequal

Path equality looks like string equality and is not. Two producers hand you two spellings of one
file, `==` says no, and nothing raises — the file is simply dropped from whatever set you were
building. Measured 2026-09-12 while writing a check that had to decide whether a path this session
wrote lay inside the repo being committed.

## `realpath` resolves symlinks; it does not canonicalise case

`os.path.realpath` (and `readlink -f`) substitutes the symlink's **stored target string**. If that
string spells a directory differently from the way it sits on disk, the result inherits the
symlink's spelling, and a case-insensitive filesystem keeps both working so nothing ever complains:

```
$ readlink ~/.claude/learnings
/Users/me/projects/dotfiles/claude/learnings     # lowercase p, as stored

$ git -C ~/.claude/learnings rev-parse --show-toplevel
/Users/me/Projects/dotfiles                      # capital P, as on disk
```

So a file edited through the symlink realpaths to `/Users/me/projects/…` while every path git
reports begins `/Users/me/Projects/…`. Both open the same bytes. Neither `==` nor `in a_set`
agrees. The observed failure: a file written through `~/.claude/skills/` was checked for membership
in a set built from `git status` output and came back `False`, so the one case the check existed for
was the one it could not see.

## What does not fix it

- **`os.path.normcase`** is a no-op everywhere except Windows, where it lowercases. On macOS it
  returns the string unchanged, so it reads like a canonicaliser and does nothing.
- **`os.path.abspath` / `normpath`** are textual. They never touch case and never resolve a link.
- **`os.path.samefile`** is genuinely correct — it compares `st_dev`/`st_ino` — but it needs both
  paths to exist. A deleted-but-uncommitted file, which is exactly what `git status` reports as
  ` D`, raises `FileNotFoundError`.

`samefile` also answers a question no textual comparison can: **is this actually a link, or a copy
standing where a link belongs?** A copy resolves to itself, so `realpath` on it returns a perfectly
sensible path and every string check calls it healthy — while it silently stops tracking the file it
was supposed to mirror. That is not hypothetical here: Git-Bash `ln -s` on Windows creates copies
rather than links, so a dotfiles install run from the wrong shell produces exactly this. Different
inodes is the only signal, and it costs nothing extra once you are using `samefile` for the case
problem anyway.

## What does

**Make both sides come from the same producer.** The comparison that worked was between two
`git rev-parse --show-toplevel` results, because git normalises to the on-disk spelling whichever
path you hand it — so asking git about the symlinked path and about the real one yields the same
string. Prefer routing both operands through one authority over fixing up the strings afterwards.

Where one side is fixed and the other is not, re-spell it onto the authoritative root. Strip the
prefix case-insensitively and re-join, trying both the authority's spelling and the realpath's:

```python
def rebase(path: str, root: str) -> str:
    """Re-spell `path` under the given spelling of `root`."""
    for base in (root, os.path.realpath(root)):
        prefix = base.rstrip(os.sep) + os.sep
        if path.casefold().startswith(prefix.casefold()):
            return os.path.join(root, path[len(prefix):])
    return path
```

`casefold()` rather than `lower()`; it is the comparison-grade fold, and it costs nothing here.
This is safe on a case-insensitive volume by definition. On a case-sensitive one it can in
principle join two files differing only in case — a shape that cannot occur on the volume where the
problem exists in the first place.

## Generating a name that already exists, on a volume that folds case

The same disagreement destroys data when the string is a name you are about to *write* rather than
one you are comparing. A helper that picks a free filename — `slug`, `slug-2`, `slug-3` — tests its
candidate against a set of names it read from the directory. Test that set with `==` and a
hand-made `Case-Test.md` does not match a generated `case-test`, so the candidate is declared free
and `open(path, "w")` opens the existing file and truncates it. Measured on NTFS 2026-09-13 in a
memo-backlog helper: exit 0, a plausible success line printed, the original memo's body gone, and
one file on disk where the tool believed there were two.

Three things have to fold, and missing any one of them reopens the hole:

- **The collision test.** `candidate.casefold() in {n.casefold() for n in taken}`.
- **The filter that builds `taken`.** A `name.endswith(".md")` test skips `Case-Test.MD`, so the
  file never enters the set the collision test consults — the casefold collision test is then correct and
  consulted an incomplete set. This one is easy to miss precisely because the *stem* logic looks
  fixed.
- **The lookup that resolves a name back to a file**, or the entry becomes unreachable by every
  spelling a listing hands back. Prefer exact match first and folded second, so two names differing
  only in case stay separately addressable on a volume that does distinguish them.

**`open(path, "x")` is a real backstop and covers only creation.** `O_EXCL` is enforced by the
filesystem, so it raises `FileExistsError` on the case-variant too — the guard you want whenever a
computed name is about to become a new file. There is **no equivalent for a rename**:
`os.replace` (and `os.rename` on POSIX) overwrites the destination by design and takes no exclusive
flag, so a move between directories has nothing between it and a silent clobber but the name it was
handed. In the measured case the write path was protected and the move path was not, so `add`
refused loudly while `done` destroyed a file — same defect, two outcomes, one of them invisible.

A regression test for this has to close *onto* an existing mixed-case twin and assert the `-2`
suffix. Asserting only that the write path refuses proves nothing about the move.

## Windows: one file under two names, without `samefile`

.NET has no `samefile`, and the obvious Win32 substitute, `GetFinalPathNameByHandleW`, is not one.
It resolves junctions, symbolic links, 8.3 names and the `\\?\` prefix, but measured on Windows 11
it still gives one file two names:

- a **hard link** resolves to the name the handle was opened through, so two links to one file give
  two different final paths;
- a **loopback share** of a local folder (`\\localhost\D$\…`) resolves to `\\?\UNC\localhost\D$\…`,
  never to `\\?\D:\…`.

Its documentation adds that on a drive a third-party driver mounted without the Mount Manager, both
`VOLUME_NAME_DOS` (flags 0) and `VOLUME_NAME_GUID` fail and only `VOLUME_NAME_NT` succeeds.

What names the file rather than the path is its identity: `GetFileInformationByHandleEx` with
`FileIdInfo` (class 18) returns `FILE_ID_INFO` — the volume serial number and a 128-bit file ID,
which is the ReFS-safe form of the older 64-bit `nFileIndex` pair. Open the handle with `CreateFileW`
and desired access `FILE_READ_ATTRIBUTES` (0x80), adding `FILE_FLAG_BACKUP_SEMANTICS` for a
directory. An attributes-only open is not checked against share modes: measured, it succeeded and
`FileIdInfo` answered while another handle held the file for writing with share mode 0, where a
read-access open with every share flag failed with error 32. A .NET `FileStream` or
`File.OpenHandle` always asks for at least read access, so an exclusive writer can refuse it. Treat a
failure (a network redirector may not answer) as "unknown", not as "different".

Testing it: a hard link (`CreateHardLinkW`) needs no elevation and is not a reparse point, so a test
can make one; a junction or symbolic link made by a non-elevated process is one the OS can refuse
to follow (WinError 448), and on Windows the `windows-link-guard.py` hook refuses a Bash command that
creates one unless the shell is elevated. The `\\?\` spelling of a path is a no-link stand-in for
"same folder, different string", though it never passes through a reparse point.

## The general rule

Treat a path string as belonging to its producer. `git`, `realpath`, a symlink target, an editor's
`file_path` argument, and `os.getcwd()` are five different producers, and any two of them can
disagree about case, about symlink resolution, about the separator (`git worktree list` prints
`C:/...` where Windows Python has `C:\...`), or about a trailing slash while naming one file.
Before comparing paths from two sources, normalise through one of them — and when a membership test
silently comes back empty, suspect the spelling before suspecting the data.
