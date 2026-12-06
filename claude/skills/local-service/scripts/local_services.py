#!/usr/bin/env python3
"""Read and edit the dashboard's local-service registry.

The registry is `local_services.json` in the dashboard's app data directory:
`{"services": {"<label>": {"dir": "<project dir>", "revoked": false}}}`. The
dashboard mints `local_services/<label>.token` for each unrevoked entry within
a few seconds and deletes it when the entry is revoked or removed; this script
never writes a token, it only edits the registry and reports the token's path.

Usage:
  local_services.py list
  local_services.py register <label> <dir> [--apply]
  local_services.py revoke <label> [--apply]
  local_services.py restore <label> [--apply]
  local_services.py rotate <label> [--apply]
  local_services.py token-path <label>

Without --apply, a write prints the registry it would leave and changes
nothing. Exit code 2 means the request was refused (the reason is printed).
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

APP_ID = "com.anothersava.claude-code-dashboard"
REGISTRY = "local_services.json"
TOKEN_DIR = "local_services"
LABEL = re.compile(r"^(?!\.)[A-Za-z0-9._-]{1,64}$")


def _app_data() -> Path:
    if sys.platform == "win32":
        return Path(os.environ["APPDATA"]) / APP_ID
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_ID
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_ID


def _refuse(reason: str) -> None:
    print(f"REFUSED: {reason}")
    sys.exit(2)


def _load(path: Path) -> dict:
    if not path.exists():
        return {"services": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        _refuse(f"{path} cannot be read as JSON ({e}); fix it by hand first")
    data.setdefault("services", {})
    return data


def _save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def _token_path(base: Path, label: str) -> Path:
    return base / TOKEN_DIR / f"{label}.token"


def _check_label(label: str) -> None:
    if not LABEL.match(label):
        _refuse(f"label {label!r} must be 1-64 of A-Z a-z 0-9 . _ - and not start with a dot")


def _describe(base: Path, data: dict) -> None:
    services = data["services"]
    if not services:
        print("no local services registered")
        return
    for label, entry in sorted(services.items()):
        if entry.get("revoked"):
            state = "revoked"
        else:
            state = "active, " + ("token present" if _token_path(base, label).exists() else "no token yet")
        print(f"{label}: {state}, dir={entry.get('dir')}")


def main(argv: list[str]) -> None:
    if len(argv) < 2:
        print(__doc__)
        sys.exit(1)
    command, args = argv[1], [a for a in argv[2:] if a != "--apply"]
    apply = "--apply" in argv[2:]
    base = _app_data()
    registry = base / REGISTRY
    data = _load(registry)
    services = data["services"]

    if command == "list":
        print(f"registry: {registry}")
        _describe(base, data)
        return
    if not args:
        _refuse(f"{command} needs a label")
    label = args[0]
    _check_label(label)

    if command == "token-path":
        print(_token_path(base, label))
        return
    if command == "register":
        if len(args) < 2:
            _refuse("register needs <label> <dir>")
        project = Path(args[1]).expanduser().resolve()
        if not project.is_dir():
            _refuse(f"{project} is not a directory")
        current = services.get(label)
        if current and Path(current.get("dir", "")).expanduser().resolve() != project:
            _refuse(f"{label} is already registered for {current.get('dir')}; pick another label")
        if current and current.get("revoked"):
            _refuse(f"{label} is registered and revoked; restore it instead")
        services[label] = {"dir": project.as_posix()}
    elif command in ("revoke", "restore"):
        if label not in services:
            _refuse(f"{label} is not registered")
        if command == "revoke":
            services[label]["revoked"] = True
        else:
            services[label].pop("revoked", None)
    elif command == "rotate":
        if label not in services or services[label].get("revoked"):
            _refuse(f"{label} is not an active service")
        token = _token_path(base, label)
        if apply:
            token.unlink(missing_ok=True)
            print(f"deleted {token}; the dashboard mints a new one within a few seconds")
        else:
            print(f"would delete {token}; the dashboard then mints a new one")
        return
    else:
        _refuse(f"unknown command {command!r}")

    if not apply:
        print(f"would write {registry}:")
        print(json.dumps(data, indent=2))
        return
    _save(registry, data)
    print(f"wrote {registry}")
    print(f"token file: {_token_path(base, label)}")


if __name__ == "__main__":
    main(sys.argv)
