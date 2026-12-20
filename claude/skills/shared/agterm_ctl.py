"""The agtermctl command line for a program agterm runs as a custom command or keymap child.

agtermctl reads no socket variable, so the socket is passed as --socket (learnings/agterm.md). Agterm gives such a
child its own instance's socket as AGT_SOCKET; any AGTERM_SOCKET it holds was inherited from wherever the app was
launched, so it is never read here. A shell spawned inside a session is a different context: it gets AGTERM_SOCKET,
which is what review_picker.py reads. The option goes last because a nested subcommand only takes its options after
its own name; agterm_tab in remote-session/mac/attach.sh does the same.
"""
from __future__ import annotations

import os


def agtermctl_argv(*args: str) -> list[str]:
    socket = os.environ.get("AGT_SOCKET")
    return ["agtermctl", *args, *(["--socket", socket] if socket else [])]
