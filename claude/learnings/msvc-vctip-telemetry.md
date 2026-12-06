# MSVC's `vctip.exe` outlives the build that started it

`vctip.exe` is the uploader for Microsoft's VC++ Technology Improvement Program, shipped in the MSVC
toolset (`VC\Tools\MSVC\<version>\bin\HostX64\x64\VCTIP.EXE`). The linker starts it, and it keeps
running after `link.exe` has exited. So any build that links through MSVC, a `cargo build` on Windows
included, leaves an orphaned `vctip.exe` behind for a while. Measured 2026-12-01: a Tauri release
build left one running with its parent `link.exe` already gone, and a process tracker that attributes
processes to the session that started them listed it as that session's leftover.

It is optional. It runs because the machine is opted in to the Visual Studio Customer Experience
Improvement Program, recorded as `OptIn=1` (DWORD) under
`HKLM\SOFTWARE\Wow6432Node\Microsoft\VSCommon\17.0\SQM` for VS 2022 (`16.0` for 2019).

The opt-out is `OptIn=0` there, or the same value under the policy key
`HKLM\Software\Policies\Microsoft\VisualStudio\SQM`, which takes precedence. Both need an elevated
write. The setting's dialog is in the Visual Studio IDE (Help > Privacy > Privacy Settings). A
Build Tools-only install, the usual one for cargo and Tauri builds, has no IDE and so no such
dialog: Microsoft's VSCEIP page says Build Tools must be configured through the registry.

`VSCMD_SKIP_SENDTELEMETRY=1`, which most answers suggest first, does not cover this case. It stops
only the telemetry call in `VsDevCmd.bat`, the developer-prompt script. Cargo and other tools that
find the linker themselves never run that script.

Deleting `vctip.exe` also works, but the next Build Tools update puts it back.

The registry opt-out does not stop the linker starting it. Measured 2026-12-06 on Build Tools 14.44:
with `OptIn=0` under both the `VSCommon\17.0\SQM` key and the policy key, a cargo release build still
left a `vctip.exe` running ten minutes after the link. Whether it still uploads anything was not
measured. Others report the same: fekir.info's "Disable vctip for good" (2026-01) set all three keys,
rebooted, still saw it, and deleted the binary. Chromium deleted it too (issues.chromium.org
40526760), and BuildXL lists `VCTIP.EXE` as a process allowed to outlive `cl.exe`/`link.exe`. So
deleting every `vctip.exe` under the Visual Studio install is the established fix; builds keep
working without it, and each Build Tools update puts it back. A Build Tools-only install sits under
`C:\Program Files (x86)\Microsoft Visual Studio`, which a search of `C:\Program Files` alone misses.
Measured 2026-12-06 on Build Tools 14.44: four copies (`Host{x64,x86}\{x64,x86}`) deleted, the
`vctip.exe.config` files beside them left, and a cargo build linked and ran with no `vctip.exe` started.
