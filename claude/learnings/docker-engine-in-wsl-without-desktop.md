# Docker Engine in WSL2 without Docker Desktop, driven from the Windows CLI

The Windows box runs containers on Docker Engine installed in its Ubuntu WSL distro, not on Docker Desktop. The
Windows `docker.exe` (and its Compose plugin) reaches that engine through an **SSH context**. Set up 2026-11-30 for
the scheduler's dev Postgres; anything in Git Bash that calls `docker` uses it.

## Why this shape

- **Lightest option when a WSL distro already runs.** The Ubuntu distro stays up anyway (`instanceIdleTimeout=-1`
  in `~/.wslconfig`, for the tmux server). Docker Engine there adds only `dockerd` and `containerd`. Podman
  machine and Rancher Desktop each register a distro of their own, and Microsoft's `wslc` (GA September 2026) runs a
  dedicated Hyper-V VM and lacked Compose in its preview.
- **The Windows CLI keeps scripts unchanged, except host bind mounts.** Compose reads the compose file and
  interpolates `${VARS}` on the Windows side, so `doppler run -- docker compose …` works as before; a `wsl docker …`
  shim would need every variable forwarded through `WSLENV`. A bind mount of a Windows path does change (see Traps).

## TCP through the WSL localhost relay loses output

The common recipe — `dockerd -H tcp://127.0.0.1:2375` and a `tcp://localhost:2375` context — answers API calls
(`docker version`, `docker ps`) but **drops every attached stream**: measured on WSL 2.6.3, `docker run --rm alpine
echo hi` printed nothing and exited 0, and so did `docker exec -i … wc -l < file`. Nothing reports a failure, so a
script reading `psql` output through `docker exec` gets empty strings. The relay mishandles TCP half-close, which
Docker's hijacked attach connections depend on (the Kiri project documents the same cause). It is also
unauthenticated: any local process could drive the engine.

SSH carries end-of-stream inside its own protocol, so the same relay is fine underneath it. After switching, all of
`docker run` output, `echo x | docker run -i … cat` and a 100,000-line `docker exec -i` stream arrived intact.

## The setup

In Ubuntu (root, via the user's own sudo):

- Docker's apt repository per docs.docker.com/engine/install/ubuntu, packages `docker-ce docker-ce-cli containerd.io
  docker-compose-plugin`. Remove Docker Desktop's integration symlink `/usr/bin/docker →
  /mnt/wsl/docker-desktop/cli-tools/…` first; Docker Desktop recreates it whenever it starts with Ubuntu integration on.
- The `openssh-server` package, with `/etc/ssh/sshd_config.d/*.conf` setting `Port <port>`, `ListenAddress 127.0.0.1`,
  `PasswordAuthentication no`. **Ubuntu 24.04 starts sshd through `ssh.socket`, which listens on 22 whatever
  `sshd_config` says**: `systemctl disable --now ssh.socket`, then enable and restart `ssh.service`.
- The port comes from the ports registry (use case `wsl-ubuntu-docker-ssh`), never picked by hand.

On Windows:

- A dedicated key, authorized in the distro user's `~/.ssh/authorized_keys`, and a `~/.ssh/config` host entry
  (`HostName 127.0.0.1`, the port, `IdentityFile`, `IdentitiesOnly yes`). WSL relays Windows' `127.0.0.1:<port>`
  into the distro.
- Record the host key before the first CLI call, since `docker.exe` runs ssh non-interactively:
  `ssh-keyscan -p <port> 127.0.0.1 >> ~/.ssh/known_hosts`.
- Create and select the context: `docker context create wsl-ubuntu --docker "host=ssh://<host alias>"`, then
  `docker context use wsl-ubuntu`.

## Traps

- **Root inside WSL.** `wsl.exe -d Ubuntu -u root -- …` needs no password, and Claude Code's auto-mode classifier
  refuses it as bypassing sudo. Hand the user a one-line PowerShell command that runs `sudo bash <script>` with its
  output redirected to a log under the repo's `tmp/`, put it on the clipboard, and read the log afterwards. Quote the
  `bash -c` body in **single quotes** for PowerShell: inside double quotes PowerShell expands `$?` itself.
- **Git Bash rewrites `/mnt/...` arguments** to `wsl.exe` into `C:/Program Files/Git/mnt/...`; prefix
  `MSYS_NO_PATHCONV=1` (`docker-windows-git-bash.md`).
- **Bind-mount sources resolve inside the distro.** The daemon is Linux in Ubuntu, so a host path must be its
  `/mnt/<drive>/…` form. A drive-letter spec fails with exit 125: `-v D:/x:/out` reports `invalid mode: /out`, from
  Git Bash with or without `MSYS_NO_PATHCONV=1` and from Node's `spawn` alike, and one with a mode suffix
  (`-v D:/x:/out:ro`) reports "invalid volume specification" (measured 2026-12-09). A single script needs no mount
  at all: `docker run --rm -i img node - < script.js`.
  Git Bash's `$PWD` (`/d/x`) is worse: the daemon creates an empty `/d/x` and the container sees nothing. A Compose
  relative bind source expands on the client to a Windows path, which the daemon cannot resolve either; named
  volumes are unaffected. Measured 2026-12-01: with `MSYS_NO_PATHCONV=1`, a `/mnt/d/…` mount and a
  `/mnt/c/Users/<user>/AppData/Local/Temp` mount both listed their files. Convert in code (`D:\a\b` → `/mnt/d/a/b`),
  or switch to a Docker Desktop context for a script that still builds drive-letter specs. The drive-letter recipe in
  `docker-windows-git-bash.md` applies only to Docker Desktop.
- **A new engine starts with empty volumes.** Data in Docker Desktop's volumes stays in Desktop's own distro
  (`docker-desktop`), so a dev database comes up empty until reseeded.
- **Docker Desktop, if started again,** reclaims `/usr/bin/docker` in Ubuntu and its own contexts. It is safe to leave
  installed only while it stays stopped.
