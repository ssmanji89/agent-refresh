import os, time, unittest

from agent_refresh import transcript as t
from tests.helpers import msg, usage, write


class TokensUsed(unittest.TestCase):
    def test_last_main_thread_usage(self):
        f = write([usage(50000), usage(120000), usage(190000, side=True)])
        self.assertEqual(t.tokens_used(f), 120000)

    def test_none_without_usage(self):
        self.assertIsNone(t.tokens_used(write([msg("user", "hi")])))

    def test_reads_only_the_tail(self):
        f = write(["{not json"] + ["x" * 1000] * 50000 + [usage(300000)])
        start = time.monotonic()
        n = t.tokens_used(f)
        self.assertEqual(n, 300000)
        self.assertLess(time.monotonic() - start, 0.5)

    def test_finds_usage_behind_large_attachments(self):
        # live 16:36:28Z: the newest 256KB held only attachments and tool output
        f = write([usage(160000, model="claude-sonnet-5-5")] + [msg("user", "y" * 100000)] * 4)
        self.assertEqual((t.tokens_used(f), t.current_model(f)), (160000, "claude-sonnet-5-5"))

    def test_usage_before_compaction_is_stale(self):
        # live 16:39:49Z: right after compaction the hook read the pre-compaction 214913 and asked again
        boundary = '{"type": "system", "subtype": "compact_boundary", "isSidechain": false}'
        f = write([usage(214913, model="claude-sonnet-5-5"), boundary, msg("user", "Continue from your handoff")])
        self.assertEqual((t.tokens_used(f), t.current_model(f)), (None, "claude-sonnet-5-5"))
        f = write([usage(214913), boundary, msg("user", "go"), usage(184000)])
        self.assertEqual(t.tokens_used(f), 184000)

    def test_corrupt_lines_skipped(self):
        self.assertEqual(t.tokens_used(write(["{bad", usage(5000), "\x00garbage"])), 5000)

    def test_missing_file(self):
        self.assertIsNone(t.tokens_used("/no/such/transcript.jsonl"))


class Model(unittest.TestCase):
    def test_current_model(self):
        self.assertEqual(t.current_model(write([usage(10, model="claude-sonnet-5-5"), usage(20)])), "claude-opus-5-5")


class Ready(unittest.TestCase):
    def test_ready_after_offset_only(self):
        before = msg("assistant", "CONTEXT-READY: old.md")
        f = write([before, msg("assistant", "Done.\nCONTEXT-READY: `HANDOFF.md`")])
        self.assertEqual(t.ready_path_after(f, len(before) + 1), "HANDOFF.md")
        self.assertEqual(t.ready_path_after(f, os.path.getsize(f)), "")

    def test_not_mid_line_and_trailing_note(self):
        self.assertEqual(t.ready_path_after(write([msg("assistant", "I will say CONTEXT-READY: x later")]), 0), "")
        self.assertEqual(t.ready_path_after(write([msg("assistant",
            "CONTEXT-READY: /p/HANDOFF.md (on branch docs/handoff, PR #65)")]), 0), "/p/HANDOFF.md")

    def test_user_text_does_not_count(self):
        self.assertEqual(t.ready_path_after(write([msg("user", "CONTEXT-READY: x.md")]), 0), "")


class ReadyAcrossCompaction(unittest.TestCase):
    def test_ready_found_when_compaction_lands_between_ask_and_reply(self):
        # review CR-01: a compact_boundary after the ask offset crashed the scan
        boundary = '{"type": "system", "subtype": "compact_boundary", "isSidechain": false}'
        f = write([usage(200000), boundary, msg("assistant", "CONTEXT-READY: HANDOFF.md")])
        self.assertEqual(t.ready_path_after(f, 0), "HANDOFF.md")

if __name__ == "__main__":
    unittest.main()
