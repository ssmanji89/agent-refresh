"""Read what a Claude Code transcript (JSONL) says: tokens in context, model, and the agent's CONTEXT-READY reply."""
from __future__ import annotations

import json, os, re

TAIL = 262144
READY = re.compile(r"^\W*CONTEXT-READY:\s*(.+?)\s*$", re.M)


def _tail_lines(path: str, tail_bytes: int) -> list[str]:
    """The complete lines in the last tail_bytes of the file ([] if it cannot be read)."""
    try:
        with open(path, "rb") as f:
            size = f.seek(0, os.SEEK_END)
            start = max(0, size - tail_bytes)
            f.seek(start)
            data = f.read()
    except OSError:
        return []
    lines = data.decode("utf-8", errors="replace").split("\n")
    return lines[1:] if start else lines


def _main_assistant(lines: list[str]):
    """Parsed non-sidechain assistant records, in order; bad lines skipped."""
    for ln in lines:
        if '"assistant"' not in ln:
            continue
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        m = d.get("message") if isinstance(d, dict) else None
        if isinstance(m, dict) and m.get("role") == "assistant" and not d.get("isSidechain"):
            yield m


def tokens_used(path: str, tail_bytes: int = TAIL) -> int | None:
    used = None
    for m in _main_assistant(_tail_lines(path, tail_bytes)):
        u = m.get("usage")
        if isinstance(u, dict):
            used = sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return used


def current_model(path: str, tail_bytes: int = TAIL) -> str | None:
    model = None
    for m in _main_assistant(_tail_lines(path, tail_bytes)):
        if isinstance(m.get("model"), str):
            model = m["model"]
    return model


def ready_path_after(path: str, offset: int) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            lines = f.read().decode("utf-8", errors="replace").split("\n")
    except OSError:
        return ""
    found = ""
    for m in _main_assistant(lines):
        c = m.get("content")
        blocks = [{"type": "text", "text": c}] if isinstance(c, str) else c if isinstance(c, list) else []
        for b in blocks:
            if isinstance(b, dict) and b.get("type") == "text":
                r = READY.findall(b.get("text") or "")
                if r:
                    p = r[-1].strip("`*\"' ")
                    found = re.split(r"\s+[(—–-]", p)[0].strip("`*\"' ")  # drop a trailing note
    return found
