# agent-refresh (Claude Code plugin)

A Claude Code session near its compaction point writes its own handoff, compaction fires early, and the compacted context carries on from that handoff — in the Claude desktop app and the CLI, with nobody typing `/compact` or `/clear`.

This is a fork of [Benjmhart/agent-refresh](https://github.com/Benjmhart/agent-refresh), which does the same job on Linux from outside Claude Code (a systemd timer that types `/clear` into tmux/herdr panes). This fork does it from inside, as a plugin, so it also works on macOS and in the desktop app.

## How a refresh goes

1. Context reaches 85% of the compaction point. After the next tool call (or when the agent stops), agent-refresh asks once:
   > [agent-refresh] Your context is near the compaction point. Finish the step you are on, start nothing new, and update your handoff now (the HANDOFF section of your task file, or HANDOFF.md): where the work stands; everything sent, posted or logged outside this repo and where; what waits on whom and when to check back; next steps; lessons. Commit it per your repo's rules, then reply exactly CONTEXT-READY: <path to the handoff>
2. The agent writes the handoff and replies `CONTEXT-READY: <path>`. agent-refresh checks the file exists, then gets out of the way; work goes on.
3. Claude Code auto-compacts at `autoCompactWindow`. agent-refresh tells the summary to open with "Continue from your handoff: <path>" and keep only what happened after the handoff.
4. Right after compaction it adds: "Continue from your handoff: <path>. Read it first, then carry on with the next step." The turn keeps going.

It never blocks a stop twice in a row, never interrupts a turn, and backs off when the agent does not answer: after 3 stops with no `CONTEXT-READY`, it waits 1, 2, 4, then 8 hours before asking again. Any error in its hooks lets the agent carry on (one `agent-refresh:` line on stderr).

## Install

```
/plugin install agent-refresh --marketplace ssmanji89/agent-refresh
```

or from a shell:

```
claude plugin marketplace add ssmanji89/agent-refresh
claude plugin install agent-refresh@agent-refresh
```

Then run `/agent-refresh:setup` once per machine. A plugin cannot set `autoCompactWindow` itself, so setup shows your current value in every settings file, proposes one (400000 for 1M-context models, `--window 200k` gives 150000), and writes `~/.claude/settings.json` only after you say yes. Without a numeric `autoCompactWindow`, agent-refresh stands down.

`/agent-refresh:status` lists recent sessions: stage, tokens in context, handoff path, back-off.

## Settings

- `autoCompactWindow` (Claude Code setting, set by setup): where compaction fires. Keep at least 100k tokens of headroom below the model's window: a value too close to the window, or too low for the tool output of one turn, makes Claude Code stop with "Autocompact is thrashing". It must also sit well above a new session's starting size, which hook output and skill lists can push past 100k tokens: a 150000 window thrashed immediately on a 149k start. A `modelSettings.<model>.autoCompactWindow` entry is honored.
- `ask_at_ratio` (plugin option, default 0.85): ask for the handoff at this fraction of the real compaction point, which Claude Code puts about 28k below `autoCompactWindow` (agent-refresh subtracts 33k).
- `AGENT_REFRESH_STATE` (environment): where per-session state lives; default `~/.local/state/agent-refresh`.
- `AGENT_REFRESH_DEBUG` (environment, e.g. through a settings file's `env`): any value appends one JSON line per hook call to `debug.log` in the state folder.

## Why compaction, not `/clear`

A clean `/clear` is what upstream does, and it is cleaner than a summary. On the desktop app it cannot be done unattended: a test on 2026-12-09 showed that clearing a desktop session leaves nothing running until the next message arrives (no `SessionStart` hook fires, a new session id starts on the next message), so nothing can restart the work. Auto-compaction stays inside the running turn, so the work continues. The summary that rides along is about 2k characters.

## Running beside other post-compaction hooks

Other plugins' carry-forward hooks may also inject context after compaction. agent-refresh adds only its one "Continue from your handoff" line, so the two do not conflict.

## Tests

```
python3 -m unittest discover -s tests -v
```

Python 3.9 or later, standard library only. The manual desktop check is in [docs/LIVE-TEST.md](docs/LIVE-TEST.md).

MIT licensed. Upstream by Ben Hart; plugin fork by ssmanji89.
