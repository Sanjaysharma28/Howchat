"""Pure functions: raw command text -> structured data. No I/O, easy to test."""
from __future__ import annotations

import json
import re
import shlex

_SIZE_RE = re.compile(r"^\s*(\d+)\s*(KB|MB|GB|TB|KiB|MiB|GiB|TiB)\s*$", re.I)
_MULT_MB = {"kb": 1 / 1024, "kib": 1 / 1024, "mb": 1, "mib": 1, "gb": 1024, "gib": 1024, "tb": 1024**2, "tib": 1024**2}


def size_to_mb(text: str) -> int | None:
    m = _SIZE_RE.match(text or "")
    if not m:
        return None
    return int(int(m.group(1)) * _MULT_MB[m.group(2).lower()])


def fmt_mb(mb: int | None) -> str:
    if mb is None:
        return "unknown"
    return f"{mb / 1024:.1f}".rstrip("0").rstrip(".") + " GB" if mb >= 1024 else f"{mb} MB"


# ---------- lscpu -J ----------
def _flatten_lscpu(items, out):
    for it in items:
        out[it["field"].rstrip(":").strip()] = it.get("data", "")
        _flatten_lscpu(it.get("children", []) or [], out)


def parse_lscpu(text: str) -> dict:
    f: dict[str, str] = {}
    _flatten_lscpu(json.loads(text).get("lscpu", []), f)
    return {
        "model": f.get("Model name"),
        "vendor": f.get("Vendor ID"),
        "architecture": f.get("Architecture"),
        "logical_cpus": int(f["CPU(s)"]) if f.get("CPU(s)", "").isdigit() else None,
        "cores_per_socket": int(f["Core(s) per socket"]) if f.get("Core(s) per socket", "").isdigit() else None,
        "threads_per_core": int(f["Thread(s) per core"]) if f.get("Thread(s) per core", "").isdigit() else None,
        "sockets": int(f["Socket(s)"]) if f.get("Socket(s)", "").isdigit() else None,
        "max_mhz": float(f["CPU max MHz"]) if f.get("CPU max MHz") else None,
    }


# ---------- /proc/meminfo ----------
def parse_meminfo(text: str) -> dict:
    kb = {}
    for line in text.splitlines():
        m = re.match(r"(\w+):\s+(\d+)\s*kB", line)
        if m:
            kb[m.group(1)] = int(m.group(2))
    return {
        "total_mb": kb["MemTotal"] // 1024 if "MemTotal" in kb else None,
        "available_mb": kb["MemAvailable"] // 1024 if "MemAvailable" in kb else None,
        "swap_total_mb": kb["SwapTotal"] // 1024 if "SwapTotal" in kb else None,
    }


# ---------- lsblk -J -b ----------
def _truthy(v) -> bool | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    return str(v) in ("1", "true")


def parse_lsblk(text: str) -> list[dict]:
    disks = []
    for d in json.loads(text).get("blockdevices", []):
        if d.get("type") != "disk" or d["name"].startswith(("zram", "ram")):
            continue  # skip loop/zram/ram: virtual devices, not hardware
        name, tran, rota = d["name"], d.get("tran"), _truthy(d.get("rota"))
        if name.startswith("nvme") or tran == "nvme":
            kind = "NVMe SSD"
        elif tran == "usb":
            kind = "USB drive"
        elif rota is True:
            kind = "HDD (rotational)"
        elif rota is False:
            kind = "SSD (non-rotational, SATA or other)"
        else:
            kind = "unknown"
        size = int(d["size"]) if d.get("size") else None
        disks.append({
            "name": name,
            "model": (d.get("model") or "").strip() or None,
            "size_gb": round(size / 1e9, 1) if size else None,
            "transport": tran,
            "kind": kind,
        })
    return disks


# ---------- lspci -mm ----------
_GPU_CLASSES = ("VGA compatible controller", "3D controller", "Display controller")


def parse_lspci_gpus(text: str) -> list[dict]:
    gpus = []
    for line in text.splitlines():
        try:
            parts = shlex.split(line)
        except ValueError:
            continue
        if len(parts) >= 4 and parts[1] in _GPU_CLASSES:
            gpus.append({"slot": parts[0], "class": parts[1], "vendor": parts[2], "device": parts[3]})
    return gpus


# ---------- dmidecode -t memory ----------
def parse_dmidecode_memory(text: str) -> dict:
    arrays, devices = [], []
    for raw in re.split(r"\n\s*\n", text):
        lines = [l for l in raw.splitlines() if l.strip() and not l.startswith(("Handle", "#"))]
        if not lines:
            continue
        header = lines[0].strip()
        kv = {}
        for l in lines[1:]:
            if ":" in l:
                k, v = l.split(":", 1)
                kv[k.strip()] = v.strip()
        if header == "Physical Memory Array":
            arrays.append(kv)
        elif header == "Memory Device":
            devices.append(kv)

    maxes = [size_to_mb(a.get("Maximum Capacity", "")) for a in arrays]
    max_mb = sum(m for m in maxes if m) if any(maxes) else None

    mods = []
    for d in devices:
        size = size_to_mb(d.get("Size", ""))
        mods.append({
            "slot": d.get("Locator"),
            "populated": size is not None,
            "size_mb": size,
            "type": d.get("Type") if size else None,
            "speed": d.get("Configured Memory Speed") or d.get("Speed") if size else None,
            "manufacturer": d.get("Manufacturer") if size else None,
        })
    installed = sum(m["size_mb"] or 0 for m in mods)
    return {
        "slots_total": len(mods),
        "slots_populated": sum(m["populated"] for m in mods),
        "installed_mb": installed,
        "max_capacity_mb": max_mb,
        "modules": mods,
    }
