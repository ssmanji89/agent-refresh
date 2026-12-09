"""The ask -> ready -> (compaction) cycle, pure: no files, no clock, no environment."""
from __future__ import annotations

import os, time

GIVE_UP = 3  # stops after the ask with no CONTEXT-READY: left alone, then backed off

ASK = ("[agent-refresh] Your context is near the compaction point. Finish the step you are on, start nothing new, and "
       "update your handoff now (the HANDOFF section of your task file, or HANDOFF.md): where the work stands; "
       "everything sent, posted or logged outside this repo and where; what waits on whom and when to check back; "
       "next steps; lessons. Commit it per your repo's rules, then reply exactly CONTEXT-READY: <path to the handoff>")
MISSING = ("[agent-refresh] CONTEXT-READY named %s, which does not exist. Write the handoff there or name the right "
           "path, then reply exactly CONTEXT-READY: <path to the handoff>")
CONTINUE = "Continue from your handoff: %s. Read it first, then carry on with the next step."
PRECOMPACT = ("Begin the summary with exactly this line: Continue from your handoff: %s. Read it first, then carry on "
              "with the next step. After that line, keep only what happened after the handoff was written; the "
              "handoff holds the rest.")


def held(st: dict, now: float) -> str:
    """Why a backed-off session waits ("no answer 3 times; next ask 12:40"), or "". Waits 1, 2, 4, 8 h."""
    n = st.get("n", 0)
    nxt = st.get("at", 0) + 3600 * 2 ** min(n - 1, 3)
    if st.get("stage") != "held" or now >= nxt:
        return ""
    return f"no answer {n} time{'s' * (n > 1)}; next ask {time.strftime('%H:%M', time.localtime(nxt))}"


def resolve_handoff(path: str, cwd: str, project_dir: str) -> str | None:
    if not path:
        return None
    p = os.path.expanduser(path)
    candidates = [p] if os.path.isabs(p) else [os.path.join(d, p) for d in (cwd, project_dir) if d]
    return next((c for c in candidates if os.path.isfile(c)), None)


def step(st: dict, *, event: str, used: int | None, ask_at: float | None, hook_active: bool, path: str,
         resolved: str | None, now: float) -> tuple[str, dict]:
    stage = st.get("stage")
    if stage == "ready":
        return "", st
    if stage == "held":
        if held(st, now):
            return "", st
        stage = None
    if stage == "asked":
        if resolved:
            return "ready", dict(st, stage="ready", path=resolved)
        if event == "tool" or hook_active:
            return "", st
        st = dict(st, stops=st.get("stops", 0) + 1)
        if st["stops"] >= GIVE_UP:
            return "give-up", {"stage": "held", "n": st.get("n", 0) + 1, "at": now}
        return ("missing", st) if path else ("", st)
    if used is None or ask_at is None or used < ask_at or (event == "stop" and hook_active):
        return "", st
    return "ask", {"stage": "asked", "at": now, "stops": 0, "n": st.get("n", 0)}
