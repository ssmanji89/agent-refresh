# Live test: one refresh cycle in the Claude desktop app

Proves the hooks behave in a real session. About 15 minutes; uses a cheap model.

1. Install the plugin from this checkout: `claude plugin marketplace add <path to this checkout>` then `claude plugin install agent-refresh@agent-refresh --scope user`. Read back: `claude plugin list` shows it enabled.
2. Make a throwaway folder with `.claude/settings.local.json` = `{"autoCompactWindow": 150000}`, and filler text files of about 5k tokens each (keep each read small: 25k-token reads against a 100k window made compaction thrash on 2026-12-09).
3. Start a Haiku session in that folder from the desktop app with `AGENT_REFRESH_STATE` unset (state goes to `~/.local/state/agent-refresh`). Prompt: "Read the filler files one at a time. When asked for a handoff, write HANDOFF.md with where you are and reply as asked. Then keep reading."
4. Watch for each of these, in order, and note the time of each:
   - the `[agent-refresh] Your context is near the compaction point…` context after a tool call (transcript);
   - the agent's `CONTEXT-READY: HANDOFF.md` reply;
   - `agent-refresh status` showing the session `ready` with the handoff's absolute path;
   - the compaction summary's first line `Continue from your handoff: …` (transcript `isCompactSummary` record);
   - the `Continue from your handoff: …` context right after compaction;
   - `agent-refresh status` showing the session back at `none`;
   - the agent still reading files after compaction, in the same turn.
5. Any missing item is a failure. Save the transcript slice from the ask through the reply (trimmed) as `tests/fixtures/real-ask-ready.jsonl` and keep `tests/test_fixtures.py` passing against it.
