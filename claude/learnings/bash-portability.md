# Bash Portability

The user runs committed shell scripts on both Windows (Git Bash, modern
bash 4/5) and macOS (system `/bin/bash`, version 3.2.57). Scripts in
shared repos should avoid bash 4+ features so they work on both.

## Why macOS bash is stuck at 3.2

Apple has not shipped a newer system bash since 2007 (license change to
GPLv3). `#!/usr/bin/env bash` resolves to `/bin/bash` unless Homebrew's
`bash` (in `/opt/homebrew/bin` or `/usr/local/bin`) is earlier on PATH.
Default Macs do not have Homebrew bash, so portable code is the safe bet.

## Bash 4+ features to avoid (with portable alternatives)

| Avoid | Portable replacement |
|---|---|
| `mapfile -t arr < <(cmd)` | `arr=(); while IFS= read -r line; do arr+=("$line"); done < <(cmd)` |
| `readarray` (alias for mapfile) | Same as above |
| `declare -A assoc` | Use parallel arrays, or `eval` tricks, or just don't |
| `${var,,}` / `${var^^}` (case) | `tr '[:upper:]' '[:lower:]'` / `'[:lower:]' '[:upper:]'` |
| `&>>` append both streams | `>>file 2>&1` |
| `[[ $a == $b ]]` (still works in 3.2) | Fine — bash 3.2 has `[[` |

## Detection

`bash --version` reports the version. On a stock Mac you'll see
`GNU bash, version 3.2.57(1)-release`. Git Bash on Windows reports 4.x
or 5.x.

## When this matters

Only for `.sh` files committed to a shared repo. Ad-hoc commands in the
Bash tool inherit whatever shell the harness picked — usually fine, but
if a command fails with `command not found: mapfile` (or similar
bash-4-only feature), suspect bash 3.2 and rewrite portably.

## Process spawns are ~100× more expensive on Windows — never fork per line

Forking a process costs ~1ms on Linux/macOS and **~100–200ms in Git Bash on Windows**. A loop body
that shells out therefore scales catastrophically: a `$(printf … | tr …)` used to trim whitespace,
run over a 28-line file for each of 4 items, turned a script that should take milliseconds into a
**30-second stall** — long enough to blow a Claude Code skill's two-minute context-probe budget and
kill skill loading outright. The same script measured 263ms once the forks were removed.

Do the work with parameter expansion, which is builtin and free:

```bash
line=${line%%#*}                          # strip a trailing comment
line=${line#"${line%%[![:space:]]*}"}     # ltrim
line=${line%"${line##*[![:space:]]}"}     # rtrim
```

Read each file **once** into a variable rather than re-reading it per item, and test membership with
a `case` glob over a newline-delimited string instead of calling `grep` per candidate:

```bash
case $declared in *$'\n'"$name"$'\n'*) continue ;; esac
```

The rule of thumb: inside any loop, treat `$( )`, pipes, `grep`, `sed`, `tr`, `cut`, and `awk` as
expensive. One invocation over the whole input is fine; one per line is not. This bites hardest in
scripts a skill runs synchronously, where the cost lands in the user's latency rather than in a
background job.

## bash vs zsh — the Bash tool is not the shell your script will run in

On macOS the Bash tool runs **zsh**, while committed scripts, CI `run:` blocks and
`#!/bin/bash` files run **bash**. Testing a snippet in the tool and shipping it is how
shell bugs get through in both directions.

**zsh does not word-split unquoted parameter expansions.** This is the big one, and it
silently changes meaning rather than erroring:

```sh
P="--project foo"
cmd $P          # bash: two args.  zsh: ONE arg "--project foo" -> "unknown flag"
for h in $list  # bash: iterates lines.  zsh: ONE iteration with the whole blob
```

Symptoms are misleading: the zsh version of the flag case fails with a flag-parsing
error from the tool being called, and the loop case silently "finds" everything missing.
Write `${=P}` in zsh, or better, don't rely on splitting at all — quote properly and
iterate with `while IFS= read -r`.

**Inside a measurement harness this is worse than confusing — the parse error becomes a
data point.** A probe shaped `run() { tool $flags; echo "exit=$?"; }` records the
*shell's* failure to pass the flags as though it were the tool's answer, so a results
table fills with clean-looking false negatives. Measured 2026-09-14: a harness probing
which `cargo check` flag sets catch a warning reported `exit=1, 0 errors` for every row,
which reads exactly like "this flag set is blind" — the real cause was `--lib --tests`
arriving as one argument. Pass flags as real positional arguments (`probe --lib --tests`
with `"$@"`), and treat a row whose exit code is not one the tool documents as a broken
probe rather than a finding.

**With `grep` the same bug produces a clean result rather than an error**, which is the
worst place for it to land: a security or confidentiality scan. `grep -rl pattern $FILES`
in zsh hands grep one argument — every path concatenated — so grep reports `No such file
or directory` on **stderr** and matches nothing. Suppress stderr, as a scan looping over
many patterns naturally does, and the whole run prints a confident sequence of zeroes.
Measured 2026-09-15: three consecutive passes over 170 files reported no findings while
reading nothing, and a `2>/dev/null` on the same line hid the only evidence.

The general defence is not a better pattern. **Grep for a string you have already
confirmed is present, and require a non-zero count before believing any absence** — a
positive control costs one line and is the only thing that distinguishes "clean" from
"never read a byte". `xargs -a <file>` is the same trap wearing a different hat: it is a
GNU extension, BSD `xargs` on macOS rejects it outright, and the error goes to the same
suppressed stderr.

**`${PIPESTATUS[0]}` expands to nothing in zsh**, so the one construction that recovers a
command's exit status from inside a pipeline reports it as blank rather than as a number.
zsh spells the array `pipestatus`, lower case and 1-indexed, so bash's `${PIPESTATUS[0]}`
is zsh's `$pipestatus[1]` — and naming bash's array under zsh is not an error, just an
unset parameter:

```sh
cmd 2>&1 | tail -3; echo "exit: ${PIPESTATUS[0]}"   # bash: "exit: 2".  zsh: "exit: "
```

Same shape as the zsh word-splitting cases: the line runs, prints something, and the
something is empty where a number would have been read. Reach for neither spelling —
redirect to a file, read `$?` on its own line, then print the file:

```sh
cmd > /tmp/out.txt 2>&1; echo "exit: $?"; tail -3 /tmp/out.txt
```

Portable to bash, zsh and `sh`, and it keeps the status beside the command that produced
it rather than behind an array whose name depends on the shell.

The redirect buys a second thing on a long-running command: the file fills as the command
writes, so its output is readable while it still runs. A pipe into `tail` or `head` withholds
every line until the command exits — so a command the harness moves to the background has an
empty output file for as long as it runs, and a 240-second wait on one taught nothing.

**zsh has special INTEGER parameters that bash leaves free, and assigning a string to one
is an arithmetic error.** `GID`, `UID`, `EUID`, `PPID` and friends are typed, so a
plain-looking assignment fails — and the message names the *value* rather than the
variable, which sends you off to inspect the data:

```sh
GID=$(cat id.txt)     # zsh: "bad math expression: operator expected at `a98ac0b71e...'"
                      # bash: fine, GID is an ordinary variable
```

Measured 2026-09-20: capturing a MongoDB ObjectId into `GID` failed three times while the
file was checked with `od -c` and proved clean — the hex was never the problem. `GID` and
`UID` are the two that turn up naturally in scripts, and a hex value is the cruel case,
because one of all digits assigns without complaint and only an id containing a letter
fails.

Pick a name the shell does not own. Lower case is the reliable habit: the typed parameters
are all upper case, and lower case is the convention for script-local variables anyway.

**Unquoted `[...]` in a path is a glob, and in zsh it is fatal or silent depending on
where it lands.** This bites hardest on Next.js dynamic routes, whose directory names
are literally bracketed:

```sh
git diff --stat -- web/src/app/events/[slug]/page.tsx   # matches NOTHING
npx vitest run src/app/events/[id]/page.test.ts         # "no matches found"
```

`[slug]` is a character class matching one of `s`, `l`, `u`, `g` — so the path is not the
path you typed. Two different failures follow, and neither says "your glob was wrong":

- Passed to a tool that takes a **pathspec** (`git diff`, `git add`, `git log`), the
  non-matching pattern reaches git, matches no tracked file, and the command **succeeds
  with empty output**. A `--shortstat` reports nothing changed and a plan built on it
  silently omits the file.
- Used where zsh must expand it first, zsh's `nomatch` aborts the whole command with
  `no matches found:` — where bash would have passed the pattern through untouched.

Quote the path (`'…/[slug]/page.tsx'`) or escape the brackets. Worth a habit: any path
with `[`, `?` or `*` in it gets single-quoted, even when it looks literal.

**An option's value is a glob position too, and the single-quote-every-glob-character
habit does not watch it.** That habit is phrased about paths, so a pattern written into a
flag reads as configuration rather than as something the shell will touch:

```sh
grep -rn PATTERN --include=*.rs src/   # zsh: "no matches found: --include=*.rs"
```

zsh expands `--include=*.rs` against the *current* directory, and finding no `.rs` file
there it aborts before grep runs at all — so the search never happens, and the message
names the flag rather than any file. bash passes the word through untouched, which is how
such a line survives in a README and then fails on one machine. Quote the value
(`--include='*.rs'`), and read a `no matches found:` that names a word starting with `--`
as this, not as a missing file. Measured 2026-10-01 against a Rust tree.

**A colon after a parameter starts a zsh history modifier**, so `"$rev:$path"` — the shape
of every git rev spec — expands to a different string. bash passes the colon through:

```sh
REV=HEAD
"$REV:config/x"     # bash: HEAD:config/x   zsh: /usr/bin/HEADonfig/x
"$REV:tests/x"      # bash: HEAD:tests/x    zsh: HEADests/x
"${REV}:config/x"   # both: HEAD:config/x
```

The modifier is the path's first letter, so the directory you name decides whether the line
works. Measured 2026-09-29 on zsh 5.9 with `REV=HEAD`:

| first segment | modifier | zsh produces |
| --- | --- | --- |
| `config/` | `:c` command path | `/usr/bin/HEADonfig/x` |
| `app/`, `assets/` | `:a` absolute path | cwd + `/HEADpp/x` |
| `hooks/` | `:h` dirname | `.ooks/x` |
| `lib/` | `:l` lowercase | `headib/x` |
| `tests/` | `:t` basename | `HEADests/x` |
| `utils/` | `:u` uppercase | `HEADtils/x` |
| `e2e/` | `:e` extension | `2e/x` |
| `src/`, `scripts/` | `:s` substitute | `bad substitution` |
| `docs/`, `README.md` | none | the string you typed |

Only `:s` errors. The rest yield a rev spec naming nothing, so `git cat-file -p` writes
`Not a valid object name` to stderr and exits non-zero — and a pipeline reports its *last*
command's status, so whatever reads the output fails on empty input and that failure is what
`&&` and `||` see. A key-rotation check written this way reported that a file would not
decrypt under a key that opens it; the sweep which contradicted it happened to spell `HEAD:`
literally, with no parameter before the colon.

Brace the parameter in every rev spec — `"${REV}:${F}"` — or run the block under bash.

**A word starting with `=` is a command lookup in zsh**, so the separator lines people put
between probe outputs break the whole chain. zsh's `EQUALS` option expands `=name` to the path
of command `name`, and that means `echo ===` asks for a command called `==`:

```sh
a; echo ===; b    # bash: prints "===".  zsh: "(eval):1: == not found", exit 1, and b never runs
echo '==='        # both: prints "==="
echo ---          # both: no expansion
```

The failure looks like one of the probes failing, and with `;` chains the commands after it
are skipped too. Measured twice on the Bash tool's zsh: on 2026-10-10 a
`sed -n …; echo ======; sed -n …` printed only the first `sed` and exited 1, and on 2026-10-21 a
five-probe chain ran only its first probe. Quote the separator, or use one that does not start
with `=`.

**`case … ) ;;` inside `$( … )` is a parse error in bash** (not in zsh):

```sh
# zsh: fine.  bash: "syntax error near unexpected token `;;'"
missing=$(for h in $list; do case "$s" in *"$h"*) ;; *) echo "$h";; esac; done)
```

Portable rewrite — no `case`, no word-splitting, works in bash, zsh and dash:

```sh
missing=$(printf '%s\n' "$list" | while IFS= read -r h; do
  [ -n "$h" ] || continue
  printf '%s' "$s" | grep -qF -- "$h" || echo "$h"
done)
```

**It is also bash-version-dependent, which is the nastier form.** Measured 2026-09-06: the same
construct is a parse error under macOS's `/bin/bash` 3.2.57 while a script containing it ran fine
on Git Bash (4.x/5.x), where it was written and tested. So this is not only a zsh-vs-bash
difference — a script can be authored, exercised and reviewed on Windows and still be dead on
arrival on every Mac. And because it is a *parse* error, it fires even when the offending line is
inside a branch that machine never takes:

```sh
if command -v transcrypt >/dev/null 2>&1; then
    DIR=$(dirname "$(command -v transcrypt)")     # the branch actually taken
else
    DIR=$(for d in …; do case … esac; done)       # never runs, still kills the script
fi
```

The fix is usually to lift the loop out of the substitution and assign in it directly, which is
clearer anyway:

```sh
DIR=
for d in "$HOME/.local/bin" "$HOME/bin" /usr/local/bin; do
    case ":$PATH:" in
        *":$d:"*) if [ -d "$d" ]; then DIR=$d; break; fi ;;
    esac
done
```

**Verify with the target shell, not the tool.** `bash -n file` / `sh -n file` catch parse
errors, and running the script under each shell catches the splitting differences. Note
`bash -n` on an *empty* file also passes — if extraction produced nothing, the check is
vacuous, so assert the file is non-empty first. For anything shared between these two machines,
`/bin/bash -n` on the Mac is the binding check: it is the oldest bash in the fleet, so it rejects
things every other shell accepts.

## A failed `$( )` yields empty, and writing that empty is the real damage

The mirror image of the `exit` inside `$( )` section, and worse when the destination is configuration. A script that
dies on a *parse* error prints to stderr and substitutes to the empty string, so the obvious one-liner
writes emptiness into the very key it was installing:

```sh
git config --local transcrypt.openssl-path "$(.../ensure-openssl-shim.sh)"
# script fails to parse -> $( ) is ""  ->  the key is now set to ""  ->  every crypt filter dies
```

That is not hypothetical: it happened here, and transcrypt's `clean`/`smudge`/`textconv` read that key
with **no** fallback, so an empty value breaks every encrypted file in the repo. The error text scrolls
past above the assignment and looks like it belongs to the script rather than to the config write.

Capture first, check, then write — and prefer a guard that names what went wrong:

```sh
SHIM=$(.../ensure-openssl-shim.sh) || { echo "shim generator failed"; exit 1; }
[ -n "$SHIM" ] || { echo "shim generator produced no path"; exit 1; }
git config --local transcrypt.openssl-path "$SHIM"
```

Both arms are needed: `||` catches a non-zero exit, and the `-n` test catches a script that exits 0
having printed nothing. When the target is config that something else depends on, read the current
value back afterwards rather than trusting the write.

## `exit` inside `$( )` ends the subshell, not the script

A validation helper written the obvious way silently does nothing:

```bash
need() { local v; v="$(getval "$1")"; [ -n "$v" ] || { echo "ERROR: $1 missing"; exit 1; }; printf '%s' "$v"; }
HOST="$(need SSH_HOST)"     # missing -> HOST holds the ERROR TEXT, script continues
```

Command substitution runs in a subshell, so `exit` terminates *that*, and the error message becomes the
variable's value. The script then proceeds with a host of `ERROR: SSH_HOST missing` — worse than crashing,
because the failure surfaces somewhere unrelated. `set -e` does not help: the substitution's non-zero status is
consumed by the assignment.

Read first, validate after, in the parent shell — and collect every problem rather than dying on the first:

```bash
HOST="$(getval SSH_HOST)"; REPO="$(getval REMOTE_REPO)"
MISSING=""
for k in HOST REPO; do [ -n "${!k}" ] || MISSING="$MISSING $k"; done
[ -n "$MISSING" ] && { echo "ERROR: missing:$MISSING"; exit 1; }
```

`${!k}` is the indirect expansion — bash-only, fine in a `#!/bin/bash` script, not in POSIX `sh`.

The same trap applies to `return` in a function called from a substitution, and to `exit` inside a pipeline
segment (`cmd | while read …; do exit 1; done` exits the subshell the loop runs in).

## A prefix assignment is not an assignment — `source`ing a "config" of commands silently loads nothing

`VAR=value command` is a **prefix assignment**: it runs `command` with `VAR` in *that command's* environment
only. The calling shell's `VAR` is untouched — not set to `value`, not cleared. So a config file whose lines
look like assignments but carry unquoted multi-word values does nothing useful when sourced:

```bash
$ printf 'BUILD_SERVICES=app migrate\n' > probe.env
$ bash -c 'BUILD_SERVICES=PRESET; source probe.env; echo "[$BUILD_SERVICES]"'
probe.env: line 1: migrate: command not found
[PRESET]
```

Two things make this nastier than a plain error. The variable keeps a *stale* value, so downstream code runs on
whatever was there before rather than failing; and the only hint is a `command not found` for a word that was
never meant to be a command, which reads like a missing dependency rather than a parse problem.

**It then fails two different ways depending on `set -e`, and each one hides something different.** Corrected
2026-09-01: an earlier version of this section said errexit "does not fire", reasoning that the failed command is
the last statement of its line so the shell carries on. That reasoning is backwards — the line's exit status *is*
the failed command's, which is precisely what errexit acts on. It fires.

```bash
$ bash -c 'source probe.env; echo "returned: $?"'
probe.env: line 1: migrate: command not found
returned: 0                      # ← reports SUCCESS; the failure is swallowed, not merely unreported

$ bash -c 'set -e; source probe.env; echo "still running"'
probe.env: line 1: migrate: command not found
                                 # ← never prints; the shell is gone, exit 127
```

Without `set -e` the source returns **0**, because a sourced file returns the status of its LAST line — so a bad
line anywhere but the end is swallowed whole, and `if source config; then` is satisfied by a file that loaded
nothing. With `set -e` the sourcing shell aborts on the spot at exit 127, and every key *below* the offending line
is never assigned while the ones above it are — a dead script plus a half-populated environment. Assume the
second when auditing: `set -e` is standard in anything that is not a throwaway, and it is the mode where the
damage reaches keys that have nothing to do with the bad line.

Both hold for the prefix assignment inline in a script, not just sourced from one. Neither is version-specific:
measured on bash 3.2.57 (macOS system bash) and on `/bin/sh`.

The same line is *fine* when read rather than executed. If a file is a data table for a program that parses it
(`grep '^KEY=' file | cut -d= -f2-`), its values can legitimately be unquoted commands, spaces and all — the
mistake is assuming that anything shaped like `KEY=value` is safe to `source`. Say so in the file itself, and
make any worked example in its header print a key that actually exists; an example quoting a key that was later
removed demonstrates nothing and hides the contradiction.

**Where the value's tail is a real executable, sourcing does not fail — it RUNS it.** The `BUILD_SERVICES=app migrate` probe is benign
only because `migrate` is on nobody's PATH. `DEV_CMD=bash ../scripts/dev.sh` parses the same way, so sourcing
assigns `bash` to `DEV_CMD` for the duration of `../scripts/dev.sh` and then executes that script — starting a
dev server as a side effect of a file you meant only to read, while `DEV_CMD` still ends up unchanged. Measured
with a stand-in that only echoes:

```bash
$ printf 'DEV_CMD=bash ../fake.sh\n' > sub/probe.env      # fake.sh echoes a marker
$ bash -c 'cd sub; DEV_CMD=PRESET; source probe.env; echo "[$DEV_CMD]"'
EXECUTED-BY-SOURCE
[PRESET]
```

So the hazard is not uniform across a family of look-alike config files: whether sourcing one is a confusing
no-op or an accidental launch depends on which values happen to name binaries. Audit the whole set, not just the
file that raised the question. Note too that the path is resolved against the *caller's* cwd, so the same file is
inert from one directory and live from another — which is exactly the kind of difference that makes it
reproduce for one person and not the next.

Measured 2026-08-30, bash 3.2 (macOS).

## Git-Bash-on-Windows traps when handing text to a Windows-native program

**A quoted heredoc still loses backslashes on the way into Python.** Writing a script inline with
`python <<'PYEOF' … PYEOF` looks like it should pass the body through verbatim, but doubled backslashes
arrive collapsed. A regex character class is where this bites, because the damage is syntactically
valid right up until it isn't:

```python
re.compile(r'[^:@/\s"\\]+')   # authored
re.compile(r'[^:@/\s"\]+')    # received -> the \] escapes the bracket
# re.PatternError: unterminated character set at position 0
```

The error names position 0, the `[` that opens the class, and the class you wrote is closed, so it reads as a
typo you cannot find. Same failure invoking PowerShell: `"$env:USERDOMAIN\$env:USERNAME"` arrives
without its separator and account lookups fail with `No mapping between account names and security IDs
was done`.

The collapse can also kill the whole command before anything runs. A body holding a quoted backslash
— `'\\'` in a Rust char literal, `['\\r', '\\n']` in Python — arrives as `'\'`, an escaped quote
that leaves the rest of the command unbalanced, and bash refuses it with `unexpected EOF while looking
for matching `''`. Nothing executes, so a multi-file write in that heredoc writes none of its files.

Fix: write the script to a real file with the Write tool and run it (`python script.py`,
`powershell -File script.ps1`). Reserve heredocs for bodies with no backslashes.

A single-quoted argument loses them too. `python script.py 'uds:\\.\pipe\LOCAL\cc-msg-…'` reached `sys.argv` as `'uds:\.\pipe…'`, with and without `MSYS_NO_PATHCONV=1` (measured 2026-11-28), so an exact compare against a stored `\\.\pipe\…` path never matched. Compare on a part the fold cannot touch, such as the last path component, or build the backslashes in the script with `chr(92)`.

**`/tmp` is not the same directory for bash and for a Windows-native interpreter.** MSYS maps `/tmp`
into the user's temp dir; Python on Windows resolves `/tmp` against the *current drive*, so a file bash
wrote to `/tmp/x` is looked for at `D:\tmp\x` and reported missing:

```
FileNotFoundError: [Errno 2] No such file or directory: '/tmp/captest/vault/index.json'
```

Both halves succeed individually, which makes it read as the writer having failed rather than the
reader looking elsewhere. Translate with `pwd -W` (or `cygpath -w`) before handing a path across, or
keep scratch files inside the project on an explicit path.

**An argument that starts with `/` gets rewritten into a Windows path, even when it is not a path.**
MSYS converts every argument that looks like a POSIX path before it reaches a Windows-native program.
So a label such as a skill name arrives as a path under the Git install directory:

```
python script.py --caller /yolo    # sys.argv: 'C:/Program Files/Git/yolo'
```

Nothing fails. The value is simply wrong wherever it is printed or compared. `MSYS_NO_PATHCONV=1` on
the command stops the rewrite, but it stops all of it, and child processes inherit the variable. A real
path such as `~/.claude/x` then reaches Python as `/c/Users/<name>/.claude/x`, which does not exist on
Windows. That breaks every path handed on by a gate script the program spawns. The fix that holds is to
pass the value without its leading slash and let the program add it back.

## A Bash tool command over about 7,700 characters is cut short

A command that is merely long fails with the same ``unexpected EOF while looking for matching`` that a collapsed
backslash gives. Measured 2026-11-14 with plain `cat <<'EOF' | wc -c` commands whose bodies held no backslash and no
quote: those of 5,303 and 6,535 characters ran, and those of 7,767 and 10,789 failed with it. Two real scripts of
8,201 and 9,759 characters failed the same way that day. One was `cat > patch.py <<'PATCH'`, so a heredoc that only
writes the script to a file is refused just the same. Both ran once the Write tool had put them in a file.

Git Bash started by a native Windows process, as the Bash tool starts it, runs at most 8,186 characters of a `-c`
script and silently drops the rest. The tool spends about 500 of those characters on its own wrapper, which puts the
command inside `eval '…'` and ends with `&& pwd -P >| <cwd file>`, and it sends every `'` in the command as the five
characters `'"'"'`. So any Bash tool command longer than about 7,700 characters, less 4 for each `'`, is cut short,
heredoc or not. Measured 2026-11-16 through both of Git for Windows' `bash.exe` binaries, which cut at the same
length whether the script was ASCII or held `é` or `—`.

**Only an error reported from `-c:` means a cut command ran nothing; after any other outcome, look for a partial
file before running the command again.** Most cuts leave a quote open and get
``unexpected EOF while looking for matching`` from `-c:`, naming `"` instead of `'` when the cut falls two or three
characters into an escaped `'`. A cut one or four characters into an escaped `'` closes the wrapper's quote, and
bash runs every complete line before it. A `cat > file <<'EOF'` heredoc then writes a truncated file and exits 0,
with nothing on stderr but ``warning: here-document at line N delimited by end-of-file (wanted `EOF')``, and a
`python - <<'EOF'` runs a truncated script, which usually dies on a `SyntaxError`. Where the cut leaves one of the
command's own quotes open, the same unexpected-EOF error comes from `eval:` instead, after the complete lines have
run. A command that overruns by less than the wrapper's tail, about 70 characters, usually runs whole, and the cut
tail then exits 0, writes the working directory into a stray file named after a prefix of the cwd file's path, or
fails with `Is a directory`. Measured the same day through the tool itself and through `bash.exe` started from
Python.

Fix: keep every command under about 6,500 characters, heredoc or not, and hand a longer script or long data over in
a file the Write tool wrote.

## `set -e` does nothing in a Bash tool command

Put a multi-step command that writes files in a script and run that, or start it as `bash <<'EOF'` with `set -e`
inside. Typed straight into the Bash tool, `set -e` never stops anything, so every line after a failed one still runs:

```
set -e
false
echo "still running"     # prints
```

The tool runs the command as `eval '…' && pwd -P …`, and bash ignores errexit in every part of an `&&` list but the
last. A `( set -e; … )` subshell inside the command inherits that and ignores it too, while a child `bash` does stop.
Measured 2026-12-29 in Git Bash. That day a staging step failed under a leading `set -e`, and the copy step after it
replaced two installed files with empty ones.

## Spawning `bash` from a Windows program gets WSL's bash, not Git Bash

Never spawn the bare name `bash` from a Windows-native process — resolve an absolute path and spawn
that, forward-slashing every path argument you hand it. The bare name goes through `CreateProcess`,
which searches the system directory **before** `PATH`, and `C:\Windows\System32\bash.exe` is the WSL
launcher, so what usually starts is a different operating system: every Windows path handed to that
shell is genuinely absent, and the failure arrives as `No such file or directory` on a path the caller
passed and can itself open. The message names `/bin/bash` whichever shell you meant to start, and may
print the path with its backslashes stripped. Run `uname -a` inside the process that failed to see which
one answered.

What makes this recognisable the next time lives in `windows-spawning-bash.md`: the disguises the
failure wears, the `uname` signatures that tell MSYS and WSL apart, the reason `shutil.which` is correct
as a resolver and a trap as an assertion, and the cases where it does not bite at all.

## A heredoc and a pipe both claim stdin — and the loser gets echoed in the error

Feeding a value to an interpreter on stdin while the *script* also arrives on stdin. Measured 2026-08-31,
and it leaked a live credential into a session transcript:

```bash
printf '%s' "$SECRET" | python3 <<'EOF'
import sys
value = sys.stdin.read()      # never sees $SECRET
...
EOF
```

Both redirections target file descriptor 0. What python actually received began with the piped value and
continued into the heredoc's text, so the first line it parsed was the secret with `import` welded onto the
end — and the `SyntaxError` printed that line verbatim. The value went to the terminal, the log and the
transcript, in a command written specifically to keep it out of all three.

**Pass the value in the environment and keep stdin for the script.** The command line stays clean (only the
`$( )` that produced it is recorded), and there is nothing for a parse error to echo:

```bash
SECRET=$(pbpaste) python3 <<'EOF'
import os
value = os.environ['SECRET']
EOF
```

The same collision applies to `ruby`/`node`/`sh` with a heredoc, and to `ssh host <<'EOF'` when you also
wanted to pipe data to the remote command. Three rules that generalise:

- **One consumer per stdin.** If the script is on stdin, data is not; if data is on stdin, put the script in
  a file or `-c`.
- **Never let a secret reach a place a parser can quote.** A syntax error prints the offending line, so any
  value that can end up *inside* the program text can end up in the error text.
- **`--silent` flags hide command OUTPUT, not command INPUT.** A tool's quiet mode does nothing about a
  value the shell already echoed while failing to run it.

The collision can also run away. On 2026-11-14 a diagnostic piped a tool's output into `python -I -` and gave
it an empty heredoc as well. Python 3.13 on Windows started its interactive REPL instead of exiting, and the
REPL printed `_pyrepl` tracebacks in a loop, 353 MB of them before anything stopped it. The Bash tool had moved
the still-running command into the background at its two-minute timeout, so the loop kept writing there until
a `TaskStop` ended it.

**A heredoc behind `xargs` feeds `xargs`, not the command it runs.** Twice in November 2026 a sender check was
written as `grep -l … | xargs -I{} python - {} <<'EOF'`. The heredoc replaced the piped file list as `xargs`'s
input, so `xargs` ran `python - "<one script line>"` once per line of the script, each child with stdin on the
null device. Python on Windows reports that device as a terminal (`sys.stdin.isatty()` is `True` under
`< /dev/null`, measured 2026-11-28 with Python 3.13), so every child started the REPL and hit the same
`_pyrepl` traceback loop. The two logs reached 129.9 GB and 5.1 GB and left the disk at 7.5 MB free. Hand
`xargs` a command that takes the file as an argument, such as a script file, never `python -`.

The safe route when the value must be validated before use is to prove it works rather than to pattern-match
it — a guessed prefix check rejected a perfectly good key here, and the fix was to attempt the API call and
store only on success. That keeps the value in a variable and a pipe, never in a command line or a script
body.

## Piping a script that leaves a server running hangs until the timeout kills it

**Redirect to a file, never a pipe, when a script detaches a process that outlives it** —
`bash ~/.claude/skills/deploy/scripts/run.sh > tmp/deploy.log 2>&1`, not `… | tail -40`. A launcher that lets its child
inherit the pipe hangs the reader until that child exits, which for a dev server is never. Why it
happens and how to fix the launcher itself is `detached-process-holds-caller-pipe.md`; this section
is the caller's side, for a launcher not yet fixed or not yet checked.

Measured 2026-10-06 on a `deploy` wrapper. The script had finished — the server was up and its
health check had answered `GET / 200` — while the `tail` behind it sat for the whole seven-minute
tool timeout. The SIGTERM that ended the timeout reached the entire pipeline, so it also killed the
server the script had just started, and the output `tail` was holding went unprinted. The terminal
showed a timeout and a dead server; the script's own log file showed a clean run.

A file redirection carries no such wait: the child inherits the descriptor and nothing reads from
the other end. `tee` does not keep the live view either, because its stdin is that same pipe — write
the file and read it afterwards.

Job control is not the workaround from the Bash tool. `set -m`, which would put the child in its own
process group so `kill -- -$PGID` could clean it up, fails in the harness's top-level zsh with
`(eval):set:6: can't change option: -m`. It works inside `bash <<'EOF'`, which is where a script
needing a process group belongs.

## Reading uptime: two mechanisms, and a parse that fails by returning a plausible number

There is no portable way to ask how long a machine has been up, and the macOS form has a trap that
produces a wrong answer rather than an error.

**Linux, and Git Bash on Windows** — `/proc/uptime`, whose first field is seconds since boot. MSYS
synthesises it, so this works in Git Bash even though Windows has no procfs. Measured, not assumed:

```bash
cut -d' ' -f1 /proc/uptime | cut -d. -f1     # -> 206438
```

**macOS** — no `/proc` at all; it comes from the kernel's boot timestamp:

```
$ sysctl -n kern.boottime
{ sec = 1780435744, usec = 167386 } Tue Jun  2 14:29:04 2026
```

**The trap:** the obvious `sed -E 's/.*sec = ([0-9]+).*/\1/'` matches **`usec`**, because `.*` is
greedy and `usec = ` ends with the literal `sec = `. It returns `167386` — a boot epoch in 1970,
and an uptime of about 56 years. Nothing errors; a threshold computed from it is simply wrong, and
wrong in a direction that looks like a very stale machine.

Match the field rather than the text around it:

```bash
sysctl -n kern.boottime |
  awk -F'[= ,]+' '{for(i=1;i<NF;i++) if($i=="sec"){print $(i+1); exit}}'
```

Cross-check any uptime arithmetic against `uptime(1)` once — 92 days from the epoch subtraction
against "92 days, 30 mins" from `uptime` is the whole verification, and it takes one line.

The general shape, which recurs well beyond this: a regex that can match a *longer token ending in
the token you wanted* fails silently. `sec`/`usec`, `id`/`uuid`, `name`/`hostname`. Anchor on a
field boundary, and prefer a field-splitting tool to a regex over the whole line.

## `A && B || C` is not if/then/else — a zero count runs both branches

`grep -c` prints its count and *exits 1 when that count is zero*. So the compact idiom prints two values:

```bash
liquid="$([ -f "$f" ] && grep -c '{%' "$f" || echo -)"   # file exists, no matches -> "0\n-"
```

`B || C` is evaluated on B's exit status, not on whether B ran, so a legitimate result of 0 with a
non-zero status falls through to C as well. Written 2026-09-08 into a skill's audit loop, where it
broke the output into two lines per repo and was only caught by running the command instead of
reading it.

Two fixes, both plain:

```bash
if [ -f "$f" ]; then liquid=$(grep -c '{%' "$f"; true); else liquid=-; fi   # explicit branches
count=$(grep -c PATTERN "$f"; true)                                        # or just neutralise the status
```

The `; true` matters on its own: under `set -e`, or inside `$( )` feeding a `set -e` script, a zero
count aborts the script for reporting zero.

Any command that signals "found nothing" through exit status is unsafe in the B slot — `grep` (1 = no
match), `diff` and `cmp` (1 = differs), `test`. Reach for `if`/`else` whenever B's failure is a
legitimate outcome rather than an error.

## Two per-line loops that report zero rather than failing

A repo sweep counting crypt-marked files reported zero for repos that had them. Both constructs in this section
produce an empty iteration, and an empty iteration is indistinguishable from an empty input — so the
result reads as a measurement of "nothing here" rather than as a loop that never ran.

**`printf '%s'` drops the last line.** With no trailing newline the final `read` returns non-zero and
its body is skipped, so a one-item list iterates zero times:

```sh
list=$(printf 'one\ntwo\nthree')                                  # no trailing newline
printf '%s' "$list"   | while IFS= read -r f; do echo "$f"; done  # one, two
printf '%s\n' "$list" | while IFS= read -r f; do echo "$f"; done  # one, two, three
```

Measured 2026-09-29 on zsh 5.9 and bash 3.2.57; it is `read`'s behaviour, not a shell difference.
Write `printf '%s\n'` every time — the extra newline on input that already ends in one costs an empty
final `read`, which the loop skips anyway.

**A missing `mapfile` leaves the array empty and the status clean.** The Bash 4+ features table says to avoid it
on macOS; what it does not say is the shape of the failure. The builtin's absence goes to stderr while
the array stays empty, and the script's exit status belongs to whatever ran next:

```
$ /bin/bash -c 'mapfile -t arr < <(printf "a\nb\n"); echo "count=${#arr[@]}"'
/bin/bash: mapfile: command not found
count=0                                    # and the -c exits 0
```

Both are `~/.claude/memory/feedback_not_run_is_not_pass.md` in a shell loop. Print the per-item count
beside each verdict: a sweep that reports a number per repo shows the zeroes, while one that reports
only totals shows a plausible sum.

## `timeout` does not exist on macOS

`timeout <n> <cmd>` is GNU coreutils. Linux and Git-Bash-on-Windows both have it; stock macOS has
neither `timeout` nor `gtimeout` unless coreutils is installed, and the command dies with
`command not found` — taking the whole step with it, since the wrapper fails before the wrapped
command ever runs. A cross-platform script that reaches for it to bound a hang is therefore most
likely to break on the one machine where it was never tested.

Bound the wait inside the tool instead, where nearly every candidate already supports it:

```bash
ssh -o ConnectTimeout=15 host …        # not: timeout 15 ssh host …
curl --max-time 15 …
git -c http.lowSpeedLimit=1 -c http.lowSpeedTime=15 …
```

From Python, pass `timeout=` to `subprocess.run` — but **catch `subprocess.TimeoutExpired`**, which it
raises rather than folding into the return code. A `timeout=` with no `except` converts a slow command
into a crash, which is worse than the hang it was added to prevent.

Where an external bound is genuinely the only option, guard it rather than assuming:
`command -v timeout >/dev/null && TO="timeout 20" || TO=""`, then `$TO cmd`.

## Asserting on a shell function's body needs `functions`, not `type`

A change to a function in an rc file is only real once the shell loads it, so the natural check is to
start a login shell and grep what it has. In zsh `type` does not print the body:

```
$ zsh -lic 'type claude'
claude is a shell function from /Users/…/.zshrc
```

Grepping that output for anything in the function returns zero matches whether or not the edit
worked, so the check reports success for a removal that never happened and for one that did. The
failure is the vacuous kind that looks like evidence: a count of zero is exactly what a correct
removal produces.

Ask for the definition instead, and assert against it:

```bash
zsh -lic 'functions claude' | grep -c -- '--name'   # 0 only when it is genuinely gone
```

Bash spells the same thing `declare -f <name>`; its `type` does print the body, so a script that
works under bash goes silent under zsh. Pair the assertion with a positive control — grep the same
output for something you know survives — or a shell that failed to start reads identically to a
clean result.

## `tar` from macOS to Linux needs `COPYFILE_DISABLE=1`, and `--no-xattrs` is the decoy

macOS attaches a `com.apple.provenance` extended attribute to ordinary files, and bsdtar carries those
attributes into the archive. GNU tar on the receiving side cannot interpret them, so it does two separate
things — and the fix for one is not the fix for the other:

| Symptom | What stops it |
| --- | --- |
| A warning line per file: `Ignoring unknown extended header keyword 'LIBARCHIVE.xattr.com.apple.provenance'` | `--no-xattrs` |
| A `._<name>` AppleDouble file written beside every real one | `COPYFILE_DISABLE=1` |

`--no-xattrs` alone silences the complaint while the sidecar files keep being written, which is the trap:
the output goes clean and the damage continues. Measured 2026-09-24 shipping 128 files — `--no-xattrs`
produced 0 warnings and 128 pieces of litter; the env var produced 128 warnings and 0 litter. Both together
give 0 and 0.

```bash
COPYFILE_DISABLE=1 tar --no-xattrs -czf - --null -T "$LIST" | ssh host 'tar xzf - -C /dest'
```

Prefer the env var to bsdtar's `--no-mac-metadata`, which says the same thing: GNU tar has no such flag and
aborts on it, so a script that also runs from Linux or Git Bash breaks, whereas an unknown variable is simply
ignored. And verify by **counting files at the destination**, not by reading the transfer's output — the
litter is invisible to a sender that reports success, and `git status` on the receiving checkout is what
surfaced it.

## `grep` and `/usr/bin/grep` can be different programs with opposite defaults

A search for non-text bytes answers "no match" on a file that provably contains them — exit 1, nothing on
stderr. The `A && B || C` idiom then reports a constant rather than a measurement, and which constant
depends on which `grep` the shell resolved.

Measured 2026-09-29 on this Mac against 64 bytes of `/dev/urandom` that contain bytes in `0x00`–`0x08` and
fail a UTF-8 decode:

| on that file | `grep` (ugrep 7.8.4) | `/usr/bin/grep` (BSD grep 2.6.0-FreeBSD) |
|---|---|---|
| `-q '[^[:print:][:space:]]'` | exit 1 — no match | exit 0 — match |
| same plus `-a` | exit 0 — match | exit 0 — match |
| `-P` | supported, via PCRE2 | `invalid option -- P`, exit 2 |

**Pass `-a` (or `--binary-files=text`) whenever the pattern can only match in a file grep would call
binary.** ugrep skips those files by default, so a detector aimed at non-text content declines to read
exactly the files it exists for. BSD grep does not skip them, so the same script is right on one and wrong
on the other with no diagnostic either way.

**Do not reach for `-P` in anything that runs on more than one machine.** It works wherever ugrep shadows
the system grep and exits 2 on a stock one, and under `2>/dev/null` that exit is silent and falls into the
`|| C` branch — the check then reports its else-answer with nothing on stderr to contradict it.

Where the question is "is this file text", ask it directly instead of through a pattern:

```bash
python3 -c 'import sys,pathlib
try: pathlib.Path(sys.argv[1]).read_bytes().decode("utf-8"); print("text")
except UnicodeDecodeError: print("binary")' "$f"
```

The case: a guard that had to prove two files held no recoverable plaintext before a credential flush
overwrote them. It reported both as readable text while they were stale-key garbage. It failed towards
caution that time, and the same construct fails the other way whenever the safe branch is the `&&` one.

## `tee` into a gitignored directory makes a gate fail on every machine but yours

Adding a log to a check step is a one-line change that passes locally and breaks for everyone else:

```bash
set -euo pipefail                       # near the top of most gate scripts
...
cargo test --lib 2>&1 | tee tmp/test.log   # tmp/ is gitignored
```

A gitignored scratch directory exists on no fresh clone and does not survive `git clean -xdf`, so
`tee` dies with `No such file or directory`, `pipefail` promotes that to the pipeline's status, and
`set -e` aborts. One `mkdir -p tmp` before the pipe is the whole fix, and it is not optional.

Three things make this worse than an ordinary missing-directory error:

- **The failure is attributed to the wrong step.** It surfaces after the step's own banner and after
  the command printed its success, so the visible transcript is a green test summary followed by a
  red gate. Anyone reading it concludes the suite failed.
- **`pipefail` is usually already on**, set once at the top of the script. A local `set -o pipefail`
  beside the new pipe is then a no-op, and — the real damage — a matching `set +o pipefail` after it
  does not "restore" anything: it disables the option for **every remaining command in the script**.
  If you did not turn it on, do not turn it off.
- **The change is invisible to the gate it modifies.** A gate cannot validate an edit to itself: it
  passes on the machine where the scratch directory happens to exist already. Reproduce it in an
  empty directory instead, which takes one line:

```bash
cd "$(mktemp -d)" && bash -c 'set -euo pipefail; echo hi | tee tmp/x.log; echo NOT_REACHED'
# tee: tmp/x.log: No such file or directory   (exit 1, NOT_REACHED never prints)
```

Same shape for any scratch path a script writes to rather than reads: a coverage file, a profile
dump, a captured diff. The directory is part of the dependency, and only a tracked file in it — or a
`mkdir -p` — makes it exist for anyone else.

## `/dev/stderr` is missing once stderr is a process substitution (Git Bash)

In Git Bash (bash 5.2, MSYS), after `exec > >(tee "$LOG") 2>&1` a later `… | tee /dev/stderr` fails with
`tee: /dev/stderr: No such file or directory`, exits 1, and the copy meant for the screen never appears; the
other half of `tee` still reaches the pipe. Reproduced 2026-12-08:

```bash
bash -c 'exec > >(cat) 2>&1; echo hi | tee /dev/stderr >/dev/null; echo status=$?'
# tee: /dev/stderr: No such file or directory
# status=1
```

To show a line and also test it, capture it first (`out=$(cmd); echo "$out"; grep -q … <<<"$out"`) rather than
teeing to `/dev/stderr`.

## `ps -e` cancels `-p` and prints every process

Select one process with `ps -o pid,ppid,command -p "$PID"`, never `ps -eo …`. On macOS `-e` is
identical to `-A` — every process on the machine — and it overrides a `-p` beside it, exiting 0
with no mention of the flag it ignored:

```sh
ps -eo pid,command -p "$PID" | wc -l   # ~600 — whatever `ps -Ao pid,command` prints
ps -o  pid,command -p "$PID" | wc -l   # 2, the header and the one process
```

Measured 2026-10-05. Nothing reports the mistake, and the cost arrives as context: that dump was
131 KB, large enough that the harness persisted it to a file instead of returning it. The flag is
easy to reach for because `man ps` on macOS defines `-e` twice — as `-A` among the options, and as
"display the environment" under the BSD forms.

**To learn which project a process belongs to, read its working directory:** `lsof -a -p "$PID" -d
cwd -Fn`, whose last line is `n<path>`. Projects that share a launcher script produce identical
`ps` output, so the command line cannot answer it — two `deploy-dev-server.sh` processes running at
once differed only by cwd, and killing by that pattern would have stopped the wrong project's
server.

## `$!` names the subshell, so `kill` leaves the real child running

Background a *command* and `$!` is that command's PID. Background anything else — a shell function, a
compound list, a subshell with a `sleep` in front of it — and `$!` is the **subshell's** PID, with the
program you meant running as its child. A `kill "$!"` then stops the wrapper, the child is reparented to
`1`, and nothing says so:

```sh
serve() { python3 server.py "$PORT"; }
serve & PID=$!          # PID is the subshell's; python3 is its child
kill -9 "$PID"          # exits 0, python3 keeps serving

( exec python3 server.py "$PORT" ) & PID=$!   # exec replaces the subshell, so PID IS python3
```

Any form whose last act is `exec` works, which is what makes the delayed-start idiom safe:
`( sleep 3; exec python3 … ) &` gives a `$!` that is the shell during the sleep and the program
afterwards.

Measured 2026-10-08, and the failure is quiet in the worst way: a harness measuring whether a proxy
truncates a response killed the wrapper instead of the server, so every case — including the control that
existed to *fail* — reported a complete body and read as a clean experiment. The orphan was found with
`ps -ax -o pid,ppid,command`, holding its port with a `ppid` of 1. Verify the kill rather than the exit
status: `kill -0 "$PID"` still succeeding, or the port still accepting, is the assertion worth making,
because `kill` reports on the process it reached and not on the one you wanted.

## Ctrl-C stops a script but not the job it backgrounded

Trap INT and TERM and kill the job yourself whenever a script backgrounds work and polls it (a heartbeat
loop around a build, say). Without job control, which a non-interactive script never has, bash starts every
`&` command with SIGINT and SIGQUIT ignored. Ctrl-C reaches the whole process group, the script dies, and the
job keeps running with nobody watching it:

```sh
make deploy > "$log" 2>&1 &
pid=$!
trap 'kill "$pid" 2>/dev/null; wait "$pid"; exit 130' INT TERM
while kill -0 "$pid" 2>/dev/null; do sleep 1; done
```

Send TERM, not INT, since the job ignores INT. GNU make passes TERM on to the recipe it is running, so
killing make also stops the compiler it started. Measured 2026-11-20 by sending SIGINT to the process group
of a script backgrounding `sleep`: the script exited and the `sleep` survived. With the trap, a slow
`make` target's `sleep` was gone within a second.

## Small differences between the Mac's userland and Git Bash's

Each of these made a test pass on one machine and prove nothing, or fail for a reason unrelated to its subject:

- **Git Bash's awk strips `\r` on input; the Mac's does not.** `printf 'AAAA\r\n' | awk '{ print length($0) }'`
  prints 4 on Git Bash and 5 on macOS. An awk program that strips CR itself behaves the same on both, but a test
  that removes the strip only fails on the Mac.
- **BSD `head` rejects `-c 0`** (`head: illegal byte count -- 0`); GNU `head` prints nothing.
- **BSD `cat` has no `-A`** (`cat: illegal option -- A`, exit 1, usage to stderr). The file's content never
  prints, so a probe run to reveal line endings or trailing whitespace shows nothing at all — which reads as
  an empty file rather than as a rejected flag, and the next command in a `;`-joined chain runs regardless.
  `cat -te` displays the same thing on both userlands.
- **Only bash 4.4 and later warn about a NUL in `$( )`** (`warning: command substitution: ignored null byte in
  input`). Every version drops the NUL, but `/bin/bash` 3.2 does it silently, so a test asserting the warning is
  gone cannot fail on the Mac. `tr -d '\000'` inside the substitution removes the warning without changing the
  compared string.
- **`mktemp -t <name>` works only on BSD.** macOS treats `-t` as a prefix and appends its own random suffix; GNU
  `mktemp` (Git Bash) reads the argument as a template, refuses one without `XXX` (`mktemp: too few X's in template`),
  and exits 1, so a script under `set -e` stops there on Windows only. `mktemp "${TMPDIR:-/tmp}/name.XXXXXX"` works
  on both. Measured 2026-11-04 with a seed script that had only ever run on the Mac.
- **A non-interactive `ssh` session on the Mac has no Homebrew on `PATH`**, so `gpg` and anything else under
  `/opt/homebrew/bin` reads as missing. Prefix the remote command with `export PATH=/opt/homebrew/bin:$PATH;`.

## Non-ASCII arguments reach Git Bash's `curl` in the ANSI code page, not UTF-8

**Send non-ASCII text to an HTTP API from Python, or give it to `curl` on stdin or in a file, never as a `curl`
argument from Git Bash on Windows.** Git Bash's `curl` receives its arguments in the Windows ANSI code page. An em
dash passed with `--data-urlencode` goes out as the single byte `0x97`, and the server stores a wrong character
while answering success.

The measurements and the ways around it are in `git-bash-native-exe-non-ascii-args.md`.

## `[ a -nt b ]` is true when `b` is missing, so a shared marker file lets a stale file through

**Give each waiter its own marker (`marker.$$`), never one fixed path.** Testing "has this file changed since I
started" by touching a marker and then checking `[ "$LOG" -nt "$MARKER" ]` works for one waiter. `test` treats a
missing right-hand file as older than any file that exists. So when two waiters share one marker path and the
first one's `trap 'rm -f "$MARKER"' EXIT` deletes it, the second one accepts the old log at once. Found by
reading a publish waiter on 2026-10-30, not by watching it fail. The `$$` version was measured in Git Bash: a
stale log gave 124, a 4-second waiter beside a 30-second one gave 124, and the long one then returned the fresh
log's status.

The marker exists because `date -r "$FILE" +%s` is not portable to every BSD `date`, some of which read `-r` only as
seconds since the epoch. On macOS 27 it does accept a file. `-nt` with a missing right-hand file came back true
in both Git Bash and the Mac's `/bin/bash` 3.2, measured 2026-10-30; the Mac's login shell, zsh, returned false,
so run the check under bash.

## `ls` output in the Bash tool carries `-F` markers, so an exact-match grep finds nothing

Git Bash on the Windows box aliases `ls='ls -F --color=auto --show-control-chars'`, and the Bash tool loads that
profile. So every directory comes out with a trailing `/` (and executables with `*`, symlinks with `@`), even
through a pipe:

```bash
ls node_modules | grep -x pg      # nothing: the entry is "pg/"
```

Measured 2026-11-05: that empty result was reported as "the `pg` module isn't installed", while
`node -e "require.resolve('pg')"` found it in that very `node_modules`. To test whether something exists, test it
directly (`[ -d node_modules/pg ]`, `require.resolve`), or bypass the alias with `command ls` or `\ls`. An empty
`ls | grep` doesn't show the thing is missing.
