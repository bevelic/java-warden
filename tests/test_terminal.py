"""End-to-end public installer checks with isolated homes and no client/model execution."""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import adapters
import terminal


class TerminalIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dist_folder = tempfile.TemporaryDirectory(prefix="warden-terminal-dist-")
        cls.addClassCleanup(cls.dist_folder.cleanup)
        cls.dist = Path(cls.dist_folder.name).resolve()
        source = Path(adapters.__file__).resolve().parents[1]
        shutil.copytree(
            source / "warden",
            cls.dist / "warden",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        (cls.dist / "tools").mkdir()
        for filename in ("tools/package.py", "LICENSE", "bootstrap.py"):
            shutil.copyfile(source / filename, cls.dist / filename)
        cls.bundle = cls.dist / "public.pyz"
        subprocess.run(
            [sys.executable, str(cls.dist / "tools/package.py"), str(cls.bundle)],
            check=True,
            capture_output=True,
            env={**os.environ, "WARDEN_VERSION": "v0.1.999"},
        )

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="warden-terminal-case-")
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.home = self.base / "home"
        self.home.mkdir()
        self.project = self.home / "work" / "中文 project"
        self.project.mkdir(parents=True)
        (self.project / "pom.xml").write_text("<project/>")
        self.env = {
            "PATH": os.environ["PATH"],
            "HOME": str(self.home),
            "XDG_STATE_HOME": str(self.base / "state"),
            "NO_COLOR": "1",
        }

    def runcli(self, *args, cwd=None, input="", code=0, executable=None):
        entry = Path(executable or self.bundle)
        flags = ["-E", "-s"] if entry.suffix == ".py" else ["-I"]
        cmd = [sys.executable, *flags, str(entry), *args]
        proc = subprocess.run(
            cmd,
            cwd=cwd or self.project,
            env=self.env,
            input=input,
            text=True,
            capture_output=True,
            check=False,
            timeout=20,
        )
        self.assertEqual(proc.returncode, code, proc.stderr + "\n" + proc.stdout)
        return proc.stdout

    def jsoncli(self, *args, **kw):
        return json.loads(self.runcli(*args, "--json", **kw))

    def install(self, *args, **kw):
        return self.jsoncli(
            "install", "--agents", "codex,claude", "--hooks", *args, **kw
        )

    def test_home_installs_only_command(self):
        result = self.install(cwd=self.home)
        self.assertEqual(result["status"], "cli-only")
        self.assertFalse((self.home / "AGENTS.md").exists())
        self.assertFalse((self.home / ".codex/hooks.json").exists())
        command = self.home / ".local/bin/warden"
        self.assertTrue(os.access(command, os.X_OK))
        self.assertIn(
            "v0.1.999", self.runcli("--version", cwd=self.home, executable=command)
        )
        self.assertEqual(
            self.jsoncli("doctor", cwd=self.home, executable=command)["status"],
            "cli-only",
        )

    def test_dryrun_preserves_project_and_command(self):
        result = self.install("--dry-run")
        self.assertEqual(result["status"], "planned")
        self.assertEqual([p.name for p in self.project.iterdir()], ["pom.xml"])
        self.assertFalse((self.home / ".local/bin/warden").exists())

    def test_install_idempotent_subdirectory_dispatch_uninstall(self):
        self.assertEqual(self.install()["status"], "installed")
        self.assertFalse(self.install()["changed"])
        command = self.home / ".local/bin/warden"
        child = self.project / "src/main/java"
        child.mkdir(parents=True)
        self.assertEqual(
            self.jsoncli("doctor", cwd=child, executable=command)["status"], "installed"
        )
        self.assertEqual(
            self.jsoncli("uninstall", cwd=child, executable=command)["status"],
            "uninstalled",
        )
        self.assertFalse((self.project / "AGENTS.md").exists())
        self.assertTrue(command.is_file())
        self.jsoncli("uninstall", "--cli-only", cwd=self.home, executable=command)
        self.assertFalse(command.exists())

    def test_no_cli_flag(self):
        self.install("--no-cli")
        self.assertFalse((self.home / ".local/bin/warden").exists())

    def test_owned_override_backed_up_and_uninstall_retains_user_text(self):
        self.install()
        file = self.project / ".agents/skills/java-warden/SKILL.md"
        original = file.read_bytes() + b"\nUser custom rule\n"
        file.write_bytes(original)
        self.runcli("install", "--agents", "codex,claude", "--hooks", code=3)
        result = self.install("--overwrite")
        backup = json.loads(Path(result["backup"]).read_text())
        self.assertEqual(
            bytes.fromhex(backup[".agents/skills/java-warden/SKILL.md"]), original
        )
        self.assertNotEqual(file.read_bytes(), original)
        self.jsoncli("uninstall")
        self.assertEqual(file.read_bytes(), original)

    def test_added_project_guidance_preserved_on_upgrade(self):
        self.install()
        file = self.project / "AGENTS.md"
        file.write_text(file.read_text() + "\nUser project rules\n")
        self.install("--overwrite")
        self.jsoncli("uninstall")
        self.assertIn("User project rules", file.read_text())
        self.assertNotIn(adapters.BEGIN, file.read_text())

    def test_hook_toggle_does_not_delete_preexisting_config(self):
        folder = self.project / ".codex"
        folder.mkdir()
        initial = {
            "other": {"value": 19},
            "hooks": {
                "Stop": [{"hooks": [{"type": "command", "command": "echo retained"}]}]
            },
        }
        config = folder / "hooks.json"
        config.write_text(json.dumps(initial))
        self.install()
        self.install("--no-hooks")
        self.assertEqual(json.loads(config.read_text()), initial)
        self.install("--hooks")
        self.jsoncli("uninstall")
        self.assertEqual(json.loads(config.read_text()), initial)

    def test_unowned_command_does_not_get_overwritten(self):
        file = self.home / ".local/bin/warden"
        file.parent.mkdir(parents=True)
        file.write_text("user executable")
        result = self.jsoncli("install", "--cli-only", code=2)
        self.assertIn("problem", result["cli"])
        self.assertEqual(file.read_text(), "user executable")
        self.assertFalse((self.project / "AGENTS.md").exists())

    def test_home_verification_rejected_before_scan(self):
        self.runcli("verify", cwd=self.home, code=3)
        self.assertFalse((self.home / ".local/state").exists())

    def test_no_color_in_piped_and_json_output(self):
        result = self.runcli("install", "--agents", "codex", "--hooks")
        self.assertNotIn("\x1b", result)
        doctor = self.runcli("doctor", "--json")
        self.assertNotIn("\x1b", doctor)
        self.assertEqual(json.loads(doctor)["status"], "installed")

    def test_color_respects_terminal_and_no_color(self):
        with (
            patch.object(sys.stdout, "isatty", return_value=True),
            patch.dict(os.environ, {"TERM": "xterm-256color"}, clear=True),
        ):
            self.assertIn("\x1b[", terminal.color("fixture", "32"))
            with patch.dict(os.environ, {"NO_COLOR": ""}):
                self.assertEqual(terminal.color("fixture", "32"), "fixture")

    def test_hook_observation_requires_paired_event_and_cwd(self):
        self.install()
        runner = self.project / ".java-warden/runtime/warden.py"

        def hook(event, sid="fixture", cwd=None):
            payload = {
                "session_id": sid,
                "hook_event_name": "SessionStart" if event == "start" else "Stop",
                "cwd": str(cwd or self.project),
            }
            return json.loads(
                self.runcli(
                    "hook",
                    "--client",
                    "codex",
                    "--event",
                    event,
                    input=json.dumps(payload),
                    executable=runner,
                )
            )

        hook("start")
        self.assertFalse(self.jsoncli("doctor")["runtime_verified"])
        (self.project / "Changed.java").write_text("class Changed {}")
        self.assertEqual(hook("stop")["decision"], "block")
        doctor = self.jsoncli("doctor")
        self.assertTrue(doctor["hook_events"]["codex"]["paired"])
        self.assertTrue(doctor["hook_events"]["codex"]["blocked"])
        self.assertFalse(doctor["runtime_verified"])  # Claude has not emitted its pair.
        self.assertEqual(hook("stop"), {})
        self.jsoncli("install", "--agents", "opencode", "--hooks")
        self.assertFalse(self.jsoncli("doctor")["hook_events"]["codex"])
        hook("start")
        hook("stop")
        self.assertTrue(self.jsoncli("doctor")["hook_events"]["codex"]["paired"])
        runner.unlink()
        self.install()
        self.assertFalse(self.jsoncli("doctor")["hook_events"]["codex"])

    def test_invalid_cwd_does_not_certify_hook_execution(self):
        self.install()
        runner = self.project / ".java-warden/runtime/warden.py"
        for event in ("start", "stop"):
            payload = {
                "session_id": "fixture",
                "hook_event_name": "SessionStart" if event == "start" else "Stop",
                "cwd": str(self.base / "unrelated"),
            }
            self.runcli(
                "hook",
                "--client",
                "codex",
                "--event",
                event,
                input=json.dumps(payload),
                executable=runner,
            )
        self.assertEqual(self.jsoncli("doctor")["hook_events"]["codex"], {})

    def test_pretend_installed_directory_not_auto_detected(self):
        (self.project / ".kimi/skills").mkdir(parents=True)
        with (
            patch.object(adapters.shutil, "which", return_value=None),
            patch.object(adapters, "desktop", return_value=False),
        ):
            observed = adapters.discover(self.project, "auto", None)
        self.assertEqual(observed["kimi"], "未检测到")

    def test_interactive_decline_writes_nothing(self):
        import warden

        answers = iter(["1", "y", "n"])
        with (
            patch.dict(os.environ, self.env),
            patch.object(
                sys, "argv", ["warden", "install", "--project", str(self.project), "-i"]
            ),
            patch.object(terminal, "ask", side_effect=lambda q: next(answers)),
            patch.object(adapters.shutil, "which", return_value="/fixture/codex"),
            patch.object(sys, "stdout", io.StringIO()),
        ):
            self.assertEqual(warden.main(), 0)
        self.assertFalse((self.project / "AGENTS.md").exists())
        self.assertFalse((self.base / "state").exists())

    def test_interactive_cancel_before_confirm_writes_nothing(self):
        import warden

        with (
            patch.dict(os.environ, self.env),
            patch.object(
                sys, "argv", ["warden", "install", "--project", str(self.project), "-i"]
            ),
            patch.object(terminal, "ask", return_value="q"),
            patch.object(adapters.shutil, "which", return_value="/fixture/codex"),
            patch.object(sys, "stdout", io.StringIO()),
        ):
            self.assertEqual(warden.main(), 0)
        self.assertFalse((self.project / "AGENTS.md").exists())

    def test_missing_runtime_file_repaired_without_overwrite(self):
        self.install()
        runtime = self.project / ".java-warden/runtime/builds.py"
        runtime.unlink()
        self.assertEqual(self.install()["status"], "installed")
        self.assertTrue(runtime.is_file())

    def test_install_error_does_not_partially_replace_project(self):
        config = self.project / ".codex/hooks.json"
        config.parent.mkdir()
        config.write_text("{invalid")
        self.runcli("install", "--agents", "codex", "--hooks", code=3)
        self.assertEqual(config.read_text(), "{invalid")
        self.assertFalse((self.project / "AGENTS.md").exists())
        self.assertFalse((self.project / ".java-warden/runtime").exists())
        self.assertFalse((self.home / ".local/bin/warden").exists())

    def test_linked_command_directory_is_preserved(self):
        outside = self.base / "outside"
        outside.mkdir()
        (self.home / ".local").symlink_to(outside, target_is_directory=True)
        result = self.jsoncli("install", "--cli-only", code=2)
        self.assertIn("problem", result["cli"])
        self.assertFalse((outside / "bin/warden").exists())

    def test_skill_without_hooks(self):
        data = self.jsoncli("install", "--agents", "kimi,zcode,opencode", "--hooks")
        self.assertFalse(data["hooks"])
        self.assertFalse(self.jsoncli("doctor")["hook_events"])


if __name__ == "__main__":
    unittest.main()
