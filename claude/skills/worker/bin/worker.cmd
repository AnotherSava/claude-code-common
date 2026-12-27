@rem `worker <slug>`: start a worker session in its own git worktree of this project; `worker --help` lists the options.
@rem The dotfiles install puts this directory on PATH; the logic is in ..\scripts\worker.py.
@python "%~dp0..\scripts\worker.py" %*
