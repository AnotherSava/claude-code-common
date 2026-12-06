#!/usr/bin/python3
"""The countdown between two reconnect attempts in mac/attach.sh, with a draft line under it.

Usage: reconnect-wait.py --tab <agterm session id> --attempt <n> --seconds <s> --draft <file>

Draws two rows where attach.sh leaves the cursor, just under its status block: the countdown, then
a line the person can type into while the link is down. What they type is written to the draft
file, and attach.sh places it in the session's prompt on the next attach without submitting it
(wsl/cc-session.sh `paste`). The file is read at start, so a draft carries over every attempt until
one attaches.

Exits 0 when the wait ends, at the deadline or on SIGUSR1, and 130 on Ctrl-C. It leaves the cursor
at the start of the countdown row and the draft row drawn under it, which is what attach.sh's
status_draw climbs over: it moves up status_rows from the countdown row and clears to the end of the
screen, so the draft row goes with the rest of the block and is drawn again here next time.

SIGUSR1 is the retry-now key. mac/retry-now.sh sends it, bound to cmd+r in agterm's keymap, and
finds this process by the `--tab` argument, which is why the session id is passed even though
nothing here reads it. Enter does nothing: it would read as sending the draft, which this line never
does, and it used to mean retry-now, so a key pressed out of habit must not lose the draft or act.

Keys typed while attach.sh's check runs, between two waits, are discarded at start, as attach.sh
discarded them before this line existed: nobody saw them typed, so they belong in no draft.
"""

import argparse
import codecs
import os
import select
import signal
import sys
import termios
import time
import unicodedata
from typing import TextIO

PLACEHOLDER = "type a draft: it goes into Claude's prompt on reconnect, not sent"
PROMPT = "  draft › "

DIM = "\033[2m"
OFF = "\033[0m"


class RetryNow(Exception):
    pass


def on_usr1(_signum: int, _frame: object) -> None:
    raise RetryNow


def cell_width(ch: str) -> int:
    if unicodedata.combining(ch):
        return 0
    return 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1


def tail_fitting(text: str, width: int) -> str:
    """The end of text that fits in width cells, with an ellipsis in front when any was cut, so the
    row never wraps: status_draw climbs a fixed count of rows and a wrapped draft would add one."""
    if sum(cell_width(c) for c in text) <= width:
        return text
    kept: list[str] = []
    used = 1  # the ellipsis
    for ch in reversed(text):
        w = cell_width(ch)
        if used + w > width:
            break
        kept.append(ch)
        used += w
    return "…" + "".join(reversed(kept))


def columns() -> int:
    """The tab's width, or terminfo's 80 where the terminal reports none, as attach.sh's tput does."""
    try:
        return os.get_terminal_size(sys.stderr.fileno()).columns or 80
    except OSError:
        return 80


def draft_row(draft: str) -> str:
    room = max(columns() - len(PROMPT) - 1, 10)
    if draft:
        return f"{DIM}{PROMPT}{OFF}{tail_fitting(draft, room)}"
    return f"{DIM}{PROMPT}{tail_fitting(PLACEHOLDER, room)}{OFF}"


def countdown_row(attempt: int, left: int) -> str:
    return f"  attempt {attempt} in {left}s · cmd+r to retry now"


def draw(out: TextIO, attempt: int, left: int, draft: str, first: bool) -> None:
    # From the draft row back to the countdown row, except on the first draw, which starts there.
    up = "" if first else "\033[1A"
    out.write(f"{up}\r\033[K{countdown_row(attempt, left)}\n\r\033[K{draft_row(draft)}")
    if not draft:
        out.write(f"\r\033[{len(PROMPT)}C")  # the cursor sits at the start of the placeholder
    out.flush()


def edit(draft: str, text: str, pending_escape: str) -> tuple[str, str]:
    """Applies typed text to the draft. Returns the draft and any escape sequence still unfinished
    at the end of text, which the next read completes."""
    seq = pending_escape
    for ch in text:
        if seq:
            seq += ch
            # ESC [ … final, ESC O x, or ESC with one other character (an Option-key chord).
            if seq == "\033[" or seq == "\033O":
                continue
            if seq.startswith("\033[") and not ("\x40" <= ch <= "\x7e"):
                continue
            seq = ""
            continue
        if ch == "\033":
            seq = ch
        elif ch in ("\x7f", "\b"):
            draft = draft[:-1]
        elif ch == "\x15":  # Ctrl-U
            draft = ""
        elif ch == "\t":
            draft += " "
        elif ch >= " ":
            draft += ch
        # Enter and every other control character do nothing; see the docstring.
    return draft, seq


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tab", required=True)
    parser.add_argument("--attempt", type=int, required=True)
    parser.add_argument("--seconds", type=int, required=True)
    parser.add_argument("--draft", required=True)
    args = parser.parse_args()

    with open(args.draft, encoding="utf-8") as f:
        draft = f.read()

    out = sys.stderr
    fd = sys.stdin.fileno()
    deadline = time.monotonic() + args.seconds
    saved = termios.tcgetattr(fd)
    raw = termios.tcgetattr(fd)
    raw[3] &= ~(termios.ECHO | termios.ICANON)
    raw[6][termios.VMIN] = 0
    raw[6][termios.VTIME] = 0
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    escape = ""
    status = 0

    signal.signal(signal.SIGUSR1, on_usr1)
    termios.tcflush(fd, termios.TCIFLUSH)
    termios.tcsetattr(fd, termios.TCSANOW, raw)
    try:
        first = True
        while True:
            left = int(deadline - time.monotonic() + 0.999)
            if left <= 0:
                break
            draw(out, args.attempt, left, draft, first)
            first = False
            tick_end = min(deadline, time.monotonic() + 1)
            while (wait := tick_end - time.monotonic()) > 0:
                ready, _, _ = select.select([fd], [], [], wait)
                if not ready:
                    continue
                data = os.read(fd, 1024)
                if not data:
                    continue
                before = draft
                draft, escape = edit(draft, decoder.decode(data), escape)
                if draft != before:
                    with open(args.draft, "w", encoding="utf-8", newline="\n") as f:
                        f.write(draft)
                    draw(out, args.attempt, left, draft, False)
    except RetryNow:
        pass
    except KeyboardInterrupt:
        status = 130
    finally:
        termios.tcsetattr(fd, termios.TCSANOW, saved)
        if not first:
            out.write("\033[1A\r")
            out.flush()
    return status


if __name__ == "__main__":
    sys.exit(main())
