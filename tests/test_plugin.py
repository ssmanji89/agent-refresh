import json, os, subprocess, sys, unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load(rel):
    with open(os.path.join(ROOT, rel)) as f:
        return json.load(f)


class Plugin(unittest.TestCase):
    def test_manifests_parse_and_name(self):
        plugin = load(".claude-plugin/plugin.json")
        self.assertEqual(plugin["name"], "agent-refresh")
        self.assertNotIn("version", plugin)
        self.assertEqual(plugin["userConfig"]["ask_at_ratio"]["default"], 0.85)
        market = load(".claude-plugin/marketplace.json")
        self.assertEqual(market["name"], "agent-refresh")
        self.assertEqual(market["plugins"][0], {"name": "agent-refresh", "source": "./"})

    def test_every_event_wired_to_run_py(self):
        hooks = load("hooks/hooks.json")["hooks"]
        self.assertEqual(set(hooks), {"Stop", "PostToolUse", "PreCompact", "SessionStart"})
        self.assertEqual(hooks["SessionStart"][0]["matcher"], "compact")
        events = {"Stop": "stop", "PostToolUse": "post-tool-use", "PreCompact": "pre-compact",
                  "SessionStart": "session-start"}
        for name, arg in events.items():
            cmd = hooks[name][0]["hooks"][0]["command"]
            self.assertEqual(cmd, f'python3 "${{CLAUDE_PLUGIN_ROOT}}/hooks/run.py" {arg}')

    def test_run_py_end_to_end(self):
        p = subprocess.run([sys.executable, os.path.join(ROOT, "hooks", "run.py"), "stop"], input="{}",
                           capture_output=True, text=True, cwd="/")
        self.assertEqual((p.returncode, p.stdout), (0, ""))
        self.assertTrue(p.stderr.startswith("agent-refresh: "))  # {} has no session id: failed open


if __name__ == "__main__":
    unittest.main()
