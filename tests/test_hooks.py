import io, json, os, shutil, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout

from agent_refresh import hooks as h, machine as m, state
from tests.helpers import append, msg, usage, write

NOW = 1_000_000.0


class Hooks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home = os.path.join(self.tmp, "home")
        self.proj = os.path.join(self.tmp, "proj")
        self.state = os.path.join(self.tmp, "state")
        os.makedirs(os.path.join(self.home, ".claude"))
        os.makedirs(self.proj)
        with open(os.path.join(self.home, ".claude", "settings.json"), "w") as f:
            json.dump({"autoCompactWindow": 400000}, f)
        os.environ["AGENT_REFRESH_STATE"] = self.state
        self.t = os.path.join(self.tmp, "s1.jsonl")
        self.env = {"CLAUDE_PROJECT_DIR": self.proj}

    def tearDown(self):
        os.chmod(self.tmp, 0o700)
        if os.path.isdir(self.state):
            os.chmod(self.state, 0o700)
        shutil.rmtree(self.tmp)
        del os.environ["AGENT_REFRESH_STATE"]

    def d(self, **kw):
        return dict({"session_id": "s1", "transcript_path": self.t, "cwd": self.proj}, **kw)

    def run_hook(self, event, **kw):
        return h.handle(event, self.d(**kw), self.env, self.home, NOW)

    def ready_file(self):
        open(os.path.join(self.proj, "HANDOFF.md"), "w").close()

    def test_full_cycle(self):
        write([usage(350000)], self.t)
        out = json.loads(self.run_hook("post-tool-use"))
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], m.ASK)
        self.assertEqual(state.load("s1")["stage"], "asked")
        append(self.t, msg("assistant", "Saved.\nCONTEXT-READY: HANDOFF.md"))
        self.ready_file()
        self.assertEqual(self.run_hook("stop", stop_hook_active=False), "")
        st = state.load("s1")
        self.assertEqual((st["stage"], st["path"]), ("ready", os.path.join(self.proj, "HANDOFF.md")))
        pre = self.run_hook("pre-compact", trigger="auto")
        self.assertTrue(pre.startswith("Begin the summary with exactly this line: Continue from your handoff: "))
        out = json.loads(self.run_hook("session-start", source="compact"))
        self.assertEqual(out["hookSpecificOutput"]["hookEventName"], "SessionStart")
        self.assertIn("Continue from your handoff: " + st["path"], out["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(state.load("s1"), {})

    def trace(self):
        with open(os.path.join(self.state, "debug.log")) as f:
            return [json.loads(l) for l in f]

    def test_debug_trace_records_each_decision(self):
        write([usage(350000)], self.t)
        self.env["AGENT_REFRESH_DEBUG"] = "1"
        self.run_hook("post-tool-use")
        rec = self.trace()[-1]
        self.assertEqual((rec["event"], rec["sid"], rec["used"], rec["ask_at"], rec["act"]),
                         ("post-tool-use", "s1", 350000, 311950.0, "ask"))

    def test_ask_accounts_for_compaction_reserve(self):
        # live 16:36:42Z: with 250000 set, compaction began right after 215949 tokens
        write([usage(320000)], self.t)  # under 0.85 x 400000, over 0.85 x (400000 - 33000)
        out = json.loads(self.run_hook("post-tool-use"))
        self.assertEqual(out["hookSpecificOutput"]["additionalContext"], m.ASK)

    def test_no_trace_without_debug(self):
        write([usage(350000)], self.t)
        self.run_hook("post-tool-use")
        self.assertFalse(os.path.exists(os.path.join(self.state, "debug.log")))

    def test_debug_trace_records_fail_open_errors(self):
        os.environ["AGENT_REFRESH_DEBUG"] = "1"
        try:
            with redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                sys.stdin, saved = io.StringIO("[]"), sys.stdin
                try:
                    h.main(["stop"])
                finally:
                    sys.stdin = saved
        finally:
            del os.environ["AGENT_REFRESH_DEBUG"]
        self.assertIn("not a JSON object", self.trace()[-1]["error"])

    def test_debug_trace_records_every_invocation(self):
        os.environ["AGENT_REFRESH_DEBUG"] = "1"
        try:
            with redirect_stdout(io.StringIO()):
                sys.stdin, saved = io.StringIO(json.dumps(self.d(source="compact"))), sys.stdin
                try:
                    h.main(["session-start"])
                finally:
                    sys.stdin = saved
        finally:
            del os.environ["AGENT_REFRESH_DEBUG"]
        self.assertEqual((self.trace()[-1]["event"], self.trace()[-1]["out"]), ("session-start", ""))

    def test_stop_blocks_once_below_point_never(self):
        write([usage(100000)], self.t)
        self.assertEqual(self.run_hook("stop", stop_hook_active=False), "")
        write([usage(350000)], self.t)
        out = json.loads(self.run_hook("stop", stop_hook_active=False))
        self.assertEqual((out["decision"], out["reason"]), ("block", m.ASK))
        self.assertEqual(self.run_hook("stop", stop_hook_active=True), "")

    def test_missing_handoff_blocks_with_missing_text(self):
        write([usage(350000)], self.t)
        self.run_hook("post-tool-use")
        append(self.t, msg("assistant", "CONTEXT-READY: nope.md"))
        out = json.loads(self.run_hook("stop", stop_hook_active=False))
        self.assertEqual(out["reason"], m.MISSING % "nope.md")

    def test_ready_written_before_the_ask_is_ignored(self):
        write([msg("assistant", "CONTEXT-READY: HANDOFF.md"), usage(350000)], self.t)
        self.ready_file()
        self.run_hook("post-tool-use")
        self.run_hook("stop", stop_hook_active=False)
        self.assertEqual(state.load("s1")["stage"], "asked")

    def test_stands_down_without_setting(self):
        os.remove(os.path.join(self.home, ".claude", "settings.json"))
        write([usage(900000)], self.t)
        for ev in ("post-tool-use", "stop", "pre-compact"):
            self.assertEqual(self.run_hook(ev, stop_hook_active=False), "")
        self.assertEqual(self.run_hook("session-start", source="compact"), "")

    def test_session_start_other_sources_ignored(self):
        state.save("s1", {"stage": "ready", "path": "/p/H.md"})
        for src in ("startup", "clear", "resume"):
            self.assertEqual(self.run_hook("session-start", source=src), "")
        self.assertEqual(state.load("s1")["stage"], "ready")

    def test_ask_ratio_bad_values(self):
        for v in ("", "abc", "0", "1.5", "nan"):
            self.assertEqual(h.ask_ratio({"CLAUDE_PLUGIN_OPTION_ASK_AT_RATIO": v}), 0.85)
        self.assertEqual(h.ask_ratio({}), 0.85)
        self.assertEqual(h.ask_ratio({"CLAUDE_PLUGIN_OPTION_ASK_AT_RATIO": "0.7"}), 0.7)
        self.assertEqual(h.ask_ratio({"CLAUDE_PLUGIN_OPTION_ask_at_ratio": "0.6"}), 0.6)

    def run_main(self, event, stdin):
        out, err = io.StringIO(), io.StringIO()
        old, old_home = sys.stdin, os.environ["HOME"]
        sys.stdin, os.environ["HOME"] = io.StringIO(stdin), self.home
        try:
            with redirect_stdout(out), redirect_stderr(err):
                code = h.main([event])
        finally:
            sys.stdin, os.environ["HOME"] = old, old_home
        self.err = err.getvalue()
        return code, out.getvalue()

    def test_fail_open(self):
        for stdin in ("", "{bad", "[]", json.dumps({"session_id": "s", "transcript_path": "/no/such"}),
                      json.dumps({"session_id": "../../etc", "transcript_path": self.t})):
            self.assertEqual(self.run_main("stop", stdin), (0, ""), stdin)

    def test_unwritable_state_dir_fails_open(self):
        write([usage(350000)], self.t)
        os.makedirs(self.state)
        os.chmod(self.state, 0o500)
        os.environ["CLAUDE_PROJECT_DIR"] = self.proj
        try:
            self.assertEqual(self.run_main("stop", json.dumps(self.d(stop_hook_active=False))), (0, ""))
            self.assertTrue(self.err.startswith("agent-refresh: "), self.err)  # it reached the save and failed open
        finally:
            del os.environ["CLAUDE_PROJECT_DIR"]

    def test_corrupt_state_file_treated_as_empty(self):
        os.makedirs(self.state)
        with open(os.path.join(self.state, "s1.json"), "w") as f:
            f.write("{nope")
        self.assertEqual(state.load("s1"), {})


if __name__ == "__main__":
    unittest.main()
