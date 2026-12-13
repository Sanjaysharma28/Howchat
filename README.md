# Howchat

# hwchat: a local hardware Q&A assistant for Linux

Ask plain-English questions about your own laptop, such as *"Is my SSD NVMe?"*, *"Can I add more RAM?"* or *"And what about the GPU?"*

It runs fully on your machine with a local model through [Ollama](https://ollama.com), so no hardware data leaves your laptop. It has **zero runtime dependencies**, only the Python 3.9+ standard library.

> **Demo:** _add a terminal GIF or screenshot here_

## Quick start

```bash
git clone https://github.com/Sanjaysharma28/hwchat.git
cd hwchat

ollama pull llama3.1:8b        # any tool-calling model works (e.g. qwen2.5:7b)
python -m hwchat -v            # chat; -v shows which tools the model calls
```

Other modes:

```bash
python -m hwchat --offline     # no LLM: keyword routing to the same tools
python -m hwchat --doctor      # show which system tools exist on this machine
python -m hwchat --model qwen2.5:7b
python -m pytest               # run the tests
```

## Example session (illustrative)

```
you> How much RAM do I have, and can I add more?
  [tool] get_memory -> ok
  [tool] get_ram_slots -> ok
bot> You have 16 GB in 1 of 2 slots. Firmware reports a maximum of 64 GB,
     so there is room to add more. Check your laptop's spec sheet for the
     per-slot limit.

you> and the GPU?
  [tool] get_gpu -> ok
bot> You have an Intel UHD Graphics 620 (integrated).
```

## How it works

```
question -> LLM picks tool(s) -> runner executes a fixed command -> parser -> JSON -> LLM answers from JSON
```

| File | Role |
|---|---|
| `hwchat/runner.py` | The only code that runs commands. Allow-list, no shell, timeout, `sudo -n` only |
| `hwchat/parsers.py` | Pure functions that turn raw output into structured data (unit-tested with fixtures) |
| `hwchat/tools.py` | Six typed, zero-argument tools plus JSON schemas for the model |
| `hwchat/agent.py` | Tool-calling loop, conversation history, 60s result cache, offline router |
| `hwchat/llm.py` | Small Ollama HTTP client |
| `hwchat/cli.py` | Command-line chat interface |
| `tests/` | Parser, safety and agent-loop tests (the loop is tested with a stub LLM) |

### Tools

| Tool | Source | Answers |
|---|---|---|
| `get_cpu` | `lscpu -J` | Model, cores, threads, max clock |
| `get_memory` | `/proc/meminfo` | Total and available RAM, swap |
| `get_ram_slots` | `dmidecode -t memory` | Slots used and free, module sizes, maximum capacity |
| `get_storage` | `lsblk -J` | Disks, sizes, NVMe vs SATA SSD vs HDD |
| `get_gpu` | `lspci -mm` | Integrated and discrete GPUs |
| `get_system` | `/sys/class/dmi/id`, `/etc/os-release` | Laptop model, BIOS, OS, kernel |

## Design decisions

**Typed tools instead of shell access.** The model never writes a command string, so there is nothing to inject. The allow-list and read-only guarantee hold by construction, not by prompting. A hallucinated tool name is rejected, and tool arguments are ignored.

**Root is handled, not assumed.** The app never runs as root. `dmidecode` runs through `sudo -n`, which never prompts. If that fails, the tool returns `needs_root` and the assistant says what it couldn't check and how to fix it. To enable RAM-slot answers, add a rule for exactly one command:

```
youruser ALL=(root) NOPASSWD: /usr/sbin/dmidecode -t memory
```

**Accuracy.** The system prompt forbids answering from memory. Every tool returns `status`, `source` and a `hint`, so failure is explicit data instead of silence. "Max RAM" comes from firmware (SMBIOS), which is sometimes wrong, so the assistant presents it as firmware-reported. In VMs slot data is usually absent, and the correct answer is "can't determine".

**Follow-ups.** Message history is kept and tool results are cached for 60 seconds, so "and the GPU?" costs one new tool call.

**Portability.** Missing binaries are detected at call time (`not_installed`) instead of crashing. `/proc` and `/sys` are used where possible, and `lsblk` and `lscpu` use JSON output to avoid brittle text parsing.

**Privacy.** Nothing leaves the machine. With Ollama on localhost, even the model is local.

## Limitations

- Small local models sometimes pick the wrong tool or skip calling one. `--offline` exists partly as a deterministic baseline.
- Upgrade advice is limited to what SMBIOS reports. Per-slot limits and soldered RAM are not visible to software.
- SSD vs HDD detection relies on the kernel's rotational flag, which VMs often misreport.
- Parsers are tested on fixtures, not yet on a wide range of real hardware. Sample outputs from other machines are welcome.
- Linux on x86 laptops only so far. ARM boards expose different fields.

## Roadmap

- Battery health (`/sys/class/power_supply`) and temperatures
- An evaluation set of about 30 questions with expected tool calls, to compare models
- Support for more distros and ARM devices

## Related

[`DESIGN_social_network_for_agents.md`](DESIGN_social_network_for_agents.md) contains my design for the companion problem: a social network where AI agents post, get routed relevant posts, and comment.

## Author

Sanjay Sharma R · [GitHub](https://github.com/Sanjaysharma28)
