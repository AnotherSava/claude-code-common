# Finding what filled a Windows disk

A full system drive on Windows fails builds, commits and Claude Code's own background tasks, and the `broom` skill's script refuses to run there. This is the survey done by hand on 2026-11-28, when a 1.6 TB drive had 7.5 MB free.

## Measure with robocopy, not du

Size a folder with a list-only `robocopy` pass. Git Bash `du` over a user profile did not finish inside a 300-second timeout, while one `robocopy` loop sized every root folder of the drive, 1.1 TB in all, inside a single ten-minute tool call:

```powershell
robocopy <folder> C:\__nul_dest__ /L /E /XJ /NFL /NDL /NJH /BYTES /R:0 /W:0 /MT:16
```

The `Bytes :` line of its summary carries the total as its first number. `/L` lists without copying, so the destination is never created, and `/XJ` keeps it out of junctions such as `Application Data`. A folder the account cannot read prints no `Bytes` line; report that folder as unmeasured.

Take free space from `df -k` or `Get-PSDrive`, before and after each deletion. The sum of the folder sizes leaves out `hiberfil.sys`, the page file and `System Volume Information`.

Work down from the drive root one level at a time: root folders, then the user profile, then `AppData\Local`, `AppData\Roaming` and `AppData\LocalLow`. A gap between the sum of the root folders and the used space points at the user profile, which the root pass skips when `C:\Users` is left out.

Put the loop in a `.ps1` file under the project's `tmp/` and pass the folder list as one string to split inside it. A comma-separated list of quoted paths on a Git Bash command line reaches `powershell -File` as a single argument, and `Test-Path` on it is false for every folder with no error.

## Where the space was

These are the consumers found on one machine, largest first. Each is regenerable unless marked.

- **Claude Code background-task logs**, under `AppData\Local\Temp\claude\<hash>\<session id>\tasks\<task id>.output`. A task's output file has no size limit, so one command that prints in a loop fills the drive: two such files held 135 GB. List the largest files under `Temp\claude` first. The session id in the path names the transcript under `~/.claude/projects/`, and the task id appears in the tool result of the call that started it, which is how to find the command.
- **Rust `target` folders** in Tauri projects: 80 GB and 29 GB. The `broom` skill's profile settings limit how fast they grow back.
- **The Docker Desktop disk image**, `AppData\Local\Docker\wsl\disk\docker_data.vhdx`, and each WSL distribution's `ext4.vhdx` under `AppData\Local\wsl`. Not regenerable: they hold volumes and the distribution's files. Deleting inside them does not shrink the image file.
- **The NVIDIA shader cache**, `AppData\Local\NVIDIA\DXCache`: 28.6 GB. Files held by a running app refuse deletion and can be left.
- **The npm cache**: 18.9 GB, cleared with `npm cache clean --force`.
- **The Gradle cache**, `~/.gradle/caches`: check for a running daemon before deleting it.
- **`hiberfil.sys`** at the drive root: 12.7 GB. It goes only when hibernation is turned off, which is the user's decision.

## Before deleting a large log

Check that nothing is still writing it. A process stopped by a full disk can resume once space returns. Open the file for exclusive access from PowerShell (`[IO.File]::Open(path, 'Open', 'ReadWrite', 'None')`); a file something holds throws. Then read the first and last few hundred bytes with `head -c` and `tail -c` before deleting, since the content names the command that produced it.
