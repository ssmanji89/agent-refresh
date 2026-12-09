"""Per-session state files: one small JSON per Claude Code session id."""
from __future__ import annotations

import json, os, re, tempfile, time

SID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


def state_dir() -> str:
    return os.environ.get("AGENT_REFRESH_STATE") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "agent-refresh")


def _path(sid: str) -> str:
    if not SID.match(sid or ""):
        raise ValueError(f"unexpected session id {sid!r}")
    return os.path.join(state_dir(), sid + ".json")


def load(sid: str) -> dict:
    try:
        with open(_path(sid)) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def save(sid: str, st: dict) -> None:
    path = _path(sid)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(st, f)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


def trace(record: dict) -> None:
    os.makedirs(state_dir(), exist_ok=True)
    with open(os.path.join(state_dir(), "debug.log"), "a") as f:
        f.write(json.dumps(dict(record, ts=time.time())) + "\n")


def prune(days: int = 7) -> None:
    d, cutoff = state_dir(), time.time() - days * 86400
    try:
        names = os.listdir(d)
    except OSError:
        return
    for n in names:
        p = os.path.join(d, n)
        try:
            if n.endswith(".json") and os.path.getmtime(p) < cutoff:
                os.remove(p)
        except OSError:
            pass
