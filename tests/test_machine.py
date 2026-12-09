import os, tempfile, unittest

from agent_refresh import machine as m

NOW = 1_000_000.0
ASKED = {"stage": "asked", "at": NOW, "stops": 0, "n": 0}


def step(st, **kw):
    args = dict(event="stop", used=350000, ask_at=340000, hook_active=False, path="", resolved=None, now=NOW)
    args.update(kw)
    return m.step(st, **args)


class Machine(unittest.TestCase):
    def test_below_ask_point_nothing(self):
        self.assertEqual(step({}, used=100), ("", {}))

    def test_stands_down_without_point(self):
        self.assertEqual(step({}, event="tool", used=10 ** 6, ask_at=None)[0], "")
        self.assertEqual(step({}, used=None)[0], "")

    def test_ask_from_stop(self):
        act, st = step({})
        self.assertEqual((act, st["stage"], st["stops"], st["at"]), ("ask", "asked", 0, NOW))

    def test_mid_turn_ask_from_tool(self):
        act, st = step({}, event="tool")
        self.assertEqual((act, st["stage"]), ("ask", "asked"))

    def test_no_block_while_hook_active(self):
        self.assertEqual(step({}, hook_active=True)[0], "")

    def test_ready_even_when_hook_active(self):
        act, st = step(dict(ASKED), hook_active=True, path="H.md", resolved="/p/H.md")
        self.assertEqual((act, st["stage"], st["path"]), ("ready", "ready", "/p/H.md"))

    def test_ready_from_tool(self):
        self.assertEqual(step(dict(ASKED), event="tool", path="H.md", resolved="/p/H.md")[0], "ready")

    def test_ready_is_terminal_until_reset(self):
        st = {"stage": "ready", "path": "/p/H.md"}
        self.assertEqual(step(st), ("", st))

    def test_missing_file_reasks_and_counts(self):
        act, st = step(dict(ASKED), path="nope.md")
        self.assertEqual((act, st["stops"]), ("missing", 1))

    def test_tool_and_hook_active_do_not_count(self):
        self.assertEqual(step(dict(ASKED), hook_active=True)[1]["stops"], 0)
        self.assertEqual(step(dict(ASKED), event="tool")[1]["stops"], 0)

    def test_give_up_then_backoff_then_ask_again(self):
        st = dict(ASKED)
        for _ in range(m.GIVE_UP - 1):
            act, st = step(st)
            self.assertEqual(act, "")
        act, st = step(st)
        self.assertEqual((act, st["stage"], st["n"]), ("give-up", "held", 1))
        self.assertTrue(m.held(st, NOW + 60))
        self.assertEqual(step(st, now=NOW + 1800)[0], "")
        act, st = step(st, now=NOW + 3601)
        self.assertEqual((act, st["n"]), ("ask", 1))
        held2 = {"stage": "held", "n": 2, "at": NOW}
        self.assertTrue(m.held(held2, NOW + 3601))
        self.assertFalse(m.held(held2, NOW + 7201))


class Texts(unittest.TestCase):
    def test_texts(self):
        self.assertTrue(m.ASK.startswith("[agent-refresh] Your context is near the compaction point."))
        self.assertTrue(m.ASK.endswith("then reply exactly CONTEXT-READY: <path to the handoff>"))
        self.assertEqual(m.CONTINUE % "HANDOFF.md",
                         "Continue from your handoff: HANDOFF.md. Read it first, then carry on with the next step.")
        self.assertTrue((m.PRECOMPACT % "H.md").startswith(
            "Begin the summary with exactly this line: Continue from your handoff: H.md."))
        self.assertIn("nope.md", m.MISSING % "nope.md")


class Resolve(unittest.TestCase):
    def setUp(self):
        self.proj = os.path.realpath(tempfile.mkdtemp())
        self.sub = os.path.join(self.proj, "sub")
        os.makedirs(self.sub)
        open(os.path.join(self.proj, "HANDOFF.md"), "w").close()
        open(os.path.join(self.sub, "local.md"), "w").close()

    def test_absolute(self):
        p = os.path.join(self.proj, "HANDOFF.md")
        self.assertEqual(m.resolve_handoff(p, self.sub, self.proj), p)

    def test_cwd_relative_first(self):
        self.assertEqual(m.resolve_handoff("local.md", self.sub, self.proj), os.path.join(self.sub, "local.md"))

    def test_project_relative_from_subdir(self):
        self.assertEqual(m.resolve_handoff("HANDOFF.md", self.sub, self.proj), os.path.join(self.proj, "HANDOFF.md"))

    def test_tilde(self):
        old = os.environ["HOME"]
        os.environ["HOME"] = self.proj
        try:
            self.assertEqual(m.resolve_handoff("~/HANDOFF.md", self.sub, self.proj), os.path.join(self.proj, "HANDOFF.md"))
        finally:
            os.environ["HOME"] = old

    def test_missing_and_empty(self):
        self.assertIsNone(m.resolve_handoff("nope.md", self.sub, self.proj))
        self.assertIsNone(m.resolve_handoff("", self.sub, self.proj))


if __name__ == "__main__":
    unittest.main()
