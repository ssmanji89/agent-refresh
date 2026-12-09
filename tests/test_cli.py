import io, json, os, shutil, tempfile, time, unittest
from contextlib import redirect_stdout

from agent_refresh import cli as c, state
from tests.helpers import usage, write


def load_settings(home):
    with open(os.path.join(home, ".claude", "settings.json")) as f:
        return json.load(f)


def put(home, data):
    os.makedirs(os.path.join(home, ".claude"), exist_ok=True)
    with open(os.path.join(home, ".claude", "settings.json"), "w") as f:
        json.dump(data, f)


def quiet(fn, *a):
    out = io.StringIO()
    with redirect_stdout(out):
        code = fn(*a)
    return code, out.getvalue()


class Setup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.home, self.proj = os.path.join(self.tmp, "home"), os.path.join(self.tmp, "proj")
        os.makedirs(self.proj)

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_proposal(self):
        self.assertEqual((c.proposal(1_000_000), c.proposal(200_000)), (400000, 150000))

    def test_refuse_low(self):
        self.assertFalse(c.check_value(99999, 1_000_000)[0])

    def test_warn_headroom(self):
        ok, why = c.check_value(150000, 200_000)
        self.assertTrue(ok)
        self.assertIn("headroom", why)
        self.assertEqual(c.check_value(400000, 1_000_000), (True, ""))

    def test_setup_dry_run_writes_nothing(self):
        code, out = quiet(c.setup, [], self.home, self.proj)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(os.path.join(self.home, ".claude", "settings.json")))
        self.assertIn("agent-refresh setup --value 400000 --yes", out)

    def test_setup_yes_preserves_other_keys(self):
        put(self.home, {"model": "opus", "hooks": {"Stop": []}})
        code, out = quiet(c.setup, ["--yes"], self.home, self.proj)
        self.assertEqual(code, 0)
        self.assertEqual(load_settings(self.home), {"model": "opus", "hooks": {"Stop": []}, "autoCompactWindow": 400000})
        self.assertIn("read back: autoCompactWindow = 400000", out)

    def test_setup_200k_window(self):
        quiet(c.setup, ["--window", "200k", "--yes"], self.home, self.proj)
        self.assertEqual(load_settings(self.home)["autoCompactWindow"], 150000)

    def test_setup_refuses_low_value(self):
        put(self.home, {"model": "opus"})
        code, _ = quiet(c.setup, ["--value", "50000", "--yes"], self.home, self.proj)
        self.assertEqual(code, 1)
        self.assertNotIn("autoCompactWindow", load_settings(self.home))

    def test_setup_refuses_corrupt_settings(self):
        os.makedirs(os.path.join(self.home, ".claude"))
        with open(os.path.join(self.home, ".claude", "settings.json"), "w") as f:
            f.write("{not json")
        code, _ = quiet(c.setup, ["--yes"], self.home, self.proj)
        self.assertEqual(code, 1)
        with open(os.path.join(self.home, ".claude", "settings.json")) as f:
            self.assertEqual(f.read(), "{not json")


class Status(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.environ["AGENT_REFRESH_STATE"] = os.path.join(self.tmp, "state")

    def tearDown(self):
        shutil.rmtree(self.tmp)
        del os.environ["AGENT_REFRESH_STATE"]

    def test_empty(self):
        code, out = quiet(c.status, [])
        self.assertEqual((code, out.strip()), (0, "no sessions yet"))

    def test_lists_sessions_newest_first(self):
        t = write([usage(123456)], os.path.join(self.tmp, "t.jsonl"))
        state.save("old", {"stage": "asked", "transcript_path": t})
        past = time.time() - 100
        os.utime(os.path.join(os.environ["AGENT_REFRESH_STATE"], "old.json"), (past, past))
        state.save("new", {"stage": "ready", "path": "/p/HANDOFF.md", "transcript_path": t})
        code, out = quiet(c.status, [])
        lines = out.strip().splitlines()
        self.assertEqual(code, 0)
        self.assertTrue(lines[1].startswith("new\tready\t123456\t/p/HANDOFF.md"), lines)
        self.assertTrue(lines[2].startswith("old\tasked\t123456"), lines)


if __name__ == "__main__":
    unittest.main()
