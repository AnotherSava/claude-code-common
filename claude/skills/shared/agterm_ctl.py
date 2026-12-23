"""The agtermctl command line for a program agterm runs as a custom command or keymap child.

agtermctl reads no socket variable, so the socket is passed as --socket (learnings/agterm.md). Agterm gives such a
child its own instance's socket as AGT_SOCKET; any AGTERM_SOCKET it holds was inherited from wherever the app was
launched, so it is never read here. A shell spawned inside a session is a different context: it gets AGTERM_SOCKET,
which is what review_picker.py reads. The option goes last because a nested subcommand only takes its options after
its own name; agterm_tab in remote-session/mac/attach.sh does the same.

It also holds the one walk over every open window's session tree, which remote-session/mac/pick-session.py and
release_companions in remote-session/mac/attach.sh both make.
"""
from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable, Iterator


def agtermctl_argv(*args: str) -> list[str]:
    socket = os.environ.get("AGT_SOCKET")
    return ["agtermctl", *args, *(["--socket", socket] if socket else [])]


def _agtermctl_result(argv: Callable[..., list[str]], *args: str) -> dict:
    """The `result` of the JSON agtermctl prints for `args`, run through `argv`; RuntimeError naming the command when
    it exits non-zero."""
    done = subprocess.run(argv(*args), capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"agtermctl {' '.join(args)}: {(done.stderr or done.stdout).strip()}")
    return json.loads(done.stdout)["result"]


def open_window_trees(argv: Callable[..., list[str]], skip_unreadable: bool) -> Iterator[tuple[str, dict]]:
    """Each open window's id and its `tree --json` tree, agtermctl run through `argv`.

    Every window is asked for, because a bare `tree --json` answers for the frontmost one only. Closed windows are
    listed too, and `tree --window` on one fails, so they are left out. A failed window list raises RuntimeError.

    A window whose tree cannot be read is passed over with `skip_unreadable`, and raises RuntimeError without it. The
    callers need opposite things there: the picker passing over a window at worst opens a second client beside a tab
    it missed, while release_companions passing over one could let a companion close with its parent unannounced.
    """
    for window in _agtermctl_result(argv, "window", "list", "--json")["windows"]:
        if window.get("open") is False:
            continue
        try:
            tree = _agtermctl_result(argv, "tree", "--json", "--window", window["id"])["tree"]
        except RuntimeError:
            if skip_unreadable:
                continue
            raise
        yield window["id"], tree
