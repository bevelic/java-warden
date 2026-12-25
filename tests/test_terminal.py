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


class TerminalViews(unittest.TestCase):
    def test_menu_uses_fixed_commands_and_keeps_query_literal(self):
        inputs = ["invalid", "m", "1", "3", "--run", "6", "q"]
        with (
            patch("builtins.input", side_effect=inputs),
            patch.object(sys, "stdout", io.StringIO()),
        ):
            self.assertEqual(
                list(terminal.menu(Path("/project"), True)),
                [["doctor"], ["rules", "--", "--run"], ["verify"]],
            )
        with (
            patch("builtins.input", side_effect=["6", "7", ""]),
            patch.object(sys, "stdout", io.StringIO()) as out,
        ):
            self.assertEqual(list(terminal.menu(None, True)), [])
            self.assertNotIn("warden verify", out.getvalue())

    def test_compact_doctor(self):
        data = {
            "scope": "global",
            "active_project": "/work/中文工程",
            "agents": ["claude", "opencode", "vscode"],
            "status": "installed",
            "files": [],
            "hook_events": {"claude": {}, "opencode": {"paired": True}},
            "effective": {
                "claude": {"source": "global"},
                "opencode": {"source": "off"},
                "vscode": {"source": "guidance"},
            },
        }
        for columns in (38, 96):
            with (
                self.subTest(columns=columns),
                patch.dict(os.environ, COLUMNS=str(columns)),
                patch.object(sys, "stdout", io.StringIO()) as out,
            ):
                terminal.result(data, None, "doctor")
                text = out.getvalue()
                for key in data["agents"]:
                    self.assertEqual(text.count(terminal.NAMES[key]), 1)
                self.assertIn("项目已停用", text)
                self.assertNotIn("已运行", text)
                self.assertNotIn("/hooks", text)
                self.assertIn("安装正常", text)
                self.assertLess(max(map(terminal.cells, text.splitlines())), columns)

    def test_absent_names_are_opt_in(self):
        result = {"kimi": {"detected": False}}
        with patch.object(sys, "stdout", io.StringIO()) as out:
            terminal.inventory(result)
            self.assertNotIn("Kimi", out.getvalue())
            terminal.inventory(result, details=True)
            self.assertIn("Kimi", out.getvalue())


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

    def test_installed_guides_outside_checkout(self):
        self.install()
        runtime = self.project / ".java-warden/runtime/warden.py"
        for entry in (self.bundle, runtime):
            data = self.jsoncli("rules", "--topic", "security", executable=entry)
            self.assertEqual({r["topic"] for r in data["guides"]}, {"security"})
            self.assertFalse(data["handbook"] or data["other_rules"])
            text = self.runcli("rules", "JW-SEC-02", executable=entry)
            for term in ("批量赋值", "验证", "OWASP"):
                self.assertIn(term, text)
            data = self.jsoncli("rules", "--strength", "强制", executable=entry)
            self.assertEqual(len(data["handbook"]), 192)
            self.assertFalse(data["guides"])

    def test_default_commands_show_one_product(self):
        self.jsoncli("install", "--global", "--agents", "codex")
        for args in ((), ("install", "--help"), ("doctor", "--global")):
            with self.subTest(args=args):
                summary = self.runcli(*args)
                for marker in ("--bundle", "--public", "访问码"):
                    self.assertNotIn(marker, summary)

    def test_help_aliases_and_non_interactive_default(self):
        guide = self.runcli("--help")
        for args in ((), ("help",), ("-h",)):
            self.assertEqual(self.runcli(*args), guide)
        for name, alias in (
            ("update", "upgrade"),
            ("verify", "check"),
            ("doctor", "status"),
            ("install", "INSTALL"),
        ):
            expected = self.runcli(name, "--help")
            self.assertEqual(self.runcli("help", alias), expected)
            self.assertEqual(self.runcli(alias, "help"), expected)
        for option in ("version", "-v", "-V"):
            self.assertEqual(self.runcli(option), self.runcli("--version"))
        self.assertFalse((self.base / "state").exists())

    def test_short_options_and_misspelling(self):
        installed = self.jsoncli("INSTALL", "-g", "--agents", "Codex， CLAUDE")
        self.assertEqual(installed["agents"], ["codex", "claude"])
        self.assertEqual(
            self.jsoncli("status", "-g"),
            json.loads(self.runcli("--json", "--global", "doctor")),
        )
        command = self.home / ".local/bin/warden"
        proc = subprocess.run(
            [sys.executable, "-I", str(command), "uninstal", "-g", "--json"],
            env=self.env,
            cwd=self.project,
            capture_output=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("warden uninstall", json.loads(proc.stderr)["error"])
        self.assertEqual(self.jsoncli("doctor", "-g")["agents"], installed["agents"])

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

    def test_install_summary_matches_actual_changes(self):
        base = ("install", "-g", "--agents", "codex")
        first = self.runcli(*base)
        self.assertIn("安装完成 · v0.1.999", first)
        self.assertNotIn("覆盖", first)
        repeated = self.runcli(*base)
        self.assertIn("无需更改", repeated)
        self.assertNotIn("/hooks", repeated)
        self.assertIn(
            "已新增  Claude Code", self.runcli("install", "-g", "--agents", "claude")
        )
        skill = self.home / adapters.SHARED_SKILL
        skill.unlink()
        self.assertIn("将修复安装", self.runcli(*base, "--dry-run"))
        self.assertFalse(skill.exists())
        self.assertIn("已补齐 1 个缺失文件", self.runcli(*base))
        self.assertTrue(skill.is_file())
        self.assertIn("无需更改", self.runcli(*base))

    def test_existing_unowned_shared_skill_is_not_removed(self):
        skill = self.home / adapters.SHARED_SKILL
        link = self.home / ".claude/skills/java-warden"
        link.parent.mkdir(parents=True)
        link.symlink_to(skill.parent, target_is_directory=True)
        skill.parent.mkdir(parents=True)
        skill.write_text("private notes")
        args = ("install", "-g", "--agents", "claude", "--no-hooks")
        self.runcli(*args, "--overwrite", code=3)
        self.assertEqual(skill.read_text(), "private notes")
        self.assertFalse((self.home / ".local/bin/warden").exists())
        skill.unlink()
        self.jsoncli(*args)
        original = skill.read_bytes()
        self.jsoncli("uninstall", "-g")
        skill.write_bytes(original)
        self.jsoncli(*args)
        self.jsoncli("uninstall", "-g")
        self.assertTrue(link.is_symlink())
        self.assertEqual(skill.read_bytes(), original)

    def test_reinstall_restores_missing_command_permission(self):
        args = ("install", "-g", "--agents", "codex")
        self.jsoncli(*args)
        entry = self.home / ".local/bin/warden"
        entry.chmod(0o600)
        self.jsoncli(*args, "--dry-run")
        self.assertFalse(os.access(entry, os.X_OK))
        self.jsoncli(*args)
        self.assertTrue(os.access(entry, os.X_OK))

    def test_unknown_skill_links_and_linked_targets_are_left_alone(self):
        target = self.base / "elsewhere"
        target.mkdir()
        file = target / "SKILL.md"
        file.write_text("shared by other tools")
        link = self.home / ".claude/skills/java-warden"
        link.parent.mkdir(parents=True)
        link.symlink_to(target, target_is_directory=True)
        args = ("install", "-g", "--agents", "codex,claude", "--overwrite")
        self.runcli(*args, code=3)
        self.assertTrue(link.is_symlink())
        self.assertFalse((self.home / ".local/bin/warden").exists())
        link.unlink()
        shared = self.home / adapters.SHARED_SKILL
        shared.parent.mkdir(parents=True)
        link.symlink_to(shared.parent, target_is_directory=True)
        shared.symlink_to(file)
        self.runcli(*args, code=3)
        self.assertEqual(file.read_text(), "shared by other tools")
        self.assertTrue(shared.is_symlink())
        self.assertFalse((self.home / ".local/bin/warden").exists())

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
                "prompt": "fix the price",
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
        data = self.jsoncli("install", "--agents", "kimi,junie,zed", "--hooks")
        self.assertFalse(data["hooks"])
        self.assertFalse(self.jsoncli("doctor")["hook_events"])

    def test_global_desktops_and_ide_aliases(self):
        first = self.jsoncli(
            "install",
            "--global",
            "--agents",
            "chatgpt,claude-desktop,opencode.app,codex,vscode,idea",
        )
        self.assertEqual(first["agents"], ["codex", "claude", "opencode", "vscode"])
        self.assertEqual(first["hook_clients"], ["codex", "claude", "opencode"])
        self.assertEqual(
            first["changed"].count(".agents/skills/java-warden/SKILL.md"), 1
        )
        self.assertNotIn(
            ".java-warden/runtime/warden.py",
            (self.home / ".agents/skills/java-warden/SKILL.md").read_text(),
        )
        self.assertFalse((self.home / "AGENTS.md").exists())
        self.assertFalse((self.project / "AGENTS.md").exists())
        self.assertTrue(
            (self.home / ".config/opencode/plugins/java-warden.js").is_file()
        )
        self.assertFalse(
            self.jsoncli("install", "--global", "--agents", "codex")["changed"]
        )
        self.assertEqual(self.jsoncli("doctor")["scope"], "global")
        self.runcli("uninstall", "--cli-only", code=3)
        self.jsoncli("uninstall", "--global")
        self.assertFalse(
            (self.home / ".config/opencode/plugins/java-warden.js").exists()
        )
        self.assertTrue((self.home / ".local/bin/warden").is_file())

    def test_global_hooks_scope_changed_java_and_non_java(self):
        self.jsoncli("install", "--agents", "codex", "--global")
        launcher = self.home / ".local/bin/warden"

        def send(cwd, event):
            return json.loads(
                self.runcli(
                    "hook",
                    "--global",
                    "--event",
                    event,
                    "--client",
                    "codex",
                    input=json.dumps(
                        {
                            "session_id": "demo",
                            "prompt": "modify Price",
                            "cwd": str(cwd),
                            "hook_event_name": "SessionStart"
                            if event == "start"
                            else "Stop",
                        }
                    ),
                    cwd=self.home,
                    executable=launcher,
                )
            )

        for cwd in (
            self.home,
            self.home / "work",
            self.base,
            Path("/"),
            Path("relative"),
        ):
            self.assertEqual(send(cwd, "start"), {})
        self.assertFalse(list((self.base / "state").glob("*/*/session-*")))
        module = self.project / "module/src/main/java"
        module.mkdir(parents=True)
        self.assertIn("hookSpecificOutput", send(module, "start"))
        (self.project / "Notes.md").write_text("docs only")
        self.assertEqual(send(module, "stop"), {})
        (module / "X.java").write_text("class X {}")
        self.assertEqual(send(module, "stop")["decision"], "block")
        self.assertEqual(send(module, "stop"), {})
        self.assertTrue(self.jsoncli("doctor", cwd=module)["runtime_verified"])
        self.assertTrue(
            self.jsoncli("doctor", "--global", cwd=self.home)["runtime_verified"]
        )
        self.jsoncli("install", "--agents", "codex", "--hooks")
        self.assertEqual(send(module, "start"), {})

    def test_global_merge_user_preferences_and_detect_missing_hook(self):
        config = self.home / ".claude/settings.json"
        config.parent.mkdir()
        config.write_text('{"other":1}')
        self.jsoncli("install", "--global", "--agents", "claude")
        prefs = json.loads(config.read_text())
        prefs["theme"] = "auto"
        config.write_text(json.dumps(prefs))
        self.assertEqual(self.jsoncli("doctor")["status"], "installed")
        prefs["hooks"]["Stop"].clear()
        config.write_text(json.dumps(prefs))
        self.assertEqual(self.jsoncli("doctor", code=2)["status"], "attention")
        self.jsoncli("uninstall", "--global")
        self.assertEqual(json.loads(config.read_text())["theme"], "auto")

    def test_global_zcode_disabled_by_owner(self):
        config = self.home / ".zcode/cli/config.json"
        config.parent.mkdir(parents=True)
        original = '{"hooks":{"enabled":false,"events":{}}}'
        config.write_text(original)
        result = self.jsoncli("install", "--global", "--agents", "zcode")
        self.assertFalse(result["hooks"])
        self.assertEqual(config.read_text(), original)

    def test_global_protocols_and_hook_removal(self):
        args = [
            "install",
            "--global",
            "--agents",
            "cursor,zcode,kimi,gemini,copilot,opencode",
        ]
        data = self.jsoncli(*args)
        self.assertEqual(len(data["hook_clients"]), 6)
        self.assertIn("[[hooks]]", (self.home / ".kimi-code/config.toml").read_text())
        config = json.loads((self.home / ".zcode/cli/config.json").read_text())
        self.assertTrue(config["hooks"]["enabled"])
        self.assertEqual(
            config["hooks"]["events"]["Stop"][0]["hooks"][0]["type"], "process"
        )
        for name in ("kimi", "cursor", "gemini", "copilot"):
            for event in ("start", "stop"):
                payload = {
                    "cwd": str(self.project),
                    "session_id": "f",
                    "hook_event_name": "SessionStart" if event == "start" else "Stop",
                }
                if name == "cursor":
                    payload = {
                        "workspace_roots": [str(self.project)],
                        "conversation_id": "f",
                        "status": "completed",
                    }
                elif name == "copilot":
                    payload = {"cwd": str(self.project), "sessionId": "f"}
                elif name == "gemini" and event == "stop":
                    payload["hook_event_name"] = "AfterAgent"
                payload["prompt"] = "modify the application"
                if event == "stop":
                    (self.project / "App.java").write_text("// " + name)
                value = self.runcli(
                    "hook",
                    "--global",
                    "--client",
                    name,
                    "--event",
                    event,
                    input=json.dumps(payload),
                    code=2 if name == "kimi" and event == "stop" else 0,
                )
                if event == "stop" and name != "kimi":
                    reply = json.loads(value)
                    if name == "cursor":
                        self.assertIn("followup_message", reply)
                    else:
                        self.assertEqual(
                            reply["decision"], "deny" if name == "gemini" else "block"
                        )
        self.assertFalse(self.jsoncli(*args, "--no-hooks")["hooks"])
        for p in (
            ".zcode/cli/config.json",
            ".kimi-code/config.toml",
            ".gemini/settings.json",
            ".copilot/hooks/java-warden.json",
            ".cursor/hooks.json",
            ".config/opencode/plugins/java-warden.js",
        ):
            self.assertFalse((self.home / p).exists(), p)

    def test_user_and_project_migrate_together(self):
        import zipfile

        import updater

        # A synthetic policy module exercises both migrations without any private content.
        bundle = self.base / "fixture.pyz"
        with zipfile.ZipFile(self.bundle) as src, zipfile.ZipFile(bundle, "w") as out:
            for f in src.namelist():
                content = src.read(f)
                if f == "edition.py":
                    content = content.replace(b"PROTECTED = False", b"PROTECTED = True")
                    content = content.replace(
                        b"RULES = set()", b'RULES = {"DEMO.EXTRA"}'
                    )
                elif f == "__main__.py":
                    # Like the sealed installer, always put the public launcher on PATH.
                    content = content.replace(
                        b"sys._warden_archive=Path(sys.argv[0]).resolve()",
                        f"sys._warden_archive=Path({str(self.bundle)!r})".encode(),
                    )
                out.writestr(f, content)
        args = ("install", "--global", "--agents", "codex,claude")
        self.install()
        self.jsoncli(*args)
        pub = self.home / ".agents/skills/java-warden/SKILL.md"
        self.jsoncli(*args, "--dry-run", executable=bundle)
        self.assertTrue(pub.exists())
        self.assertEqual(list(pub.parent.parent.glob("java-warden*/SKILL.md")), [pub])
        conflict = self.home / ".java-warden/runtime/edition.py"
        conflict.parent.mkdir(parents=True)
        conflict.write_text("unmanaged")
        self.runcli(*args, executable=bundle, code=3)
        self.assertTrue(pub.exists())
        self.assertEqual(conflict.read_text(), "unmanaged")
        conflict.unlink()
        data = self.jsoncli(*args, executable=bundle)
        self.assertTrue(data["replaced"])
        self.assertTrue(pub.is_file())
        self.assertEqual(list(pub.parent.parent.glob("java-warden*/SKILL.md")), [pub])
        self.assertTrue((self.project / ".java-warden/runtime/warden.py").exists())
        self.assertTrue((self.project / ".java-warden/.gitignore").exists())
        entry = self.home / ".local/bin/warden"
        for command in ("doctor", "plan", "rules"):
            self.assertEqual(
                self.jsoncli(command, executable=entry)["edition"], "bundle"
            )
        self.jsoncli(
            "configure",
            "--block",
            "DEMO.EXTRA",
            "--require",
            "ExtraTest",
            executable=entry,
        )
        self.assertIn(
            "DEMO.EXTRA", self.runcli("doctor", "--details", executable=entry)
        )
        for flags in (
            ("--global", "--dry-run"),
            ("--global", "--agents", "kimi"),
            ("--agents", "codex"),
        ):
            self.assertEqual(
                self.jsoncli("install", *flags, executable=entry)["edition"], "bundle"
            )
        # Replacing the shared core must not re-authenticate or change installed rules.
        with (
            patch.dict(os.environ, self.env),
            patch.object(sys, "_warden_archive", entry, create=True),
            patch.object(updater, "download", return_value=self.bundle.read_bytes()),
        ):
            updater.replace("v0.1.999", updater.snapshot())
        self.assertIn(
            "DEMO.EXTRA", self.jsoncli("rules", executable=entry)["other_rules"]
        )
        self.assertIn("ExtraTest", self.runcli("status", "--details", executable=entry))
        data = self.jsoncli(*args, "--public", executable=entry)
        self.assertTrue(data["replaced"])
        self.assertNotIn("bundle", str(data))
        for command in (
            ("doctor", "--details"),
            ("doctor", "--global", "--json"),
            ("configure", "--profile", "general", "--json"),
        ):
            text = self.runcli(*command, executable=entry)
            self.assertNotIn("DEMO.EXTRA", text)
            self.assertNotIn("ExtraTest", text)
        self.assertTrue(pub.is_file())
        self.assertEqual(list(pub.parent.parent.glob("java-warden*/SKILL.md")), [pub])
        self.assertEqual(
            len(list(self.project.glob(".java-warden*/runtime/warden.py"))), 1
        )
        self.assertTrue((self.project / ".java-warden/runtime/warden.py").is_file())
        self.assertEqual(
            (self.project / "AGENTS.md")
            .read_text()
            .count("<!-- java-warden:begin -->"),
            1,
        )
        for f in (self.project / ".codex/hooks.json", self.home / ".codex/hooks.json"):
            self.assertEqual(len(json.loads(f.read_text())["hooks"]["Stop"]), 1)

    def test_targeted_install_removal_and_inheritance(self):
        self.jsoncli("install", "--global", "--agents", "codex")
        data = self.jsoncli("install", "--agents", "codex,claude")
        self.assertEqual(data["effective"]["codex"]["source"], "global")
        self.assertEqual(data["effective"]["claude"]["source"], "guidance")
        self.assertEqual(
            self.jsoncli("install", "--agents", "codex", "--no-hooks")["effective"][
                "codex"
            ]["source"],
            "off",
        )
        self.assertEqual(
            self.jsoncli("install", "--agents", "codex", "--inherit-hooks")[
                "hook_mode"
            ],
            "inherit",
        )
        self.assertEqual(self.jsoncli("uninstall", "--dry-run")["status"], "planned")
        data = self.jsoncli("uninstall", "--agents", "claude", "--dry-run")
        self.assertEqual(data["removed_agents"], ["claude"])
        self.assertTrue((self.project / "CLAUDE.md").exists())
        self.jsoncli("uninstall", "--agents", "claude")
        self.assertFalse((self.project / "CLAUDE.md").exists())
        self.assertEqual(self.jsoncli("doctor")["agents"], ["codex"])
        self.jsoncli("install", "--agents", "claude", "--replace-agents")
        self.assertEqual(self.jsoncli("doctor")["agents"], ["claude"])
        self.assertEqual(self.jsoncli("doctor", "--global")["agents"], ["codex"])

    def test_cli_task_and_contracts(self):
        self.install()
        self.assertEqual(len(self.jsoncli("rules", "--contracts")), 13)
        self.assertTrue(
            self.jsoncli("rules", "TEST.ASSERTION_REMOVED")["details"][0]["reason"]
        )
        self.jsoncli(
            "configure", "--module", "api", "--contract", "audit_time_fields=at"
        )
        self.jsoncli("configure", "--delivery", "observe")
        rec = self.jsoncli("plan", "--intent", "develop", "--path", "api")
        self.assertTrue(rec["task"]["id"])
        (self.project / "api").mkdir()
        (self.project / "api/new.sql").write_text(
            "create table msg(gmt_create datetime);"
        )
        rec = self.jsoncli("verify", "--task", rec["task"]["id"], code=2)
        self.assertIn("审计时间字段", str(rec["gaps"]))
        self.assertIn("contracts", rec)
        self.assertEqual(
            self.jsoncli("doctor", "--details")["policy"]["delivery"], "observe"
        )


if __name__ == "__main__":
    unittest.main()
