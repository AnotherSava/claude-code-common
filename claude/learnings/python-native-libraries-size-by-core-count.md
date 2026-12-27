# Native libraries under Python size themselves by the core count

numpy and onnxruntime size their thread pools by the core count by default. On a machine with many cores, that costs
memory in every process and makes parallel processes slow each other. Measured on Windows 11 with 24 physical and 32
logical cores, Python 3.13.

## numpy reserves about 32 MB per thread on import

The OpenBLAS that ships in numpy's Windows wheel starts one thread per logical core, up to the `MAX_THREADS` it was
built with, and reserves a buffer for each as it loads. That limit is 24 in the numpy 2.5.5 wheel, and
`numpy.show_config()` prints it. `import numpy` alone took a process from 7 MB to 757 MB of private commit, with 29 MB
of it in RAM. With 8 threads it took 242 MB, and with one 17 MB.

Task Manager's default memory column shows RAM in use, so it hides the reservation. It still counts against the
system's commit limit. Read it as `PrivatePageCount` in `Win32_Process`, or as `memory_info().private` in psutil.

Set the variable before the first `import numpy` in the process. A package's `__init__.py` works, provided nothing
imports numpy before the package:

```python
import os

os.environ["OPENBLAS_NUM_THREADS"] = "1"
```

Child processes inherit it. Keep the default in a program that spends its time in large matrix products or
factorizations, because those are what the threads speed up; elementwise work does not use them.

## onnxruntime's default threads fight across processes

A session's intra-op pool defaults to one thread per physical core. A test suite reading text with RapidOCR took longer split over
three processes than in one, until each session was capped at 8 threads:

```python
RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads": 8})
```

With onnxruntime alone, set `SessionOptions.intra_op_num_threads`. Cap it before judging whether splitting work over
processes helps. The cap is for several processes at once: in a single process, one thread per call made reading far
slower (`game-screenshot-text-recognition.md`).
