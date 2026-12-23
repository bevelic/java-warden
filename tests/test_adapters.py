import importlib.util
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import components


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        env = patch.dict("os.environ", {"XDG_STATE_HOME": str(self.base / "state")})
        env.start()
        self.addCleanup(env.stop)
        self.dist = self.base / "dist"
        self.dist.mkdir()
        for name in components.RUNTIME:
            shutil.copyfile(
                Path(__file__).resolve().parents[1] / "warden" / name, self.dist / name
            )
        shutil.copyfile(
            Path(__file__).resolve().parents[1] / "warden" / "adapters.py",
            self.dist / "adapters.py",
        )
        (self.dist / "warden.py").write_text("# fixture only\n")
        (self.dist / "SKILL.md").write_text(
            "---\nname: java-warden\ndescription: example\n---\nVerify code\n"
        )
        spec = importlib.util.spec_from_file_location(
            "test_fixture_adapters", self.dist / "adapters.py"
        )
        self.a = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.a)
        self.root = self.base / "project with spaces"
        self.root.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_install_repeat_restore(self):
        orig = b"# My project\nOriginal rules\n"
        (self.root / "AGENTS.md").write_bytes(orig)
        first = self.a.install(self.root, "codex,claude", True)
        self.assertEqual(first["status"], "installed")
        self.assertEqual(self.a.install(self.root, "codex,claude", True)["changed"], [])
        self.assertEqual(self.a.doctor(self.root)["status"], "installed")
        hooks = json.loads((self.root / ".codex/hooks.json").read_text())
        self.assertIn("--event stop", hooks["hooks"]["Stop"][0]["hooks"][0]["command"])
        self.assertIn(
            "project with spaces", hooks["hooks"]["Stop"][0]["hooks"][0]["command"]
        )
        self.assertEqual(self.a.uninstall(self.root)["status"], "uninstalled")
        self.assertEqual((self.root / "AGENTS.md").read_bytes(), orig)
        self.assertFalse((self.root / "CLAUDE.md").exists())

    def test_preserve_later_instructions_hooks_runtime(self):
        self.a.install(self.root, "claude", True)
        p = self.root / "CLAUDE.md"
        p.write_text(p.read_text() + "\nUser extra\n")
        p = self.root / ".claude/settings.local.json"
        data = json.loads(p.read_text())
        data["extra"] = 123
        p.write_text(json.dumps(data))
        p = self.root / ".java-warden/runtime/warden.py"
        p.write_text("user changed\n")
        out = self.a.uninstall(self.root)
        self.assertEqual(out["status"], "partial")
        self.assertIn("User extra", (self.root / "CLAUDE.md").read_text())
        self.assertNotIn("java-warden:begin", (self.root / "CLAUDE.md").read_text())
        self.assertEqual(
            json.loads((self.root / ".claude/settings.local.json").read_text())[
                "extra"
            ],
            123,
        )
        self.assertEqual(p.read_text(), "user changed\n")

    def test_symlink_refused_before_any_write(self):
        outside = self.base / "outside"
        outside.mkdir()
        (self.root / ".claude").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.a.install(self.root, "claude", True)
        self.assertEqual(list(outside.iterdir()), [])
        self.assertFalse((self.root / "AGENTS.md").exists())

    def test_existing_skill_not_overwritten(self):
        p = self.root / ".agents/skills/java-warden"
        p.mkdir(parents=True)
        (p / "SKILL.md").write_text("user skill")
        with self.assertRaises(ValueError):
            self.a.install(self.root, "codex", False)
        self.assertEqual((p / "SKILL.md").read_text(), "user skill")

    def test_dry_run(self):
        self.assertEqual(
            self.a.install(self.root, "codex", True, True)["status"], "planned"
        )
        self.assertEqual(list(self.root.iterdir()), [])

    def test_auto(self):
        self.a.desktop = lambda n: False
        with patch.object(
            self.a.shutil,
            "which",
            side_effect=lambda n: "/fixture/" + n if n == "kimi" else None,
        ):
            self.assertEqual(
                self.a.install(self.root, "auto", False)["agents"], ["kimi"]
            )
        self.assertFalse((self.root / ".kimi/config.toml").exists())

    def test_invalid_hook_config_no_writes(self):
        p = self.root / ".codex"
        p.mkdir()
        (p / "hooks.json").write_text("{broken")
        with self.assertRaises(ValueError):
            self.a.install(self.root, "codex", True)
        self.assertFalse((self.root / "AGENTS.md").exists())

    def test_changed_managed_runtime_refuses_upgrade(self):
        self.a.install(self.root, "codex", False)
        (self.root / ".java-warden/runtime/warden.py").write_text("custom")
        with self.assertRaises(ValueError):
            self.a.install(self.root, "codex", False)

    def test_existing_hooks_restore_exact(self):
        p = self.root / ".codex"
        p.mkdir()
        original = b'{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"echo old"}]}]},"other":true}'
        (p / "hooks.json").write_bytes(original)
        self.a.install(self.root, "codex", True)
        self.a.uninstall(self.root)
        self.assertEqual((p / "hooks.json").read_bytes(), original)

    def test_unowned_block_refused(self):
        (self.root / "AGENTS.md").write_text(
            self.a.BEGIN + "\nuser data\n" + self.a.END
        )
        with self.assertRaises(ValueError):
            self.a.install(self.root, "codex", False)

    def test_unknown_agent(self):
        with self.assertRaises(ValueError):
            self.a.install(self.root, "../x", False)


if __name__ == "__main__":
    unittest.main()
