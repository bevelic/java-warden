"""Install an executable public zipapp. Never put decrypted policies on PATH."""

import hashlib
import os
import re
import runpy
import shutil
import sys
import tempfile
import zipfile
from pathlib import Path

import adapters

MARKER = (
    b'@echo off\r\n@python -I -X utf8 "%~f0" %*\r\n@exit /b %ERRORLEVEL%\r\n@rem warden:cli-v1\r\n'
    if os.name == "nt"
    else b'#!/bin/sh\n# warden:cli-v1\nexec python3 -I "$0" "$@"\n'
)


def target():
    return (
        Path.home().resolve()
        / ".local/bin"
        / ("warden.cmd" if os.name == "nt" else "warden")
    )


def on_path():
    found = shutil.which("warden")
    return bool(found and Path(found).resolve() == target())


def version_from(source):
    match = re.search(
        rb'^VERSION = "(dev|v[0-9]+\.[0-9]+\.[0-9]+)"\r?$', source, re.MULTILINE
    )
    return match[1].decode("ascii") if match else None


def _installed_version(path):
    # Read only the version constant. An old or damaged command must never run.
    try:
        with zipfile.ZipFile(path) as archive, archive.open("terminal.py") as source:
            return version_from(source.read(4096))
    except (KeyError, zipfile.BadZipFile, NotImplementedError):
        return None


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
    note["existing"] = dest.exists()
    note["previous_version"] = _installed_version(dest) if dest.exists() else None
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
        "not_in_path": not dry and not on_path(),
    }


BUILD_FILES = (
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
)

ALIASES = {"upgrade": "update", "status": "doctor", "check": "verify"}


def arguments(argv):
    """Normalize command words only. Never case-fold a path or a rule query."""
    if not argv:
        return []
    args = list(argv)
    prefix = []
    while args and args[0] in ("--json", "--global", "-g"):
        prefix.append(args.pop(0))
    if not args:
        return prefix
    if args[0].lower() == "help" or args[0] in ("-h", "--help"):
        if len(args) == 1:
            return ["--help"]
        args = [*args[1:], "--help"]
    if len(args) == 1 and args[0].lower() in ("version", "-v", "--version"):
        return ["--version"]
    name = args[0].lower()
    if len(args) == 2 and args[1].lower() == "help":
        args[1] = "--help"
    return [ALIASES.get(name, name), *prefix, *args[1:]]


def locate(start, java_only=False):
    """Resolve one Java root, without walking an arbitrary directory tree."""
    home = Path.home().resolve()
    candidate = None
    for folder in (start, *start.parents):
        if folder in (home, folder.parent):
            break
        if not java_only and (folder / ".java-warden/runtime/warden.py").is_file():
            return folder
        if any(
            (folder / f).is_file() and not (folder / f).is_symlink()
            for f in BUILD_FILES
        ) or any(
            (folder / n).is_dir() and not (folder / n).is_symlink()
            for n in ("src/main/java", "src/test/java")
        ):
            candidate = folder
        if (folder / ".git").exists():
            if not candidate and any(
                p.is_file() and not p.is_symlink() for p in folder.glob("*.java")
            ):
                candidate = folder
            if not candidate and java_only:
                # Only inspect direct modules in a Git repository. Do not descend into user workspaces.
                for i, sub in enumerate(folder.iterdir()):
                    if i >= 128:
                        break
                    if (
                        sub.name.startswith(".")
                        or sub.is_symlink()
                        or not sub.is_dir()
                        or sub.name in ("node_modules", "target", "build", "dist")
                    ):
                        continue
                    if any((sub / f).is_file() for f in BUILD_FILES):
                        candidate = folder
                        break
            return candidate if java_only else (candidate or folder)
    return candidate


def launcher_data():
    raw = Path(sys._warden_archive).read_bytes()
    return target(), raw if raw.startswith(MARKER) else MARKER + raw


def select_rules(folder):
    """Use one installed extension with the launcher's own core, before imports.

    A project file is never imported directly. Only the bytes matching its
    user-owned installation record may enter the isolated package directory.
    """
    args = sys.argv[1:]
    if (
        not args
        or args[0] in ("clients", "--version")
        or any(f in args for f in ("-h", "--help"))
        or (args[0] == "update" and not hasattr(sys, "_warden_update"))
    ):
        return
    installing = args[0] == "install"
    if installing and (
        "--public" in args
        or "--cli-only" in args
        or ("--bundle" in args and "--dry-run" not in args)
        or (Path(sys._warden_archive) != target() and "--dry-run" not in args)
    ):
        return
    home = Path.home().resolve()
    registered = adapters._load(home, True)
    root = home
    if (
        not registered
        and not {"--global", "-g"}.intersection(args)
        and args[0] not in ("hook", "update")
    ):
        selected = next(
            (a.partition("=")[2] for a in args if a.startswith("--project=")), None
        )
        if "--project" in args and args.index("--project") + 1 < len(args):
            selected = args[args.index("--project") + 1]
        root = Path(selected).resolve() if selected else locate(Path.cwd().resolve())
        registered = adapters._load(root) if root and root != home else None
    if (installing or args[0] == "update") and not registered:
        # Project-only installation. Reuse its rules when adding another project.
        for place, user in adapters._registered(adapters.PRODUCT):
            record = adapters._load(place, user)
            if (
                record
                and record.get("edition") == "bundle"
                and not record.get("partial")
            ):
                root, registered = place, record
                break
    if not registered or registered.get("edition") != "bundle":
        return
    rel = ".java-warden/runtime/edition.py"
    data = adapters._read(root, rel)
    expected = registered["files"].get(rel, {}).get("sha256")
    if not data or hashlib.sha256(data).hexdigest() != expected:
        if args[0] in ("doctor", "uninstall"):
            return
        raise ValueError("本地安装文件缺失或已修改，请重新安装 Java Warden。")
    (Path(folder) / "edition.py").write_bytes(data)
    sys._warden_reusing = True


def install_bundle():
    with tempfile.TemporaryDirectory(prefix="warden-install-") as temp:
        entry = Path(temp) / "bootstrap.py"
        with zipfile.ZipFile(sys._warden_archive) as archive:
            entry.write_bytes(archive.read("bootstrap.py"))
        # The embedded installer uses this launcher's core with the matching
        # rules payload, even when the latest hosted archive has an older UI.
        runpy.run_path(str(entry), run_name="__main__")
