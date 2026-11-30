# Reading another process's environment, command line and start time

A process of the same user can read another's environment on Windows and macOS with no elevation, which is how a background process is tied back to whatever started it: a detached child keeps its parent's environment block. Every process a Claude Code session's Bash tool starts carries `CLAUDE_PID` (the agent's pid) and `CLAUDE_CODE_SESSION_ID`, and keeps them after it detaches and its spawner exits. Measured 2026-11-29 on Windows (BlueStacks' `HD-Adb.exe` adb server, a WOW64 process, and a Tauri app deployed from a session) and on macOS (a `nohup` double-forked process, and the deployed app).

**Keep only the variables you need.** The same block holds `CLAUDE_CODE_MESSAGING_TOKEN`, the session's inbox credential. A probe that prints every `CLAUDE_*` variable puts that token in a transcript.

## Windows: the PEB

Open the process with `PROCESS_QUERY_INFORMATION | PROCESS_VM_READ`, then read `RTL_USER_PROCESS_PARAMETERS` through the PEB with `ReadProcessMemory`.

| | 64-bit process | 32-bit process under WOW64 |
|---|---|---|
| PEB address | `NtQueryInformationProcess(ProcessBasicInformation = 0)`, second pointer of `PROCESS_BASIC_INFORMATION` | `NtQueryInformationProcess(ProcessWow64Information = 26)` |
| `ProcessParameters` in the PEB | `0x20` | `0x10` |
| `CommandLine` (`UNICODE_STRING`) | `0x70` | `0x40` |
| `Environment` pointer | `0x80` | `0x48` |
| `EnvironmentSize` | `0x3F0` | `0x290` |

- Check `IsWow64Process` first.
- `ProcessWow64Information` answers a pointer-sized value: a 64-bit caller must pass an 8-byte buffer. A 4-byte one leaves the read address wrong, and the first read fails with error 299.
- A `UNICODE_STRING` is a `u16` length, then the buffer pointer at the pointer size (offset 8 native, 4 under WOW64).
- The environment is UTF-16 `NAME=value` entries separated by NULs.
- A process that cannot be opened (elevated, protected, such as `audiodg.exe`) answers error 5; treat it as unknown, never as unrelated-and-safe.
- `GetProcessTimes` gives the creation time as a `FILETIME`, which with the pid identifies the process across pid reuse.

## macOS: `KERN_PROCARGS2` and `proc_pidinfo`

`sysctl({CTL_KERN, KERN_PROCARGS2, pid})`, sized by `KERN_ARGMAX`, returns a native `int` argc, the executable path, NUL padding, `argc` NUL-terminated arguments, then the environment's entries up to an empty one. `ps eww -p <pid>` shows the same, as the same user, with no sudo.

The start time is in `proc_pidinfo(pid, PROC_PIDTBSDINFO, …)`: `struct proc_bsdinfo` is 136 bytes and ends with `pbi_start_tvsec` and `pbi_start_tvusec`, two `u64`s at offsets 120 and 128. Those offsets come from the header layout; no code reading them had run yet at the time of writing.
