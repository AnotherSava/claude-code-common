"""The project a remote-session tab in agterm shows, read from the tab's foreground argv.

A remote tab tells agterm nothing else about its project: it opens in `/` (pick-session.py says why) and its
process runs on this Mac while the project lives on the other machine. So a caller that acts on "this session's
project" asks here first, and a tab this answers None for is a local one.
"""
from __future__ import annotations

# The project is the word after whichever of these the argv carries. Two of them, because agterm names a pane by its
# process group leader and that is attach.sh, which loops over ssh rather than exec'ing into it, while an ssh run by
# hand carries the project inside the remote command instead, after cc-session.sh. The argv is flattened to words
# first so one rule covers both: in the first shape the marker and the project are separate arguments, in the second
# two words of one. attach.sh refuses a project name carrying a space, so flattening cannot split one in half. The
# Claude Code Dashboard keeps the same rule (ATTACH_MARKERS in its terminals/agterm_wire.rs), so the two change
# together.
FOREGROUND_MARKERS = ("/attach.sh", "/cc-session.sh")


def remote_project(foreground: list[str] | None) -> str | None:
    """The far project a tab whose foreground argv is `foreground` is attached to, or None for a local tab."""
    words = " ".join(foreground or []).split()
    for index, word in enumerate(words):
        if word.endswith(FOREGROUND_MARKERS) and words[index + 1:index + 2]:
            return words[index + 1]
    return None
