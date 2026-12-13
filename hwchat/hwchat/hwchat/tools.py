"""Typed, read-only tools exposed to the LLM.

Each tool takes no arguments, runs a fixed allow-listed command (or reads a
fixed /proc|/sys file), and returns a dict:
    {"status": "ok", "data": ..., "summary": "...", "source": "..."}
 or {"status": "error", "reason": "needs_root|not_installed|...", "hint": "..."}
The model never sees raw terminal output and never writes a command.
"""
from __future__ import annotations

import os
import platform
from pathlib import Path

from . import parsers, runner


def _read(path: str) -> str | None:
    try:
        return Path(path).read_text().strip()
    except OSError:
        return None


def _err(r: runner.Result, hint: str = "") -> dict:
    hints = {
        "needs_root": "This needs root. Run once with sudo, or add a sudoers rule for exactly: dmidecode -t memory",
        "not_installed": "The required tool is not installed on this machine.",
    }
    return {"status": "error", "reason": r.status, "hint": hint or hints.get(r.status, r.detail)}


def get_cpu() -> dict:
    r = runner.run("lscpu")
    if not r.ok:
        return _err(r)
    d = parsers.parse_lscpu(r.output)
    ghz = f", up to {d['max_mhz'] / 1000:.1f} GHz" if d["max_mhz"] else ""
    s = f"{d['model']} - {d['cores_per_socket']} cores x {d['sockets']} socket(s), {d['logical_cpus']} logical CPUs{ghz}"
    return {"status": "ok", "data": d, "summary": s, "source": "lscpu -J"}


def get_memory() -> dict:
    txt = _read("/proc/meminfo")
    if txt is None:
        return {"status": "error", "reason": "error", "hint": "/proc/meminfo unreadable"}
    d = parsers.parse_meminfo(txt)
    s = f"{parsers.fmt_mb(d['total_mb'])} RAM usable by the OS, {parsers.fmt_mb(d['available_mb'])} currently available"
    return {"status": "ok", "data": d, "summary": s, "source": "/proc/meminfo"}


def get_ram_slots() -> dict:
    r = runner.run("dmidecode_memory")
    if not r.ok:
        return _err(r)
    d = parsers.parse_dmidecode_memory(r.output)
    if d["slots_total"] == 0:
        return {"status": "error", "reason": "no_data", "hint": "No memory slot info reported (common in VMs)."}
    mods = "; ".join(
        f"{m['slot']}: {parsers.fmt_mb(m['size_mb'])} {m['type']} {m['speed'] or ''}".strip() if m["populated"] else f"{m['slot']}: empty"
        for m in d["modules"]
    )
    s = f"{d['slots_populated']} of {d['slots_total']} slots populated ({mods}). Installed: {parsers.fmt_mb(d['installed_mb'])}."
    if d["max_capacity_mb"]:
        head = d["max_capacity_mb"] - d["installed_mb"]
        s += (f" Firmware reports max total capacity {parsers.fmt_mb(d['max_capacity_mb'])}, i.e. {parsers.fmt_mb(max(head, 0))} of headroom."
              " This figure is reported by firmware and is sometimes inaccurate; check the laptop's spec sheet for the per-slot limit.")
    else:
        s += " Maximum supported capacity was not reported."
    return {"status": "ok", "data": d, "summary": s, "source": "dmidecode -t memory"}


def get_storage() -> dict:
    r = runner.run("lsblk")
    if not r.ok:
        return _err(r)
    disks = parsers.parse_lsblk(r.output)
    s = "; ".join(f"{d['name']}: {str(d['size_gb']) + ' GB' if d['size_gb'] else 'unknown size'} {d['kind']}" + (f" ({d['model']})" if d["model"] else "") for d in disks) or "No physical disks found"
    return {"status": "ok", "data": disks, "summary": s, "source": "lsblk -J",
            "note": "Virtual machines can misreport rotational/SSD status."}


def get_gpu() -> dict:
    r = runner.run("lspci")
    if not r.ok:
        return _err(r)
    gpus = parsers.parse_lspci_gpus(r.output)
    if not gpus:
        return {"status": "ok", "data": [], "summary": "No GPU/display controller found via PCI.", "source": "lspci -mm"}
    s = "; ".join(f"{g['vendor']} {g['device']}" for g in gpus)
    return {"status": "ok", "data": gpus, "summary": s, "source": "lspci -mm"}


def get_system() -> dict:
    dmi = lambda n: _read(f"/sys/class/dmi/id/{n}")  # noqa: E731 - readable without root
    os_name = None
    txt = _read("/etc/os-release") or ""
    for line in txt.splitlines():
        if line.startswith("PRETTY_NAME="):
            os_name = line.split("=", 1)[1].strip('"')
    d = {
        "vendor": dmi("sys_vendor"), "product": dmi("product_name"), "bios_version": dmi("bios_version"),
        "os": os_name, "kernel": platform.release(), "machine": platform.machine(),
    }
    s = f"{d['vendor'] or 'Unknown vendor'} {d['product'] or ''}".strip() + f", {d['os'] or 'unknown OS'}, kernel {d['kernel']}"
    return {"status": "ok", "data": d, "summary": s, "source": "/sys/class/dmi/id, /etc/os-release"}


REGISTRY = {f.__name__: f for f in (get_cpu, get_memory, get_ram_slots, get_storage, get_gpu, get_system)}

_DESC = {
    "get_cpu": "CPU model, core/thread counts, architecture and max clock speed.",
    "get_memory": "Total and available RAM as seen by the operating system, and swap size.",
    "get_ram_slots": "Physical RAM slots: how many exist, which are populated, module sizes/types/speeds, and maximum supported capacity. Use this for upgrade questions. May need root.",
    "get_storage": "Physical disks: size, model, and whether each is NVMe SSD, SATA SSD or HDD.",
    "get_gpu": "Graphics devices (integrated and discrete) found on the PCI bus.",
    "get_system": "Laptop vendor/model, BIOS version, OS and kernel.",
}

SCHEMAS = [
    {"type": "function", "function": {"name": n, "description": _DESC[n],
                                      "parameters": {"type": "object", "properties": {}}}}
    for n in REGISTRY
]
