# Registering a Windows scheduled task without admin rights

Everything in this file was measured on Windows 11 with a non-elevated PowerShell
(`WindowsPrincipal.IsInRole(Administrator)` → `False`), registering into the user's own task space.

## What a non-admin can and cannot register

| Attempt | Result |
| --- | --- |
| `-LogonType Interactive` + daily trigger | **OK** |
| `-LogonType Interactive` + full settings set | **OK** |
| `-LogonType S4U` ("run whether logged on or not") | **FAILED — Access is denied** |
| `-AtLogOn` trigger with no `-User` | **FAILED — Access is denied** |
| `-AtLogOn -User <current identity>` | **OK** |

Two of those failures are worth knowing because the error names no cause — both surface as a bare
`Access is denied` from `Register-ScheduledTask`, with nothing pointing at which parameter caused it.

**S4U is the one people reach for**, because it is how you get "run whether the user is logged on or
not" without storing a password. It requires elevation. If you cannot elevate, the honest options are
Interactive (runs only while logged on) or a stored password — there is no third way. Note S4U also
gets a restricted token with no access to network resources, so for any task that must reach a remote
host it is the wrong choice even when you *can* register it.

**An unscoped `-AtLogOn` means "any user who logs on"**, which is a privileged, machine-wide
registration. Scoping it to the current account makes it a per-user trigger and registers fine:

```powershell
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name   # e.g. MACHINE\User
New-ScheduledTaskTrigger -AtLogOn -User $identity
```

## Defaults that silently defeat the point

`New-ScheduledTaskSettingsSet` defaults, read off a fresh object:

- `StartWhenAvailable` = **False** — a run missed because the machine was off is simply skipped, never
  caught up. For anything that must not miss a day, this must be set explicitly.
- `DisallowStartIfOnBatteries` = **True** — on a laptop the task silently does not start on battery.
- `ExecutionTimeLimit` = `PT72H`. A process meant to run until logoff takes
  `-ExecutionTimeLimit ([TimeSpan]::Zero)`, which registers unelevated and reads back as `PT0S`.
- `Priority` = `7`, which Task Scheduler runs below normal, with low I/O and memory priority. A service
  meant to run at normal priority takes `-Priority 4`.

```powershell
New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew `
    -ExecutionTimeLimit (New-TimeSpan -Hours 2) -Priority 4
```

Read the registered settings back with `(Get-ScheduledTask -TaskName X).Settings` — note the property
is `MultipleInstances`, **not** `MultipleInstancesPolicy`; the latter formats as blank and reads like
the setting failed to apply when it did.

## Avoiding a console window, and the cost of doing so

Point the action at `pythonw.exe` rather than `python.exe`. Resolve it from the active interpreter
instead of hardcoding an install path:

```powershell
$pythonw = & python -c "import os,sys;print(os.path.join(os.path.dirname(sys.executable),'pythonw.exe'))"
```

`pythonw` discards stdout **and** stderr. A crash under it leaves no trace anywhere, so the script must
write its own log file and a heartbeat — otherwise the first symptom of a broken daily job is noticing,
weeks later, that nothing has been produced.

## Verify by firing it, not by registering it

Registration succeeding says nothing about whether the task runs. The task's own session differs from
an interactive shell in working directory, PATH, and access to ssh keys and agents — the classic
"works when I run it by hand, fails at 03:00".

```powershell
Start-ScheduledTask -TaskName X
Get-ScheduledTaskInfo -TaskName X | Select LastRunTime, LastTaskResult, NumberOfMissedRuns
```

`LastTaskResult` of `0` plus an observable side effect (a log line, a changed heartbeat file) is the
proof. Assert the side effect, not just the exit code.

## The account that registered a task cannot replace it

Registering unelevated works; re-registering what you registered does not. Measured 2026-09-22 from
the same non-elevated account that created the task:

```
icacls C:\Windows\System32\Tasks\<TaskName>
  <DOMAIN>\<user>:(R)
  BUILTIN\Administrators:(I)(R,W,D,WDAC,WO)
  NT AUTHORITY\SYSTEM:(I)(R,W,D,WDAC,WO)
```

Read-only for its own creator, so `Unregister-ScheduledTask` answers `Access is denied` and
`Register-ScheduledTask -Force` answers the same. An elevated run succeeds and leaves that ACL
exactly as it was, so every later replacement needs elevation too — the steady state, not a one-off
to clear. Only the first install runs without it, which makes "it needs no elevation" true of the
install and false of the upgrade.

Silencing the removal makes it much harder to read. With `-ErrorAction SilentlyContinue` on
`Unregister-ScheduledTask`, the denial is swallowed and surfaces one line later as
`Register-ScheduledTask : Cannot create a file when that file already exists` — an error about the
wrong step, naming neither the task nor elevation. Check the removal where it happens, and translate
the access failure into a message that says which task and that an Administrator prompt is the fix.

Stopping before replacing is its own hazard, because `Stop-ScheduledTask` *does* succeed unelevated.
An installer that stops the task and then fails to register leaves it stopped, so the thing it was
keeping alive is gone until the next logon with nothing saying so. Restart it on the failure path.

## `RestartCount` did not restart a task whose process was killed

Do not count on `-RestartCount` to bring back a process that something else killed. Measured 2026-11-29: a task registered with `-RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)` had its process ended with `taskkill /PID <pid> /T /F`. The task went to `Ready` with `LastTaskResult` 1, and Task Scheduler started no new instance in the half hour after. A new instance would have logged a failed bind, because another process had taken its port by then, and the log holds none. A process that exits by itself with a failure code was not tried.

A restart of the service by other means therefore needs no step that stops the task first.

### A repeating trigger restarts it

Give a task that must stay up a second trigger that fires every few minutes, and `-MultipleInstances IgnoreNew`. A
firing does nothing while the process runs and starts it when it does not:

```powershell
$triggers = @(
    (New-ScheduledTaskTrigger -AtLogOn -User $identity),
    (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5))
)
New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero)
```

Measured 2026-12-31 with a `pythonw` watcher: killed with `taskkill /F`, it was running again at the next 5-minute
firing. Without a `-RepetitionDuration` the trigger registers with an empty duration, which repeats without end. The
process has to be the task's own action: a launcher that starts a service and exits leaves the task `Ready`, and every
firing then starts another copy.

## Bash-to-PowerShell quoting

Invoking a non-trivial PowerShell snippet from Git Bash via `powershell -Command "..."` mangles
backslashes, so `$env:USERDOMAIN\$env:USERNAME` arrives broken and account lookups fail with
`No mapping between account names and security IDs was done`. Write the script to a `.ps1` and run it
with `-File`; the same rule that applies to Python heredocs applies here.

## A winget-installed tool on PATH may be a 0-byte alias that resolves in some contexts and not others

`winget` does not put the real executable on PATH. It puts a shim in `%LOCALAPPDATA%\Microsoft\WinGet\Links\`
which is a **0-byte reparse point** (an App Execution Alias) pointing into
`%LOCALAPPDATA%\Microsoft\WinGet\Packages\<Publisher>.<Package>_<hash>\<tool>.exe`.

```powershell
(Get-Item "$env:LOCALAPPDATA\Microsoft\WinGet\Links\<tool>.exe" -Force).Attributes
# Archive, ReparsePoint      <- length is 0
```

**Whether it resolves depends on the calling context, and the failure is silent.** Invoked through
PowerShell over an SSH session it produced no stdout, no stderr and no testable exit code — three separate
probes came back completely empty, which reads exactly like "the tool is not installed" and sent a
diagnosis down the wrong path entirely. Invoked non-interactively through Git Bash on the same machine the
same alias worked fine, because MSYS follows the reparse point. So neither "it works" nor "it emits
nothing" is a property of the alias — it is a property of the alias *and* the shell resolving it.

For a scheduled task this matters twice over: the task runs in a context you did not test interactively,
and a tool that silently produces nothing is far worse than one that errors. A credential helper that
renders an empty environment lets the real command run *unauthenticated* rather than failing fast.

**Call the absolute `WinGet\Packages\...` path in anything scheduled**, and resolve it once at install time
rather than hardcoding the hash-suffixed directory, which changes on package upgrade:

```powershell
$exe = (Get-ChildItem "$env:LOCALAPPDATA\Microsoft\WinGet\Packages" -Recurse -Filter <tool>.exe |
        Select-Object -First 1).FullName
```

The general rule this is an instance of: **on Windows, "the command is on PATH" is not the same claim as
"this context can execute it"** — and a reparse point is exactly the kind of thing an existence check sees
through without noticing. The same blindness is why file-walking code needs an explicit reparse-attribute
test rather than a symlink test.

## Task Scheduler cannot invoke MSYS `bash.exe` directly

Registering a task whose action *is* Git's `bash.exe` looks correct and does nothing. Measured on Windows 11:

```
LastTaskResult : 1        within seconds
the script     : never runs
any log        : nothing written, so LastTaskResult is the only evidence
```

Every obvious explanation was ruled out one at a time, and each was wrong:

- Both `Git\bin\bash.exe` and `Git\usr\bin\bash.exe` run fine standalone, and both find `doppler` on PATH.
- The entry script runs clean under either, exit 0.
- `Start-Process` with the **identical** exe, arguments and working directory exits 0. So it is not the
  binary, the arguments, the script, or the working directory.
- `bash missing-file.sh` returns **exit 0**, not 127 — so "it cannot find the script" was never a viable
  theory either, though it is the first one that comes to mind.

The fix is to launch it through something that supplies the console MSYS bash expects. `cmd.exe` does:

```powershell
$bash = 'C:\Program Files\Git\bin\bash.exe'
$cmd  = Join-Path $env:SystemRoot 'System32\cmd.exe'
$args = '/c "{0}" path/to/script.sh >> path\to\task.log 2>&1' -f $bash
New-ScheduledTaskAction -Execute $cmd -Argument $args -WorkingDirectory $repo
```

Keep the redirect. It captures bash's own startup failures, which the script by definition cannot log about
itself — exactly the silent `LastTaskResult : 1` class of failure.

### …but `cmd.exe` puts the console window straight back

This silently undoes *Avoiding a console window*, for every bash job. The two fixes are natural to
reach independently and they contradict each other: a task shaped like the `cmd.exe` `New-ScheduledTaskAction` block flashes a window on
the user's desktop every night at whatever hour it runs, and nobody connects that to a section about
`pythonw` written for Python entry points.

Both can be had at once, with a launcher that is itself GUI-subsystem and starts the child with
`CREATE_NO_WINDOW` (`0x08000000`):

```python
# run-hidden.py -- invoked as: pythonw.exe run-hidden.py --log <file> -- <cmd> <args...>
subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
               creationflags=0x08000000 if os.name == "nt" else 0)
```

```powershell
New-ScheduledTaskAction -Execute $pythonw `
  -Argument ('"{0}" --log "{1}" -- "{2}" {3}' -f $launcher, $log, $bash, 'path/to/script.sh') `
  -WorkingDirectory $repo
```

**Both halves are required.** `pythonw` alone still flashes, because the child is a separate process that
allocates its own console; `CREATE_NO_WINDOW` alone still flashes, because the launcher itself had one.

And because `pythonw` discards stdout and stderr, the launcher has to capture the child's output itself —
which replaces the `>>` redirect the `cmd.exe` form depended on, and generalises the no-window trick from
"Python entry points only" to any command at all.

## Nothing you rely on interactively is necessarily on a task's PATH

Read the persisted values, not the ones your shell happens to have:

```powershell
[Environment]::GetEnvironmentVariable('Path','Machine')
[Environment]::GetEnvironmentVariable('Path','User')
```

Measured on a normal developer machine: **Git's `bin` is on neither**, so a bare `bash` resolves in an
interactive shell only. WinGet's `Links` directory *is* on the User PATH, so its App Execution Aliases
resolve for a task running as that user — but those aliases are 0-byte reparse points, so verify rather
than assume. A task built on either registers fine, fires at 03:00, and dies with "not recognized" where
nobody is watching.

Reference every executable by absolute path in the task definition, and resolve anything else explicitly
inside the script with a fallback that **fails loudly** rather than inheriting whatever PATH happens to hold.

## A directory-scoped credential makes `WorkingDirectory` mandatory

The Doppler CLI token is scoped per directory: it resolves from the repo it was authorised in and fails
everywhere else with `you must provide a token`. A task that does not set `-WorkingDirectory` therefore
authenticates in an interactive test and fails unattended, with an error that sounds like a credential
problem rather than a location one.

## Running a user task on demand, and passing it a one-off argument

A task registered for the current user can be started and ended from that user's ordinary, unelevated shell:
`schtasks /Run /TN <name>` and `schtasks /End /TN <name>` both succeeded on 2026-12-01 on Windows 11 (from Git Bash,
with `MSYS_NO_PATHCONV=1` so `/Run` and `/TN` are not rewritten as paths). Changing the task's definition still
needs an Administrator prompt, as above.

**Ending a task leaves what its launcher started running.** Measured 2026-12-29 with a task whose action was a
`pythonw` launcher that ran `doppler run -- python -m <service>`: `/End` reported success and the task went to
`Ready`, while the service kept answering on its port. The next `/Run` then started a second copy beside it. A
launcher for a long-lived service therefore checks that the service's port is free before it starts one, and
restarting the service means ending the service's own process, not the task.

The process `/Run` starts belongs to Task Scheduler (its parent is the scheduler's `svchost`). It runs at the
task's priority, not the caller's: `Normal` for a task registered with `-Priority 4`, below normal for one left
at the default `7`. It inherits none of the caller's environment. That makes `/Run` on a `-Priority 4` task the
way to restart a long-lived service from a shell whose children carry something unwanted: a Claude Code session's
below-normal priority and its `CLAUDE_PID`, by which the session dashboard ties a process to the session and may
stop it when the session ends.

`/Run` takes no arguments, and the action's argument list is part of the definition. To pass a one-off option,
the caller leaves a flag file and the task's launcher consumes it: deletes it and adds the option. A launch with no
flag file, such as the logon trigger, behaves as before.
