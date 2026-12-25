"""Exercise real packaged upgrades in disposable homes. Only HTTP is simulated."""

import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

import adapters
import command
import terminal
import updater

ROOT = Path(__file__).resolve().parents[1]
OLD, NEW = "v0.1.9", "v0.1.10"


class ReleaseLookup(unittest.TestCase):
    def error(self, code):
        return HTTPError(updater.LATEST, code, "gateway", {}, None)

    def response(self, tag, url=None):
        resp = MagicMock()
        resp.__enter__.return_value = resp
        resp.read.return_value = json.dumps({"tag_name": tag}).encode()
        resp.geturl.return_value = url or updater.RELEASES + "tag/" + tag
        return resp

    def simulate(self, responses):
        opener = MagicMock()
        opener.open.side_effect = responses
        for item in (
            patch.object(updater, "build_opener", return_value=opener),
            patch.object(updater.time, "sleep"),
        ):
            item.start()
            self.addCleanup(item.stop)
        return opener.open

    def test_transient_504_retries_api(self):
        call = self.simulate([self.error(504), self.response(NEW)])
        self.assertEqual(updater.latest(), NEW)
        self.assertEqual(
            [c.args[0].full_url for c in call.call_args_list], [updater.LATEST] * 2
        )

    def test_repeated_504_uses_only_official_redirect(self):
        page = self.response(NEW)
        call = self.simulate([self.error(504), self.error(504), page])
        self.assertEqual(updater.latest(), NEW)
        req = call.call_args.args[0]
        self.assertEqual(
            (req.get_method(), req.full_url), ("HEAD", updater.RELEASES + "latest")
        )
        page.read.assert_not_called()

    def test_fallback_rejects_other_repositories_and_non_release_tags(self):
        for url in (
            "https://github.com/other/repo/releases/tag/" + NEW,
            updater.RELEASES + "tag/v1.2.3-rc.2",
            updater.RELEASES + "tag/v1.2.3?x",
        ):
            with self.subTest(url=url):
                call = self.simulate([self.error(403), self.response(NEW, url)])
                with self.assertRaisesRegex(ValueError, "API HTTP 403"):
                    updater.latest()
                self.assertEqual(call.call_count, 2)

    def test_dual_outage_and_download_errors_are_distinct(self):
        self.simulate(
            [self.error(504), self.error(504), TimeoutError(), TimeoutError()]
        )
        with self.assertRaisesRegex(ValueError, "API HTTP 504.*Release 页面 请求超时"):
            updater.latest()
        self.simulate([self.error(502), self.error(502)])
        with self.assertRaisesRegex(ValueError, "SHA256SUMS.*HTTP 502"):
            updater.download(NEW)


class Update(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.base = Path(directory.name).resolve()
        for tag in (OLD, NEW):
            subprocess.run(
                [sys.executable, str(ROOT / "tools/package.py"), str(cls.base / tag)],
                env=dict(os.environ, WARDEN_VERSION=tag),
                capture_output=True,
                check=True,
            )
        cls.data = (cls.base / NEW).read_bytes()

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=self.base)
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.project = self.home / "项目 A"
        self.project.mkdir()
        (self.project / "pom.xml").write_text("<project/>")
        env = patch.dict(
            os.environ,
            HOME=str(self.home),
            USERPROFILE=str(self.home),
            XDG_STATE_HOME=str(self.home / "state"),
        )
        env.start()
        self.addCleanup(env.stop)
        self.entry = command.target()
        for obj, name, value in (
            (sys, "_warden_archive", self.entry),
            (terminal, "VERSION", OLD),
        ):
            mock = patch.object(obj, name, value, create=True)
            mock.start()
            self.addCleanup(mock.stop)
        self.cli("install", "--cli-only", entry=self.base / OLD)
        self.before = self.entry.read_bytes()

    def cli(self, *args, entry=None):
        proc = subprocess.run(
            [sys.executable, "-I", str(entry or self.entry), *args, "--json"],
            cwd=self.project,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=15,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def http(self, url, limit):
        if url == updater.LATEST:
            return json.dumps({"tag_name": NEW}).encode()
        prefix = updater.DOWNLOAD + NEW + "/"
        if url == prefix + "SHA256SUMS":
            return (
                hashlib.sha256(self.data).hexdigest() + "  java-warden.pyz\n"
            ).encode()
        self.assertEqual(url, prefix + "java-warden.pyz")
        return self.data

    def update(self, *, check=False, yes=False, code=0):
        with (
            patch.object(updater, "fetch", side_effect=self.http) as fetch,
            patch.object(sys, "stdout", io.StringIO()) as out,
        ):
            self.assertEqual(
                updater.run(Namespace(json=True, check=check, yes=yes)), code
            )
            return json.loads(out.getvalue()), fetch.call_count

    def test_check_no_downgrade_and_no_implicit_confirmation(self):
        for current, state in (
            (OLD, "available"),
            (NEW, "current"),
            ("v1.0.0", "ahead"),
            ("dev", "local"),
        ):
            with (
                self.subTest(current=current),
                patch.object(terminal, "VERSION", current),
            ):
                report, count = self.update(check=True, yes=True)
                self.assertEqual((report["status"], count), (state, 1))
                if state in ("ahead", "current"):
                    self.assertEqual(self.update(yes=True)[1], 1)
        report, count = self.update(code=2)
        self.assertEqual((report["status"], count), ("confirmation_required", 1))
        self.assertEqual(self.before, self.entry.read_bytes())

    def test_local_build_never_installs_a_legacy_release(self):
        with (
            patch.object(terminal, "VERSION", "dev"),
            patch.object(updater, "latest", return_value="v0.1.8"),
        ):
            report, count = self.update(yes=True, code=2)
        self.assertEqual((report["status"], count), ("unsupported", 0))
        self.assertEqual(self.before, self.entry.read_bytes())

    def test_preserves_scopes_hooks_and_policy(self):
        self.cli("install", "--global", "--agents", "claude", "--no-hooks")
        self.cli("install", "--agents", "codex", "--hooks")
        self.cli("configure", "--require", "MyTest")
        other = self.home / "other"
        other.mkdir()
        self.cli("install", "--project", str(other), "--agents", "vscode")
        report, count = self.update(yes=True)
        self.assertEqual((report["status"], count), ("updated", 3))
        self.assertEqual(
            set(report["locations"]), set(map(str, (self.home, self.project, other)))
        )
        self.assertEqual(self.entry.read_bytes(), command.MARKER + self.data)
        for root in (other, self.project):
            self.assertIn(NEW, (root / ".java-warden/runtime/terminal.py").read_text())
        personal = self.cli("doctor", "--global")
        self.assertEqual(
            (personal["agents"], personal["hook_mode"]), (["claude"], "off")
        )
        project = self.cli("doctor")
        self.assertEqual((project["agents"], project["hook_mode"]), (["codex"], "on"))
        self.assertEqual(project["policy"]["require"], ["MyTest"])
        self.assertEqual(
            self.cli("doctor", "--project", str(other))["hook_mode"], "inherit"
        )

    def test_upgrade_after_clients_started_sharing_a_skill(self):
        self.cli("install", "-g", "--agents", "codex,claude,zcode,opencode")
        target = self.home / adapters.SHARED_SKILL
        manifest = adapters.manifest_path(self.home, True)
        previous = json.loads(manifest.read_bytes())
        previous.pop("version")
        previous.pop("shared_skills")
        manifest.write_text(json.dumps(previous))
        links = []
        for name in (".claude", ".zcode", ".config/opencode"):
            link = self.home / name / "skills/java-warden"
            link.rename(link.with_name("previous"))
            link.symlink_to(
                os.path.relpath(target.parent, link.parent), target_is_directory=True
            )
            links.append(link)
        original = target.read_bytes()
        self.assertEqual(self.cli("doctor", "-g")["status"], "installed")
        preview = self.cli(
            "install", "-g", "--agents", "codex", "--dry-run", entry=self.base / NEW
        )
        self.assertEqual(preview["previous_version"], OLD)
        self.assertEqual(preview["shared_clients"], ["claude", "zcode", "opencode"])
        self.assertEqual(json.loads(manifest.read_bytes()), previous)
        self.assertEqual(self.before, self.entry.read_bytes())
        self.assertEqual(self.update(yes=True)[0]["status"], "updated")
        migrated = json.loads(manifest.read_bytes())
        self.assertEqual(migrated["version"], NEW)
        self.assertEqual(sum(rel.endswith("/SKILL.md") for rel in migrated["files"]), 1)
        self.assertEqual(len(migrated["shared_skills"]), 3)
        self.assertEqual(self.cli("install", "-g", "--agents", "claude")["changed"], [])
        self.cli("uninstall", "-g", "--agents", "codex,opencode")
        self.assertEqual(target.read_bytes(), original)
        self.assertEqual(self.cli("doctor", "-g")["status"], "installed")
        self.cli("uninstall", "-g")
        self.assertFalse(target.exists())
        self.assertTrue(all(link.is_symlink() for link in links))

    def test_conflict_in_last_project_aborts_entire_update(self):
        self.cli("install", "--agents", "codex")
        other = self.home / "项目 Z"
        other.mkdir()
        self.cli("install", "--project", str(other), "--agents", "codex")
        conflict = other / ".java-warden/runtime/warden.py"
        conflict.write_text("user change")
        with self.assertRaisesRegex(ValueError, "已修改"):
            self.update(yes=True)
        self.assertEqual(self.before, self.entry.read_bytes())
        self.assertIn(
            OLD, (self.project / ".java-warden/runtime/terminal.py").read_text()
        )
        self.assertEqual(conflict.read_text(), "user change")

    def test_invalid_metadata_and_digest_do_not_run_installer(self):
        for tag in ("latest", "v2/../dev", 2, "v1.2.3-rc.1"):
            with self.assertRaises(ValueError):
                updater.number(tag)
        with (
            patch.object(updater, "fetch", side_effect=[b"wrong checksum", self.data]),
            patch.object(subprocess, "run") as runner,
        ):
            with self.assertRaisesRegex(ValueError, "校验失败"):
                updater.replace(NEW, updater.snapshot())
            runner.assert_not_called()
        self.assertEqual(self.before, self.entry.read_bytes())

    def test_changed_installation_after_confirmation_cancels_update(self):
        plan = updater.snapshot()
        self.cli("install", "--agents", "codex")
        with (
            patch.object(updater, "fetch", side_effect=self.http),
            self.assertRaisesRegex(ValueError, "已更改"),
        ):
            updater.replace(NEW, plan)
        self.assertEqual(self.before, self.entry.read_bytes())
