# A process pool's workers outlive a parent killed by force

A service that keeps a `ProcessPoolExecutor` worker for life leaves that worker behind each time the service is
killed by force (`taskkill /F`, `Stop-Process`, `os.kill` on Windows). The worker keeps waiting for work and keeps
its memory. After one day of redeploys, a bot had left three workers of 0.9 GB each running (Windows 11, Python 3.13.5).
No cleanup in the parent can help, because a forced end runs none of it.

## End the worker from inside

Start a daemon thread in the pool's `initializer` that waits for the parent and then ends the worker:

```python
import multiprocessing, os, threading
from concurrent.futures import ProcessPoolExecutor

def _end_with_parent() -> None:
    parent = multiprocessing.parent_process()
    assert parent is not None
    parent.join()
    os._exit(0)

def _start() -> None:
    threading.Thread(target=_end_with_parent, daemon=True).start()

pool = ProcessPoolExecutor(1, initializer=_start)
```

`os._exit` is needed because `sys.exit` in a thread ends only that thread.

## Test it with an abrupt end

Run a parent script that submits one task to the pool, waits for its result and then calls `os._exit(1)`, with its
stdout on a pipe. Without the wait, the parent is gone before the worker has started, the worker fails on its own, and
the test passes with no watcher thread in place. The worker inherits the pipe, so reading it to the end finishes only
once both processes have ended:

```python
parent = subprocess.Popen([sys.executable, "parent.py"], stdout=subprocess.PIPE)
reader = threading.Thread(target=parent.stdout.read, daemon=True)
reader.start()
reader.join(10)
assert not reader.is_alive(), "the worker outlived its parent"
```

Put the time limit on the reader, because `subprocess.run(..., timeout=...)` hangs on Windows in the very case the
test is for: after the timeout it kills the parent and then reads the pipe again with no limit, so it returns only
when somebody ends the worker (measured on Python 3.13.5: a 6-second timeout had not raised after 14 seconds). A
failing run leaves its worker behind; have the parent print the worker's pid so it can be ended. A parent that exits
normally shuts its pool down, so that test passes either way.

Workers left by versions of the service from before this thread have to be ended once by hand.
