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

Not yet measured: whether a build run after the registry change still starts `vctip.exe`.
