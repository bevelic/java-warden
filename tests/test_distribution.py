import hashlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("test_launcher", ROOT / "bootstrap.py")
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class Distribution(unittest.TestCase):
    def test_single_core_and_sealed_extension(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d) / "java-warden.pyz"
            for script, arg in [("package.py", str(base)), ("package_bundle.py", d)]:
                subprocess.run(
                    [sys.executable, str(ROOT / "tools" / script), arg],
                    capture_output=True,
                    check=True,
                )
            with (
                zipfile.ZipFile(base) as public,
                zipfile.ZipFile(Path(d) / launcher.NAME) as bundle,
            ):
                self.assertNotIn("payload.sealed", public.namelist())
                self.assertNotIn("core/edition.py", bundle.namelist())
                self.assertEqual(
                    bundle.read("payload.sealed"),
                    (ROOT / "distribution/rules.sealed").read_bytes(),
                )
                self.assertEqual(bundle.read("LICENSE"), public.read("LICENSE"))
                for name in launcher.FILES:
                    self.assertEqual(bundle.read("core/" + name), public.read(name))

    def test_reject_before_network_or_writes(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.pyz"
            with (
                patch.object(
                    sys, "argv", ["bootstrap.py", "download", "--bundle", str(path)]
                ),
                patch.object(launcher, "access", return_value="invalid"),
                patch.object(launcher, "unlock", side_effect=ValueError("rejected")),
                patch.object(launcher, "download") as get,
            ):
                with self.assertRaises(ValueError):
                    launcher.main()
                get.assert_not_called()
                self.assertFalse(path.exists())

    def test_unexpected_edition_rejected_even_if_transport_hash_matches(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("payload.sealed", b"unexpected")
        body = b.getvalue()
        sha = (hashlib.sha256(body).hexdigest() + "  " + launcher.NAME).encode()
        with (
            patch.object(sys, "argv", ["bootstrap.py", "install", "--bundle"]),
            patch.object(launcher, "access", return_value="fixture"),
            patch.object(launcher, "unlock", return_value=b"other"),
            patch.object(launcher, "download", side_effect=[body, sha]),
            patch.object(subprocess, "run") as runner,
        ):
            with self.assertRaises(ValueError):
                launcher.main()
            runner.assert_not_called()

    def test_installer_never_prompts_for_routine_commands(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = (
                Path(tmp)
                / ".local/bin"
                / ("warden.cmd" if os.name == "nt" else "warden")
            )
            target.parent.mkdir(parents=True)
            target.write_bytes(b"#!/bin/sh\n# warden:cli-v1\n")
            with (
                patch.object(Path, "home", return_value=Path(tmp)),
                patch.object(launcher, "access") as access,
                patch.object(launcher, "download") as download,
                patch.object(subprocess, "run") as runner,
            ):
                runner.return_value.returncode = 0
                for args in (
                    ["doctor"],
                    ["install", "--global"],
                    ["install", "--bundle", "--dry-run"],
                ):
                    with patch.object(sys, "argv", ["setup.pyz", *args]):
                        self.assertEqual(launcher.main(), 0)
                access.assert_not_called()
                download.assert_not_called()

    def test_alternative_edition_refused(self):
        import adapters

        with (
            tempfile.TemporaryDirectory() as d,
            patch.dict(os.environ, {"XDG_STATE_HOME": d}),
        ):
            project = Path(d) / "project"
            runtime = project / ".java-warden/runtime"
            runtime.mkdir(parents=True)
            (runtime / "warden.py").write_text("existing")
            with self.assertRaises(ValueError):
                adapters.install(project, "codex")
            self.assertFalse((project / "AGENTS.md").exists())
