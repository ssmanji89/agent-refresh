"""Read what a Claude Code transcript (JSONL) says: tokens in context, model, and the agent's CONTEXT-READY reply."""
from __future__ import annotations

import json, os, re

TAIL = 262144
MAX_TAIL = TAIL * 64  # 16MB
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
    """Parsed non-sidechain assistant records, in order, with None marking a compaction; bad lines skipped."""
    for ln in lines:
        if '"compact_boundary"' in ln:
            yield None
            continue
        if '"assistant"' not in ln:
            continue
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        m = d.get("message") if isinstance(d, dict) else None
        if isinstance(m, dict) and m.get("role") == "assistant" and not d.get("isSidechain"):
            yield m


def _last_main(path: str, pick, tail_bytes: int, since_compaction: bool = False):
    """pick() of the newest main-thread assistant message that has a value, widening the tail
    x4 up to MAX_TAIL when large attachments or tool output push every assistant line out of it.
    since_compaction: values from before the last compaction are stale, so give None instead."""
    while True:
        found, compacted = None, False
        for m in _main_assistant(_tail_lines(path, tail_bytes)):
            if m is None:
                if since_compaction:
                    found, compacted = None, True
                continue
            v = pick(m)
            if v is not None:
                found = v
        if found is not None or compacted or tail_bytes >= MAX_TAIL:
            return found
        tail_bytes *= 4


def _usage(m: dict) -> int | None:
    u = m.get("usage")
    return sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")) \
        if isinstance(u, dict) else None


def tokens_used(path: str, tail_bytes: int = TAIL) -> int | None:
    return _last_main(path, _usage, tail_bytes, since_compaction=True)


def current_model(path: str, tail_bytes: int = TAIL) -> str | None:
    return _last_main(path, lambda m: m["model"] if isinstance(m.get("model"), str) else None, tail_bytes)


def ready_path_after(path: str, offset: int) -> str:
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            lines = f.read().decode("utf-8", errors="replace").split("\n")
    except OSError:
        return ""
    found = ""
    for m in _main_assistant(lines):
        if m is None:  # a compaction between the ask and the reply
            continue
        c = m.get("content")
        blocks = [{"type": "text", "text": c}] if isinstance(c, str) else c if isinstance(c, list) else []
        for b in blocks:
            if isinstance(b, dict) and b.get("type") == "text":
                r = READY.findall(b.get("text") or "")
                if r:
                    p = r[-1].strip("`*\"' ")
                    found = re.split(r"\s+[(—–-]", p)[0].strip("`*\"' ")  # drop a trailing note
    return found
