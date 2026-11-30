# Renaming a folder on Windows that is "in use"

A Windows directory cannot be renamed or moved while any process has it as its **current working directory**, even when that process has no file open in it. `Move-Item` then fails with one of two messages, depending on who holds it:

- `The process cannot access the file because it is being used by another process.` (`IOException`, `MoveDirectoryItemIOError`) when another process holds it.
- `Cannot move item because the item at '<path>' is in use.` (`PSInvalidOperationException`) when the PowerShell session running the command is itself inside the folder. The fix is `Set-Location` to the parent first.

## Holders that are easy to miss

- **A detached server started from a session in that folder.** Measured 2026-11-29: BlueStacks' `HD-Adb.exe` adb server, started by a Claude Code session's `adb` call, kept the project folder as its cwd long after the session ended. Its parent (the short-lived adb client) had exited, so it showed under no session's process tree.
- **The user's own shell prompt**, or another terminal tab or Explorer window inside the folder.

## Finding the holder without Sysinternals

`handle.exe` is not installed by default. A process's cwd is readable through `psutil` for every process the user can open (elevated and system processes cannot be read, so a clean result is not proof):

```python
import psutil
target = r"d:\projects\example".lower()
for p in psutil.process_iter(["pid", "name"]):
    try:
        cwd = (p.cwd() or "").lower()
    except (psutil.AccessDenied, psutil.NoSuchProcess):
        continue
    if cwd == target or cwd.startswith(target + "\\"):
        print(p.info["pid"], p.info["name"], cwd)
```

When `psutil` is not installed, `pip install --target tmp/psutil_pkg psutil` and put that directory on `sys.path` for the one run, then delete it.

Stopping the holder is the user's call: auto mode refuses `taskkill` on a process the session did not start. Hand over `Stop-Process -Id <pid> -Force` instead. An adb server restarts on the next adb call, from whatever directory that call runs in.
