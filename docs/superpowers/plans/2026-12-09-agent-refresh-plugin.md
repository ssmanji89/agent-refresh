# agent-refresh Claude Code Plugin Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn a fork of Benjmhart/agent-refresh into a Claude Code plugin that asks the agent for its handoff before an early auto-compaction and points the compacted context at that handoff.

**Architecture:** Four plugin hooks (Stop, PostToolUse, PreCompact, SessionStart `compact`) call one Python entry point. Pure modules decide (transcript parsing, settings lookup, a state machine); a thin hooks module does I/O and fails open. A `bin/agent-refresh` CLI and two slash commands handle one-time setup of `autoCompactWindow` and status.

**Tech Stack:** Python 3 standard library only (`unittest`), Claude Code plugin manifests (`.claude-plugin/plugin.json`, `marketplace.json`, `hooks/hooks.json`).

**Spec:** `docs/superpowers/specs/2026-12-09-agent-refresh-plugin-design.md` .

## Global Constraints

- Python 3 standard library only; code must run on Python 3.9 (macOS Command Line Tools python3): use `from __future__ import annotations`, no `match`, no runtime `X | Y` types.
- Hooks fail open: any exception → exit 0, no stdout, one stderr line `agent-refresh: <first line of error>`.
- Hook stdout/additionalContext under 10,000 characters.
- Never write `~/.claude/settings.json` without the explicit `--yes` flag.
- `autoCompactWindow` below 100000 is refused; absent, non-numeric or `"auto"` → plugin stands down.
- `ask_at_ratio` default 0.85.
- Upstream MIT LICENSE kept unchanged; README credits Ben Hart's upstream.
- Repo: public fork `ssmanji89/agent-refresh`, plugin name `agent-refresh`, marketplace name `agent-refresh`.
- Commit messages: English, imperative, and no model-credit trailers (no `Co-Authored-By` naming a model, no session URLs, no "Generated with").
- State dir: `$AGENT_REFRESH_STATE`, else `$XDG_STATE_HOME/agent-refresh`, else `~/.local/state/agent-refresh` (upstream's).

## Review Focus

1. Transcript model id does not match any `modelSettings` key (e.g. `claude-opus-5-5` vs a key `opus`) → use the top-level `autoCompactWindow`, never crash. Test in Task 2.
2. A 50 MB transcript on every PostToolUse → the hook must not read the whole file; `tokens_used` reads only the tail. Test in Task 1.
3. Corrupt JSON lines, missing or corrupt state file, unwritable state dir, empty stdin → exit 0, empty stdout. Test in Task 4.
4. `CONTEXT-READY` path given as `~/x.md`, absolute, in backticks, with a trailing note, or relative to the project root while the session cwd is a subdirectory → resolved and checked correctly. Test in Task 3 (`resolve_handoff`).
5. `ask_at_ratio` option empty, `abc`, `0`, or `1.5` → default 0.85. Test in Task 4.

---

### Task 0: Fork, clone, branch, bring the docs in

**Files:**
- Create: `docs/superpowers/specs/2026-12-09-agent-refresh-plugin-design.md`, `docs/superpowers/plans/2026-12-09-agent-refresh-plugin.md` (copies from the scratchpad paths above)

- [ ] **Step 1: Confirm the target folder is free and python3 is ≥3.9**

Run: `test ! -e ~/Documents/GitHub/agent-refresh && python3 -c 'import sys; assert sys.version_info >= (3,9); print(sys.version)'`
Expected: a version line, exit 0. If the folder exists, stop and ask the owner.

- [ ] **Step 2: Fork and clone**

Run: `gh repo fork Benjmhart/agent-refresh --clone --remote ~/Documents/GitHub/agent-refresh` then `git -C ~/Documents/GitHub/agent-refresh remote -v`
Expected: `origin` = `ssmanji89/agent-refresh`, `upstream` = `Benjmhart/agent-refresh`. Read back: `gh repo view ssmanji89/agent-refresh --json isFork,parent` shows `isFork: true`, parent `Benjmhart/agent-refresh`.

- [ ] **Step 3: Branch and copy the docs**

Run: `git -C ~/Documents/GitHub/agent-refresh checkout -b feat/claude-plugin origin/main`, copy the two scratchpad files to the paths above.

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers
git commit -m "docs: add plugin design and implementation plan"
```

---

### Task 1: Transcript parsing

**Files:**
- Create: `agent_refresh/__init__.py` (empty), `agent_refresh/transcript.py`
- Test: `tests/test_transcript.py`, `tests/helpers.py`

**Interfaces:**
- Produces:
  - `tests/helpers.py`: `msg(role: str, text: str, **kw) -> str` and `usage(tokens: int, side: bool = False, model: str = "claude-opus-5-5") -> str` (upstream's helpers; `usage` also sets `message.model`).
  - `tokens_used(path: str, tail_bytes: int = 262144) -> int | None` — last non-sidechain `input + cache_creation + cache_read` usage in the last `tail_bytes` of the file (seek to `max(0, size - tail_bytes)`, drop the first partial line).
  - `current_model(path: str, tail_bytes: int = 262144) -> str | None` — `message.model` of the last non-sidechain assistant line in the tail.
  - `ready_path_after(path: str, offset: int) -> str` — the path from the last `^\W*CONTEXT-READY:\s*(.+?)\s*$` line in assistant text written after byte `offset`, with upstream's cleanup (strip backticks/quotes/asterisks, drop a trailing ` (note`/` — note`); `""` if none.

- [ ] **Step 1: Write the failing tests** (write lines to a temp file per test)

```python
def test_last_main_thread_usage(self):      # sidechain ignored
    f = write([usage(50000), usage(120000), usage(190000, side=True)])
    self.assertEqual(t.tokens_used(f), 120000)

def test_none_without_usage(self):
    self.assertIsNone(t.tokens_used(write([msg("user", "hi")])))

def test_reads_only_the_tail(self):          # Review Focus 2
    f = write(["{not json" * 1] + ["x" * 1000] * 50000 + [usage(300000)])   # ~50 MB
    start = time.monotonic(); n = t.tokens_used(f)
    self.assertEqual(n, 300000); self.assertLess(time.monotonic() - start, 0.5)

def test_current_model(self):
    self.assertEqual(t.current_model(write([usage(10, model="claude-sonnet-5-5"), usage(20)])), "claude-opus-5-5")

def test_ready_after_offset_only(self):
    before = msg("assistant", "CONTEXT-READY: old.md"); f = write([before, msg("assistant", "Done.\nCONTEXT-READY: `HANDOFF.md`")])
    self.assertEqual(t.ready_path_after(f, len(before) + 1), "HANDOFF.md")
    self.assertEqual(t.ready_path_after(f, os.path.getsize(f)), "")

def test_not_mid_line_and_trailing_note(self):
    self.assertEqual(t.ready_path_after(write([msg("assistant", "I will say CONTEXT-READY: x later")]), 0), "")
    self.assertEqual(t.ready_path_after(write([msg("assistant", "CONTEXT-READY: /p/HANDOFF.md (on branch docs/handoff, PR #65)")]), 0), "/p/HANDOFF.md")

def test_corrupt_lines_skipped(self):        # Review Focus 3
    self.assertEqual(t.tokens_used(write(["{bad", usage(5000), "\x00garbage"])), 5000)
```

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m unittest tests.test_transcript -v`
Expected: FAIL / ImportError on `agent_refresh.transcript`.

- [ ] **Step 3: Implement the three functions in `agent_refresh/transcript.py`** (port upstream `left_from_lines` and `ready_path`; open with `errors="replace"`).

- [ ] **Step 4: Run to verify they pass**

Run: `python3 -m unittest tests.test_transcript -v`
Expected: 7 tests OK.

- [ ] **Step 5: Commit**

```bash
git add agent_refresh tests
git commit -m "Add transcript parsing: tokens used, model, CONTEXT-READY after an offset"
```

---

### Task 2: Effective compaction point from settings

**Files:**
- Create: `agent_refresh/settings.py`
- Test: `tests/test_settings.py`

**Interfaces:**
- Produces:
  - `MIN_WINDOW = 100000`
  - `settings_layers(project_dir: str, home: str) -> list[tuple[str, dict]]` — `(path, parsed)` for `home/.claude/settings.json`, `project_dir/.claude/settings.json`, `project_dir/.claude/settings.local.json`, lowest precedence first; missing or invalid JSON files skipped.
  - `compaction_point(project_dir: str, model: str | None, home: str) -> int | None` — later layers override earlier; within the merged view a `modelSettings[model].autoCompactWindow` (exact key match) beats top-level `autoCompactWindow`; returns an `int` ≥ `MIN_WINDOW`, else `None` (absent, `"auto"`, string, bool, below minimum).

- [ ] **Step 1: Write the failing tests** (temp home and project dirs)

```python
def test_none_when_unset(self):                       self.assertIsNone(s.compaction_point(proj, "m", home))
def test_user_value(self):        put(home, {"autoCompactWindow": 400000}); self.assertEqual(s.compaction_point(proj, "m", home), 400000)
def test_project_local_wins(self): put(home, {"autoCompactWindow": 400000}); put(proj, {"autoCompactWindow": 300000}, local=True); self.assertEqual(s.compaction_point(proj, "m", home), 300000)
def test_model_entry_wins(self):  put(home, {"autoCompactWindow": 400000, "modelSettings": {"claude-opus-5-5": {"autoCompactWindow": 500000}}}); self.assertEqual(s.compaction_point(proj, "claude-opus-5-5", home), 500000)
def test_unmatched_model_falls_back(self):  # Review Focus 1
    put(home, {"autoCompactWindow": 400000, "modelSettings": {"opus": {"autoCompactWindow": 500000}}}); self.assertEqual(s.compaction_point(proj, "claude-opus-5-5", home), 400000)
def test_auto_and_low_values_stand_down(self):
    for v in ("auto", "400000", True, 99999): put(home, {"autoCompactWindow": v}); self.assertIsNone(s.compaction_point(proj, None, home))
def test_invalid_json_layer_skipped(self): write_raw(proj, "{nope"); put(home, {"autoCompactWindow": 400000}); self.assertEqual(s.compaction_point(proj, None, home), 400000)
```

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m unittest tests.test_settings -v`
Expected: FAIL / ImportError.

- [ ] **Step 3: Implement `settings_layers` and `compaction_point` in `agent_refresh/settings.py`**

- [ ] **Step 4: Run to verify they pass**

Run: `python3 -m unittest tests.test_settings -v`
Expected: 7 tests OK.

- [ ] **Step 5: Commit**

```bash
git add agent_refresh/settings.py tests/test_settings.py
git commit -m "Read the effective autoCompactWindow across settings layers"
```

---

### Task 3: State machine, texts, handoff path resolution

**Files:**
- Create: `agent_refresh/machine.py`
- Test: `tests/test_machine.py`

**Interfaces:**
- Produces:
  - `GIVE_UP = 3`
  - `ASK: str` — exactly the spec's ask text: `"[agent-refresh] Your context is near the compaction point. Finish the step you are on, start nothing new, and update your handoff now (the HANDOFF section of your task file, or HANDOFF.md): where the work stands; everything sent, posted or logged outside this repo and where; what waits on whom and when to check back; next steps; lessons. Commit it per your repo's rules, then reply exactly CONTEXT-READY: <path to the handoff>"`
  - `MISSING: str` — `"[agent-refresh] CONTEXT-READY named %s, which does not exist. Write the handoff there or name the right path, then reply exactly CONTEXT-READY: <path to the handoff>"`
  - `CONTINUE: str` — `"Continue from your handoff: %s. Read it first, then carry on with the next step."` (upstream's, unchanged)
  - `PRECOMPACT: str` — `"Begin the summary with exactly this line: Continue from your handoff: %s. Read it first, then carry on with the next step. After that line, keep only what happened after the handoff was written; the handoff holds the rest."`
  - `held(st: dict, now: float) -> str` — upstream's, unchanged (1, 2, 4, 8 h).
  - `resolve_handoff(path: str, cwd: str, project_dir: str) -> str | None` — expanduser; absolute → itself if it exists; relative → first existing of `cwd/path`, `project_dir/path`; else `None`.
  - `step(st: dict, *, event: str, used: int | None, ask_at: float | None, hook_active: bool, path: str, resolved: str | None, now: float) -> tuple[str, dict]` — `event` is `"stop"` or `"tool"`. Actions: `""`, `"ask"`, `"ready"`, `"missing"`, `"give-up"`. State keys: `stage` (`none`/`asked`/`ready`/`held`), `at`, `stops`, `n`, `path`. Rules:
    - `ready` → `("", st)`.
    - `held` and `held(st, now)` → `("", st)`; once the backoff ends, treat as `none`.
    - `asked`: `resolved` → `("ready", {..., stage: ready, path: resolved})` on either event. Else on `tool` or when `hook_active` → `("", st)`. Else on `stop`: `stops += 1`; if `stops >= GIVE_UP` → `("give-up", {stage: held, n: n+1, at: now})`; elif `path` (named but missing) → `("missing", st)`; else `("", st)`.
    - `none`: `used is None or ask_at is None or used < ask_at` → `("", st)`; `event == "stop" and hook_active` → `("", st)`; else `("ask", {stage: asked, at: now, stops: 0, n: st.get("n", 0)})`.

- [ ] **Step 1: Write the failing tests** (port upstream `Machine` and `Texts`, adapted)

```python
NOW = 1_000_000.0
def test_below_ask_point_nothing(self): self.assertEqual(m.step({}, event="stop", used=100, ask_at=340000, hook_active=False, path="", resolved=None, now=NOW), ("", {}))
def test_stands_down_without_point(self): self.assertEqual(m.step({}, event="tool", used=10**6, ask_at=None, hook_active=False, path="", resolved=None, now=NOW)[0], "")
def test_mid_turn_ask_from_tool(self): act, st = m.step({}, event="tool", used=350000, ask_at=340000, hook_active=False, path="", resolved=None, now=NOW); self.assertEqual((act, st["stage"]), ("ask", "asked"))
def test_no_block_while_hook_active(self): self.assertEqual(m.step({}, event="stop", used=350000, ask_at=340000, hook_active=True, path="", resolved=None, now=NOW)[0], "")
def test_ready_even_when_hook_active(self):
    st = {"stage": "asked", "at": NOW, "stops": 0, "n": 0}
    act, st2 = m.step(st, event="stop", used=350000, ask_at=340000, hook_active=True, path="H.md", resolved="/p/H.md", now=NOW)
    self.assertEqual((act, st2["stage"], st2["path"]), ("ready", "ready", "/p/H.md"))
def test_missing_file_reasks_and_counts(self):
    st = {"stage": "asked", "at": NOW, "stops": 0, "n": 0}
    act, st = m.step(st, event="stop", used=350000, ask_at=340000, hook_active=False, path="nope.md", resolved=None, now=NOW)
    self.assertEqual((act, st["stops"]), ("missing", 1))
def test_hook_active_stops_do_not_count(self):
    st = {"stage": "asked", "at": NOW, "stops": 0, "n": 0}
    self.assertEqual(m.step(st, event="stop", used=1, ask_at=1, hook_active=True, path="", resolved=None, now=NOW)[1]["stops"], 0)
def test_give_up_then_backoff_then_ask_again(self): ...  # 3 stops → ("give-up", held, n=1); NOW+1800 → ""; NOW+3601 → "ask" with n=1; held n=2 lasts 7200 s
def test_texts(self):
    self.assertTrue(m.ASK.startswith("[agent-refresh] Your context is near the compaction point."))
    self.assertTrue(m.ASK.endswith("then reply exactly CONTEXT-READY: <path to the handoff>"))
    self.assertEqual(m.CONTINUE % "HANDOFF.md", "Continue from your handoff: HANDOFF.md. Read it first, then carry on with the next step.")
def test_resolve_handoff(self):  # Review Focus 4: ~, absolute, cwd-relative, project-relative from a subdir cwd, missing
    ...
```

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m unittest tests.test_machine -v`
Expected: FAIL / ImportError.

- [ ] **Step 3: Implement `held`, `resolve_handoff`, `step` and the four texts in `agent_refresh/machine.py`**

- [ ] **Step 4: Run to verify they pass**

Run: `python3 -m unittest tests.test_machine -v`
Expected: all OK.

- [ ] **Step 5: Commit**

```bash
git add agent_refresh/machine.py tests/test_machine.py
git commit -m "Add the ask/ready/held state machine and prompt texts"
```

---

### Task 4: Hook handlers, state store, fail-open entry point

**Files:**
- Create: `agent_refresh/state.py`, `agent_refresh/hooks.py`
- Test: `tests/test_hooks.py`

**Interfaces:**
- Consumes: Task 1 `tokens_used`, `current_model`, `ready_path_after`; Task 2 `compaction_point`; Task 3 `step`, `resolve_handoff`, `ASK`, `MISSING`, `CONTINUE`, `PRECOMPACT`.
- Produces:
  - `state.py`: `state_dir() -> str`; `load(sid: str) -> dict` (missing/corrupt → `{}`); `save(sid: str, st: dict) -> None` (atomic write via temp file + `os.replace`; creates the dir); `prune(days: int = 7) -> None`.
  - `hooks.py`: `ask_ratio(env: dict) -> float` (reads `CLAUDE_PLUGIN_OPTION_ASK_AT_RATIO`, then `CLAUDE_PLUGIN_OPTION_ask_at_ratio`; accepts 0 < r < 1, else 0.85).
  - `handle(event: str, data: dict, env: dict, home: str, now: float) -> str` — returns the exact stdout (JSON text or plain text or `""`). `event` ∈ `stop`, `post-tool-use`, `pre-compact`, `session-start`. `project_dir` = `env["CLAUDE_PROJECT_DIR"]` else `data["cwd"]`. For stage `asked`, `path = ready_path_after(transcript_path, st["offset"])` and `resolved = resolve_handoff(path, data["cwd"], project_dir)`. After `step` returns, set `new_st["transcript_path"]` and, on an `"ask"` action, `new_st["offset"] = os.path.getsize(transcript_path)`; save only when it changed. `session-start` also calls `state.prune()`. Output mapping:
    - stop + `ask` → `{"decision":"block","reason":ASK}`; stop + `missing` → `{"decision":"block","reason":MISSING % path}`; anything else → `""`.
    - post-tool-use + `ask` → `{"hookSpecificOutput":{"hookEventName":"PostToolUse","additionalContext":ASK}}`; else `""`. Skip all transcript reads when stage is `ready` or an unexpired `held` (fast path).
    - pre-compact + stage `ready` → `PRECOMPACT % path` (plain text); else `""`.
    - session-start with `source == "compact"` + stage `ready` → `{"hookSpecificOutput":{"hookEventName":"SessionStart","additionalContext":CONTINUE % path}}` and state reset to `{}`; else `""`.
  - `main(argv: list[str]) -> int` — reads stdin JSON, calls `handle`, prints the result, returns 0; on any exception prints nothing to stdout, one stderr line, returns 0.

- [ ] **Step 1: Write the failing tests** (temp transcript, temp state dir via `AGENT_REFRESH_STATE`, temp home with `autoCompactWindow: 400000`, ratio 0.85 → ask point 340000)

```python
def test_full_cycle(self):
    write_t([usage(350000)])
    out = json.loads(h.handle("post-tool-use", d(), ENV, HOME, NOW)); self.assertEqual(out["hookSpecificOutput"]["additionalContext"], m.ASK)
    append_t(msg("assistant", "CONTEXT-READY: HANDOFF.md")); touch(PROJ, "HANDOFF.md")
    self.assertEqual(h.handle("stop", d(stop_hook_active=False), ENV, HOME, NOW), "")
    self.assertEqual(st()["stage"], "ready")
    self.assertTrue(h.handle("pre-compact", d(trigger="auto"), ENV, HOME, NOW).startswith("Begin the summary with exactly this line: Continue from your handoff: "))
    out = json.loads(h.handle("session-start", d(source="compact"), ENV, HOME, NOW)); self.assertIn("Continue from your handoff:", out["hookSpecificOutput"]["additionalContext"])
    self.assertEqual(st(), {})
def test_stop_blocks_once_below_point_never(self): ...      # 350000 → block with ASK; 100000 → ""
def test_ready_written_before_the_ask_is_ignored(self): ... # CONTEXT-READY line before the ask offset does not count
def test_stands_down_without_setting(self): ...             # no autoCompactWindow → "" for every event
def test_session_start_other_sources_ignored(self): ...     # source startup/clear/resume → ""
def test_ask_ratio_bad_values(self):                        # Review Focus 5
    for v in ("", "abc", "0", "1.5"): self.assertEqual(h.ask_ratio({"CLAUDE_PLUGIN_OPTION_ASK_AT_RATIO": v}), 0.85)
    self.assertEqual(h.ask_ratio({"CLAUDE_PLUGIN_OPTION_ASK_AT_RATIO": "0.7"}), 0.7)
def test_fail_open(self):                                   # Review Focus 3
    for stdin in ("", "{bad", json.dumps({"session_id": "s", "transcript_path": "/no/such"})):
        code, out = run_main("stop", stdin); self.assertEqual((code, out), (0, ""))
    os.chmod(STATE, 0o500); code, out = run_main("stop", json.dumps(d())); self.assertEqual((code, out), (0, ""))
```

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m unittest tests.test_hooks -v`
Expected: FAIL / ImportError.

- [ ] **Step 3: Implement `state.py` and `hooks.py`** (`handle` is the only place that touches files and env; `main` wraps it in one `try/except Exception`).

- [ ] **Step 4: Run all tests**

Run: `python3 -m unittest discover -s tests -v`
Expected: all OK.

- [ ] **Step 5: Commit**

```bash
git add agent_refresh tests/test_hooks.py
git commit -m "Add hook handlers with a fail-open entry point and per-session state"
```

---

### Task 5: Plugin manifests and hook wiring

**Files:**
- Create: `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `hooks/hooks.json`, `hooks/run.py`
- Test: `tests/test_plugin.py`

**Interfaces:**
- Consumes: Task 4 `agent_refresh.hooks.main`.
- Produces: hook commands `python3 "${CLAUDE_PLUGIN_ROOT}/hooks/run.py" <stop|post-tool-use|pre-compact|session-start>`; `run.py` puts its parent's parent on `sys.path` and calls `sys.exit(main(sys.argv[1:]))`.
  - `plugin.json`: `name: "agent-refresh"`, description, author, `license: "MIT"`, `userConfig: {"ask_at_ratio": {"type": "number", "title": "Ask for the handoff at", "description": "Fraction of the compaction point at which the agent is asked to write its handoff", "default": 0.85, "min": 0.5, "max": 0.98}}`. No `version` field, so installs track the repo commit.
  - `marketplace.json`: marketplace `name: "agent-refresh"`, `owner: {"name": "ssmanji89"}`, one plugin `{"name": "agent-refresh", "source": "./"}`.
  - `hooks.json`: top-level `"hooks"` with `Stop` (no matcher), `PostToolUse` (matcher `"*"`), `PreCompact` (no matcher), `SessionStart` (matcher `"compact"`).

- [ ] **Step 1: Write the failing tests**

```python
def test_manifests_parse_and_name(self):
    self.assertEqual(load(".claude-plugin/plugin.json")["name"], "agent-refresh")
    self.assertEqual(load(".claude-plugin/marketplace.json")["plugins"][0], {"name": "agent-refresh", "source": "./"})
    self.assertNotIn("version", load(".claude-plugin/plugin.json"))
def test_every_event_wired_to_run_py(self):
    hooks = load("hooks/hooks.json")["hooks"]
    self.assertEqual(set(hooks), {"Stop", "PostToolUse", "PreCompact", "SessionStart"})
    self.assertEqual(hooks["SessionStart"][0]["matcher"], "compact")
def test_run_py_end_to_end(self):          # subprocess: python3 hooks/run.py stop < {} → exit 0, empty stdout
    p = subprocess.run([sys.executable, "hooks/run.py", "stop"], input="{}", capture_output=True, text=True)
    self.assertEqual((p.returncode, p.stdout), (0, ""))
```

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m unittest tests.test_plugin -v`
Expected: FAIL (files missing).

- [ ] **Step 3: Write the four files**

- [ ] **Step 4: Run tests and Claude Code's validator**

Run: `python3 -m unittest discover -s tests -v && claude plugin validate .`
Expected: all OK; validator reports no errors (if this Claude Code has no `plugin validate`, record that and rely on Task 8's live install).

- [ ] **Step 5: Commit**

```bash
git add .claude-plugin hooks tests/test_plugin.py
git commit -m "Wire the plugin: manifests, marketplace entry and four hooks"
```

---

### Task 6: Setup and status CLI, slash commands

**Files:**
- Create: `agent_refresh/cli.py`, `bin/agent-refresh` (executable shim: `exec python3 "$(dirname "$0")/../agent_refresh/cli.py" "$@"` or `-m` with the root on `PYTHONPATH`), `commands/setup.md`, `commands/status.md`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: Task 2 `settings_layers`, `compaction_point`, `MIN_WINDOW`; Task 4 `state.load`, `state.state_dir`; Task 1 `tokens_used`.
- Produces:
  - `proposal(window: int) -> int` — 400000 when `window >= 1_000_000`, else 150000.
  - `check_value(value: int, window: int) -> tuple[bool, str]` — refuse `< MIN_WINDOW`; warn (ok, message) when `window - value < 100000`.
  - `setup(argv: list[str], home: str, project_dir: str) -> int` — flags `--window 1m|200k` (default `1m`), `--value N` (default `proposal`), `--yes`. Without `--yes`: print every layer's `autoCompactWindow` (and `modelSettings` entries), the effective value, the proposal, any warning, and the exact command to apply; write nothing. With `--yes`: merge `autoCompactWindow` into `home/.claude/settings.json` (preserving every other key, atomic write), read the file back, print the read-back value; exit 1 if refused or the read-back differs.
  - `status(argv: list[str]) -> int` — one line per state file, newest first: session id, stage, tokens used (from the stored transcript path), handoff path, held-until in local time.
  - `commands/setup.md`: tells Claude to run `agent-refresh setup`, show the output, ask the user, and only on a yes run it again with `--yes` and the same `--value`, then show the read-back.
  - `commands/status.md`: tells Claude to run `agent-refresh status` and show it.

- [ ] **Step 1: Write the failing tests**

```python
def test_proposal(self): self.assertEqual((c.proposal(1_000_000), c.proposal(200_000)), (400000, 150000))
def test_refuse_low(self): self.assertFalse(c.check_value(99999, 1_000_000)[0])
def test_warn_headroom(self): ok, msg = c.check_value(150000, 200_000); self.assertTrue(ok); self.assertIn("headroom", msg)
def test_setup_dry_run_writes_nothing(self): before = snapshot(home); c.setup([], home, proj); self.assertEqual(snapshot(home), before)
def test_setup_yes_preserves_other_keys(self):
    put(home, {"model": "opus", "hooks": {"Stop": []}}); self.assertEqual(c.setup(["--yes"], home, proj), 0)
    self.assertEqual(load_settings(home), {"model": "opus", "hooks": {"Stop": []}, "autoCompactWindow": 400000})
def test_setup_refuses_low_value(self): self.assertEqual(c.setup(["--value", "50000", "--yes"], home, proj), 1); self.assertNotIn("autoCompactWindow", load_settings(home))
def test_status_lists_sessions(self): ...  # two state files → two lines, newest first, stage shown
```

- [ ] **Step 2: Run to verify they fail**

Run: `python3 -m unittest tests.test_cli -v`
Expected: FAIL / ImportError.

- [ ] **Step 3: Implement `cli.py`, the `bin/` shim (chmod +x) and the two command files**

- [ ] **Step 4: Run all tests and the shim**

Run: `python3 -m unittest discover -s tests -v && bin/agent-refresh status`
Expected: all OK; status prints a header or "no sessions yet", exit 0.

- [ ] **Step 5: Commit**

```bash
git add agent_refresh/cli.py bin commands tests/test_cli.py
git commit -m "Add setup and status: autoCompactWindow with consent, per-session view"
```

---

### Task 7: Retire the daemon, README, CI

**Files:**
- Delete: `agent_refresh.py`, `test_agent_refresh.py`, `tests/live.sh`
- Modify: `README.md` (rewrite), `.github/workflows/ci.yml`
- Create: `docs/LIVE-TEST.md`

**Interfaces:**
- Consumes: everything above.

- [ ] **Step 1: Delete the upstream daemon files** and confirm nothing imports them: `grep -rn "agent_upgrade\|agent_refresh.py\|systemd" --include=*.py --include=*.json . ` → no hits outside `docs/`.

- [ ] **Step 2: Rewrite `README.md`**: what it does (one paragraph + the four-step flow), install (`claude plugin marketplace add ssmanji89/agent-refresh`, `claude plugin install agent-refresh@agent-refresh`, then `/agent-refresh:setup`), the `ask_at_ratio` option, the thrash-guard warning, running alongside other carry-forward plugins carry hooks (agent-refresh adds one pointer line only), what changed from upstream and why (desktop app support; the 2026-12-09 test showing desktop clear cannot restart a session), credit and link to Benjmhart/agent-refresh, MIT.

- [ ] **Step 3: Write `docs/LIVE-TEST.md`**: the manual desktop check from Task 8, as numbered steps with the expected log lines.

- [ ] **Step 4: Update CI** to run `python3 -m unittest discover -s tests -v` on Python 3.9 and 3.12, with no agent-upgrade checkout.

- [ ] **Step 5: Run all tests**

Run: `python3 -m unittest discover -s tests -v`
Expected: all OK.

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "Retire the systemd/tmux daemon; document the plugin, live test and CI"
```

---

### Task 8: Live test in the desktop app, captured fixtures

**Files:**
- Create: `tests/fixtures/real-ask-ready.jsonl` (trimmed, no secrets or client data), `tests/test_fixtures.py`

**Interfaces:**
- Consumes: the installed plugin.

- [ ] **Step 1: Install from the local checkout**

Run: `claude plugin marketplace add ~/Documents/GitHub/agent-refresh && claude plugin install agent-refresh@agent-refresh --scope user`
Expected: read back with `claude plugin list` showing `agent-refresh` enabled.

- [ ] **Step 2: Scratch project with a low but safe compaction point**: a throwaway folder whose `.claude/settings.local.json` sets `autoCompactWindow: 150000` and `AGENT_REFRESH_STATE` pointing into the folder; a `HANDOFF.md`-writing task prompt; filler files read in ~5k-token chunks (the 2026-12-09 thrash happened with ~25k-token reads against 100k).

- [ ] **Step 3: Run a Haiku session in the desktop app through one cycle** and record, with timestamps: the PostToolUse ask in the transcript; the agent's `CONTEXT-READY`; state `ready`; `PreCompact` output; the compaction summary's first line `Continue from your handoff: …`; `SessionStart(compact)` context; state reset; the turn continuing.
Expected: every item observed. Any missing item is a failure to fix before Task 9, not a note.

- [ ] **Step 4: Capture the transcript slice** around the ask and the reply into `tests/fixtures/real-ask-ready.jsonl`, and add `test_real_transcript_ready` asserting `ready_path_after` and `tokens_used` give the observed values.

- [ ] **Step 5: Run all tests**

Run: `python3 -m unittest discover -s tests -v`
Expected: all OK.

- [ ] **Step 6: Commit**

```bash
git add tests/fixtures tests/test_fixtures.py docs/LIVE-TEST.md
git commit -m "Add a fixture captured from a live desktop refresh cycle"
```

---

### Task 9: Review, merge, install from GitHub

- [ ] **Step 1: Push and open the PR** within the fork: `git push -u origin feat/claude-plugin`, `gh pr create --repo ssmanji89/agent-refresh --base main --head feat/claude-plugin`.

- [ ] **Step 2: One whole-branch review** with a fresh `gsd-code-reviewer` (standard depth) over the PR's changed files; fix only Critical correctness/security findings in one commit; list the rest in the PR description.

- [ ] **Step 3: Merge** with `gh pr merge --squash --match-head-commit <head sha>`.

- [ ] **Step 4: Switch the install to GitHub**

Run: `claude plugin marketplace remove agent-refresh && claude plugin marketplace add ssmanji89/agent-refresh && claude plugin install agent-refresh@agent-refresh --scope user`
Expected: read back `claude plugin list` (enabled) and the installed cache path holding `hooks/hooks.json` at the merged commit.

- [ ] **Step 5: Run `/agent-refresh:setup` on the owner's Mac**, show the proposal, apply only on the owner's yes, read back `~/.claude/settings.json`.
