#!/bin/sh
# Runs one of wsl/cc-session.sh's printing words for a project on the Windows machine, from a Mac
# program that is not a tab, and passes its stdout, stderr and exit status through.
#
# Usage: far-session.sh <project> <word>
#
# The ssh allocates no terminal, because the Windows sshd drops a command's exit status whenever it
# does (cc-session.sh's header has the measurement), and keeps no connection alive, since the call
# is one question and its answer. Its caller is skills/memo/memos_panel.py, for the `memos` word.

set -eu

here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
. "$here/../lib.sh"
remote_session_load_config "$here/../config.secret.env" || exit 1

if [ $# -ne 2 ]; then
    echo "usage: far-session.sh <project> <word>" >&2
    exit 2
fi
if ! remote_session_name_survives "$1"; then
    echo "far-session: '$1' has a character that does not survive the Windows shell" >&2
    exit 1
fi

exec ssh -n -T -o ConnectTimeout=10 "$REMOTE_USER@$REMOTE_HOST" "$(remote_session_far_command "$1") resume $2"
