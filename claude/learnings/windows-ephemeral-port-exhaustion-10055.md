# Windows: WinError 10055 and "all such ports being in use" with almost no ports in use

A single connection fails with WinError 10055 (`WSAENOBUFS`), or the System log shows Tcpip event 4231 (TCP) or 4266
(UDP): "A request to allocate an ephemeral port number from the global TCP/UDP port space has failed due to all such
ports being in use". Both read as a program using up the ports. On a machine with WSL2 or Hyper-V there may be no such
program: about 1 ephemeral bind in 16,384 fails there with nearly every port free, and the next bind succeeds.

## Tell it from real exhaustion

Count the ports in use before looking for a program that holds them, in PowerShell without elevation:

```powershell
(Get-NetTCPConnection | ? LocalPort -ge 49152 | select -Unique LocalPort).Count
(Get-NetUDPEndpoint | ? LocalPort -ge 49152 | select -Unique LocalPort).Count
netsh int ipv4 show dynamicport tcp
netsh int ipv4 show dynamicport udp
reg query HKLM\SYSTEM\CurrentControlSet\Services\Tcpip\Parameters /v PortTrackerEnabledMode
sc.exe query fse
```

This bug fits when all of these hold:

- The counts are far below the size of the range.
- The range ends at 65535: a start of 49152 with 16384 ports.
- `PortTrackerEnabledMode` is 2 and the `fse` driver is RUNNING.

Counts near the size of the range mean real exhaustion, and the fix below does not help. A range that already ends at
65534 rules this bug out.

Do not use the event count as the failure rate. The 26 failures measured below added no event to the System log.

## Fix: end the range at 65534

Run these from an elevated PowerShell (`windows-uac-elevation-from-agent-shell.md` covers elevating from an agent's
shell). The setting is persistent, and a Windows reinstall loses it.

```powershell
netsh int ipv4 set dynamicport tcp start=49152 num=16383
netsh int ipv4 set dynamicport udp start=49152 num=16383
netsh int ipv6 set dynamicport tcp start=49152 num=16383
netsh int ipv6 set dynamicport udp start=49152 num=16383
```

The ipv4 commands changed the ipv6 values as well on the machine measured, and two commenters on the issue below saw the
same. Read all four back to confirm it:

```powershell
foreach ($f in 'ipv4', 'ipv6') { foreach ($p in 'tcp', 'udp') {
  netsh int $f show dynamicport $p store=persistent } }
```

The same commands with `num=16384` restore the default. Whether a Windows update resets the range is not known, so read
it again if the error returns.

## Measure it

This loop binds 150,000 UDP sockets one at a time in Windows PowerShell, without elevation. For TCP, replace
`'Dgram', 'Udp'` with `'Stream', 'Tcp'`. The option `0x3005` is `SO_RANDOMIZE_PORT`.

```powershell
$ep = [Net.IPEndPoint]::new([Net.IPAddress]::Any, 0); $fail = 0; $N = 150000
for ($i = 0; $i -lt $N; $i++) {
  $s = [Net.Sockets.Socket]::new('InterNetwork', 'Dgram', 'Udp')
  try { $s.SetSocketOption('Socket', [Net.Sockets.SocketOptionName]0x3005, $true)
        $s.Bind($ep) } catch [Net.Sockets.SocketException] { $fail++ } finally { $s.Close() }
}
"$fail failures in $N binds"
```

One bad port in 16,384 predicts about 9 failures per run. Keep `$N` this high: a run of a few thousand binds usually
shows 0 with the bug present.

Results on 2026-12-30, on Windows 11 build 26300 (tcpip.sys 10.0.26100.10068, fse.sys 10.0.26100.10248) with a WSL2
distro running, 519 TCP and 114 UDP ports in use:

| Range | UDP failures | TCP failures | Port 65535 handed out |
|---|---|---|---|
| 49152 to 65535 (default) | 10 in 150,000 | 16 in 150,000 | never |
| 49152 to 65534 | 0 in 150,000 | 0 in 150,000 | outside the range |

Every failure was error 10055. With the default range, ports 65530 to 65534 were each handed out 6 to 13 times per run.
A second run of the loop with the shorter range also gave 0 failures for both protocols.

## Reported cause

The source is [microsoft/WSL issue 42170](https://github.com/microsoft/WSL/issues/42170), open when read on 2026-12-30.
The loop and the fix come from it. Its reporter's explanation, which Microsoft has not confirmed there:

- The port tracker setting comes with the Hyper-V networking package, which VirtualMachinePlatform, Hyper-V and
  Application Guard each install.
- When a bind picks port 65535, the number wraps to 0 on its way into the `fse` port tracker. The tracker rejects port
  0, and tcpip reports the rejection as no free port.

A comment there from 2026-12-24 reports the same failures on another build 26300 machine, over IPv4 and IPv6, and none
in 400,000 binds with the range ending at 65534.

The measurements above show that port 65535 is never handed out and that excluding it stops the failures. They do not
show the wrap to 0. Check the issue for a Windows build with a fix before applying the range change to a new machine.
