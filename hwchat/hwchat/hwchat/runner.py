"""The ONLY place in the project that executes external commands.

Safety properties, by construction:
  * Commands come from a fixed allow-list keyed by name. Callers (and the LLM)
    never supply argv, so there is no way to inject arguments.
  * shell=False, stdin closed, hard timeout, C locale for stable output.
  * Everything allow-listed is read-only (lscpu, lsblk, lspci, dmidecode -t).
  * Root is never assumed. Commands needing root run via `sudo -n` (no prompt);
    if that is not permitted we return status="needs_root" instead of failing.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass

# key -> (argv, needs_root)
ALLOWED: dict[str, tuple[list[str], bool]] = {
    "lscpu": (["lscpu", "-J"], False),
    "lsblk": (["lsblk", "-J", "-b", "-o", "NAME,TYPE,SIZE,TRAN,ROTA,MODEL"], False),
    "lspci": (["lspci", "-mm"], False),
    "dmidecode_memory": (["dmidecode", "-t", "memory"], True),
}

_SEARCH_PATH = os.environ.get("PATH", "") + ":/usr/sbin:/sbin:/usr/bin:/bin"


@dataclass
class Result:
    status: str  # ok | not_installed | needs_root | timeout | not_allowed | error
    output: str = ""
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def available() -> dict[str, bool]:
    """Which allow-listed binaries exist on this machine (used by --doctor)."""
    return {k: shutil.which(v[0][0], path=_SEARCH_PATH) is not None for k, v in ALLOWED.items()}


def run(key: str, timeout: float = 5.0) -> Result:
    if key not in ALLOWED:
        return Result("not_allowed", detail=f"'{key}' is not an allow-listed command")
    argv, needs_root = ALLOWED[key]
    exe = shutil.which(argv[0], path=_SEARCH_PATH)
    if exe is None:
        return Result("not_installed", detail=f"{argv[0]} not found")
    argv = [exe, *argv[1:]]

    if needs_root and os.geteuid() != 0:
        sudo = shutil.which("sudo", path=_SEARCH_PATH)
        if sudo is None:
            return Result("needs_root", detail="not root and sudo is unavailable")
        argv = [sudo, "-n", *argv]  # -n: never prompt, fail fast

    try:
        p = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            stdin=subprocess.DEVNULL,
            env={"LC_ALL": "C", "PATH": _SEARCH_PATH},
            shell=False,
        )
    except subprocess.TimeoutExpired:
        return Result("timeout", detail=f"{key} exceeded {timeout}s")
    except OSError as e:
        return Result("error", detail=str(e))

    if p.returncode != 0:
        err = (p.stderr or "").lower()
        if any(s in err for s in ("password is required", "permission denied", "not in the sudoers", "operation not permitted")):
            return Result("needs_root", detail=(p.stderr or "").strip()[:200])
        return Result("error", detail=(p.stderr or "").strip()[:200])
    return Result("ok", output=p.stdout)
