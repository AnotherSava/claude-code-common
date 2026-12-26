# Reading a process's CPU and GPU load the way Task Manager does

A live load readout has to cost less than what it measures. The obvious .NET API for the GPU half, the
`System.Diagnostics.PerformanceCounter` package, does not meet that bar. The PDH API underneath it does.
Measured 2026-12-23 in a .NET 10 WinForms app on a 32-thread Windows 11 desktop (build 26300).

## CPU

Task Manager's per-process CPU figure is a share of all logical processors:

```csharp
process.Refresh();
var cpu = process.TotalProcessorTime;
var percent = (cpu - lastCpu).TotalMilliseconds
    / (Stopwatch.GetElapsedTime(lastWall, now).TotalMilliseconds * Environment.ProcessorCount) * 100;
```

## GPU

**Task Manager's per-process GPU figure is the utilization of that process's busiest engine.** The source is
the `GPU Engine` counter set, counter `Utilization Percentage`. Its instance names begin with the owning
process id, as in `pid_1234_luid_0x0_0x1A2B_phys_0_eng_3_engtype_VideoEncode`. Take the maximum over the
process's instances.

**Avoid `PerformanceCounter` for this.** Its first `GetInstanceNames()` on the category took 2.6–2.9 s of
wall time and 2.3 s of CPU, and reading 30 engine counters took about 50 ms (about 1.7 ms each). A readout
sitting beside the CPU figure inflates that figure.

**PDH with a wildcard path** opened in 0.25–0.43 s. Each collection then took under 1 ms with no measurable
CPU, and re-expanded the wildcard, so engines the process starts using later appear on their own. Put an
underscore before the `*`, so that pid 12 does not match pid 123's engines:

```csharp
PdhOpenQueryW(null, IntPtr.Zero, out var query);
PdhAddEnglishCounterW(query, $@"\GPU Engine(pid_{pid}_*)\Utilization Percentage", IntPtr.Zero, out var counter);
PdhCollectQueryData(query);            // a rate counter's first collection only stores the baseline

// once per tick:
PdhCollectQueryData(query);
uint size = 0;
PdhGetFormattedCounterArrayW(counter, PDH_FMT_DOUBLE | PDH_FMT_NOCAP100, ref size, out _, IntPtr.Zero);
var buffer = Marshal.AllocHGlobal((int)size);
PdhGetFormattedCounterArrayW(counter, PDH_FMT_DOUBLE | PDH_FMT_NOCAP100, ref size, out var count, buffer);
// buffer holds `count` PDH_FMT_COUNTERVALUE_ITEM_W; take the max DoubleValue over items with CStatus 0 or 1
```

The flag `PDH_FMT_DOUBLE` is 0x200 and `PDH_FMT_NOCAP100` is 0x8000. Declare the item with `LayoutKind.Sequential` as
`{ IntPtr Name; { uint CStatus; double DoubleValue; } }`. Sequential layout aligns the double to 8 bytes,
which matches the native struct.

These return codes are normal operation, not failures:

| Code | From | Meaning |
|---|---|---|
| `PDH_NO_DATA` 0x800007D5 | `PdhCollectQueryData` | No instance matches yet: the process has not touched the GPU |
| `PDH_CSTATUS_INVALID_DATA` 0xC0000BBA | `PdhGetFormattedCounterArrayW` | The first collection after instances appeared; a rate needs two samples |
| `PDH_MORE_DATA` 0x800007D2 | The size query (null buffer) | Expected; `size` now holds the byte count |

Close the query with `PdhCloseQuery`. All five functions are in `pdh.dll`; use the `W` entry points with
`CharSet.Unicode`.
