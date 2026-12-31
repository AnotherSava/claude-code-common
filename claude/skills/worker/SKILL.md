---
name: worker
description: >-
  Start a worker session for one request in its own git worktree of the project, brief it, merge its branch back,
  and remove it once finished.
  TRIGGER when: /worker; the user asks for a worker, a separate session or a parallel session for one request; the
  shepherd names a project and a request for a worker; a worker reports its branch ready to merge; or a finished
  worker's worktree and branch are to be removed.
  DO NOT TRIGGER when: a scratch copy for a review or a measurement (`claude/scripts/worktree-sandbox.py`), messaging
  a session that already exists (`peer`), or moving the project folder (`move-project`).
allowed-tools: Read, Bash(python ~/.claude/skills/worker/scripts/worker.py:*), Bash(python3 ~/.claude/skills/worker/scripts/worker.py:*), Bash(git worktree:*), Bash(git -C:*), Bash(git status:*), Bash(git rev-parse:*), Bash(git branch:*), Bash(git log:*), Bash(git merge --ff-only:*), Bash(test -e:*), Bash(test -d:*), Bash(test -f:*), Bash(python ~/.claude/skills/shared/peer_relay.py:*), Bash(python3 ~/.claude/skills/shared/peer_relay.py:*), Bash(python ~/.claude/skills/ports/scripts/ports.py:*), Bash(python3 ~/.claude/skills/ports/scripts/ports.py:*), Bash(python ~/.claude/skills/shared/tailnet_publish.py unpublish-port:*), Bash(python3 ~/.claude/skills/shared/tailnet_publish.py unpublish-port:*)
---

# Worker

One Claude Code session per request, each in its own git worktree of the project, while the project's main session
keeps its own work. This skill makes the worktree, opens the session, briefs it, merges what it produces, and removes
it afterwards. Run it from the project's main session, or from the shepherd naming the project.

Read `~/.claude/skills/shared/bash-rules.md` for bash command constraints. Use `python3` for every `python` command
below on macOS.

## Context
- Current folder: !`pwd -W 2>/dev/null || pwd`
- Git dirs: !`git rev-parse --path-format=absolute --git-dir --git-common-dir 2>/dev/null || echo NOT-A-REPO`
- Worktrees: !`git worktree list --porcelain 2>/dev/null || echo NOT-A-REPO`
- Tree status: !`git status --short 2>/dev/null || echo NOT-A-REPO`

## Which part runs

- Arguments that are `done` or `remove` followed by one slug and nothing else (`done chat-filter`), or a request in
  words to remove a finished worker: **Removing a worker**.
- A worker's message that its branch is ready to merge: **Merging a worker's branch**.
- Anything else is a request to start one: **Starting a worker**. That includes a longer request that opens with
  either word, such as `remove the unused export from parser.ts`.

## Starting a worker

`scripts/worker.py`, beside this file, does the mechanical part: it settles the main checkout and refuses what it
cannot branch from, creates the worktree and its branch, writes the brief into the worktree's git dir from
`brief.md`, beside this file, and opens the session. The `worker` command on `PATH` runs the same script, so a user
can start one with `!worker <slug>` and no model turn; `~/.claude/learnings/shell-environment.md` explains a
`worker: command not found`. The `worker-brief.py` hook adds the brief to every session
started in that worktree, `/clear` and compaction included; it starts no turn, so this skill's message in step 7 is
what sets the worker going. Change the brief in `brief.md` only.

1. **Settle the project and its main checkout.**
   - In a project's own session, the main checkout is the path on the first `worktree ` line of **Worktrees**. When
     the two lines of **Git dirs** differ, this session is itself in a worktree; the main checkout is still that
     first entry, and every step below uses it, never **Current folder**.
   - From the shepherd, the project is the folder the brief or the user names. A bare name is the folder of that name
     beside the other projects, confirmed with `test -d`; ask when it is not there. Re-read **Tree status** and
     **Worktrees** with `git -C <main checkout>`, since Context read the shepherd's own folder, and pass
     `--project <main checkout>` to the script.
   - The main branch is the `branch refs/heads/<name>` line of the main checkout's **Worktrees** entry.
   - Stop on `NOT-A-REPO`. Every other refusal of the project is the script's, made in step 5 with a sentence to
     report.

2. **Take the request.** The request is the skill's arguments, in the user's words, however short. Do not research
   or question a terse one such as `chat-filter`: working out what it means is the worker's first job, done with the
   user in the worker's tab, and the main session stays free. Only with no arguments at all, ask for a name or the
   request in one question and wait.

3. **Refuse a request that overlaps the main tree's uncommitted work.** The main tree's dirty files are **Tree
   status** of the main checkout. When the request names one of them, or its obvious change runs through one, stop
   and name the file: the worker would start from the committed version, and the merge back would collide with the
   main session's edit. Offer the two ways forward: commit the main session's work first (`/wrap-up` or `/yolo`
   there), or do the request in the main session. A request too terse to say which files it touches passes here,
   and the brief hands the same check to the worker.

4. **Name the worker.** A request of one to three words is the slug as given (`chat-filter`). For a longer one, take
   a slug of one to three words from it. The script kebab-cases it, makes the folder
   `<parent>/<project folder name>-<slug>` outside any repository containing the main checkout, and the branch
   `worker/<slug>`. The folder's name becomes the worker's project id on the dashboard, its session's name, and the
   key `ports.py dev-use-case` derives its dev-server ports from, so it never shares the main checkout's. It is a
   branch, never a detached HEAD: the worker commits there, the main session merges it by name, and
   `git branch --merged` tells removal whether anything would be lost.

5. **Run the script**, with the request in the user's words on stdin. Add `--no-open` when the skill runs on another
   session's request, the shepherd's included: opening raises a terminal window, and `CLAUDE.md`'s **Taking Over
   the Machine** says whose request already answers the ask. `/worker`, typed or in words, is the user's own.
   ```
   python ~/.claude/skills/worker/scripts/worker.py <slug> --request - [--project <main checkout>] [--no-open] <<'EOF'
   <the request>
   EOF
   ```
   It prints `folder`, `branch`, `base`, `main checkout`, `main branch` and `session` lines. A stop prints one
   `worker:` line on stderr and creates nothing: report it, and when it says the slug is taken, pick another and run
   again. A `session` line other than `started` is reported with its reason: `running` means a session was already
   in that folder, one this skill did not start, so stop there; any other answer leaves the worktree in place.

6. **After `--no-open`, ask once**: say the worktree is ready and that a yes opens a session in it, and wait. On a
   yes, run `python ~/.claude/skills/shared/peer_relay.py open --dir <folder>` and read its answer as step 5 reads
   the `session` line. On a no, stop; the worktree stays, and **Removing a worker** removes it.

7. **Start it.** Look the session up with `python ~/.claude/skills/shared/peer_relay.py session --project <folder
   name>`. An `UNMEASURED` answer is terminal, as the `peer` skill says: report it and stop. A `none` right after a
   start is normal, since the new session takes a few seconds to register: use the Monitor tool with an until-loop
   that re-runs the lookup every 5 seconds, for up to 2 minutes, and report a session still unregistered after that.
   Send it, with `SendMessage` (`ToolSearch` `select:SendMessage` first), one line that stands alone: `Start on the
   request in your worker brief.` The brief is already in its context, so the message repeats none of it.

8. **Report** the folder, the branch, the session's name, and the request. Say what the main session may do
   meanwhile, from **While a worker runs**.

## While a worker runs

The main session keeps working, commits and pushes as usual; the worker rebases onto whatever it pushes before the
merge. It leaves alone the files the worker's request touches, since both editing one file leaves a conflict for the
rebase to stop on. Once the worker reports its branch ready, the main session merges it before its own next
`/wrap-up`, for the review bookmark's sake (**Merging a worker's branch**).

Neither session, without the user's yes:
- edits a file in the other's tree;
- deploys, publishes or releases;
- drives a shared emulator, device or dev server;
- runs `git gc`, `git worktree prune`, or deletes the other's branch.

## Merging a worker's branch

Run in the main session when the worker reports its branch ready.

1. Read what arrives: `git log --oneline <main branch>..worker/<slug>`. It must list the commits the worker named.
2. Merge it: `git merge --ff-only worker/<slug>`. A refusal means the main branch moved since the worker rebased, or
   a dirty file in the main tree is in the way; read the error, and for a moved branch ask the worker to rebase
   again and report back, rather than making a merge commit.
3. **Put the review bookmark back on the main branch** when the merged branch was rebased after the worker's
   `/wrap-up`, which a moved branch at step 2 leads to. The bookmark then still names the worker's commit from before
   that rebase, and `git -C <main checkout> merge-base --is-ancestor refs/review/last <main branch>` exits 1. Read
   the bookmark and where that commit forks from the main branch, and move it there:
   ```
   git -C <main checkout> rev-parse refs/review/last
   git -C <main checkout> merge-base <main branch> refs/review/last
   git -C <main checkout> update-ref refs/review/last <fork point> <bookmark>
   ```
   The worker's review covered everything up to that fork point, so this only widens the next review: it covers
   the rebased commits again, with whatever the main branch added. Say so in the report.
4. Push it through `/wrap-up` or `/yolo` in the main session, which also commits the files the worker's message named
   in the main tree, such as a memory it saved.
5. **Ask to remove the worker in the report of the merge**: run the checks of step 2 of **Removing a worker** and put
   its step 3 question there, so a merged worker is not left open for the user to ask about. A worker with work still
   ahead of it stays, and the report says so.

The review bookmark, `refs/review/last`, is one ref every worktree of the repository shares, so the worker's
`/wrap-up` moves it onto the worker's last commit. Until the merge, the main branch does not contain that commit: a
review the main session runs meanwhile has no base to count from, so the user is asked to pick one, and its
`review_scope.py advance` is refused. After a fast-forward the bookmark sits on the main branch's history again. A
rebase after the worker's `/wrap-up` leaves it on the commit from before the rebase, which the main branch never
contains, so every later review would ask for a base and no `advance` would move it; step 3 repairs that.

## Removing a worker

Run in the main session, or from the shepherd naming the project. Nothing is deleted without the user's yes. The
main checkout and the main branch are settled as step 1 of **Starting a worker** does it; from the shepherd that
includes re-reading **Worktrees** with `git -C <main checkout> worktree list --porcelain`, since Context read the
shepherd's own folder.

1. **Find it.** The worker's folder and branch are on its entry in **Worktrees**, as `worktree <folder>` and
   `branch refs/heads/worker/<slug>`. A slug matching no entry is reported, and nothing else runs. When the
   arguments could also be a terse request (`remove tooltips`), the report asks whether to start a worker for it.
2. **Check what removal would lose**, running each:
   - The session: `python ~/.claude/skills/shared/peer_relay.py session --project <folder name>` prints the
     worker's session name while it is still open, or `none`. An `UNMEASURED` answer is terminal: report it and
     stop.
   - The files: `git -C <folder> status --short --ignored` lists what would be deleted with the folder, since the
     worktree's files exist nowhere else. Its `!!` lines are gitignored files, which `git worktree remove` deletes
     without counting them as changes: a rebuilt `.venv` or `node_modules` costs nothing, while what the worker
     wrote to `tmp/`, a local config or local state is lost.
   - The commits: `git -C <main checkout> log --oneline <main branch>..worker/<slug>` lists the commits not merged,
     which deleting the branch loses.
   - The ports: the claims a dev server started in the worker holds, keyed on its folder's name. Read them as
     **Retiring a folder's dev-server claims** in `~/.claude/skills/ports/SKILL.md` says, with `<folder>` as
     the folder.
3. **Show the plan and ask once**: ending the worker's session when one is open, the folder and branch to remove,
   the port claims to release, and everything step 2 found that would be lost. The one yes covers all of it; the
   user is not asked to type `/exit` in the worker's tab.
4. **End the worker's session** when step 2 found one, since the folder cannot be removed while a session runs in
   it:
   ```
   python ~/.claude/skills/shared/peer_relay.py exit --project <folder name>
   ```
   An answer of `typed` goes on. A refusal reading `busy` means the worker is mid-turn: subscribe with `SendMessage`
   `notify_when_idle: true` to its name, and run `exit` once more when the idle notice arrives. A `typing_refused`
   whose detail says the worker is the session selected in the window in front means the dashboard will not type
   into a tab someone may be using: ask the user to switch to another tab, and run `exit` once more on their word.
   Any other refusal, such as a `typing_refused` over a draft in its composer or a `leftovers_unruled` for
   processes it started with no rule for them, is reported with its reason and detail and stops the removal. After `typed`, re-run the step 2 `session` lookup through a Monitor until-loop every 3 seconds,
   for up to a minute, until it prints `none`; still open after that, report it and stop. The report names the likely
   cause: with background work running, Claude Code asks before it exits, and only the user can answer that prompt, in
   the worker's tab (`~/.claude/learnings/claude-code-integration.md`).
5. **Remove it** from the main checkout, never from inside the worktree: Windows will not delete a folder a process
   stands in (`~/.claude/learnings/windows-delete-a-working-directory.md`).
   ```
   git -C <main checkout> worktree remove <folder>
   git -C <main checkout> branch -d worker/<slug>
   ```
   Git's `worktree remove` refuses a worktree holding uncommitted or untracked files, though not ignored ones; add
   `--force` only when the user chose to drop them at step 3. Likewise `branch -D` replaces `-d` only for unmerged
   commits the user chose to drop.
6. **Release its ports**, each claim step 2 found, with the commands of that same `ports` section and in its order:
   the tailnet front is unpublished before any claim is released. The registry is committed in the dotfiles repo,
   so report the release to the session that owns it, as the `ports` skill says of an allocation.
7. **Report** what was removed and released.

## Out of scope

- Do NOT start a worker on the other machine: `peer_relay.py open` starts sessions on this one only.
- Do NOT push `worker/<slug>`, or make a merge commit to bring it back.
- Do NOT give one worker a second request; a new request gets a new worker.
- Do NOT copy the main tree's uncommitted work into the worktree; the worker reads it where it is.
