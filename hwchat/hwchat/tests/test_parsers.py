import json
from hwchat import parsers, runner, tools, agent

DMI = """# dmidecode 3.3
Getting SMBIOS data from sysfs.

Handle 0x0007, DMI type 16, 23 bytes
Physical Memory Array
\tLocation: System Board Or Motherboard
\tMaximum Capacity: 64 GB
\tNumber Of Devices: 2

Handle 0x0008, DMI type 17, 40 bytes
Memory Device
\tSize: 16 GB
\tLocator: DIMM A
\tType: DDR4
\tSpeed: 2667 MT/s
\tManufacturer: Samsung
\tConfigured Memory Speed: 2667 MT/s

Handle 0x0009, DMI type 17, 40 bytes
Memory Device
\tSize: No Module Installed
\tLocator: DIMM B
\tType: Unknown
"""

LSBLK = json.dumps({"blockdevices": [
    {"name": "nvme0n1", "type": "disk", "size": 512110190592, "tran": "nvme", "rota": False, "model": "Samsung SSD 970 "},
    {"name": "sda", "type": "disk", "size": 1000204886016, "tran": "sata", "rota": True, "model": "WDC WD10"},
    {"name": "loop0", "type": "loop", "size": 1000, "tran": None, "rota": False, "model": None},
]})

LSPCI = '''00:02.0 "VGA compatible controller" "Intel Corporation" "UHD Graphics 620" -r07 "Dell" "0832"
01:00.0 "3D controller" "NVIDIA Corporation" "GP108M [GeForce MX150]" -ra1 "Dell" "0832"
00:1f.3 "Audio device" "Intel Corporation" "Sunrise Point-LP HD Audio" -r21 "Dell" "0832"
'''

LSCPU = json.dumps({"lscpu": [
    {"field": "Architecture:", "data": "x86_64"},
    {"field": "CPU(s):", "data": "8"},
    {"field": "Model name:", "data": "Intel(R) Core(TM) i5-8250U", "children": [
        {"field": "Thread(s) per core:", "data": "2"},
        {"field": "Core(s) per socket:", "data": "4"},
        {"field": "Socket(s):", "data": "1"}]},
    {"field": "CPU max MHz:", "data": "3400.0000"},
]})


def test_dmidecode():
    d = parsers.parse_dmidecode_memory(DMI)
    assert d["slots_total"] == 2 and d["slots_populated"] == 1
    assert d["installed_mb"] == 16384 and d["max_capacity_mb"] == 65536
    assert d["modules"][1]["populated"] is False


def test_dmidecode_vm_has_no_slots():
    assert parsers.parse_dmidecode_memory("# dmidecode 3.3\n")["slots_total"] == 0


def test_lsblk_classification():
    disks = parsers.parse_lsblk(LSBLK)
    assert [d["name"] for d in disks] == ["nvme0n1", "sda"]  # loop device ignored
    assert disks[0]["kind"] == "NVMe SSD" and disks[1]["kind"].startswith("HDD")


def test_lspci_gpus_only():
    g = parsers.parse_lspci_gpus(LSPCI)
    assert len(g) == 2 and g[1]["vendor"] == "NVIDIA Corporation"


def test_lscpu_nested_children():
    c = parsers.parse_lscpu(LSCPU)
    assert c["cores_per_socket"] == 4 and c["threads_per_core"] == 2 and c["max_mhz"] == 3400.0


def test_meminfo():
    m = parsers.parse_meminfo("MemTotal:       16314508 kB\nMemAvailable:    8000000 kB\nSwapTotal: 2097148 kB\n")
    assert m["total_mb"] == 15932


def test_runner_rejects_unlisted_command():
    assert runner.run("rm -rf /").status == "not_allowed"


def test_unknown_tool_is_refused():
    a = agent.Agent("x", "http://localhost:1")
    assert a._execute("os.system")["reason"] == "unknown_tool"


def test_missing_binary_degrades_gracefully(monkeypatch):
    monkeypatch.setattr(runner.shutil, "which", lambda *a, **k: None)
    r = tools.get_gpu()
    assert r["status"] == "error" and r["reason"] == "not_installed"


def test_ram_slots_needs_root_message(monkeypatch):
    monkeypatch.setattr(runner, "run", lambda k, timeout=5: runner.Result("needs_root"))
    r = tools.get_ram_slots()
    assert r["reason"] == "needs_root" and "sudoers" in r["hint"]


def test_ram_slots_summary(monkeypatch):
    monkeypatch.setattr(runner, "run", lambda k, timeout=5: runner.Result("ok", output=DMI))
    s = tools.get_ram_slots()["summary"]
    assert "1 of 2 slots" in s and "64 GB" in s and "48 GB of headroom" in s


def test_offline_unknown_question():
    assert "don't know" in agent.offline_answer("what's the weather?")


def test_agent_loop_with_stub_llm(monkeypatch):
    """Model asks for a tool, we run it, model answers from the tool result."""
    calls = []

    def fake_chat(model, messages, tool_schemas, host):
        calls.append(messages[-1]["role"])
        if messages[-1]["role"] == "user":
            return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "get_memory", "arguments": {}}}]}
        assert messages[-1]["role"] == "tool" and "MemTotal" not in messages[-1]["content"]  # structured, not raw
        return {"role": "assistant", "content": "You have RAM."}

    monkeypatch.setattr(agent.llm, "chat", fake_chat)
    a = agent.Agent("m", "h")
    assert a.ask("how much ram?") == "You have RAM."
    assert calls == ["user", "tool"]
    a.ask("again?")  # follow-up reuses history; tool result is cached
    assert len(a.messages) > 5


def test_zram_ignored():
    j = json.dumps({"blockdevices": [{"name": "zram0", "type": "disk", "size": 0, "tran": None, "rota": False, "model": None}]})
    assert parsers.parse_lsblk(j) == []
