# Lowering a Python worker's priority on Windows

You need this when a worker process does background CPU work, such as parsing screenshots, while the main
process runs something that must finish fast. A worker at normal priority competes with the main process
for the CPU. In one measurement, a single OCR worker running beside a screen-driving loop slowed that loop
from 287 s to 407 s. With the worker set below normal, the loop took about 335 s.

## Set the priority in the pool's initializer

```python
import ctypes, os, sys
from concurrent.futures import ProcessPoolExecutor

BELOW_NORMAL_PRIORITY_CLASS = 0x4000

def _below_normal() -> None:
    if sys.platform == "win32":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.SetPriorityClass.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        if not kernel32.SetPriorityClass(kernel32.GetCurrentProcess(), BELOW_NORMAL_PRIORITY_CLASS):
            raise ctypes.WinError(ctypes.get_last_error())
    else:
        os.nice(5)

pool = ProcessPoolExecutor(1, initializer=_below_normal)
```

**Declare `restype` and `argtypes` for both calls.** If you leave them out, ctypes treats every return
value as a C `int`. `GetCurrentProcess` returns the pseudo-handle `-1`, which is pointer-sized on 64-bit
Windows. Passed back as a 32-bit int, it is no longer a valid handle, and `SetPriorityClass` fails with
`WinError 6` ("The handle is invalid").

## Run it from a file, not from stdin

Windows starts pool workers with the `spawn` method, and each worker re-imports the main module. A script
fed through stdin (`python - <<'EOF'`) has no file for the worker to import, so the pool fails. To probe the
pool by hand, write the script to a file under the project's `tmp/` and run that file.

## Use a process when the work keeps state between calls

Use a separate process, not a thread, when the library keeps per-call state on a shared object. The
RapidOCR engine is one example: it stores the flags of each call on the engine. A text-line read and a
word-box read from two threads interleave, and one of them gets the other's result type
(`TypeError: object of type 'WordInfo' has no len()`). A one-worker process gives that worker its own
engine.
