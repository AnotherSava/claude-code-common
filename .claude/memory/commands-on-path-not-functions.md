---
name: commands-on-path-not-functions
description: Shell commands a skill provides are scripts on PATH, not ~/.bashrc functions, decided 2026-12-26 for worker; build and deploy stay functions
metadata:
  type: project
---

A shell command a skill provides is a script in that skill's `bin` directory, which the install puts on `PATH`. `dev-port` and `worker` are built this way. On 2026-12-26 the user asked whether `worker` should be a function like `!build` and `!deploy`, had the question checked with the shepherd session, and approved the `PATH` install.

**Why:** a `.cmd` file beside the script makes the command work in PowerShell and cmd too, where a `~/.bashrc` function does not exist. `claude/hooks/check-install.py` reports a missing `PATH` directory at session start, while `~/.bashrc` is outside this repo and nothing checks it.

**How to apply:** give a new command a `bin` script. `build` and `deploy` stay functions; the shepherd advised against moving them as part of this. `claude/learnings/shell-environment.md` lists the commands of both kinds.
