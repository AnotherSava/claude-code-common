# Windows kernel "Toke" paged-pool leak: measuring it, and what the workaround did not fix

**Symptom.** Commit charge runs out (Python raising `MemoryError`, apps failing to start) on a machine up for weeks,
while no process accounts for the memory: Task Manager's paged pool reads tens of GB and does not shrink when the big
processes close.

**Measure it by pool tag** without poolmon, from Python, through `NtQuerySystemInformation(22)`
(`SystemPoolTagInformation`). On x64 each record is 40 bytes: tag (4), paged allocs (4), paged frees (4), padding (4),
paged bytes (8), nonpaged allocs (4), nonpaged frees (4), nonpaged bytes (8); the buffer starts with a 4-byte count
and records begin at offset 8. Grow the buffer while the call returns `0xC0000004`.

On a Windows 11 build 26300 box up 19 days (measured 2026-11-30) the tag `Toke` (access tokens) held 10.7 GB in
5.19 million live objects, with `SeAt`, `SeTd` and `SeDt` adding about 3 GB more, while no process had more than
17,000 handles open. The token count kept growing by about 40 a minute at idle, and 300 launches of
`cmd /c cmd /c rem` left 184 more behind.

**Known cause, reported for builds 26200.x:** `win32kfull!CForegroundLaunch::_CheckAllowForeground` takes a reference
on the parent's primary token and never releases it, so every process that starts a process leaks one token. Process
launches from Git Bash, which a coding agent makes constantly, are a heavy feed. Source: the Microsoft Q&A thread
"Windows 11 25H2 (26200.8655): unbounded paged-pool leak in 'Toke' tag".

**The published workaround did not stop it on the build 26300 box.** It sets the *live* `ForegroundLockTimeout` to 0
with `SystemParametersInfo(SPI_SETFOREGROUNDLOCKTIMEOUT, 0, …)` after every logon, since the registry value is
overwritten at logon. On that box the live value already read 0, and the leak went on at the rates above. So check both the
live value and the leak rate before relying on it.

**Only a restart frees it.** With Fast Startup on, Shut down keeps the kernel state; use Restart. Check
`HiberbootEnabled` under `HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Power`.
