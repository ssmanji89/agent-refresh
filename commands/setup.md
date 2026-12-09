---
description: Set autoCompactWindow so agent-refresh can ask for a handoff before an early compaction
argument-hint: "[--window 1m|200k] [--value N]"
---

Run `agent-refresh setup $ARGUMENTS` with the Bash tool and show the user its full output.

It writes nothing on this first run. Ask the user whether to apply the proposed value. Only if they say yes, run it again with the same arguments plus `--value <the proposed value> --yes`, and show the `read back:` line. If the user says no, change nothing.

If the output says `refused`, show why and stop.
