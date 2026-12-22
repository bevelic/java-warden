"""Install an executable public zipapp. Never put decrypted policies on PATH."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import adapters
import edition

MARKER = (
    b'@echo off\r\n@python -I -X utf8 "%~f0" %*\r\n@exit /b %ERRORLEVEL%\r\n@rem warden:cli-v1\r\n'
    if os.name == "nt"
    else b'#!/bin/sh\n# warden:cli-v1\nexec python3 -I "$0" "$@"\n'
)


def target():
    return Path.home() / ".local/bin" / ("warden.cmd" if os.name == "nt" else "warden")


def global_command(dry=False, remove=False):
    dest = target()
    note = {"path": str(dest), "preview": dry}
    if any(p.is_symlink() for p in (dest.parent, dest.parent.parent)):
        return {
            **note,
            "problem": "命令目录包含符号链接，已跳过写入 · " + str(dest.parent),
        }
    if dest.is_symlink() or (
        dest.exists()
        and (not dest.is_file() or not dest.read_bytes().startswith(MARKER))
    ):
        return {**note, "problem": "已有同名命令，已保留 · " + str(dest)}
    if remove:
        if not dry:
            dest.unlink(missing_ok=True)
        return {**note, "action": "将移除" if dry else "已移除"}
    archive = getattr(sys, "_warden_archive", None)
    if archive is None:
        raise ValueError("请使用发行包安装 warden 命令")
    raw = Path(archive).read_bytes()
    data = raw if raw.startswith(MARKER) else MARKER + raw
    unchanged = dest.exists() and dest.read_bytes() == data and os.access(dest, os.X_OK)
    if not dry and not unchanged:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=dest.parent) as directory:
            temp = Path(directory) / "warden"
            temp.write_bytes(data)
            temp.chmod(0o700)
            os.replace(temp, dest)
    return {
        **note,
        "action": "已就绪" if unchanged else "将安装" if dry else "已安装",
        "not_in_path": not dry and Path(shutil.which("warden") or ".") != dest,
    }


def locate(start):
    """Never cross an unrelated Git root or search the home directory."""
    home = Path.home().resolve()
    candidate = None
    for folder in (start, *start.parents):
        if folder == home or folder == folder.parent:
            break
        if any(
            (folder / n / "runtime/warden.py").is_file()
            for n in (".java-warden", edition.OTHER_RUNTIME)
        ):
            return folder
        if (folder / ".git").exists():
            return folder
        if any(
            (folder / f).is_file()
            for f in (
                "pom.xml",
                "build.gradle",
                "build.gradle.kts",
                "settings.gradle",
                "settings.gradle.kts",
            )
        ):
            candidate = folder
    return candidate


def internal_project(root, args):
    """Use only a runtime with locally recorded hashes. Never import from the working tree."""
    if (
        edition.PROTECTED
        or not (root / edition.OTHER_RUNTIME / "runtime/warden.py").is_file()
    ):
        return None
    state = adapters.state_dir(root)
    manifest = (
        state.parent.parent
        / edition.OTHER_RUNTIME.lstrip(".")
        / state.name
        / "install.json"
    )
    if not manifest.is_file() or manifest.is_symlink():
        raise ValueError("未找到内部版本机安装记录，请在可信项目内重新安装")
    records = json.loads(manifest.read_bytes())["files"]
    with tempfile.TemporaryDirectory(prefix="warden-dispatch-") as temp:
        folder = Path(temp)
        for name in (
            "adapters.py",
            "builds.py",
            "checks.py",
            "engine.py",
            "workspace.py",
            "warden.py",
            "edition.py",
            "terminal.py",
            "command.py",
            "standards.py",
            "handbook.tsv",
        ):
            rel = edition.OTHER_RUNTIME + "/runtime/" + name
            if (
                name in ("terminal.py", "command.py", "standards.py", "handbook.tsv")
                and rel not in records
            ):
                continue
            data = adapters._read(root, rel)
            if not data or hashlib.sha256(data).hexdigest() != records.get(rel, {}).get(
                "sha256"
            ):
                raise ValueError("内部版文件与本机安装记录不符，请核对 " + rel)
            (folder / name).write_bytes(data)
        return subprocess.run(
            [
                sys.executable,
                "-E",
                "-s",
                str(folder / "warden.py"),
                *args,
                "--project",
                str(root),
            ],
            check=False,
        ).returncode


def install_internal():
    import zipfile

    with tempfile.TemporaryDirectory(prefix="warden-install-") as temp:
        entry = Path(temp) / "bootstrap.py"
        with zipfile.ZipFile(sys._warden_archive) as archive:
            entry.write_bytes(archive.read("bootstrap.py"))
        args = [s for s in sys.argv[1:] if s != "--fincone"]
        return subprocess.run(
            [sys.executable, "-I", str(entry), *args], check=False
        ).returncode
