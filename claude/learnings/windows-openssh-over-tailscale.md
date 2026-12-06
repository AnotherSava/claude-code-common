# Driving a Windows host over SSH on a tailnet

Reaching a Windows machine non-interactively from another machine. The coordinates for the actual hosts are
in `[[machines-private]]`; everything here is platform mechanics and applies to any Windows box.

## Tailscale SSH will not do it

Tailscale's SSH **server** component does not run on Windows — Linux and macOS only. A Windows node can
connect *out* via Tailscale SSH but can never accept it, and the failure is quiet: `tailscale status --json`
shows the peer online with no `sshHostKeys`, and `ssh` just times out. The supported paths are native Windows
OpenSSH over the tailnet, RDP, or an SSH server inside WSL2. Use native OpenSSH.

**On macOS that support is variant-dependent, so "Linux and macOS" oversells it.** The SSH server needs the
open-source `tailscale` + `tailscaled` CLI build; the App Store and standalone (macsys) GUI variants cannot
host it, and one of those is what a Mac normally runs. A tailnet SSH policy rule is required on top. So the
same quiet `sshHostKeys: null` means "not enabled" *or* "cannot be enabled here", and the two are
indistinguishable from the far end — `tailscale ssh <host>` just falls through to a plain port-22 dial and
reports `connection refused`. Establish which variant a Mac runs before proposing Tailscale SSH for it;
otherwise native Remote Login is the shorter path.

## Enabling it

Administrator PowerShell, once:

```powershell
Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
Set-Service -Name sshd -StartupType Automatic
Start-Service sshd
```

`Add-WindowsCapability` **already creates its own firewall rule** (`OpenSSH-Server-In-TCP`, Private profile).
Adding a second `New-NetFirewallRule` for port 22 on top is redundant, and worse, it sets up the trap in "Scoping to the tailnet: check for more than one rule".

## The admin-account key trap

For an account in the Administrators group, sshd reads `C:\ProgramData\ssh\administrators_authorized_keys`
and **ignores** the user's `~/.ssh/authorized_keys` entirely. It also ignores that file if its ACLs are not
restricted to Administrators and SYSTEM. Both failures present as `Permission denied (publickey)` — identical
to never having installed the key.

```powershell
$f = "$env:ProgramData\ssh\administrators_authorized_keys"
Add-Content -Path $f -Value $key -Encoding ascii
icacls $f /inheritance:r /grant "Administrators:F" /grant "SYSTEM:F"
```

Pick the path by **group membership**, not by whether the shell is elevated —
`([Security.Principal.WindowsIdentity]::GetCurrent()).Groups -contains 'S-1-5-32-544'`. An
`IsInRole(Administrator)` check answers "is this shell elevated", which sends a non-elevated admin down the
profile branch and produces a key file sshd will never read.

## Scoping to the tailnet: check for more than one rule

Windows Firewall takes the **union** of Allow rules, so scoping one rule while another still allows the port
changes nothing — and looks like it worked. Enumerate everything on the port first:

```powershell
Get-NetFirewallRule -Direction Inbound -Enabled True | ForEach-Object {
  $r = $_; $p = $r | Get-NetFirewallPortFilter
  if ($p.LocalPort -contains 22) { $i = $r | Get-NetFirewallInterfaceFilter
    Write-Output ("{0} {1} {2} {3}" -f $r.Name, $r.Action, $r.Profile, ($i.InterfaceAlias -join "+")) } }
```

Then scope every one of them: `Set-NetFirewallRule -Name <rule> -InterfaceAlias Tailscale`.

Two things worth knowing before choosing this:

- **`-Profile` is usually the wrong lever.** The Tailscale adapter and the physical NIC are typically *both*
  `Private`, so a profile restriction does not separate them. Only the interface filter does.
- **Alias matching is brittle.** If a Tailscale upgrade recreates the adapter as `Tailscale 1`, the rules stop
  matching and SSH times out indistinguishably from "sshd was never installed".
  `Get-NetFirewallRule -Name sshd | Get-NetFirewallInterfaceFilter` is the check.

Tailnet-only is not the same as nobody: Tailscale does not gate services by default, so every device on the
tailnet reaches it. ACLs are the layer for that.

## Quoting: the default shell is cmd.exe

`ssh host "powershell -Command \"...\""` routes through **cmd.exe**, which eats `|`, `>`, `<` and `&` before
PowerShell ever sees them. A `>` inside the command silently redirects the output into a file named after the
next token — the command appears to do nothing while having worked perfectly.

Encode instead, and quoting stops mattering:

```bash
ENC=$(printf '%s' "$PS_SCRIPT" | iconv -f UTF-8 -t UTF-16LE | base64 | tr -d '\n')
ssh host "powershell -NoProfile -EncodedCommand $ENC"
```

**Or send the script on stdin**, which cmd.exe never parses. Measured 2026-11-20 from the Mac, for both
shells, with pipes, `$` and tmux `#{...}` formats arriving intact:

```bash
ssh -T host "wsl -d Ubuntu -- sh -s" <<'EOF'
tmux list-panes -a -F '#{session_name} #{pane_width}x#{pane_height}' | grep cc-
EOF
ssh -T host "powershell -NoProfile -Command -" <<'EOF'
Get-Process claude | ForEach-Object { "{0} {1}" -f $_.Id,$_.StartTime }

EOF
```

Leave `-n` off, since it replaces stdin with `/dev/null`. The same `-F '#{...}'` written inline in the
ssh argument failed with `-F expects an argument`. PowerShell reading `-Command -` runs each complete line as
it arrives, so a multi-line `foreach { … }` block printed nothing; keep each statement on one line and end the
script with a blank line.

Non-ASCII survives the trip both ways. Measured 2026-12-04: a `sh -s` script carrying a UTF-8 `✓` loaded it
into a tmux buffer on the far side unchanged, and `capture-pane` returned it, along with emoji pane titles,
intact on stdout. So text from the Mac (a paste, a message body) can travel on stdin to a WSL program instead
of in an argument, which cmd.exe would mangle.

Two more cleanups for readable output: start the script with `$ProgressPreference = "SilentlyContinue"` or
PowerShell emits a wall of `#< CLIXML` progress objects onto the stream, and pipe results through `tr -d '\r'`
locally since every line arrives CRLF.

## An sshd session cannot answer what the interactive shell's environment holds

Route an environment question to the Claude session already running on that box, through the `peer`
skill: its Bash tool runs in the real Git Bash, so ask it for the raw output and read that. An sshd
session answers about an environment nobody works in — its default shell is cmd.exe and nothing sources
Git Bash's profile, so a variable the interactive shell sets for itself is simply absent. The one that
matters is `SHELL`, since a native program reads it to find an interpreter. Measuring `bash -lc` over
SSH reaches the login profile but still not the variables a desktop parent process contributes.

## Handing it data: send a program on stdin, not a command line

Encoding solves a *script* cmd.exe would mangle. It does not solve a command carrying *data* — a
destination path, a file's contents — because every byte of that data sits in the same string sshd
hands to cmd.exe, and no quoting makes it safe. Single quotes are literal characters there; `&`,
`|`, `<`, `>`, `^` and `%` are metacharacters; and the POSIX utilities a one-liner reaches for are
absent.

Put the data on stdin and keep the remote command to bare tokens:

```bash
printf '%s' "$PROGRAM" | ssh host "python -"
```

Build the program with every variable inlined as a literal, so nothing variable reaches a shell:

```python
program = ("import pathlib\n"
           f"p = pathlib.Path({json.dumps(dest)})\n"
           "p.parent.mkdir(parents=True, exist_ok=True)\n"
           f"p.write_bytes({json.dumps(payload)}.encode('utf-8'))\n")
```

Any string put through `json.dumps` is also a valid Python string literal, and it escapes every
non-ASCII character, so the program stays pure ASCII whatever the payload holds. The bare
`python -` tokenizes the same under cmd.exe and sh, so the command string parses identically on
either side. It writes bytes because `write_text` on a Windows peer turns every `\n` into `\r\n`
(`git-line-endings.md`, under "Python scripts that edit files write CRLF").

What the obvious alternatives do instead, measured against a Windows peer 2026-09-18–19:

| sent | result |
|---|---|
| `cat <file>` | `'cat' is not recognized as an internal or external command` |
| `mkdir -p D:/a/b` | `The syntax of the command is incorrect.` |
| `mkdir D:/a` — no `-p`, forward slashes alone | `The syntax of the command is incorrect.` |
| `'…'` around a path | literal apostrophes in the filename |
| `python -c "print(a, \"\|\", b)"` | `The filename, directory name, or volume label syntax is incorrect.` |

Both halves of the `mkdir` line fail on their own: cmd's `mkdir` has no `-p`, and it rejects `/`
as a separator even without one. The last row is the trap that survives switching to Python — a
`-c` one-liner still travels through cmd, so a metacharacter inside it is eaten before Python sees
it.

The failure is directional, which is what hides it. That same `mkdir -p '<dir>' && cat > '<path>'`
works against a POSIX peer, so a two-machine setup keeps its cache warm in one direction and cold
in the other, with only a per-run warning to say so. Prefer stdin to `-EncodedCommand` whenever the
payload can grow, too: base64 in argv is bounded by cmd.exe's command-line limit, and stdin is not.

That preference holds for an interpreter that reads its whole program first, like `python -`. It fails
for `powershell -Command -`, which runs stdin line by line. Measured 2026-11-19: a one-line
`Get-Counter … | ForEach-Object { … }` fed that way printed its rows, while the same loop written over
several lines, with its `{` block spanning them, printed nothing at all and exited 0, twice. The empty
output looks exactly like "nothing matched". Keep a PowerShell program on stdin to one line per
statement, or send it with `-EncodedCommand`, which ran the multi-line form correctly.

## ssh.exe as a *client*, spawned inside an sshd session, cannot forward stdin

Driving a Windows box over SSH and having *it* ssh somewhere else — a peer scan, a relayed
command — puts ssh.exe inside an sshd session. There it hangs the moment it has to forward any
stdin at all, and the hang is silent: it prints its version banner and stops, before the line where
it would normally say it is reading its config.

Measured 2026-09-14, same session, same target, only the handle type differing:

| call | handles | result |
|---|---|---|
| `ssh host "echo hi"` (no stdin data) | pipes | **hangs** |
| `ssh host "echo hi"` (no stdin data) | files | 0.2 s |
| `ssh host "cat"` with 53 KB in | files | 0.2 s |
| `ssh host "python3 -"` with 18 bytes in | pipes | **hangs** |

Payload size is irrelevant — 18 bytes hangs exactly like 53 KB. `git` and `gh` on the same box,
in the same session, use pipes happily, so this is ssh.exe specifically rather than subprocess
pipes in general.

**From an ordinary console on that machine it all works.** Confirmed by having something with a real
console run the same probe (`SSH_CONNECTION` empty, `SESSIONNAME=Console`): all four calls returned,
including piping a 53 KB script into the far side's interpreter. So the defect belongs to the
*nesting*, not to ssh.exe.

The consequences, of which the second is the expensive one:

- **Use real file handles, not `capture_output=True` / `input=`,** for any ssh.exe you spawn from
  Python on Windows. `tempfile.TemporaryFile()` for all three handles costs a few lines and works in
  both contexts.
- **A test harness that reaches the box over SSH cannot test that box's own outbound ssh.** Every
  route onto the machine is an sshd session, so the harness is inside the fault it is measuring, and
  the symptom — a 300 s timeout reported as the far end being unreachable — looks exactly like a real
  network or auth failure. Nothing on the machine can tell you otherwise. Get a process with a real
  console there to run the probe: the user's own shell, or the Claude session already running on that
  box, reached through the `peer` skill. Then have it write to a file you read back over SSH,
  per [[feedback_route_output_not_paste]].
- **A console probe run over SSH has the same blind spot.** `AttachConsole` to a desktop session's
  process returns 5 for every target, a live console included, so reading another console's title
  over SSH measures nothing; see [[windows-terminal-title]].

## A winget tool and anything reading the credential store fail here

Two failures that look like a broken tool and are the session. Measured 2026-11-04 with Doppler v3.76.0.

- **A winget-installed command will not start.** `doppler --version` answered `The system cannot execute
  the specified program.` The PATH entry is the 0-byte alias under `%LOCALAPPDATA%\Microsoft\WinGet\Links`,
  which an sshd session cannot run; `windows-scheduled-tasks-nonadmin.md` has the same alias failing from a
  scheduled task. Put the real directory, `…\WinGet\Packages\<id>\`, first on PATH for the one command.
- **With the real binary, anything needing the Windows credential store still fails.** `doppler run` then
  stopped at `Unable to retrieve value from system keyring` / `A specified logon session does not exist`:
  an sshd logon carries no credential-manager session. Nothing that reads Doppler secrets can be tested
  over SSH; it has to run in the user's own session, through its live Claude session or by hand.

## Nothing you start here outlives the connection

Win32-OpenSSH puts the session in a job object with Kill-on-Job-Close, so every process an `ssh`
command starts is killed the moment the connection drops — `start "" /b` does not escape it, and
neither does a Windows process launched indirectly through WSL interop. A scheduled task does. The
measurements, and what that means for anything meant to keep running, are in
[[windows-persistent-terminal-session]].

## A command run under a terminal always exits 0

With a pty allocated, this sshd hands the client 0 whatever the remote command exited with.
Measured 2026-10-20 from the Mac against OpenSSH_for_Windows 9.5p2: `ssh -tt` returned 0 for
remote exits 1, 2, 4 and 7, from plain cmd.exe and through `wsl` alike, while the same commands
without a terminal returned each code intact. The upstream report is Win32-OpenSSH issue #1737.

So a caller that branches on the remote status cannot read it from the run that needs the
terminal. Ask the question first over `ssh -n -T`, where the code survives, and treat the `-t`
run's status as saying only whether the transport held. `claude/remote-session/mac/attach.sh` does
this with `cc-session.sh … check` before every attach.

## Starting WSL in a directory: `--cd` falls back to `/` and still exits 0

`wsl -d <distro> --cd /mnt/d/projects -e pwd` survives cmd.exe as bare tokens and prints the
directory, so it is the way to open a WSL shell somewhere specific over this sshd. A directory that
does not exist is not an error, though. Measured 2026-11-13: `--cd` on a missing path printed
`CreateProcessCommon:792: chdir(...) failed 2` to stderr, then ran the command in `/` and exited 0.
A caller deriving the path from a name has to check it exists first, or it gets a shell in the
wrong place with nothing failing. The same session showed this WSL has no `xterm-ghostty` terminfo
(`infocmp xterm-ghostty` fails), so a client passing that `TERM` relies on whatever the sshd and
conhost layer substitutes.

## You cannot drop privileges here, and `runas` says nothing about it

An sshd session for an account in the Administrators group arrives **elevated** — High mandatory
level, `SeCreateSymbolicLinkPrivilege` enabled — so anything measured from it is measured with
rights an ordinary desktop shell does not have. Testing what happens *without* elevation needs a
different route, and the obvious one is not it:

```
runas /trustlevel:0x20000 "cmd /c C:\path\to\probe.cmd"
```

Measured 2026-09-18: that returns **exit 0** and runs nothing. No output file appeared anywhere
under the profile, and `runas` printed no error — it needs an interactive desktop to start the new
console on, and an sshd session has none. A scheduled task registered at `RunLevel Limited` would
get a filtered token, but it runs in the logged-on user's session and flashes a console on their
screen, which [[feedback_no_flashing_windows]] rules out.

What is left is a person at that machine running the command in an ordinary PowerShell window, with
the result written to a file this side reads back over SSH per [[feedback_route_output_not_paste]].
Say that plainly rather than reporting the elevated measurement as though it covered both.

## A Rust build cannot run here

Do not plan to compile a Rust project over SSH to check a Windows-only code path: the toolchain does
not start. rustup's `cargo.exe` proxy fails at once with `The system cannot execute the specified
program.`, and `rustup run stable cargo …` gets further, then every `rustc` spawn fails with `The path
cannot be traversed because it contains an untrusted mount point. (os error 448)`. `rustup show
active-toolchain` answers normally, so the toolchain is installed and only executing it is refused.
Measured 2026-11-22 on a scratch copy unpacked under `%TEMP%`, so the clone's location is not the cause.

Batch the check differently: invert the platform gates in a scratch copy and `cargo check` it on the
machine you are on, or leave the compile to that machine's own session or CI. A `cmd /c` chain that
echoes `%ERRORLEVEL%` after the build reports the echo's status, so read the log for the compiler's
own verdict.

## Probing reachability without fooling yourself

- **zsh has no `/dev/tcp`.** That is a bash feature; `(echo >/dev/tcp/host/port)` under zsh reports every port
  closed. Real false negatives came from this. Use `nc -z`.
- **Give it 8–10 seconds.** `nc -z -G 5 -w 5` returned "filtered" for a port that was genuinely open; the same
  probe at `-G 10 -w 10` connected. A short timeout is indistinguishable from a firewall drop.
- **Always probe a control port.** When testing that a rule closed port X, check a port you expect to stay
  open in the same run. Without it there is no way to tell "the rule worked" from "the probe is broken".
