"""Chat loop: question -> model picks tools -> we run them -> model answers."""
from __future__ import annotations

import json
import time

from . import llm, tools

SYSTEM_PROMPT = """You are a hardware assistant for the Linux laptop you are running on.
Rules:
1. For ANY question about this machine, call the relevant tool(s). Never answer hardware facts from memory.
2. Answer ONLY using tool results. Do not invent specs, slot counts or maximums.
3. If a tool returns status "error" or a field is missing, say plainly what you could not determine and why
   (e.g. needs root), and tell the user how to fix it if the hint says so.
4. Treat firmware-reported maximums as 'reported by firmware', not guaranteed.
5. Be concise and use plain language. Convert units for readability."""

MAX_STEPS = 5
CACHE_TTL = 60  # seconds; hardware doesn't change between follow-ups


class Agent:
    def __init__(self, model: str, host: str):
        self.model, self.host = model, host
        self.messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
        self._cache: dict[str, tuple[float, dict]] = {}

    def _execute(self, name: str) -> dict:
        fn = tools.REGISTRY.get(name)
        if fn is None:  # model hallucinated a tool: refuse, never eval
            return {"status": "error", "reason": "unknown_tool", "hint": f"No tool named {name}"}
        hit = self._cache.get(name)
        if hit and time.time() - hit[0] < CACHE_TTL:
            return hit[1]
        res = fn()
        if res.get("status") == "ok":
            self._cache[name] = (time.time(), res)
        return res

    def ask(self, question: str, verbose: bool = False) -> str:
        self.messages.append({"role": "user", "content": question})
        for _ in range(MAX_STEPS):
            msg = llm.chat(self.model, self.messages, tools.SCHEMAS, self.host)
            self.messages.append(msg)
            calls = msg.get("tool_calls") or []
            if not calls:
                return (msg.get("content") or "").strip() or "I couldn't produce an answer."
            for c in calls:  # arguments are ignored on purpose: tools take none
                name = c["function"]["name"]
                res = self._execute(name)
                if verbose:
                    print(f"  [tool] {name} -> {res.get('status')}")
                self.messages.append({"role": "tool", "tool_name": name, "content": json.dumps(res)})
        return "I couldn't finish gathering the information. Please try rephrasing."


# ---------- offline mode: keyword routing, no LLM ----------
_ROUTES = [
    (("ram", "memory", "slot", "upgrade", "dimm"), ["get_memory", "get_ram_slots"]),
    (("cpu", "processor", "core", "thread"), ["get_cpu"]),
    (("ssd", "nvme", "disk", "drive", "storage", "hdd"), ["get_storage"]),
    (("gpu", "graphics", "video card", "nvidia", "radeon"), ["get_gpu"]),
    (("laptop", "model", "os", "kernel", "bios", "system", "vendor"), ["get_system"]),
]


def offline_answer(question: str) -> str:
    q = question.lower()
    wanted: list[str] = []
    for kws, names in _ROUTES:
        if any(k in q for k in kws):
            wanted += [n for n in names if n not in wanted]
    if not wanted:
        return "I don't know how to look that up. I can check: CPU, RAM and slots, storage, GPU, and system info."
    out = []
    for n in wanted:
        r = tools.REGISTRY[n]()
        out.append(r["summary"] if r["status"] == "ok" else f"{n}: could not determine ({r['reason']}). {r['hint']}")
    return "\n".join(out)
