"""Where Claude Code will auto-compact: the effective autoCompactWindow across settings layers."""
from __future__ import annotations

import json, os

MIN_WINDOW = 100000  # Claude Code's documented minimum for autoCompactWindow
COMPACT_RESERVE = 33000  # compaction starts below the setting: live 2026-12-09 preTokens 221613 at 250000 (~28.4k), plus margin


def settings_layers(project_dir: str, home: str) -> list[tuple[str, dict]]:
    paths = [os.path.join(home, ".claude", "settings.json"),
             os.path.join(project_dir, ".claude", "settings.json"),
             os.path.join(project_dir, ".claude", "settings.local.json")]
    layers = []
    for p in paths:
        try:
            with open(p) as f:
                d = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            layers.append((p, d))
    return layers


def _window(v) -> int | None:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= MIN_WINDOW else None


def compaction_point(project_dir: str, model: str | None, home: str) -> int | None:
    top, per_model = None, None
    for _, d in settings_layers(project_dir, home):
        if "autoCompactWindow" in d:
            top = d["autoCompactWindow"]
        entry = (d.get("modelSettings") or {}).get(model) if model and isinstance(d.get("modelSettings"), dict) else None
        if isinstance(entry, dict) and "autoCompactWindow" in entry:
            per_model = entry["autoCompactWindow"]
    return _window(per_model) if per_model is not None else _window(top)
