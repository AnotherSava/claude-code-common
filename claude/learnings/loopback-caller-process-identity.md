# Naming the local process that called a loopback TCP server

A server on `127.0.0.1` that wants to know which local process sent a request does not need a Unix socket or a named pipe. Both platforms tell an unprivileged process of the same user who owns each end of a TCP connection, and that ownership comes from the kernel, which is the same provenance `LOCAL_PEERPID` or `GetNamedPipeClientProcessId` gives. Keeping TCP keeps every existing HTTP client working, and on Windows it avoids a client rewrite, since CPython 3.13 on Windows has no `socket.AF_UNIX`.

Measured 2026-11-29 against a running axum 0.8 server on each machine, with a child process connecting and holding the connection open.

## Windows: `GetExtendedTcpTable`

`iphlpapi!GetExtendedTcpTable(buf, &size, FALSE, AF_INET, TCP_TABLE_OWNER_PID_ALL /* 5 */, 0)` returns `MIB_TCPTABLE_OWNER_PID`: a `DWORD` count followed by `MIB_TCPROW_OWNER_PID { state, localAddr, localPort, remoteAddr, remotePort, owningPid }`, six `DWORD`s. No elevation is needed. One read of about 540 rows took 0.5 ms.

- Addresses and ports are in network byte order in memory. The port is the low two bytes of its `DWORD`, so read it as `u16::from_be_bytes([b[0], b[1]])` over the `DWORD`'s native bytes.
- Call once with a null buffer for the size, allocate, call again, and retry while it answers `ERROR_INSUFFICIENT_BUFFER` (122), since the table can grow between the two calls.
- Use a `u32`-aligned buffer; the rows are `DWORD` fields.
- A server bound to IPv4 only needs only the `AF_INET` table.

## macOS: `lsof -Fpn`

`/usr/sbin/lsof -nP -a -iTCP@127.0.0.1:<client port> -sTCP:ESTABLISHED -Fpn` took 13 ms in the 2026-11-29 session, and 21 to 31 ms per call over five runs of a later re-measurement on the Mac on 2026-11-30, against a plain Python listener instead of the axum server. It prints a `p<pid>` line per process, an `f<fd>` line per descriptor, and an `n<local>-><remote>` line per connection:

```text
p9711
f3
n127.0.0.1:57383->127.0.0.1:9077
p43788
f10
n127.0.0.1:9077->127.0.0.1:57383
```

`-iTCP@host:port` matches either end, so the server's own half comes back too. A libproc scan (`proc_listallpids`, `PROC_PIDLISTFDS`, `PROC_PIDFDSOCKETINFO`) is faster, about 3 ms over 650 processes, but means hand-declaring `socket_fdinfo`'s layout. `lsof` exits 1 when it matches nothing, which is an answer, not a failure.

## Matching the row

- Match on both endpoints: the row whose local end is the client's address and whose remote end is the server's. The server's half of the same connection has them reversed.
- Exclude the server's own pid.
- Expect more than one owner where a socket was inherited across a fork, and decide what that means rather than taking the first.
- Read the table while the request is still being handled. The client is blocked waiting for the response, so its port cannot have been reused yet.

## Walking up to a parent on Windows

Windows keeps a process's parent pid after the parent exits and reuses the number. An orphan's parent link can therefore name an unrelated process started later. Check each link with the creation times from `OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` and `GetProcessTimes`, and stop at a parent created after its child, or at one whose time cannot be read. macOS gives an orphan to launchd, so its links stay true.

## What it does not prove

The kernel names a process. Anything mapped from there, such as a registry file naming a session or an image named `claude`, is state a process of the same user can write. Code running as the same user can also, on Windows, name any process it can open as its parent (`PROC_THREAD_ATTRIBUTE_PARENT_PROCESS`). The check holds against processes that only claim a name, not against same-user code set on impersonating.

## Testing from outside the caller's process tree

Everything a session runs is its descendant. On Windows a process with no such ancestor can be started through WMI, which makes `WmiPrvSE.exe` its parent:

```powershell
Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine = 'cmd /c curl ... > out.json'}
```
