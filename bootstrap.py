"""Rule bundle launcher. Credentials stay on this machine."""

import base64
import getpass
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import warnings
import zipfile
from pathlib import Path

NAME = "java-warden-bundle.pyz"
URL = "https://github.com/bevelic/java-warden/releases/latest/download/"
FILES = (
    "components.py",
    "tasks.py",
    "registry.py",
    "impact.py",
    "terminal.py",
    "command.py",
    "updater.py",
    "clients.py",
    "opencode.js",
    "delivery.py",
    "kilo.js",
    "standards.py",
    "handbook.tsv",
    "guidance.tsv",
    "adapters.py",
    "builds.py",
    "checks.py",
    "engine.py",
    "warden.py",
    "workspace.py",
    "SKILL.md",
)
TICKET = "YWTeQJ4zhyWNwwQsNaUeyAfF0h1g2tXw4dU0B3qaCr9Dm+cAqAtnOkVRpp2S0y+zU9bqAx2f45b/d5nERZtQjWklqr1pLtac3nNqbA=="
# The built-in crypto implementation performs both key derivation and authenticated decryption.
OPEN = r"""
const { scryptSync, createDecipheriv } = require('node:crypto');
const input = JSON.parse(require('node:fs').readFileSync(0,'utf8'));
const data = Buffer.from(input.blob,'base64');
const key = scryptSync(input.code, data.subarray(0,16), 32,
  { N:131072, r:8, p:1, maxmem:256*1024*1024 });
const cipher = createDecipheriv('aes-256-gcm',key,data.subarray(16,28),{authTagLength:16});
cipher.setAAD(Buffer.from(input.purpose));
cipher.setAuthTag(data.subarray(28,44));
const plain = Buffer.concat([cipher.update(data.subarray(44)),cipher.final()]);
process.stdout.write(plain);
"""


def access():
    if not sys.stdin.isatty() and os.name == "nt":
        raise ValueError("请使用交互式终端")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            value = getpass.getpass("访问码（输入时不显示） ")
        except (getpass.GetPassWarning, EOFError, KeyboardInterrupt):
            raise ValueError("请在交互式终端输入访问码。") from None
    if not value:
        raise ValueError("访问码不能为空。")
    return value


def unlock(secret, blob, purpose):
    request = json.dumps(
        {
            "code": secret,
            "blob": base64.b64encode(blob).decode("ascii"),
            "purpose": "java-warden/bundle/v1/" + purpose,
        }
    ).encode()
    env = {
        k: v for k, v in os.environ.items() if k not in ("NODE_OPTIONS", "NODE_PATH")
    }
    proc = subprocess.run(
        ["node", "-e", OPEN],
        input=request,
        capture_output=True,
        check=False,
        timeout=30,
        env=env,
    )
    if proc.returncode:
        raise ValueError("访问码错误或安装包已损坏。")
    return proc.stdout


def download(filename):
    result = subprocess.run(
        [
            "curl",
            "--proto",
            "=https",
            "--proto-redir",
            "=https",
            "-fsSL",
            "--max-time",
            "120",
            URL + filename,
        ],
        capture_output=True,
        check=False,
        timeout=125,
    )
    if result.returncode:
        raise ValueError("下载失败，请检查 GitHub Release 的网络连接")
    return result.stdout


def main():
    args = sys.argv[1:]
    online = bool(TICKET)
    if not args or args[0] in ("--help", "-h"):
        print("Java Warden  安装程序")
        print("安装后，使用 warden --help 查看命令。")
        return 0
    action = args[0]
    explicit = "--bundle" in args[1:]
    if (
        action not in ("install", "download")
        or not explicit
        or any(flag in args for flag in ("--dry-run", "--help", "-h"))
    ):
        # Offline archives are installers. Routine commands use the installed
        # launcher, without opening the sealed payload or starting a downloader.
        if action == "download":
            raise ValueError("请使用安装说明中的完整下载命令。")
        target = (
            Path.home() / ".local/bin" / ("warden.cmd" if os.name == "nt" else "warden")
        )
        if target.is_symlink() or not target.is_file():
            raise ValueError("未安装 Java Warden，请使用安装说明中的完整命令。")
        with target.open("rb") as stream:
            if b"warden:cli-v1" not in stream.read(128):
                raise ValueError("未找到 Java Warden 命令。")
        return subprocess.run(
            [sys.executable, "-I", str(target), *args], check=False
        ).returncode
    args.remove("--bundle")
    if "--public" in args or "--bundle" in args or "--cli-only" in args:
        raise ValueError("安装参数冲突，请检查命令。")
    if action == "download" and (not online or len(args) > 2):
        raise ValueError("下载命令无效。")
    if not shutil.which("node"):
        raise ValueError("未找到 Node.js，请安装后重试。")
    if online and not shutil.which("curl"):
        raise ValueError("在线安装需要 curl。")
    secret = access()
    if online:
        expected = unlock(secret, base64.b64decode(TICKET), "download")
        package = download(NAME)
        checksums = download("SHA256SUMS").decode().splitlines()
        if hashlib.sha256(package).hexdigest() + "  " + NAME not in checksums:
            raise ValueError("发行包完整性检查失败，请重新下载")
    else:
        package = Path(sys.argv[0]).read_bytes()
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        data = archive.read("payload.sealed")
        if online and hashlib.sha256(data).digest() != expected:
            raise ValueError("发行包与引导器版本不符，请重新取得同版引导器")
        if args[0] == "download":
            path = Path(args[1] if len(args) > 1 else NAME)
            with path.open("xb") as dest:
                dest.write(package)
            print("安装包已保存至", path)
            return 0
        extension = unlock(secret, data, "install")
        del secret
        with tempfile.TemporaryDirectory(prefix="java-warden-") as tmp:
            folder = Path(tmp)
            (folder / "edition.py").write_bytes(extension)
            current = getattr(sys, "_warden_archive", None) if online else None
            launcher = (
                Path(current).read_bytes() if current else archive.read("launcher.pyz")
            )
            (folder / "launcher.pyz").write_bytes(launcher)
            with zipfile.ZipFile(io.BytesIO(launcher)) as core:
                for name in FILES:
                    (folder / name).write_bytes(core.read(name))
            command = "import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); sys._warden_archive=sys.path[0]+'/launcher.pyz'; runpy.run_path(sys.path[0]+'/warden.py',run_name='__main__')"
            return subprocess.run(
                [sys.executable, "-I", "-c", command, tmp, *args], check=False
            ).returncode


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        ValueError,
        OSError,
        zipfile.BadZipFile,
        KeyError,
        subprocess.SubprocessError,
    ) as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(3)
