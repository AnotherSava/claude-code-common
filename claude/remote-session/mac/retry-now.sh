#!/bin/sh
# Ends the reconnect countdown in one agterm tab at once, so the next attempt starts now.
#
# Usage: retry-now.sh <agterm session id>
#
# Bound to cmd+r in agterm's keymap, chained after the overlay reload that chord also does, so it
# runs only where the tab has no page to reload. It signals the tab's mac/reconnect-wait.py, found by
# the `--tab` argument attach.sh gives it; a tab not counting down has no such process, and pkill's
# exit 1 then reports the chord as failed, as the reload alone did. The id is checked against the
# UUID alphabet first, since it becomes part of a pkill pattern.

case ${1:-} in
    '' | *[!0-9A-Fa-f-]*)
        echo "usage: retry-now.sh <agterm session id>" >&2
        exit 2
        ;;
esac

exec pkill -USR1 -f -- "reconnect-wait.py --tab $1 "
