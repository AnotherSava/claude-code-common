# A Python venv for a git worktree, without reinstalling

A linked worktree has no `.venv` of its own (it is gitignored), so a project's commit gate that runs `.venv/Scripts/python.exe` fails there before it reaches ruff or the tests. Reinstalling the requirements costs minutes and, for a project carrying OpenCV and an OCR runtime, about a gigabyte. Pointing a link at the main checkout's `.venv` needs an elevated shell on Windows: the Bash hook `windows-link-guard.py` blocks `mklink /J` from a non-elevated shell, since Windows can refuse to follow a link a non-administrator made (`git-bash-windows-symlinks.md`).

Make a bare venv from the same base interpreter, and hand it the main venv's packages through a `.pth` file:

```bash
# The base interpreter the main venv was built from:
BASE="$(/path/to/main/.venv/Scripts/python.exe <<'EOF'
import sys
print(sys.base_prefix)
EOF
)"
"$BASE/python.exe" -m venv --without-pip .venv
printf '%s\n' '/path/to/main/.venv/Lib/site-packages' > .venv/Lib/site-packages/main-venv.pth
.venv/Scripts/python.exe -m ruff --version && .venv/Scripts/python.exe -m pytest --version
```

Python's `site` module appends every line of a `.pth` file in site-packages to `sys.path`, so imports resolve from the main venv. Anything run as `python -m <module>` works, `ruff` included. The main venv's console-script `.exe` wrappers do not come along, so a gate calling `ruff` or `pytest` bare would need `-m` instead.

The base interpreter must be the main venv's: compiled extensions are built for that Python's ABI. Measured 2026-12-23 on Windows 11 with Python 3.13: ruff, pytest, `cv2` and `rapidocr` all loaded, and nothing needed elevation.
