"""agent-refresh setup | status — one-time autoCompactWindow setup (with consent) and a per-session view."""
from __future__ import annotations

import argparse, json, os, sys, tempfile, time

from agent_refresh import state
from agent_refresh.machine import held
from agent_refresh.settings import MIN_WINDOW, compaction_point, settings_layers
from agent_refresh.transcript import tokens_used

HEADROOM = 100000  # tokens a single turn's tool output may need above the compaction point (thrash guard)


def proposal(window: int) -> int:
    return 400000 if window >= 1_000_000 else 150000


def check_value(value: int, window: int) -> tuple[bool, str]:
    if value < MIN_WINDOW:
        return False, f"refused: {value} is below Claude Code's minimum autoCompactWindow of {MIN_WINDOW}"
    if window - value < HEADROOM:
        return True, (f"warning: {value} leaves {window - value} tokens of headroom below the {window}-token window; "
                      f"large tool output in one turn can make auto-compaction thrash")
    return True, ""


def setup(argv: list[str], home: str, project_dir: str) -> int:
    ap = argparse.ArgumentParser(prog="agent-refresh setup")
    ap.add_argument("--window", choices=("1m", "200k"), default="1m")
    ap.add_argument("--value", type=int)
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args(argv)
    window = 1_000_000 if a.window == "1m" else 200_000
    value = a.value if a.value is not None else proposal(window)
    for path, d in settings_layers(project_dir, home):
        per_model = {k: v.get("autoCompactWindow") for k, v in (d.get("modelSettings") or {}).items()
                     if isinstance(v, dict) and "autoCompactWindow" in v}
        print(f"{path}: autoCompactWindow = {d.get('autoCompactWindow', '(unset)')}"
              + (f"; modelSettings {per_model}" if per_model else ""))
    print(f"effective (no model entry): {compaction_point(project_dir, None, home) or 'none — agent-refresh stands down'}")
    ok, why = check_value(value, window)
    print(f"proposed: autoCompactWindow = {value} in {os.path.join(home, '.claude', 'settings.json')}")
    if why:
        print(why)
    if not ok:
        return 1
    if not a.yes:
        print(f"to apply: agent-refresh setup --value {value} --yes" + (" --window 200k" if a.window == "200k" else ""))
        return 0
    return _write(os.path.join(home, ".claude", "settings.json"), value)


def _write(path: str, value: int) -> int:
    try:
        with open(path) as f:
            d = json.load(f)
    except FileNotFoundError:
        d = {}
    except (OSError, ValueError) as e:
        print(f"refused: cannot read {path} ({e}); fix it by hand first")
        return 1
    if not isinstance(d, dict):
        print(f"refused: {path} is not a JSON object")
        return 1
    d["autoCompactWindow"] = value
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    with os.fdopen(fd, "w") as f:
        json.dump(d, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    with open(path) as f:
        got = json.load(f).get("autoCompactWindow")
    print(f"read back: autoCompactWindow = {got}")
    return 0 if got == value else 1


def status(argv: list[str]) -> int:
    d = state.state_dir()
    try:
        files = sorted((os.path.join(d, n) for n in os.listdir(d) if n.endswith(".json")),
                       key=os.path.getmtime, reverse=True)
    except OSError:
        files = []
    if not files:
        print("no sessions yet")
        return 0
    print("session\tstage\ttokens\thandoff\tback-off")
    for f in files:
        sid = os.path.basename(f)[:-5]
        st = state.load(sid)
        used = tokens_used(st["transcript_path"]) if st.get("transcript_path") else None
        until = held(st, time.time())
        print(f"{sid}\t{st.get('stage') or 'none'}\t{used if used is not None else '?'}\t{st.get('path', '')}\t{until}")
    return 0


def main(argv: list[str]) -> int:
    if argv[:1] == ["setup"]:
        return setup(argv[1:], os.path.expanduser("~"), os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    if argv[:1] == ["status"]:
        return status(argv[1:])
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
