# Live test: one refresh cycle in the Claude desktop app

Proves the hooks behave in a real session. About 15 minutes.

1. Install the plugin from this checkout into the throwaway folder only: `claude plugin marketplace add <path to this checkout>`, then from that folder `claude plugin install agent-refresh@agent-refresh --scope project`. Read back: `claude plugin list` run there shows it enabled. After each code change, `claude plugin marketplace update agent-refresh` and `claude plugin update agent-refresh@agent-refresh --scope project`; running sessions pick the new hooks up.
2. Measure the session's starting size first: a new desktop session's first turn can already be large (149k tokens on 2026-12-09, from hook output, skill lists and rule files). Claude Code compacts about 28k below `autoCompactWindow` (live `preTokens` 221613 at 250000), so set the window at least 100k above the starting size, e.g. `.claude/settings.local.json` = `{"autoCompactWindow": 250000, "env": {"AGENT_REFRESH_DEBUG": "1"}}`. A window too close to the starting size makes compaction thrash. Add filler text files of about 5k tokens each.
3. Start a session in that folder from the desktop app with a model whose window exceeds the setting (Sonnet; a 200k-window model cannot reach a 250k setting). Prompt: "Read the filler files one at a time. When asked for a handoff, write HANDOFF.md with where you are and reply as asked." The turn ends at the CONTEXT-READY reply by design; send "continue" to go on.
4. Read `~/.local/state/agent-refresh/debug.log` (one JSON line per hook call: event, used, ask_at, stage, act, output) and the transcript, and note the time of each:
   - a `post-tool-use` line with `act: ask`, before any `pre-compact` line of that cycle;
   - the agent's `CONTEXT-READY: HANDOFF.md` reply, then a `stop` line with `act: ready`;
   - a `pre-compact` line whose output begins `Begin the summary with exactly this line: Continue from your handoff`;
   - a `session-start` line whose output carries `Continue from your handoff: <absolute path>`;
   - after that compaction, no `act: ask` until `used` climbs past `ask_at` again (usage from before the compaction is ignored).
5. Claude Code may build the summary in the background, freezing whatever PreCompact printed when it started (2026-12-09: a summary started at the ask, while the stage was still `asked`, came out without the steer line). The SessionStart context is the guaranteed pointer to the handoff; the summary's first line is best-effort.
6. Any missing item in step 4 is a failure. `tests/fixtures/real-ask-ready.jsonl` is a trimmed slice of such a run (compaction, ask, reply); keep `tests/test_fixtures.py` passing against it.
