"""Local task contracts. Never persist prompt text, source, or build output."""

import json
import os
import re
import secrets
import time
from contextlib import contextmanager
from pathlib import Path

import adapters
import workspace as ws

INTENTS = ("develop", "verify", "review", "read", "docs", "unknown")
LIFETIME = 24 * 3600
SAFE_ID = re.compile(r"[0-9a-f]{16}")
READ_ONLY = ("read", "review", "docs")


def classify(text):
    """Hints may suppress work, never grant permissions or execute commands."""
    if not isinstance(text, str) or not text.strip():
        return "unknown"
    text = text[:6000].lower()
    if re.search(
        r"只读|不要使用工具|(?:不|无需)(?:要)?(?:修改|改动?|写|动)(?:任何|任何项目)?(?:代码|文件|工作区|源码|仓库)(?:[。！!，,\s]|$)|不做修改|只(?:分析|解释|看|评审)|read[ -]?only|do not (?:edit|modify|change)|don't (?:edit|modify|change)",
        text,
    ):
        return "read"
    if re.search(r"只(?:写|改|更新|修改)文档|docs? only", text):
        return "docs"
    if re.search(
        r"请?验证(?:我|已有|现有|当前)|仅验证|只验证|verify (?:the |my )?(?:current|existing)|run (?:the )?tests",
        text,
    ):
        return "verify"
    if re.search(
        r"修复|实现|修改|开发|增加|新增|完善|优化|重构|编写|添加|调整|\b(?:implement|fix|modify|refactor|develop|add|update|write|build)\b",
        text,
    ):
        return "develop"
    if re.search(r"评审|审查|review", text):
        return "review"
    if re.search(r"解释|分析|如何|为什么|看看|explain|why|what is", text):
        return "read"
    return "unknown"


def state_path(root, file):
    directory = adapters.runtime_dir(root)
    if (
        Path(file).name != file
        or directory.is_symlink()
        or directory.parent.is_symlink()
        or (directory / file).is_symlink()
    ):
        raise ValueError("状态文件路径无效")
    return directory / file


def load(root, file):
    p = state_path(root, file)
    if file == "policy.json" and not p.exists():
        # A first run may inherit common project choices; subsequent writes are local.
        p = adapters.state_dir(root) / file
        if p.is_symlink():
            raise ValueError("配置文件不能是符号链接")
    if not p.exists():
        return {}
    try:
        value = json.loads(p.read_bytes())
    except FileNotFoundError:
        return {}
    if not isinstance(value, dict):
        raise TypeError("状态文件格式错误")
    if file == "policy.json":
        # Older installations used one shared file. Never print or enforce
        # extension IDs from that file with a different set of rules.
        import checks

        if set(value.get("block", ())) - checks.RULES:
            return {"block": sorted(set(value["block"]) & checks.RULES)}
    return value


def save(root, file, value):
    adapters._atomic(
        state_path(root, file),
        json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode(),
    )


@contextmanager
def lock(root, kind="state", timeout=12):
    """Short state transitions. The build mutex is distinct from this lock."""
    p = state_path(root, kind + ".lock")
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(
        os.open(p, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600), "r+b"
    ) as f:
        if os.name == "nt":
            import msvcrt

            def acquire():
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            def acquire():
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)

        deadline = time.monotonic() + timeout
        while True:
            try:
                acquire()
                break
            except (BlockingIOError, PermissionError):
                if time.monotonic() >= deadline:
                    raise TimeoutError("本地任务正在使用该工程，请稍后复验")
                time.sleep(0.012)
        yield


def read(root, tid):
    if not SAFE_ID.fullmatch(tid):
        raise ValueError("无效的任务编号")
    task = load(root, "task-" + tid + ".json")
    if not task or not 0 <= time.time() - task["created"] < LIFETIME:
        raise ValueError("任务不存在或已过期，请重新确认检查范围")
    return task


def selection(paths):
    result = []
    for path in paths:
        p = Path(path)
        if p.is_absolute() or ".." in p.parts or not p.parts:
            raise ValueError("任务路径须相对于工程目录，不能跨出工程")
        result.append(p.as_posix())
    return sorted(set(result))


def assertions(root, name):
    from checks import _assertions

    try:
        return sorted(
            ws.identity(pair) for pair in _assertions(ws.read_text(root, name))
        )
    except (ValueError, UnicodeError):
        return []


def create(root, snap, intent, paths=(), required=()):
    _, base, files, _, _ = snap
    task = {
        "id": secrets.token_hex(8),
        "intent": intent,
        "created": time.time(),
        "base": base,
        "initial": files,
        "paths": selection(paths),
        "required": sorted(set(required)),
        "staged": ws.staged(root, base) if base else [],
        "generation": 1,
        "assertions": {
            name: assertions(root, name)
            for name in files
            if intent == "develop" and ws.kind(name) == "test"
        },
    }
    save(root, "task-" + task["id"] + ".json", task)
    return task


def bind(root, tid, intent, paths, required):
    with lock(root):
        task = read(root, tid)
        if task.get("closed"):
            raise ValueError("任务已经结束，请重新建立本次检查范围")
        if intent and intent != task["intent"]:
            if (
                task["intent"] in READ_ONLY
                or task["intent"] == "verify"
                and intent == "develop"
            ):
                raise ValueError("该任务只允许只读或核验，不能扩大修改范围")
            task["intent"] = intent
        task["paths"] = selection([*task["paths"], *paths])
        task["required"] = sorted(set(task.get("required", [])) | set(required))
        task.pop("released", None)
        task["generation"] += 1
        save(root, "task-" + tid + ".json", task)
        return task


def select(task, files):
    if not task:
        return files
    paths = task["paths"]
    if paths:
        return {
            k: v
            for k, v in files.items()
            if any(k == p or k.startswith(p + "/") for p in paths)
        }
    if task["intent"] == "develop":
        return {k: v for k, v in files.items() if v != task["initial"].get(k)}
    return files


def overlaps(root, task, files):
    """An explicit simultaneous claim is ambiguous, even with identical file bytes."""
    if not task or task["intent"] != "develop" or not files:
        return []
    conflicts = set()
    for path in adapters.runtime_dir(root).glob("task-*.json"):
        if path.stem == "task-" + task["id"] or path.is_symlink():
            continue
        other = load(root, path.name)
        if (
            other.get("closed")
            or other.get("released")
            or not other.get("paths")
            or other.get("intent") != "develop"
            or time.time() - other.get("created", 0) >= LIFETIME
        ):
            continue
        conflicts.update(select(other, files))
    return sorted(conflicts)


def purge(root, now):
    for prefix, age in (
        ("receipt-", LIFETIME),
        ("run-", LIFETIME),
        ("task-", LIFETIME),
        ("session-", LIFETIME),
        ("static-", LIFETIME * 7),
    ):
        for p in adapters.runtime_dir(root).glob(prefix + "*.json"):
            try:
                if not p.is_symlink() and now - p.stat().st_mtime > age:
                    p.unlink(missing_ok=True)
            except FileNotFoundError:
                pass
