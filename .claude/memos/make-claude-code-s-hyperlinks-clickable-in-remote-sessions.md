---
created: 2026-12-18 10:24:58
---

# Make Claude Code's hyperlinks clickable in remote sessions under tmux

Under tmux 3.4 (WSL Ubuntu) attached from Ghostty 1.4.0, Claude Code emits OSC 8 hyperlinks and tmux capture-pane -e shows them stored, but the client's terminal-features list (xterm*:clipboard:ccolour:cstyle:focus:title) lacks hyperlinks, so tmux drops OSC 8 and a plain click opens nothing. Cmd+click works only on URL text Ghostty sees, so a markdown link (label only) is worse than a bare URL there. Next step: add tmux set-option -as terminal-features ',xterm*:hyperlinks' in claude/remote-session/lib.sh beside the set-titles options, confirm a click opens a link, and if it does not, correct the memory feedback_local_deploy_give_url for tmux sessions. Reported 2026-12-17 by the scheduler session; the user had parked the fix.
