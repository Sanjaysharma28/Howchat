from __future__ import annotations

import argparse

from . import runner
from .agent import Agent, offline_answer
from .llm import LLMError


def main() -> None:
    ap = argparse.ArgumentParser(prog="hwchat", description="Ask questions about this Linux machine's hardware.")
    ap.add_argument("--model", default="llama3.1:8b", help="Ollama model with tool-calling support")
    ap.add_argument("--host", default="http://localhost:11434")
    ap.add_argument("--offline", action="store_true", help="No LLM: keyword routing to the same tools")
    ap.add_argument("--doctor", action="store_true", help="Show which system tools are available and exit")
    ap.add_argument("-v", "--verbose", action="store_true", help="Show which tools are called")
    a = ap.parse_args()

    if a.doctor:
        for k, ok in runner.available().items():
            print(f"{'OK     ' if ok else 'MISSING'} {k}")
        return

    agent = None if a.offline else Agent(a.model, a.host)
    print(f"hwchat ({'offline' if a.offline else a.model}) - ask about your hardware. Type 'quit' to exit.")
    while True:
        try:
            q = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if q.lower() in ("quit", "exit", ":q"):
            break
        if not q:
            continue
        try:
            print("bot>", offline_answer(q) if a.offline else agent.ask(q, a.verbose))
        except LLMError as e:
            print("error:", e)
