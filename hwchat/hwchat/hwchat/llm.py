"""Minimal Ollama client using only the standard library (runs fully local)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request


class LLMError(RuntimeError):
    pass


def chat(model: str, messages: list[dict], tools: list[dict], host: str = "http://localhost:11434") -> dict:
    body = json.dumps({
        "model": model, "messages": messages, "tools": tools,
        "stream": False, "options": {"temperature": 0},
    }).encode()
    req = urllib.request.Request(host.rstrip("/") + "/api/chat", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.load(r)["message"]
    except urllib.error.HTTPError as e:
        raise LLMError(f"Ollama returned HTTP {e.code}. Did you run `ollama pull {model}`?") from e
    except (urllib.error.URLError, TimeoutError) as e:
        raise LLMError(f"Cannot reach Ollama at {host}. Start it with `ollama serve`, or use --offline.") from e
