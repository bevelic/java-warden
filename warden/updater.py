"""Explicit, version-pinned updates of the installed command and its integrations."""

import hashlib
import io
import json
import re
import subprocess
import sys
import tempfile
import time
import zipfile
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

import adapters
import command
import terminal

LATEST = "https://api.github.com/repos/bevelic/java-warden/releases/latest"
RELEASES = "https://github.com/bevelic/java-warden/releases/"
DOWNLOAD = RELEASES + "download/"
PACKAGE = "java-warden.pyz"
# Earlier releases only have the standalone installer. They cannot preserve
# registered installations when replacing a local build.
LAST_MANUAL_RELEASE = (0, 1, 8)


class HTTPSOnly(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.startswith("https://"):
            raise ValueError("下载地址无效，已停止更新。")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class RequestFailed(ValueError):
    pass


def _request(url, limit=None):
    headers = {"User-Agent": "Java-Warden/" + terminal.VERSION}
    if url == LATEST:
        headers["Accept"] = "application/vnd.github+json"
    request = Request(url, headers=headers, method="HEAD" if limit is None else "GET")
    opener = build_opener(HTTPSOnly)
    timeout = 6 if url in (LATEST, RELEASES + "latest") else 20
    for attempt in range(2):
        try:
            with opener.open(request, timeout=timeout) as response:
                if limit is None:
                    return response.geturl()
                return response.read(limit + 1)
        except HTTPError as exc:
            exc.close()
            reason = f"HTTP {exc.code}"
            if exc.code not in (408, 500, 502, 503, 504):
                break
        except (OSError, HTTPException) as exc:
            reason = (
                "请求超时"
                if isinstance(getattr(exc, "reason", exc), TimeoutError)
                else "连接失败"
            )
        if not attempt:
            time.sleep(0.4)
    raise RequestFailed(reason)


def fetch(url, limit):
    data = _request(url, limit)
    if not data or len(data) > limit:
        raise ValueError("下载内容不完整或超出大小限制。")
    return data


def number(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("无法识别发行版本号。")
    return tuple(map(int, tag[1:].split(".")))


def latest():
    try:
        data = json.loads(fetch(LATEST, 1024 * 1024))
        tag = data["tag_name"]
        if data.get("draft") or data.get("prerelease"):
            raise KeyError
    except RequestFailed as api_error:
        # The public release redirect remains available during API outages
        # and rate limits. Only accept a stable tag of this exact repository.
        try:
            location = _request(RELEASES + "latest")
            prefix = RELEASES + "tag/"
            if not location.startswith(prefix):
                raise RequestFailed("跳转地址无效")
            tag = location[len(prefix) :]
            number(tag)
        except ValueError as web_error:
            raise ValueError(
                f"查询版本失败（GitHub API {api_error}，Release 页面 {web_error}）。请检查网络后重试。"
            ) from None
    except (KeyError, TypeError, json.JSONDecodeError, UnicodeError):
        raise ValueError("未找到可用的正式版，请稍后重试。") from None
    number(tag)
    return tag


def download(tag):
    number(tag)
    url = DOWNLOAD + tag + "/"
    filename = "SHA256SUMS"
    try:
        checksums = fetch(url + filename, 65536).splitlines()
        filename = PACKAGE
        data = fetch(url + filename, 16 * 1024 * 1024)
    except RequestFailed as exc:
        raise ValueError(
            f"从 GitHub 下载 {filename} 失败（{exc}）。请重试 warden update。"
        ) from None
    digest = hashlib.sha256(data).hexdigest()
    if (digest + "  " + PACKAGE).encode() not in checksums:
        raise ValueError("安装包校验失败，未更改本机安装。")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if "updater.py" not in archive.namelist():
                raise ValueError("该版本不支持就地更新，已保留当前安装。")
            if (
                f'VERSION = "{tag}"'.encode()
                not in archive.read("terminal.py").splitlines()
            ):
                raise ValueError("安装包版本与发行版本不符，已停止更新。")
    except (KeyError, zipfile.BadZipFile):
        raise ValueError("安装包不完整，已停止更新。") from None
    return data


def snapshot():
    problem = command.global_command(dry=True).get("problem")
    if problem:
        raise ValueError(problem)
    target = command.target()
    if not target.is_file():
        raise ValueError("未找到已安装的 warden 命令。")
    missing = []
    installs = {
        str(root): hashlib.sha256(
            adapters.manifest_path(root, user).read_bytes()
        ).hexdigest()
        for root, user in sorted(
            adapters._registered(adapters.PRODUCT, missing=missing)
        )
    }
    return {
        "command": hashlib.sha256(target.read_bytes()).hexdigest(),
        "installs": installs,
        "missing": sorted(missing),
    }


def replace(tag, plan):
    # Run the verified new core in isolation. The old interpreter cannot know
    # which files, hook formats or migrations are required by the next release.
    data = download(tag)
    with tempfile.TemporaryDirectory(prefix="warden-update-") as directory:
        package = Path(directory) / PACKAGE
        package.write_bytes(data)
        entry = (
            "import json,runpy,sys; sys._warden_update=json.load(sys.stdin); "
            "runpy.run_path(sys.argv.pop(1),run_name='__main__')"
        )
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                "-X",
                "utf8",
                "-c",
                entry,
                str(package),
                "update",
                "--json",
            ],
            input=json.dumps({"tag": tag, **plan}).encode(),
            capture_output=True,
            check=False,
        )
    if result.returncode:
        try:
            message = json.loads(result.stderr)["error"]
        except (KeyError, TypeError, ValueError):
            message = "更新失败，请运行 warden doctor 检查本机安装。"
        raise ValueError(message)
    if command.target().read_bytes() != command.MARKER + data:
        raise ValueError("无法确认更新结果，请运行 warden version 核对版本。")


def run(args):
    expected = getattr(sys, "_warden_update", None)
    if expected is not None:
        if expected["tag"] != terminal.VERSION or snapshot() != {
            k: expected[k] for k in ("command", "installs", "missing")
        }:
            raise ValueError("本机安装已更改，请重新运行 warden update。")
        adapters.refresh(command.launcher_data(), expected)
        return 0

    current = terminal.VERSION
    if not args.json:
        terminal.header("检查更新")
        if terminal.interactive():
            terminal.write("正在查询 GitHub…", style="2")
            sys.stdout.flush()
    tag = latest()
    if current == "dev":
        state = "local"
    elif number(tag) > number(current):
        state = "available"
    else:
        state = "current" if tag == current else "ahead"
    if state in ("local", "available") and number(tag) <= LAST_MANUAL_RELEASE:
        state = "unsupported"
    report = {"status": state, "current": current, "latest": tag}

    def finish(code=0):
        if args.json:
            print(json.dumps(report, ensure_ascii=False))
        else:
            print()
        return code

    if not args.json:
        terminal.update_versions(report)
    if args.check or state in ("current", "ahead"):
        return finish()
    if state == "unsupported":
        return finish(2 if args.yes else 0)
    if getattr(sys, "_warden_archive", None) != command.target():
        raise ValueError("请使用已安装的命令运行 warden update。")
    plan = snapshot()
    report.update(locations=list(plan["installs"]), skipped=plan["missing"])
    if not args.json:
        terminal.update_scope(report)
    if not args.yes:
        if args.json or not terminal.interactive():
            report.update(status="confirmation_required", next="warden update --yes")
            if not args.json:
                terminal.line("info", "确认更新请运行 warden update --yes")
            return finish(2)
        try:
            answer = terminal.ask(f"确认安装 {tag}？[y/N]")
        except EOFError:
            answer = ""
        if answer.lower() not in ("y", "yes", "是"):
            report["status"] = "cancelled"
            terminal.line("info", "已取消更新")
            return finish()
    if not args.json:
        terminal.write("正在下载并校验安装包…", style="2")
        sys.stdout.flush()
    replace(tag, plan)
    report["status"] = "updated"
    if not args.json:
        terminal.line("ok", "已更新至 " + tag)
    return finish()
