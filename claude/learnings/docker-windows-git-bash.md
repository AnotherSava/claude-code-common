# Docker from Git Bash and Node on Windows

Invoking a container (e.g. the OrcaSlicer `orca-spike` image, or any `docker run`)
on this Windows box hits two path-translation traps, plus a heredoc gotcha.

The box's selected engine is Docker Engine in WSL over an SSH context
(`docker-engine-in-wsl-without-desktop.md`). There a bind-mount source resolves
inside the distro, so it must be `/mnt/<drive>/…`: the `$PWD` and drive-letter
mount forms below work only against a Docker Desktop context.

## Git Bash mangles container-absolute paths (`MSYS_NO_PATHCONV`)

MSYS2/MINGW (Git Bash) auto-rewrites Unix-looking *arguments* into Windows paths.
A container-side path passed to `docker run` — `/out/build-profiles.sh`,
`/opt/orcaslicer/bin/orca-slicer`, the container side of a `-v host:/prof` mount,
even a `/tmp/x.mjs` arg handed to `node` — gets silently rewritten to e.g.
`C:/Program Files/Git/out/...`, so the command fails with "No such file or directory."

A whole `-v` spec whose host side is a Git Bash path is converted as a
colon-separated path list, with the halves joined by `;`. Measured 2026-12-01:
`"/d/x/scripts:/scripts:ro"` reached a native program as
`D:\x\scripts;C:\Program Files\Git\scripts;ro`. One such run left an empty host
directory named `scripts;C` beside the real `scripts`.

Fix: prefix the command with `MSYS_NO_PATHCONV=1`. (Double-slash `//out/...` is an
alternative but applies per-arg and reads worse.)

The same rewrite hits *any* native Windows binary, not just `docker` — e.g.
`doppler secrets set UPLOAD_DIR='/data/uploads'` silently stored
`C:/Program Files/Git/data/uploads` in Doppler (a value with a non-slash prefix like
`file:/data/db.sqlite` is NOT converted — only args that *start* like a path). Besides
`MSYS_NO_PATHCONV=1`, a *value* (as opposed to a real path arg) can be **piped via
stdin**, which dodges the conversion entirely and, for a secret, also keeps it off the
command line: `printf '%s' '/data/uploads' | doppler secrets set UPLOAD_DIR -p proj -c cfg --silent`.
Verify by reading the value back — a native tool reading it doesn't re-convert.

Against Docker Desktop, `$PWD` (`/d/…`) works as the host side. Against the WSL
engine it mounts an empty directory with no error, so pass `/mnt/d/…` instead:

```bash
MSYS_NO_PATHCONV=1 docker run --rm \
  -v "/mnt/d/work/web/slicer/profiles:/out" \
  --entrypoint bash img /out/build.sh
```

## Spawning docker from Node: forward-slash host paths

`child_process.spawn` bypasses MSYS, but Node hands you backslash host paths.
Docker Desktop accepts forward-slash absolute paths *with* the drive letter —
`D:/work/x:/prof:ro` — so normalize with `p.replace(/\\/g, "/")` before
building the `-v` spec. Docker Desktop shares `D:` and
`C:\Users\…\AppData\Local\Temp` (i.e. `os.tmpdir()`) by default, so staging temp
dirs there mounts without extra config.

The WSL engine rejects a drive-letter spec with exit 125 (`invalid mode: /out`, or
"invalid volume specification" when a `:ro` suffix follows); it needs the
`/mnt/<drive>/…` form, which reaches both `D:` and the Temp dir:

```js
const slash = (p) => path.resolve(p).replace(/\\/g, "/");
// Docker Desktop:
spawn("docker", ["run", "--rm", "-v", `${slash(hostDir)}:/out`, image, ...]);
// Docker Engine in WSL:
const wslPath = (p) => slash(p).replace(/^([A-Za-z]):/, (_, d) => `/mnt/${d.toLowerCase()}`);
spawn("docker", ["run", "--rm", "-v", `${wslPath(hostDir)}:/out`, image, ...]);
```

## Heredoc eats backslashes — use the Write tool

Writing a JS file via `cat > f.mjs <<'EOF' … EOF` collapsed `\\` to `\` (breaking a
`/\\/g` regex) *even with a quoted delimiter*. For any file containing
backslashes/regex escapes, use the Write tool, not a Bash heredoc.
