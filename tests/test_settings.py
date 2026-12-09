import json, os, tempfile, unittest

from agent_refresh import settings as s


def put(root, data, local=False):
    d = os.path.join(root, ".claude")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "settings.local.json" if local else "settings.json"), "w") as f:
        json.dump(data, f)


class CompactionPoint(unittest.TestCase):
    def setUp(self):
        self.home, self.proj = tempfile.mkdtemp(), tempfile.mkdtemp()

    def test_none_when_unset(self):
        self.assertIsNone(s.compaction_point(self.proj, "m", self.home))

    def test_user_value(self):
        put(self.home, {"autoCompactWindow": 400000})
        self.assertEqual(s.compaction_point(self.proj, "m", self.home), 400000)

    def test_project_local_wins(self):
        put(self.home, {"autoCompactWindow": 400000})
        put(self.proj, {"autoCompactWindow": 350000})
        put(self.proj, {"autoCompactWindow": 300000}, local=True)
        self.assertEqual(s.compaction_point(self.proj, "m", self.home), 300000)

    def test_model_entry_wins(self):
        put(self.home, {"autoCompactWindow": 400000,
                        "modelSettings": {"claude-opus-5-5": {"autoCompactWindow": 500000}}})
        self.assertEqual(s.compaction_point(self.proj, "claude-opus-5-5", self.home), 500000)

    def test_unmatched_model_falls_back(self):
        put(self.home, {"autoCompactWindow": 400000, "modelSettings": {"opus": {"autoCompactWindow": 500000}}})
        self.assertEqual(s.compaction_point(self.proj, "claude-opus-5-5", self.home), 400000)
        self.assertEqual(s.compaction_point(self.proj, None, self.home), 400000)

    def test_auto_and_low_values_stand_down(self):
        for v in ("auto", "400000", True, 99999, None):
            put(self.home, {"autoCompactWindow": v})
            self.assertIsNone(s.compaction_point(self.proj, None, self.home), v)

    def test_invalid_json_layer_skipped(self):
        os.makedirs(os.path.join(self.proj, ".claude"))
        open(os.path.join(self.proj, ".claude", "settings.json"), "w").write("{nope")
        put(self.home, {"autoCompactWindow": 400000})
        self.assertEqual(s.compaction_point(self.proj, None, self.home), 400000)

    def test_layers_order(self):
        put(self.home, {"a": 1})
        put(self.proj, {"a": 2}, local=True)
        self.assertEqual([d["a"] for _, d in s.settings_layers(self.proj, self.home)], [1, 2])


if __name__ == "__main__":
    unittest.main()
