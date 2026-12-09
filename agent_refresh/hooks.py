"""Claude Code hook handlers. handle() does the I/O around the pure machine; main() never fails the hook."""
from __future__ import annotations

import json, math, os, sys, time

from agent_refresh import state
from agent_refresh.machine import ASK, CONTINUE, MISSING, PRECOMPACT, held, resolve_handoff, step
from agent_refresh.settings import COMPACT_RESERVE, compaction_point
from agent_refresh.transcript import current_model, ready_path_after, tokens_used

DEFAULT_RATIO = 0.85


def ask_ratio(env: dict) -> float:
    raw = env.get("CLAUDE_PLUGIN_OPTION_ASK_AT_RATIO") or env.get("CLAUDE_PLUGIN_OPTION_ask_at_ratio") or ""
    try:
        r = float(raw)
    except ValueError:
        return DEFAULT_RATIO
    return r if math.isfinite(r) and 0 < r < 1 else DEFAULT_RATIO


def _context(event: str, data: dict, st: dict, env: dict, home: str, now: float) -> str:
    t, cwd = data["transcript_path"], data.get("cwd") or ""
    project_dir = env.get("CLAUDE_PROJECT_DIR") or cwd
    if st.get("stage") == "ready" or held(st, now):
        return ""  # fast path: no transcript reads on every tool call
    point = compaction_point(project_dir, current_model(t), home)
    path = ready_path_after(t, st.get("offset", 0)) if st.get("stage") == "asked" else ""
    used, ask_at = tokens_used(t), (point - COMPACT_RESERVE) * ask_ratio(env) if point else None
    act, new = step(st, event="tool" if event == "post-tool-use" else "stop", used=used,
                    ask_at=ask_at, hook_active=bool(data.get("stop_hook_active")),
                    path=path, resolved=resolve_handoff(path, cwd, project_dir), now=now)
    if env.get("AGENT_REFRESH_DEBUG"):
        state.trace({"event": event, "sid": data["session_id"], "used": used, "ask_at": ask_at,
                     "stage": st.get("stage"), "act": act, "project_dir": project_dir})
    new = dict(new, transcript_path=t)
    if act == "ask":
        new["offset"] = os.path.getsize(t)
    if new != st:
        state.save(data["session_id"], new)
    if event == "post-tool-use":
        return json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": ASK}}) \
            if act == "ask" else ""
    if act == "ask":
        return json.dumps({"decision": "block", "reason": ASK})
    if act == "missing":
        return json.dumps({"decision": "block", "reason": MISSING % path})
    return ""


def handle(event: str, data: dict, env: dict, home: str, now: float) -> str:
    sid = data["session_id"]
    st = state.load(sid)
    if event in ("stop", "post-tool-use"):
        return _context(event, data, st, env, home, now)
    if event == "pre-compact":
        return PRECOMPACT % st["path"] if st.get("stage") == "ready" else ""
    if event == "session-start":
        state.prune()
        if data.get("source") == "compact" and st.get("stage") == "ready":
            state.save(sid, {})
            return json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                      "additionalContext": CONTINUE % st["path"]}})
        return ""
    raise ValueError(f"unknown event {event!r}")


def main(argv: list[str]) -> int:
    try:
        data = json.loads(sys.stdin.read())
        if not isinstance(data, dict):
            raise ValueError("hook input is not a JSON object")
        out = handle(argv[0], data, dict(os.environ), os.path.expanduser("~"), time.time())
        if os.environ.get("AGENT_REFRESH_DEBUG"):
            state.trace({"event": argv[0], "sid": data.get("session_id"), "out": out[:120]})
        if out:
            print(out)
    except Exception as e:  # fail open: a broken hook must never block the agent
        msg = (str(e).splitlines() or [type(e).__name__])[0]
        print("agent-refresh: " + msg, file=sys.stderr)
        if os.environ.get("AGENT_REFRESH_DEBUG"):
            try:
                state.trace({"event": argv[0] if argv else "", "error": msg})
            except Exception:
                pass
    return 0
