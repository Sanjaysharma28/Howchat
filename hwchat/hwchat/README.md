# hwchat - a local hardware Q&A assistant for Linux

Ask plain-English questions about your own laptop: *"Is my SSD NVMe?"*, *"Can I add more RAM?"*, *"and what about the GPU?"*

Runs fully on your machine (local model via [Ollama](https://ollama.com)). **Zero runtime dependencies** - Python 3.9+ standard library only.

## Quick start
```bash
ollama pull llama3.1:8b          # any tool-calling model works (e.g. qwen2.5:7b)
python -m hwchat -v              # chat; -v shows which tools the model called
python -m hwchat --offline       # no LLM: keyword routing to the same tools
python -m hwchat --doctor        # which system tools exist on this machine
python -m pytest                 # tests (parsers, safety, agent loop with a stub LLM)
```

## How it works
```
question -> LLM picks tool(s) -> runner executes fixed command -> parser -> JSON -> LLM answers from JSON
```
| File | Role |
|---|---|
| `runner.py` | The only code that runs commands. Allow-list, no shell, timeout, `sudo -n` only |
| `parsers.py` | Pure functions: raw output -> structured data (unit-tested with fixtures) |
| `tools.py` | 6 typed, zero-argument tools + JSON schemas for the model |
| `agent.py` | Tool-calling loop, history for follow-ups, 60s result cache, offline router |
| `llm.py` | Tiny Ollama HTTP client |

## Design decisions
**Why typed tools instead of letting the model run shell commands?** The model never produces a command string, so there is nothing to inject. The allow-list and read-only guarantee hold by construction, not by prompting. A hallucinated tool name is rejected; tool arguments are ignored.

**Root.** The app never runs as root. `dmidecode` runs via `sudo -n` (never prompts). If that fails, the tool returns `needs_root` and the assistant says what it couldn't check and how to fix it. To enable RAM-slot answers, add a rule for exactly one command:
```
youruser ALL=(root) NOPASSWD: /usr/sbin/dmidecode -t memory
```

**Accuracy.** The system prompt forbids answering from memory. Tools return `status`, `source` and a `hint`, so failure is explicit data, not silence. "Max RAM" comes from firmware (SMBIOS), which is sometimes wrong, so the assistant is told to present it as firmware-reported. In VMs slot data is usually absent and the answer is "can't determine".

**Follow-ups.** Message history is kept; tool results are cached 60s, so "and the GPU?" costs one new tool call.

**Portability.** Missing binaries are detected at call time (`not_installed`) rather than crashing; `/proc` and `/sys` are used where possible; `lsblk`/`lscpu` use JSON output to avoid brittle text parsing.

**Privacy.** Nothing leaves the machine. With Ollama on localhost, even the LLM is local.

## Limitations (honest list)
- Small local models sometimes pick the wrong tool or skip calling one; `--offline` exists partly as a deterministic baseline.
- Upgrade advice is limited to what SMBIOS reports; per-slot limits and soldered RAM aren't visible to software.
- SSD vs HDD detection relies on the kernel's rotational flag, which VMs misreport.
- Parsers are tested on fixtures, not yet on a wide range of real hardware. Contributions of `dmidecode`/`lspci` samples welcome.
- Linux/x86 laptops only so far; ARM boards expose different fields.

## Ideas to extend
Battery health (`/sys/class/power_supply`), temperatures, per-tool arguments with strict schemas, evaluation set of 30 questions with expected tool calls.
