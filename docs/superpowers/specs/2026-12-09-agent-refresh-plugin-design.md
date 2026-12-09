# agent-refresh as a Claude Code plugin — design

Date: 2026-12-09. Status: draft for owner approval. Upstream: https://github.com/Benjmhart/agent-refresh (MIT, 0.1.3, Python, Linux-only).

## Intent and the why

The owner runs all-day ticket work in Claude Code sessions, mostly in the Claude desktop app (Code tab) on macOS. Those sessions run out of context mid-day. When Claude Code compacts on its own, the summary keeps the gist but drops what a ticket day needs: which notes and emails went out, which time windows were logged, what waits on whom. Upstream agent-refresh solves this on Linux by having the agent write its own handoff and then starting a fresh context from it, but it drives sessions from outside (systemd timer, `/proc`, typing `/clear` into tmux/herdr panes) and cannot run on the owner's Mac or in the desktop app.

The fork keeps upstream's core idea — **the agent writes its own handoff before the context is reset, and the reset context continues from that handoff** — and reimplements it from inside Claude Code as a plugin, so it works in the desktop app and the CLI, with nobody typing `/compact` or `/clear`.

## Goals

1. A standalone fork repo that installs as a Claude Code plugin from its own marketplace (`.claude-plugin/marketplace.json` + `plugin.json`).
2. When a session's context crosses a threshold, the agent is asked once to write or update its handoff and reply `CONTEXT-READY: <path>`.
3. Compaction then happens automatically, earlier than Claude Code's default, and the compacted context opens with "Continue from your handoff: <path>. Read it first, then carry on with the next step."
4. Works in the desktop app and the CLI, macOS and Linux, with no external daemon.
5. Never interrupts a turn, never loops the agent, and backs off when the agent ignores the ask (upstream's 3-idle-stops give-up, then 1, 2, 4, 8 h).

## Non-goals

- A true empty-context reset (`/clear`) on desktop. Ruled out by the 2026-12-09 test below.
- Upstream's tmux/herdr pane driver. The owner first chose "both modes, Linux on plain tmux"; the design dropped it because `autoCompactWindow` gives the same result in the Linux CLI with no daemon. (Design call, owner can reverse.)
- Writing the handoff for the agent. The agent writes it; the plugin only asks, checks the file exists, and points at it.
- Any client-specific or organization-specific logic. The plugin is client-agnostic.

## Anti-goals (failure even if it "works")

- The agent stops doing its task to babysit the plugin, or is asked repeatedly in a loop.
- Compaction thrashing (Claude Code ends the turn with "Autocompact is thrashing") because the compaction point was set too low.
- A conflicting or doubled handoff instruction when another plugin's carry-forward hooks also fire after compaction.
- Silent failure: the agent replies CONTEXT-READY for a file that does not exist, and the compacted context is pointed at nothing.

## Evidence this design rests on (2026-12-09 throwaway test, desktop app, Haiku session)

| Question | Result |
|---|---|
| Does desktop `clear_session` fire `SessionStart(clear)` so an `asyncRewake` hook can restart work? | No. No hook fired during 54 s idle; a new session id started with `source: startup` only when the next message arrived. |
| Is `autoCompactWindow` honored in desktop? | Yes. Auto compaction fired (`trigger: auto`). |
| Does work continue through auto compaction? | Yes. An 18-read task finished across 3 compactions in one turn. |
| Does `SessionStart(compact)` fire, same session? | Yes, same session id, in-process. |
| Can `PreCompact` stdout steer the summary? | Partly. It is added to the default instructions: the summary led with the requested line but stayed ~1.7–2.3k chars. |
| Risk | `autoCompactWindow: 100000` with ~25k-token reads tripped the thrash guard and ended the turn with an error. |

Documented facts used (code.claude.com/docs/en/hooks, /settings-reference, /plugins-reference): Stop hook `{"decision":"block","reason":...}` and `stop_hook_active`; `SessionStart` sources `startup|resume|clear|compact|fork` and `hookSpecificOutput.additionalContext` (10k-char cap); `PreCompact` `trigger` and stdout-as-summary-instructions; `autoCompactWindow` (tokens ≥ 100000 or `"auto"`, any settings file, also per model under `modelSettings`); plugin `userConfig` exposed to hooks as `CLAUDE_PLUGIN_OPTION_<KEY>`; plugin `bin/` on the Bash tool's PATH. Hooks get no context-usage field; the status line does (`context_window.*`).

## Approaches considered

- **A. Lean compaction (chosen).** Stop hook asks for the handoff before the compaction point; `autoCompactWindow` makes compaction fire early; `PreCompact` and `SessionStart(compact)` point the new context at the handoff. Zero restart delay, every mechanism verified in desktop. Trade-off: a ~2k-char summary rides along, so the context is lean, not empty.
- **B. Clean slate on desktop** (agent calls `clear_session("self")`, a `SessionStart(clear)` `asyncRewake` hook restarts the turn). Owner's first pick; ruled out by the test: desktop clear leaves nothing running to restart the session.
- **B′. Cron restart after clear.** Rejected by the owner (≥1–2 min delay) and by the test (the session process, and its crons, are gone after a desktop clear).
- **Upstream pane driver, packaged.** Linux/tmux only; not the owner's environment.
- **Headless `claude -p "/compact" --resume`.** Undocumented, races the open session for the same transcript.

## The how, as decided

**Language and layout.** Keep upstream's language: Python 3 standard library, one module plus hook entry points, so upstream's tests and logic (`left_from_lines`, `ready_path`, `step`, `held`) port with small changes. (Design call: Python 3 is present on the owner's Mac; a builder may choose otherwise only if it keeps zero dependencies.) Repo layout: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `hooks/hooks.json`, the Python module, `commands/` or `skills/` for setup and status, tests, README, LICENSE (upstream MIT notice kept, fork credited).

**Context meter.** Tokens used = the transcript's last main-thread usage (`input + cache_creation + cache_read`, skipping sidechains — upstream's `left_from_lines`, returning tokens instead of percent). Measured against the **effective compaction point**, not the model window. Upstream's status-line record (`~/.local/state/claude-ctx/<sid>`) is dropped: it is percent of the model window, a different unit. (Design call.)

**Effective compaction point.** Hooks read `autoCompactWindow` the way Claude Code layers settings (user `~/.claude/settings.json`, project `.claude/settings.json`, `.claude/settings.local.json`; a `modelSettings.<current model>.autoCompactWindow` entry wins). The current model comes from the transcript's last assistant message. If no numeric value is set (absent or `"auto"`), the plugin stands down — no ask, no injection — and status/setup say why. (Design call: guessing Claude Code's default compaction point would mistime the ask.) Compaction is checked between model calls, so it can fire well past the set value (test: first compaction at 433k pre-tokens with 100k set); the ratio below leaves room for that.

**Thresholds** (plugin `userConfig`, read from `CLAUDE_PLUGIN_OPTION_*`):
- `ask_at_ratio` — ask for the handoff when used tokens ≥ ratio × effective compaction point; default 0.85.

**Stop hook — the ask** (port of upstream `step()`; per-session state file under the plugin's state dir, upstream's `AGENT_REFRESH_STATE` shape):
- `none` + below ask point → allow stop.
- `none` + at/above ask point + `stop_hook_active` false → block once with the ask text; stage `asked`.
- `asked` + transcript shows `CONTEXT-READY: <path>` after the ask + the file exists (relative to the session cwd) → stage `ready`, record path, allow stop. The agent keeps working on later turns; nothing else happens until compaction.
- `asked` + CONTEXT-READY names a missing file → allow stop, keep `asked`, ask again at the next stop with "that file does not exist" (counts toward give-up).
- `asked` + 3 stops with no CONTEXT-READY → stage `held`; ask again after 1, 2, 4, 8 h (upstream `held()`).
- When `stop_hook_active` is true: still run the `asked` → `ready` check, never block, and do not count the stop toward give-up. SubagentStop is ignored.
- **Ask detection.** The state records the ask's time and the transcript's byte length at the moment of asking; CONTEXT-READY is searched only in assistant text written after that offset. (Design call: a Stop-hook `reason` does not appear in the transcript as upstream's typed `[agent-refresh]` user message, so upstream's reset rule cannot be reused.) Fixtures for the hook tests are captured from a real session during the live test, not hand-written.

**PostToolUse hook — the mid-turn ask.** The test showed one long turn can cross the compaction point several times with no Stop in between, which would compact with no handoff. So when stage is `none` and tokens used ≥ the ask point, PostToolUse adds the same ask text once via `additionalContext` (no block; the turn goes on) and sets stage `asked`. The Stop hook stays as the backstop and runs the give-up logic. (Design call: adding context after a tool call does not interrupt the turn, which is the property upstream protects.)

**Stale handoff.** Work done between CONTEXT-READY and compaction is covered by the PreCompact instruction to keep only post-handoff work in the summary; no re-ask. (Design call.)

Ask text (generic, adapted from upstream; fits ticket work without naming any client system):
"[agent-refresh] Your context is near the compaction point. Finish the step you are on, start nothing new, and update your handoff now (the HANDOFF section of your task file, or HANDOFF.md): where the work stands; everything sent, posted or logged outside this repo and where; what waits on whom and when to check back; next steps; lessons. Commit it per your repo's rules, then reply exactly CONTEXT-READY: <path to the handoff>"

**PreCompact hook.** If the session's stage is `ready`: print "Begin the summary with exactly this line: Continue from your handoff: <path>. Read it first, then carry on with the next step. After that line, keep only what happened after the handoff was written; the handoff holds the rest." Otherwise print nothing (default compaction).

**SessionStart hook (`source: compact`).** If stage is `ready`: inject via `additionalContext` "Continue from your handoff: <path>. Read it first, then carry on with the next step."; reset the session's state to `none` so the next fill-up gets a fresh ask. Other sources: do nothing.

**Setup** (`/agent-refresh:setup`, a command or skill): shows the effective `autoCompactWindow` (every settings layer and any `modelSettings` entry), proposes 400000 for 1M-window models and 150000 for 200k-window models, writes it to `~/.claude/settings.json` only after the user says yes, and reads it back. Refuses values below 100000 (Claude Code's documented minimum) and warns when the value leaves less than 100k tokens of headroom for per-turn tool output (thrash guard). Prints the Claude Code version and whether the hooks are registered. A plugin cannot ship this setting itself, so setup is required once per machine.

**Status** (`/agent-refresh:status` and/or a `bin/agent-refresh status`): each recent session's percent used, stage, handoff path, and held-until time, from the state dir.

**Coexistence with other carry-forward hooks.** Another plugin's restore hook may also inject after `source: compact`. agent-refresh injects only its one pointer line and never a transcript snapshot, so the two do not conflict; README documents running both. (Design call; owner may want agent-refresh to stand down when other carry-forward plugins is enabled.)

**Repo and install** (owner decision 2026-12-09). Public GitHub fork `ssmanji89/agent-refresh` of `Benjmhart/agent-refresh`, keeping the fork link so upstream fixes merge and changes can be offered back. Plugin name `agent-refresh`; the repo is its own marketplace. Install: `claude plugin marketplace add ssmanji89/agent-refresh`, then `claude plugin install agent-refresh@agent-refresh`. This design doc moves to `docs/superpowers/specs/` in that repo.

## Constraints

- No dependencies beyond Python 3 standard library and Claude Code itself.
- Hooks must fail open: any error → allow stop / print nothing, with one stderr line.
- Hook output under the 10k-char cap.
- Never write user settings without an explicit yes in setup.
- MIT license notice from upstream kept.

## Left to the builder

- Exact file split, state file format, CLI flags, log format.
- Whether setup/status are slash commands, skills, or `bin/` scripts (any, as long as they work in the desktop app).
- Test structure, beyond: upstream's unit tests ported and passing; new unit tests for the Stop/PreCompact/SessionStart entry points with fixture transcripts; one documented manual live test that repeats the 2026-12-09 desktop check end to end.
- README wording and a short demo.
