# A git worktree inside a container

A linked worktree's `.git` is a one-line file, `gitdir: <absolute path to the main repo>/.git/worktrees/<name>`, and
the main repo's `worktrees/<name>/gitdir` points back with an absolute path too. Made on Windows, both are drive-letter
paths (`D:/…`), so a container that mounts the folders under `/work` sees a `.git` file naming a path that does not
exist there, and every `git` command in it fails. A tool that diffs against a base, such as a gate's `--changed` mode,
then cannot run.

- The options `git worktree add --relative-paths` and `git worktree repair --relative-paths` write relative links,
  but only from Git 2.48. Git for Windows 2.39 refuses the option (`error: unknown option 'relative-paths'`),
  measured 2026-12-23.
- The working fix on an older Git is a second clone instead of a worktree: clone the same remote into a sibling folder
  and check the branch out there. Its `.git` is a real directory, so the mount carries it whole.
