import os, tempfile, unittest

from agent_refresh import transcript as t

FIXTURE = os.path.join(os.path.dirname(__file__), "fixtures", "real-ask-ready.jsonl")


def offset_after(path, needle):
    """Byte offset just past the first line containing needle."""
    with open(path, "rb") as f:
        pos = 0
        for line in f:
            pos += len(line)
            if needle.encode() in line:
                return pos
    raise AssertionError(needle + " not in fixture")


class RealTranscript(unittest.TestCase):
    """Trimmed from a live desktop session, 2026-12-09 16:39Z: compaction, the ask, the reply."""

    def test_real_transcript_ready(self):
        self.assertEqual(t.ready_path_after(FIXTURE, offset_after(FIXTURE, "[agent-refresh]")), "HANDOFF.md")

    def test_real_transcript_usage_after_compaction(self):
        self.assertEqual(t.current_model(FIXTURE), "claude-sonnet-5-5")
        self.assertGreater(t.tokens_used(FIXTURE), 150000)

    def test_real_transcript_pre_compaction_usage_is_stale(self):
        with open(FIXTURE) as f, tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as out:
            out.writelines(f.readlines()[:2])  # last usage before compaction, then the boundary
        try:
            self.assertIsNone(t.tokens_used(out.name))
        finally:
            os.remove(out.name)
