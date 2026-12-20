# A Claude session on the Windows machine, open from both machines

Some work only the Windows machine can do — a WinForms tray app, a Tauri build, anything that has to
appear on a real desktop. Running Claude there over an ordinary SSH connection gets you a session
that dies the moment the laptop lid closes, and one that only the machine you opened it from can see.

This gives you a session that keeps working while you are away from it, and that you can watch from
agterm on the Mac and from a terminal on the Windows box **at the same time**. The agent is a native
Windows process with a `D:\...` working directory, native toolchains and desktop access; WSL and tmux
only hold the terminal it lives in.

## Using it

From the Mac, press **cmd+shift+r** in agterm. A fuzzy picker lists the Windows machine's attachable
sessions, each with its status and what it is working on; choosing one opens it as a tab in a
workspace called `remote`, created on first use. The tab is titled with the session's status, as it
is on the Windows machine, behind a `⇄` that marks it as remote. A session that already has a tab on
this Mac is left out of that list, because the keystroke's job is to open what is not already open;
agterm's own session palette, **ctrl+p**, is what reaches a tab you have lost track of. Typing such a
session's name still brings its tab forward, from whichever agterm window holds it, rather than
opening a second client on it.

To start something new, take the last row — **Start a project…** — which opens a second picker over
the projects on that machine, so a name is completed rather than remembered. It is a second step
rather than part of the first list because those folders would bury the handful of running sessions
the keystroke exists for. When every running session already has a tab here, the first list has
nothing left to offer and the keystroke opens that second picker straight away.

A folder is offered when it holds a `.claude` directory, which Claude Code creates the first time it
runs somewhere — so the list is the places Claude is actually used rather than every folder on the
disk. On this tree that is 23 projects out of 153 folders; `.git` would have offered 29, mostly
adding third-party clones while missing two working folders that are not repositories. A project
Claude has never run in has no marker yet, and is reached by typing its path.

Attachable means running inside the holder's tmux server, which is what every session started
through `claude` on that machine now does. A Claude started some other way — an older session, or
one launched outside the shell function — owns its terminal's own pty, and nothing can join it, so
the picker leaves it out rather than offering something that cannot be done.

The status and task beside each row come from the Claude Code Dashboard. That is decoration: when
the dashboard is not running the rows still list, without it.

On the Windows machine, start a session the way you always did — `claude` in the project directory.
The shell function now runs it inside the holder's tmux server, so it survives a disconnect and the
Mac can attach to it later. Nothing about how you invoke it changed: it resumes the conversation
already in that directory and starts one where there is none. To set a running session back to a
fresh conversation, use `/clear` inside it, from whichever terminal is watching.

Claude Code's own subcommands — `claude update`, `claude doctor`, `claude mcp` and the others
`claude --help` lists — run straight through, outside tmux, because they open no session. So do the
flags that print and exit, `--print`, and `--bg`, which Claude Code itself refuses while
`disableAgentView` is set. Only an interactive session is wrapped, which is why the
one-per-directory rule below never stands in the way of updating.

One session per directory, and one terminal per machine onto it. Running `claude` where a session is
already going attaches to that session instead of starting a second conversation in the same
project — including while the Mac is watching it, which is the pair of viewers the whole design is
for. It refuses when a terminal on this machine is already attached, which would be two windows
onto one pane, and when an attached client recorded no machine, because that client could be a
terminal here (see "When something is wrong"). Two directories that share a last name —
`scheduler/docs` and `travel/docs` — are different sessions, because the name is built from the
whole path below the projects root.

Which machine a client is at is recorded by whatever attached it, and read back off that client's
own process. Nothing infers it: measured against one local client and one from the Mac, every
ambient signal separated them for reasons that were not the machine, and `attach.cmd` runs on this
box the same script the Mac runs over ssh, so a second local terminal reproduces the remote's
fingerprint exactly, apart from the `active-pane` flag the attach sets to put `⇄` in a remote tab's
title. That flag comes from the machine the entry point states, not from anything observed. A
client that recorded nothing is therefore refused rather than guessed at.

To re-attach a session already running there, from this repo's root:

```
claude\remote-session\windows\attach.cmd scheduler
```

Every route creates the session if it is not running yet and attaches to it if it is. Opening a
second client while the first is attached is the point, not a conflict. A route that has to create
one resumes the conversation already in that directory, whichever machine it is invoked from, so
picking a project from the Mac comes back to where that project was left rather than starting over.

Detach with tmux's `Ctrl-b d`. The session and everything in it keep running; closing the terminal
does the same thing. On the Mac a detach closes the tab as well, and so does the session ending on
the Windows side — the agent exiting, or a `tmux kill-session` there — so neither leaves a dead tab
behind. A `tmux kill-server` there closes the tab too, without a message, since the Windows sshd
reports the attach's failure as 0. A connection that drops is different — the tab opens another
one by itself.

Closing the lid on battery sleeps the Mac within the minute, and the ssh under each tab then dies
some hours later with neither end having noticed: on 2026-10-03 three of them took between 1h15m
and 6h34m, every one while the laptop was still asleep. Nothing on the Windows machine is touched
by that, tmux keeping both the session and the agent in it, so the tab reattaches to the same
conversation about a minute and a half after the Mac wakes — ssh takes up to 75 seconds to notice
a transport that died during the sleep, and the first retry follows five seconds later — retrying
from there out to once a minute for as long as that machine is away. cmd+r in the tab skips the
wait and Ctrl-C stops it. A reconnect creates the session when it is gone, the same as the
picker does, so a tab that outlives a reboot of the Windows machine comes back resuming that
directory's conversation. A reconnect is an attach like any other, so the Windows terminal's
window takes this Mac's size again each time.

The one session a reconnect does not bring back is one whose agent exited cleanly: `/exit` typed on
either machine, or the Claude Code Dashboard closing an idle session by typing it. That exit records
a marker on the Windows side, and a reconnect that finds the session gone and the marker present
closes the tab instead, as it would have had it been awake to see the exit. A tab agterm restores
counts as a reconnect, since it runs the same command again. A pick, cmd+shift+r, `attach.cmd` and
`claude` in the folder are a person asking, so they create the session whatever the marker says,
and creating it clears the marker. A reboot or logoff is expected to kill the agent with a
non-zero status, which records nothing and keeps the reboot case above resuming; that has not been
watched on a real reboot, and Claude Code does exit 0 when its terminal's output fails under it, so
if a tab closes after a reboot instead, cmd+shift+r brings the conversation back. A pick made
while the holder is down stays a pick through its retries, so it creates the session once the
holder is back.

**cmd+shift+m** in a remote tab opens the memos page with the backlog of that project on the
Windows machine, read through `mac/far-session.sh` and `wsl/cc-session.sh`'s `memos` word. Its
Start and Refine icons type into the tab only while the far session's status in the tab title says
the agent is at its prompt. The memo skill describes the page.

**cmd+d** in a remote tab opens a split holding a shell on the Windows machine, in that project's
directory under WSL, in place of a shell on the Mac. The shell is started by `wsl/cc-session.sh`,
so a project whose directory is gone gets the same refusal as its session rather than a shell in
`/`. The split is a plain ssh with the attach's connection deadline and none of its retries: a
connection that drops closes the split while the main pane reconnects, and cmd+d opens a new one.
If the main pane stops while a split is open and you press a key in the stopped pane, agterm moves
the split into its place; the split's command names the project after `cc-session.sh`, so
cmd+shift+r takes that tab for the project's attached one until you close it, leaving the project
out of the first list and raising the shell when you type or browse to it.
An agterm build older than agtermctl's `session split command` keeps cmd+d local, and every attach
then prints `attach: could not point this tab's cmd+d at <host>` among the lines above the session.

### The keystroke, and why it is not the attach command

The keymap line runs `mac/pick-session.sh`, not the attach directly. agterm runs a keymap command
via `/bin/sh -c` **detached with no terminal**, so a full-screen program bound straight to a chord
has no TTY and exits the moment it starts. The script instead asks agterm for a real session and
hands it the attach as that session's process, which is where the TTY comes from.

Rebind it by editing the `command "Remote session"` line in `~/.config/agterm/keymap.conf` and
running `agtermctl keymap reload`. That file is per-machine and is not part of this repo.

For a tab to come back attached after an agterm restart, turn on restoring running commands in
agterm's settings; the default brings it back as a plain shell. The `tmux` entry in
`restore-denylist.conf` does not apply here — it matches on basename, this is `attach.sh`, and
re-running it reattaches to the session on the other machine, or starts it again where that
machine no longer holds one — unless its agent exited cleanly, in which case the restored tab
closes, as described under reconnects.

### What the two terminals share

Both clients draw the same session, so both see every keystroke either of you types. tmux sizes a
shared window to the client with the **most recent activity** (`window-size latest`, its default,
which nothing here leaves changed: tmux ignores a detached `new-session`'s size while any client is
attached, so a new session's window is resized to the size asked for and then handed back to
`latest`). Once a 120-column agterm tab attaches or is typed in, a 200-column
Windows terminal also renders at 120; typing in the wider one widens the window again, and the
narrow one then shows only part of it. When one client detaches, the window takes the size of the
one that is left.

Both tabs are titled with the session's status. The Claude Code Dashboard on the Windows machine
writes it once and tmux passes it to every attached terminal, so the two stay in step. The Mac tab
has `⇄` in front, which tells the Mac's own dashboard which machine's row that tab names: it reads a
badged title carrying a status against its synced rows only, so leaving one of these tabs marks the
Windows session read rather than a same-named local one.

Until the dashboard first writes to a new session, its tabs show the path of the `claude.exe` it
runs. If the dashboard stops, they keep the last status it wrote. A title carrying no status names no
row, so the Mac dashboard falls through to the tab's working directory — and the picker opens these
tabs in `/`, which derives an empty project id that matches no row at all. A tab you attach by hand
sits in a real project directory, which does derive this machine's row for that project; the credit
is refused anyway, because the tab holds a transport, and a transport is credited only where a
badged title named the row, never where the working directory did.

## Setting it up

Run the installer on the Windows machine, from this repo's root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File claude\remote-session\windows\install.ps1
```

**Re-run it from an Administrator PowerShell.** A first install needs no elevation; replacing a
registration that already exists does, because the task file grants the account that created it
read-only access — `icacls %SystemRoot%\System32\Tasks\ClaudeRemoteSessionHolder` shows who can
write it. A run without elevation stops at that point and says which task it could not replace,
leaving the holder as it found it.

It writes `%USERPROFILE%\.wslconfig`, registers a hidden scheduled task called
`ClaudeRemoteSessionHolder`, starts it, and then checks that the holder came up rather than assuming
it. Re-run it after changing the installer itself, `holder.sh`, `run-hidden.py`, or what
`holder.sh` uses from `lib.sh` — the keepalive session's name and the check for whether the holder
is up. The holder and `run-hidden.py` run from copies outside the checkout, with `lib.sh` beside the
holder's, and only the installer refreshes them. They live outside it because a running script is
an open file handle on Windows, and leaving either in place makes `git pull` on that machine fail
while the holder is up. Everything else here is read from the checkout on each run, so `git pull`
is enough for a change to it, and re-running the installer for one kills every session.

It also writes the `claude` function into every shell that has a profile. Git Bash, Windows
PowerShell 5.1 and PowerShell 7 each read their own file and none of them is version-controlled, so
it builds the function from `config.secret.env` rather than leaving them to be kept in step by
hand. It leaves alone a function that already makes exactly this call (same distro and repo path,
and in Git Bash the `MSYS_NO_PATHCONV=1` prefix that keeps the script path from being rewritten),
and prints the replacement for any other `claude` function rather than overwriting it, since a
profile holds plenty the installer did not write.

Run that part on its own when a shell's `claude` function is missing or wrong — it touches neither
the holder nor the scheduled task, so nothing running dies:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File claude\remote-session\windows\install-shells.ps1
```

After the repo moves or the distro is renamed, update `REPO_WSL_PATH` or `WSL_DISTRO` in
`config.secret.env` and run `install.ps1` again, because the scheduled task names the distro and
starts in the checkout's `windows` folder. Its first step finds each profile still calling the old
path, prints the new function and stops before the task is touched; paste that function into each
profile it names, then run `install.ps1` once more.

**Close your sessions before re-running `install.ps1`.** Re-registering the task stops the holder,
and every session's `claude.exe` belongs to that holder's job object, so all of them are killed —
the tmux server itself survives, which makes the loss easy to miss until you look for a session
that is no longer there.

The Mac needs nothing installed. It needs SSH access to the Windows machine, which
`claude/learnings/windows-openssh-over-tailscale.md` covers.

Both halves come from one checkout of this repo, present on both machines, so a single `git pull`
delivers the Windows scripts and the Mac script together.

### Machine coordinates

Host alias, account, distro name, projects root, the path to `claude.exe`, and the name the
dashboard knows that machine by all live in `config.secret.env` beside this file, encrypted in git
with transcrypt and plaintext in your working tree. The dashboard's device name is its own key
rather than a reuse of the ssh alias: they are separate facts that only happen to resemble each
other, and the roster is matched on it exactly.

A remote tab's agterm sidebar tint is not set here: the Mac's dashboard tints every `⇄` tab from
the `tab_tints` setting in its own config.

A fresh clone reads the file as ciphertext until transcrypt is unlocked there once, which the
`/transcrypt` skill does. Every script checks for that state by name, so an unlocked-clone failure
says so instead of surfacing as a missing setting.

## When something is wrong

**A tab says `reconnecting` and stays there.** The Mac cannot reach the Windows machine, or the
session holder there is down, which the tab's status block names. Nothing is lost while the machine
is away — tmux over there holds the session and the agent in it — and the tab attaches itself as
soon as that machine answers. Apart from a holder that is down, which a new tab waits on too, only a
tab that has already held a session waits like this; a tab saying `not connected` or `refused` does
not come back on its own. The tab shows one status block, redrawn on every attempt: which machine
is unreachable and since when, ssh's latest error under it, and a countdown to the next attempt. On
the first failure after a held session drops, the block shows only its header, with no time yet:
the dropped attach printed its error on tmux's screen, which the tab leaves, so ssh's line arrives
with the next attempt. That ssh line is what separates an absent machine from a changed host key or
a renamed WSL distro, which end in the same exit code. A holder that is down shows how to start it
in the same place. cmd+r during the countdown tries again at once, and Ctrl-C stops it trying.
Enter does nothing there.

**Typing while the link is down.** A line under the countdown takes a draft: type there, with
Backspace and Ctrl-U to edit, and on the next attach the draft appears in Claude's prompt without
being sent, for you to read and submit. It is placed whenever the agent's prompt takes text: idle,
done, after an error, or waiting on background work (⏳). When the agent is mid-turn (🔵), is waiting
on a question or a permission, or the reconnect had to create the session, the draft goes on the
clipboard instead and a panel over the tab says why. A tab that ends without placing it, by
stopping, by a refusal or by the session ending on the far side, puts the draft on the clipboard
and prints it under its notice. Keys typed while an attempt is under way, outside the draft line,
are not echoed: they are discarded when that attempt fails, and reach the agent when it attaches.

cmd+r is the `Reload page` line in `~/.config/agterm/keymap.conf`, which reloads an overlay's page
and, in a tab with no overlay, runs `mac/retry-now.sh` with the tab's session id.

**A tab says it stopped reconnecting.** That tab is finished with. Close it, then cmd+shift+r, which
lists the project again and resumes that directory's conversation. Reaching for the chord without
closing it opens a second tab beside the first.

**A tab says `not connected`.** Close it, then cmd+shift+r, which tries the whole thing again from
the picker. This one is waiting for nothing: a tab that could not connect retries only once an
attempt has lasted long enough to prove a session was really up, and this one never got that far,
so the reason it failed is as likely to be permanent as not — a refused key, a changed host key and
a renamed WSL distro all end in the same exit code an absent machine does. The ssh lines above the
message are what separate them.

**A tab says `refused`.** Close it, then cmd+shift+r. The far side answered rather than went quiet,
with a status that means neither a lost link nor a connection that could not be opened, so there is
nothing for the tab to wait for; the common one is a project directory that does not exist on that
machine, which typing a path into **Start a project…** reaches where picking a row cannot. The
lines above the message carry the far side's own reason.

**A tab asks whether to restart tmux.** tmux on the Windows machine has stopped drawing new panes,
so a session opened now would be a blank screen that ignores keys; the lines above list the sessions
running there. Answering `y` stops that tmux server and restarts the holder, then starts
every one of those sessions again with its conversation resumed, and the tab opens its own. Every
other terminal attached to one of them, on either machine, says it is waiting and reattaches by
itself, except one attached to a session started outside `WSL_PROJECT_ROOT`: that terminal drops to
its shell, and running `claude` again in that directory reattaches to the recreated session. A
session started on Windows as `claude` with extra arguments comes back without them. Any
other answer leaves everything running and stops the tab.

**A tab asks whether to restart its session.** tmux draws again, but this session was created while
it did not, and it has stayed a blank screen. Answering `y` restarts that one session with its
conversation resumed, and leaves every other agent running. A session whose window is one line high,
as under a background tab that stays a 1x1 client, is never asked about: one line proves nothing, and
the attach resizes it.

**Attaching says the holder is not running.** The scheduled task stopped, most often because you
logged off and back on without it re-triggering. Start it:

```powershell
schtasks /run /tn ClaudeRemoteSessionHolder
```

The check behind this message is whether the holder's tmux server is up, so seeing it means that
server is gone, and every session that ran in it is gone too. Starting the task brings the server
back, not the sessions. A Mac tab that hit this keeps retrying as `reconnecting` and attaches
once the holder's tmux server is back.

When the server died while the holder script stayed alive, after a `tmux kill-server` or a crash,
the task still shows as running and `schtasks /run` does nothing. End it first, then start it:

```powershell
schtasks /end /tn ClaudeRemoteSessionHolder
schtasks /run /tn ClaudeRemoteSessionHolder
```

**The session vanished after a disconnect.** A session is only durable if the holder's tmux server
created it. `attach.sh` and `attach.cmd` both refuse to start one any other way, so this means
something started `tmux new-session` directly over SSH — use the scripts.

**A session you started with `claude` is not in the picker.** That shell's `claude` function is
launching `claude.exe` itself instead of going through `start-here.sh`, so the session owns its
terminal's own pty and nothing can attach to it. Run the shell installer above, which names the
profile and prints what to put there, then restart that terminal — a shell reads its profile only at
startup, so the window you are standing in keeps the old function however the file now reads.

**It says a client is attached that recorded no machine.** That client attached before the origin
was recorded, or by driving tmux directly. Reattach it — cmd+shift+r on the Mac, `attach.cmd` here —
and `claude` can tell it from a terminal on this machine again. Every client attached at the moment
this shipped reads that way once, and clears on its next attach.

**A subcommand answers with "attach to the session already running here".** Claude Code has gained a
command that the pass-through list in `wsl/start-here.sh` does not name, so it was treated as a
request to start a session. Add it to that list — `claude --help` prints the current set.

**A folder with a space in its name is refused from the Mac.** The project name is data travelling
through the Windows shell, where `a b` arrives as `a` and no quoting prevents it — so it is refused
at the boundary rather than opening on the wrong directory. Start that one on the Windows machine
with `claude` in the folder, which passes nothing across.

**Nothing explains it.** The holder writes to
`%LOCALAPPDATA%\claude-remote-session\holder.log`. It is the only place a failure can surface,
because the launcher runs under `pythonw` to keep a console window off the desktop, and `pythonw`
discards everything else.

## What it does not survive

Logging off ends the holder, and with it every session. The task is triggered at logon, so logging
back on restores the holder — but the sessions themselves are gone and must be started again. A
reboot is the same thing with extra steps.

This is the cost of running in the interactive desktop session, and it buys the thing the setup
exists for: a background service session cannot reach the desktop, so an agent hosted there could
build and test a Windows GUI app but never see it or drive it.

## How it is put together

Every piece below exists because something simpler was measured not to work; the measurements are in
`claude/learnings/windows-persistent-terminal-session.md`.

- **`.wslconfig`** stops WSL shutting an idle distro down, which it otherwise does about 45 s after
  the last connection closes.
- **`wsl/holder.sh`**, run by the scheduled task, holds the distro open and owns the tmux server.
  Both matter: a tmux server created over SSH hands every Windows process inside it to that
  connection's job object, so its sessions die at disconnect while everything around them stays
  healthy.
- **`windows/run-hidden.py`** launches the holder with no console window, and logs what it otherwise
  could not report.
- **`wsl/cc-session.sh`** creates or attaches one project's session, running the native `claude.exe`
  from a `/mnt/d` working directory so the Windows child gets a real `D:\...` path. With a trailing
  `detach` it creates the session and stops before attaching, which is how the Windows dashboard
  starts a session for a project it has a message for and nothing running in; that caller names the
  project by its Windows path, which must lie under `WSL_PROJECT_ROOT`. With a trailing `name` it
  prints the project and then its tmux session name and touches nothing, which is how the Windows
  dashboard learns which holder session a running agent is in, so it can ask the Mac to open a tab
  on one a message reached; it parses those two lines. With a trailing `shell` it
  opens a login shell in the project's directory and touches no session, which is what cmd+d runs.
  With a trailing `memos` it prints the project's open memos as JSON and touches no session either,
  which is what the memos page in a remote tab reads through `mac/far-session.sh`.
  With a trailing `paste` it places the text on its stdin in the session's prompt as a bracketed
  paste, unsent, and only while the pane's title shows the agent idle, done, in error or waiting on
  background work (⏳); that is how a draft typed into a reconnecting Mac tab arrives, and any
  refusal exits 8.
  With a trailing `restart` it fixes what the check found blank: a tmux server that no longer draws
  new panes is stopped and brought back through the holder, with every session that was running
  created again, or a single session that never drew is created again on its own. Either way the
  terminals attached to those sessions reattach by themselves, except one on a session started
  outside `WSL_PROJECT_ROOT`, which is only detached. It is what the Mac's attach runs when you
  answer `y` to its restart question.
- **`wsl/start-here.sh`** is what the Windows machine's `claude` function runs. It does the same for
  whatever directory you are standing in, which is what makes every session started there
  attachable. Every shell on that machine calls it and nothing else, so no profile carries behaviour
  of its own that can drift from the rest.
- **`windows/install-shells.ps1`** puts that call in each shell's profile. It builds the call from
  the config, so after a repo move or a distro rename one run prints the new function for every
  profile still holding the old one. It never overwrites an existing `claude` function: one without
  the current call is reported, and the run stops.
- **`mac/attach.sh`** and **`windows/attach.cmd`** are the two ways in, and
  **`mac/pick-session.sh`** is what the keystroke runs: it asks tmux on the far side which sessions
  exist, decorates them from the dashboard, opens agterm's picker, and creates the tab in the
  `remote` workspace. The Mac's attach loops over ssh rather than exec'ing into it, so a connection
  that drops reattaches with nobody there to ask for it. The picker hands the tab a one-shot start
  token that its first pass deletes, which is how a pick is told apart from agterm replaying the same
  command to restore the tab. Each pass asks `cc-session.sh … check` over an ssh with no terminal before
  attaching, because the Windows sshd reports every remote exit as 0 once a terminal is allocated,
  and that check is the only place a refusal — the holder down, a missing directory, a session ended
  on purpose, a tmux server or a session that has stopped drawing — can be read.
  Between two attempts the attach hands the tab to **`mac/reconnect-wait.py`**, which draws the
  countdown and the draft line under it, and **`mac/retry-now.sh`** is what cmd+r runs to end that
  wait early.
- **`mac/far-session.sh`** runs one of `cc-session.sh`'s printing words for a project from a Mac
  program that is not a tab, over an ssh with no terminal so the exit status survives, and passes
  its output and status through. The memos page reads a remote tab's backlog through it.
- **`lib.sh`** holds what more than one piece has to agree on: the config loader, the rule for naming
  a session, the keepalive session's name, the check for whether the holder is up, the read that
  turns a session's attached clients into the machines they are sitting at, the command a new
  session runs — resume the directory's conversation or start one, with Claude's own title writes
  switched off — the attach itself, which decides how each terminal shows that title, and the
  creation of a session, which keeps a pane whose command failed — without that a session created
  for an argument Claude Code rejects disappears in the same instant, taking the error with it. The
  next attach to that failed session, through `claude` in that directory or through `cc-session.sh`,
  runs the check that prints what the pane said and clears it, and starts a fresh session. The
  creation also makes a clean exit leave a marker, so a reconnect does not undo it. Two more serve
  the Mac callers: the set of characters a project name may hold to survive the Windows sshd's
  `cmd.exe`, which `mac/attach.sh` and `mac/far-session.sh` both check and the dashboard mirrors,
  and the remote command line that runs `cc-session.sh` for a project from the Mac. Each is there
  because the alternative is two copies drifting — two scripts deriving a name from different inputs
  and disagreeing about it, or a rename that leaves three other places looking for a session nobody
  creates. The installer reads the keepalive name out of this file rather than repeating it, since
  PowerShell cannot source it.

tmux rather than `claude --bg` and `claude attach` is the one design choice worth knowing about:
`claude attach` serves a single viewer, and a second attach takes the session away from the first.
Everything above is the price of the second viewer. If you ever stop wanting it, that pair needs no
WSL, no tmux and no scheduled task.
