"""Project-only client integration. No global config or model calls."""

import hashlib
import json
import os
import shlex
import shutil
import sys
import time
from pathlib import Path

import edition

CLIENTS = {
    "codex": ".agents",
    "claude": ".claude",
    "kimi": ".kimi",
    "zcode": ".zcode",
    "opencode": ".opencode",
}
BEGIN = "<!-- java-warden:begin -->"
END = "<!-- java-warden:end -->"
MANIFEST = ".java-warden/install.json"


def _root(root):
    root = Path(root).absolute()
    if root.is_symlink() or not root.is_dir():
        raise ValueError("请选择存在且不是符号链接的项目目录")
    return root.resolve()


def state_dir(root):
    base = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local/state"))
    if not base.is_absolute():
        raise ValueError("XDG_STATE_HOME 必须为绝对路径")
    return base / "java-warden" / _hash(os.fsencode(root.resolve()))


def _path(root, rel):
    if rel == MANIFEST:
        directory = state_dir(root)
        if directory.is_symlink() or (directory / "install.json").is_symlink():
            raise ValueError("状态目录不能是符号链接")
        return directory / "install.json"
    rel = Path(rel)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("无效项目路径 · " + str(rel))
    path = root
    for part in rel.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("受管路径包含符号链接 · " + str(rel))
    if path.exists() and not path.is_file():
        raise ValueError("需要普通文件 · " + str(rel))
    return path


def _read(root, rel):
    p = _path(root, rel)
    return p.read_bytes() if p.exists() else None


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _atomic(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".java-warden-tmp")
    if temp.exists() or temp.is_symlink():
        raise ValueError("临时文件冲突 · " + str(temp))
    try:
        with os.fdopen(
            os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as f:
            f.write(data)
        if path.exists():
            os.chmod(temp, path.stat().st_mode & 0o777)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def _load(root):
    raw = _read(root, MANIFEST)
    if raw is None:
        return None
    m = json.loads(raw)
    if m.get("schema") != 1 or not isinstance(m.get("files"), dict):
        raise ValueError("安装清单格式不受支持")
    allowed = {
        "AGENTS.md",
        "CLAUDE.md",
        ".codex/hooks.json",
        ".claude/settings.local.json",
    }
    allowed.add(".java-warden/.gitignore")
    allowed.add(".agents/skills/java-warden/agents/openai.yaml")
    allowed.update(d + "/skills/java-warden/SKILL.md" for d in CLIENTS.values())
    for rel in m["files"]:
        if rel not in allowed and Path(rel).parent != Path(".java-warden/runtime"):
            raise ValueError("安装清单路径无效")
        _path(root, rel)
    return m


def desktop(name):
    if sys.platform == "darwin":
        app = {
            "zcode": "ZCode",
            "opencode": "OpenCode",
            "codex": "Codex",
            "claude": "Claude",
        }.get(name)
        if app and any(
            (directory / (app + ".app")).is_dir()
            for directory in (Path("/Applications"), Path.home() / "Applications")
        ):
            return True
    return False


def discover(root, agents, previous):
    explicit = agents != "auto"
    wanted = {x.strip() for x in agents.split(",") if x.strip()} if explicit else set()
    if explicit and (not wanted or wanted.difference(CLIENTS)):
        raise ValueError("客户端请使用 auto 或用逗号分隔 " + ", ".join(CLIENTS))
    existing = set(previous["agents"] if previous else ())
    clients = {}
    for name, folder in CLIENTS.items():
        if name in wanted:
            source = "指定"
        elif name in existing:
            source = "已接入"
        elif explicit:
            source = "未选择"
        elif shutil.which(name):
            source = "命令行"
        elif desktop(name):
            source = "桌面应用"
        elif (
            name == "codex"
            and (root / ".codex/config.toml").is_file()
            or (
                any(
                    (root / folder / file).is_file()
                    for file in (
                        "config.toml",
                        "settings.json",
                        "opencode.json",
                        "settings.local.json",
                    )
                )
                and name != "codex"
            )
        ):
            source = "项目配置"
        else:
            source = "未检测到"
        clients[name] = source
    return clients


def install(
    root: Path,
    agents: str = "auto",
    hooks=None,
    dry_run: bool = False,
    *,
    overwrite=False,
    preview=None,
):
    root = _root(root)
    if root in (Path.home().resolve(), Path(root.anchor)):
        raise ValueError("不能将主目录或文件系统根目录当作项目，请进入实际项目再安装")
    if (root / edition.OTHER_RUNTIME / "runtime" / "warden.py").is_file():
        raise ValueError("请先卸载同一项目内的另一版本，避免重复检查")
    previous = _load(root)
    if previous and previous.get("partial"):
        raise ValueError("上次卸载有冲突，请先检查 doctor 中保留的文件")
    clients = discover(root, agents, previous)
    selected = [n for n, how in clients.items() if how not in ("未选择", "未检测到")]
    if hooks is None:
        hooks = bool(previous and previous["hooks"])
    hooks = bool(hooks and set(selected).intersection({"codex", "claude"}))
    windows_hooks = hooks and os.name == "nt"
    if windows_hooks:
        hooks = False
    info = {
        "agents": selected,
        "detected": clients,
        "hooks": hooks,
        "upgrade": bool(previous),
    }
    if windows_hooks:
        info["hook_warning"] = (
            "Windows 原生命令行仅安装项目指令与 Skill。自动钩子请在 WSL 环境单独接入。"
        )
    if preview:
        preview(info)
    if not selected:
        return {
            **info,
            "status": "unavailable",
            "reason": "未检测到可接入的客户端，可用 --agents 显式指定",
        }
    originals = {}
    drift = {}

    def read(rel):
        if rel not in originals:
            originals[rel] = _read(root, rel)
        return originals[rel]

    plan = {}
    records = {}

    def add(rel, data, kind="owned", detail=None):
        old = read(rel)
        prev = previous["files"].get(rel) if previous else None
        changed = prev and old is not None and _hash(old) != prev["sha256"]
        if changed:
            if not overwrite:
                raise ValueError(
                    "受管文件有改动，请确认后用 --overwrite 备份并覆盖 · " + rel
                )
            drift[rel] = old.hex()
        if old is not None and not prev and kind == "owned" and old != data:
            raise ValueError("同名文件不属于本工具，已保留 · " + rel)
        if kind == "owned" and old == data and not prev:
            return  # Pre-existing identical file remains user-owned.
        original = (
            prev.get("original") if prev else (old.hex() if old is not None else None)
        )
        if changed and kind == "owned" and not rel.startswith(".java-warden/"):
            original = old.hex()
        elif changed and kind == "block":
            block = prev["detail"]
            if block.encode() in old:
                original = old.replace(block.encode(), b"", 1).hex()
            elif BEGIN.encode() in old:
                raise ValueError("自有指令块也被编辑，请保留用户文本并先核对 · " + rel)
            else:
                original = old.hex()
        elif changed and kind == "hooks":
            original = _strip_hooks(old, prev["detail"]).hex()
        records[rel] = {
            "kind": kind,
            "sha256": _hash(data),
            "original": original,
            "detail": detail,
        }
        if old != data:
            plan[rel] = data

    source = Path(__file__).resolve().parent
    skill = source / "SKILL.md"
    if not skill.is_file():
        raise ValueError("发行包缺少 SKILL.md")
    if edition.PROTECTED:
        add(".java-warden/.gitignore", b"*\n")
    runtime = [
        source / name
        for name in (
            "adapters.py",
            "terminal.py",
            "command.py",
            "standards.py",
            "handbook.tsv",
            "edition.py",
            "builds.py",
            "checks.py",
            "engine.py",
            "warden.py",
            "workspace.py",
        )
        if (source / name).is_file()
    ] + [skill]
    if not (source / "warden.py").is_file():
        raise ValueError("发行包缺少 warden.py")

    def skill_content():
        data = skill.read_bytes()
        return data.replace(b"python3 ", b"python ") if os.name == "nt" else data

    for src in runtime:
        if src.is_symlink():
            raise ValueError("运行时文件不能是符号链接")
        add(
            ".java-warden/runtime/" + src.name,
            skill_content() if src == skill else src.read_bytes(),
        )
    invocation = shlex.join(["python3", str(root / ".java-warden/runtime/warden.py")])
    guide = (
        "python" if os.name == "nt" else "python3"
    ) + " .java-warden/runtime/warden.py"
    block = (
        BEGIN
        + "\nRead existing AGENTS.md project guidance before applying these instructions. Java development tasks use java-warden. For trusted projects, first read .java-warden/runtime/SKILL.md and choose the task focus for `"
        + guide
        + " plan` from the project root. For trusted builds, before replying run `"
        + guide
        + " verify --run` from the root. For untrusted projects do not execute project files, disclose missing checks. Repair issues within the task scope and re-run verification. "
        "Report success only for the current verified snapshot. Preserve existing user changes.\n"
        + END
    )
    instructions = {"AGENTS.md"}
    if "claude" in selected:
        instructions.add("CLAUDE.md")
    for rel in sorted(instructions):
        old = (read(rel) or b"").decode("utf-8")
        if (
            old.count(BEGIN) != old.count(END)
            or old.count(BEGIN) > 1
            or old.find(END) < old.find(BEGIN)
        ):
            raise ValueError("指令标记不完整 · " + rel)
        if BEGIN in old and (not previous or rel not in previous["files"]):
            raise ValueError("已有来源未知的指令块 · " + rel)
        if BEGIN in old:
            a, b = old.index(BEGIN), old.index(END) + len(END)
            text = old[:a] + block + old[b:]
        else:
            text = old + ("\n\n" if old else "") + block + "\n"
        add(rel, text.encode(), "block", block)
    for name in selected:
        rel = CLIENTS[name] + "/skills/java-warden/SKILL.md"
        add(rel, skill_content())
        if name == "codex":
            add(
                ".agents/skills/java-warden/agents/openai.yaml",
                'interface:\n  display_name: "Java 守望者"\n  short_description: "根据项目约定设计、编码，交付前自动检查、修复并复验"\n'.encode(),
            )
        if not hooks or name not in ("codex", "claude"):
            continue
        rel = ".codex/hooks.json" if name == "codex" else ".claude/settings.local.json"
        try:
            data = json.loads((read(rel) or b"{}").decode())
        except ValueError as exc:
            raise ValueError("钩子配置不是有效 JSON，请先检查 " + rel) from exc
        if not isinstance(data, dict) or not isinstance(data.get("hooks", {}), dict):
            raise TypeError("钩子结构无效 · " + rel)
        if previous and rel in previous["files"] and read(rel):
            data = json.loads(_strip_hooks(read(rel), previous["files"][rel]["detail"]))
        groups = {}
        for event, cli_event in [("SessionStart", "start"), ("Stop", "stop")]:
            group = {
                "hooks": [
                    {
                        "type": "command",
                        "command": invocation
                        + " hook --client "
                        + name
                        + " --event "
                        + cli_event,
                        "timeout": 30,
                    }
                ]
            }
            groups[event] = group
            entries = data.setdefault("hooks", {}).setdefault(event, [])
            if not isinstance(entries, list):
                raise TypeError("事件配置无效 · " + rel)
            if group not in entries:
                entries.append(group)
        add(
            rel,
            (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode(),
            "hooks",
            groups,
        )
    if previous and previous["hooks"] and not hooks:
        for rel, record in previous["files"].items():
            if record["kind"] != "hooks":
                continue
            raw = read(rel)
            if raw is None:
                continue
            if _hash(raw) != record["sha256"]:
                plan[rel] = _strip_hooks(raw, record["detail"])
            else:
                plan[rel] = (
                    bytes.fromhex(record["original"])
                    if record["original"] is not None
                    else None
                )
    manifest = {"schema": 1, "agents": selected, "hooks": hooks, "files": records}
    payload = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
    if read(MANIFEST) != payload or plan:
        plan[MANIFEST] = payload
    if not dry_run:
        before = originals
        if drift:
            backup = state_dir(root) / ("backup-" + str(time.time_ns()) + ".json")
            _atomic(backup, json.dumps(drift).encode())
            info["backup"] = str(backup)
        applied = []
        try:
            for rel, data in plan.items():
                if _read(root, rel) != before[rel]:
                    raise ValueError("安装时文件被其他进程修改 · " + rel)
                if data is None:
                    _path(root, rel).unlink()
                else:
                    _atomic(_path(root, rel), data)
                applied.append(rel)
        except Exception:
            for rel in reversed(applied):
                path = _path(root, rel)
                if _read(root, rel) == plan[rel]:
                    if before[rel] is None:
                        path.unlink()
                    else:
                        _atomic(path, before[rel])
            raise
    return {
        **info,
        "drift": list(drift),
        "status": "planned" if dry_run else "installed",
        "changed": [rel for rel in plan if rel != MANIFEST],
        "local_manifest": MANIFEST in plan,
        "limitations": (["钩子需要客户端加载，Codex 需要审核信任。"] if hooks else []),
    }


def _strip_hooks(raw, groups):
    data = json.loads(raw)
    config = data.get("hooks", {})
    for event, group in groups.items():
        entries = config.get(event, [])
        if group in entries:
            entries.remove(group)
            if not entries:
                config.pop(event, None)
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()


def uninstall(root: Path):
    root = _root(root)
    m = _load(root)
    if not m:
        return {"status": "not-installed", "changed": [], "preserved": []}
    changed, preserved = [], []
    for rel, item in reversed(list(m["files"].items())):
        raw = _read(root, rel)
        if raw is None:
            continue
        replacement = (
            bytes.fromhex(item["original"])
            if item.get("original") is not None
            else None
        )
        if _hash(raw) != item["sha256"]:
            if item["kind"] == "block":
                text = raw.decode("utf-8")
                block = item["detail"]
                if block not in text:
                    preserved.append(rel)
                    continue
                replacement = text.replace(block, "", 1).encode()
            elif item["kind"] == "hooks":
                replacement = _strip_hooks(raw, item["detail"])
            else:
                preserved.append(rel)
                continue
        path = _path(root, rel)
        if (
            edition.PROTECTED
            and rel == ".java-warden/.gitignore"
            and any(x.startswith(".java-warden/") for x in preserved)
        ):
            preserved.append(rel)
            continue
        if replacement is None:
            path.unlink()
        else:
            _atomic(path, replacement)
        changed.append(rel)
    if not preserved:
        _path(root, MANIFEST).unlink()
    else:
        m["partial"] = True
        m["files"] = {rel: m["files"][rel] for rel in preserved}
        _atomic(
            _path(root, MANIFEST),
            (json.dumps(m, ensure_ascii=False, indent=2) + "\n").encode(),
        )
    return {
        "status": "partial" if preserved else "uninstalled",
        "changed": changed,
        "preserved": preserved,
    }


def evidence_id(root):
    path = _path(root, MANIFEST)
    if not path.exists():
        return ""
    return _hash(path.read_bytes() + str(path.stat().st_mtime_ns).encode())


def hook_events(root, manifest):
    events = {}
    if not manifest.get("hooks"):
        return events
    key = evidence_id(root)
    for client in manifest["agents"]:
        if client not in {"codex", "claude"}:
            continue
        events[client] = {}
        path = state_dir(root) / ("observed-" + client + ".json")
        if path.is_file() and not path.is_symlink():
            observation = json.loads(path.read_bytes())
            if observation.get("fingerprint") == key:
                events[client] = {
                    k: observation[k]
                    for k in ("SessionStart", "Stop", "paired", "blocked")
                    if k in observation
                }
    return events


def doctor(root: Path):
    root = _root(root)
    m = _load(root)
    if not m:
        return {"status": "not-installed", "agents": []}
    files = []
    for rel, record in m["files"].items():
        data = _read(root, rel)
        files.append(
            {
                "path": rel,
                "status": "missing"
                if data is None
                else "unchanged"
                if _hash(data) == record["sha256"]
                else "modified",
            }
        )
    clean = not m.get("partial") and all(f["status"] == "unchanged" for f in files)
    events = hook_events(root, m) if clean else {}
    return {
        "status": "installed" if clean else "attention",
        "hook_events": events,
        "agents": m["agents"],
        "files": files,
        "hooks_requested": m["hooks"],
        "runtime_verified": bool(events)
        and all(info.get("paired", False) for info in events.values()),
        "hook_trust": "not-verified",
    }
