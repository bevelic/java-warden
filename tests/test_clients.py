"""Host protocol fixtures. No model, personal config or third party CLI is used."""

import io
import json
import os
import shlex
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import adapters
import clients
import delivery
import engine
import workspace


class ClientProtocols(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        env = patch.dict(
            os.environ,
            {"HOME": str(self.home), "XDG_STATE_HOME": str(self.home / "state")},
        )
        env.start()
        self.addCleanup(env.stop)
        self.project = self.home / "project 含 空格"
        self.project.mkdir()
        (self.project / "pom.xml").write_text("<project/>")
        self.source = self.project / "TestSubject.java"

    def test_every_user_scope_adapter_restores(self):
        agents = ",".join(clients.HOOKS)
        args = {
            "agents": agents,
            "user": True,
            "launcher": (self.home / "bin/warden", b"fixture"),
        }
        original = b'{"other": true, "hooks":{"Stop":[{"matcher":"retain"}]}}'
        for name in ("codebuddy", "qwen", "qoder", "trae-cn", "devin"):
            path = self.home / clients.hook_file(name, True)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(original)
        data = adapters.install(self.home, **args)
        self.assertEqual(set(data["hook_clients"]), set(clients.HOOKS))
        self.assertEqual(adapters.install(self.home, **args)["changed"], [])
        self.assertTrue(
            all(
                (self.home / clients.hook_file(n, True)).is_file()
                for n in clients.HOOKS
            )
        )
        self.assertEqual(adapters.doctor(self.home, True)["status"], "installed")
        self.assertTrue((self.home / ".kimi-code/config.toml").is_file())
        self.assertEqual(adapters.uninstall(self.home, True)["status"], "uninstalled")
        for name in ("codebuddy", "qwen", "qoder", "trae-cn", "devin"):
            self.assertEqual(
                (self.home / clients.hook_file(name, True)).read_bytes(), original
            )

    def test_project_configurations_and_regional_dedup(self):
        data = adapters.install(self.project, ",".join(clients.HOOKS), True)
        self.assertEqual(
            set(data["hook_clients"]),
            set(clients.HOOKS) - {"kimi", "trae-cn", "qoder-cn"},
        )
        for name in data["hook_clients"]:
            path = self.project / clients.hook_file(name, False)
            if name in clients.PLUGINS:
                self.assertNotIn("__WARDEN_", path.read_text())
                continue
            config = json.loads(path.read_bytes())
            if name == "kiro":
                self.assertEqual(config["version"], "v1")
                events = {e["trigger"]: [e["action"]] for e in config["hooks"]}
            elif name == "antigravity":
                events = config["java-warden"]
            elif name in ("devin", "droid"):
                events = config
            elif name == "zcode":
                events = config["hooks"]["events"]
            else:
                events = config["hooks"]
            self.assertEqual(set(events), set(clients.events(name)))
            entries = events[clients.events(name)[2]]
            self.assertEqual(len(entries), 1)
            cmd = entries[0].get("hooks", entries)[0]
            argv = cmd.get("args") or shlex.split(cmd.get("bash") or cmd["command"])
            self.assertEqual(argv[-4:], ["--client", name, "--event", "stop"])
        self.assertFalse(
            adapters.install(self.project, ",".join(clients.HOOKS), True)["changed"]
        )
        self.assertTrue((self.project / ".trae/cli/hooks.json").exists())
        self.assertFalse(adapters.install(self.project, "auto", False)["hooks"])
        self.assertEqual(adapters.uninstall(self.project)["status"], "uninstalled")

    def test_foreign_hook_updates_are_preserved(self):
        for name in ("antigravity", "devin", "droid", "qwen"):
            with self.subTest(name=name):
                adapters.install(self.project, name, True)
                path = self.project / clients.hook_file(name, False)
                contents = json.loads(path.read_bytes())
                contents["extra"] = {"keep": True}
                path.write_text(json.dumps(contents))
                self.assertEqual(adapters.doctor(self.project)["status"], "installed")
                adapters.install(self.project, name, True)
                adapters.uninstall(self.project)
                self.assertEqual(json.loads(path.read_bytes())["extra"], {"keep": True})

    def test_all_native_stop_outputs(self):
        for name in clients.HOOKS:
            with self.subTest(name=name):
                self.source.write_text("class Example {}")

                def send(index, name=name, **payload):
                    phase = ("start", "prompt", "stop")[index]
                    event = clients.events(name)[index]
                    raw = {
                        "session_id": name,
                        "cwd": str(self.project),
                        "hook_event_name": event,
                        "invocationNum": 0,
                        "prompt": "fix Example",
                        "status": "completed",
                        **payload,
                    }
                    data = clients.normalize(name, phase, raw)
                    reply = delivery.hook(self.project, phase, name, data)
                    out, err = io.StringIO(), io.StringIO()
                    with redirect_stdout(out), redirect_stderr(err):
                        code = clients.respond(name, reply)
                    return (
                        code,
                        json.loads(out.getvalue())
                        if out.getvalue().startswith("{")
                        else {},
                        err.getvalue(),
                    )

                _, context, _ = send(0)
                if name == "antigravity":
                    self.assertIn("injectSteps", context)
                send(1)
                self.source.write_text("class Example { int x; }")
                code, result, stderr = send(2)
                if name in ("kimi", "qoder", "qoder-cn"):
                    self.assertEqual(code, 2)
                    self.assertIn("尚未验证", stderr)
                elif name == "grok":
                    self.assertFalse(result)
                elif name == "cursor":
                    self.assertIn("尚未验证", result["followup_message"])
                elif name == "codebuddy":
                    self.assertIs(result["continue"], False)
                else:
                    self.assertEqual(
                        result["decision"],
                        {"antigravity": "continue", "gemini": "deny"}.get(
                            name, "block"
                        ),
                    )
                self.assertEqual(send(2, stop_hook_active=True), (0, {}, ""))

    def test_ids_cancellation_and_background(self):
        data = {
            "conversationId": "a",
            "workspacePaths": [str(self.project)],
            "hookEventName": "Stop",
            "continuationActive": True,
        }
        self.assertTrue(
            clients.normalize("antigravity", "stop", data)["stop_hook_active"]
        )
        for more in (
            {"rootConversationId": "b"},
            {"fullyIdle": False},
            {"terminationReason": "USER_CANCELED"},
            {"error": "failed"},
        ):
            self.assertFalse(clients.normalize("antigravity", "stop", {**data, **more}))
        self.assertFalse(
            clients.normalize(
                "antigravity", "prompt", {"conversationId": "a", "invocationNum": 3}
            )
        )
        self.assertFalse(
            clients.normalize("kimi", "stop", {"session_id": "a", "agent_id": "child"})
        )
        self.assertFalse(
            clients.normalize(
                "cursor", "stop", {"conversation_id": "a", "status": "aborted"}
            )
        )
        self.assertEqual(
            clients.normalize(
                "codebuddy", "prompt", {"session_id": "a", "generation_id": "g"}
            )["task_id"],
            "g",
        )

    def test_discovery(self):
        def which(name):
            return name in {
                "agy",
                "qodercn",
                "qodercli",
                "traecli",
                "qwen",
                "droid",
                "cbc",
                "kilo",
                "grok",
                "devin",
                "kiro-cli",
            }

        seen = clients.discover(
            self.project, "auto", None, lambda n: n == "trae-cn", which
        )
        self.assertEqual(
            {n for n in seen if seen[n] != "未检测到"},
            {
                "antigravity",
                "qoder",
                "qoder-cn",
                "trae-cli",
                "qwen",
                "droid",
                "codebuddy",
                "kilo",
                "grok",
                "devin",
                "kiro",
                "trae-cn",
            },
        )

    def test_qwen_filtered_git_environment(self):
        subprocess.run(["git", "init", "-q"], cwd=self.project, check=True)
        with patch.dict(
            os.environ,
            {
                "GIT_CONFIG_COUNT": "2",
                "GIT_CONFIG_VALUE_0": "x",
                "GIT_CONFIG_KEY_1": "test.warden",
                "GIT_CONFIG_VALUE_1": "retain",
            },
        ):
            os.environ.pop("GIT_CONFIG_KEY_0", None)
            self.assertEqual(
                workspace.git(self.project, "config", "--get", "test.warden").strip(),
                b"retain",
            )
            self.assertEqual(os.getenv("GIT_CONFIG_COUNT"), "2")

    def invoke(self, phase, **kwargs):
        return delivery.hook(
            self.project,
            phase,
            "codex",
            {
                "cwd": str(self.project),
                "session_id": "x",
                "prompt": "fix Price",
                "hook_event_name": delivery.EVENTS[phase],
                **kwargs,
            },
        )

    def verdict(self):
        return engine.load(self.project, "observed-codex.json")["delivery"]

    def test_multiple_tasks_proof_and_progress_limit(self):
        adapters.install(self.project, "codex", True)
        self.invoke("start")
        self.invoke("prompt", task_id="one")
        self.source.write_text("class X {}")
        self.assertFalse(self.invoke("stop", task_id="old"))
        first = self.invoke("stop", task_id="one")
        self.invoke("prompt", prompt=first["reason"])
        self.assertFalse(self.invoke("stop", stop_hook_active=True))
        self.assertEqual(self.verdict(), "stalled")
        self.source.write_text("class Y {}")
        self.assertTrue(self.invoke("stop", stop_hook_active=True))
        with patch("builds.execute", return_value={"passed": 1, "problems": []}):
            self.assertEqual(engine.verify(self.project, True)[1], 0)
        self.assertFalse(self.invoke("stop", stop_hook_active=True))
        self.assertEqual(self.verdict(), "checked")
        report = adapters.doctor(self.project)
        delivery.assess_delivery(report, self.project)
        self.assertEqual(report["levels"]["codex"], 4)
        self.source.write_text("class ChangedAfterStop {}")
        delivery.assess_delivery(report, self.project)
        self.assertEqual(report["levels"]["codex"], 3)
        self.assertEqual(report["verification"], "expired")
        self.invoke("prompt", task_id="two")
        self.assertFalse(self.invoke("stop", task_id="two"))
        for i in range(4):
            self.source.write_text(f"class X{i} {{}}")
            self.assertEqual(bool(self.invoke("stop", task_id="two")), i < 3)
        self.assertEqual(self.verdict(), "limit")
        self.invoke("prompt", task_id="three")
        self.source.write_text("class Next {}")
        self.assertTrue(self.invoke("stop", task_id="three"))

    def test_incomplete_versus_unavailable(self):
        self.invoke("start")
        self.source.write_text("class App {}")
        for message, verdict in [
            ("没有本次运行成功的测试证据", "requested"),
            ("缺少构建工具 mvn", "unavailable"),
        ]:
            with patch("builds.execute", return_value={"problems": [message]}):
                self.assertEqual(engine.verify(self.project, True)[1], 2)
            self.invoke("stop")
            self.assertEqual(self.verdict(), verdict)
