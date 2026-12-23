"""Reversible project and user integration, with preflight and edition migration."""

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import clients as hosts
import components
import edition

CLIENTS = hosts.SPECS
desktop = hosts.desktop
PRODUCT = hosts.PRODUCT
BEGIN = "<!-- java-warden:begin -->"
END = "<!-- java-warden:end -->"
MANIFEST = ".java-warden/install.json"


def _root(root):
    root = Path(root).absolute()
    if root.is_symlink() or not root.is_dir():
        raise ValueError("请选择存在且不是符号链接的项目目录")
    return root.resolve()


def state_dir(root, product=PRODUCT):
    base = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local/state"))
    if not base.is_absolute():
        raise ValueError("XDG_STATE_HOME 必须为绝对路径")
    return base / product / _hash(os.fsencode(root.resolve()))


def _path(root, rel):
    if rel == MANIFEST:
        return manifest_path(root)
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
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".java-warden-tmp-")
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        if path.is_symlink():
            raise ValueError("拒绝替换符号链接")
        if path.exists():
            os.chmod(temp, path.stat().st_mode & 0o777)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def manifest_path(root, user=False, product=PRODUCT):
    directory = state_dir(root, product)
    if directory.parent.is_symlink():
        raise ValueError("状态目录不能是符号链接")
    return _path(
        directory.parent,
        directory.name + ("/user-install.json" if user else "/install.json"),
    )


def _load(root, user=False, product=PRODUCT):
    path = manifest_path(root, user, product)
    if not path.exists():
        return None
    m = json.loads(path.read_bytes())
    if (
        m.get("schema") != 1
        or not isinstance(m.get("files"), dict)
        or m.get("root", str(root)) != str(root)
        or not set(m["agents"]) <= CLIENTS.keys()
    ):
        raise ValueError("安装清单格式或位置不受支持")
    allowed = hosts.allowed(user, product)
    for rel, item in m["files"].items():
        if rel not in allowed and Path(rel).parent != Path("." + product + "/runtime"):
            raise ValueError("安装清单路径无效")
        if item["kind"] not in ("owned", "block", "hooks"):
            raise ValueError("安装清单类型无效")
        _path(root, rel)
    return m


def discover(root, agents, previous):
    return hosts.discover(root, agents, previous, desktop, shutil.which)


class Changes:
    """Virtualize removals during preflight. Commit only after validating every target."""

    def __init__(self):
        self.before = {}
        self.after = {}
        self.executable = None

    def read(self, path):
        if path not in self.before:
            self.before[path] = path.read_bytes() if path.exists() else None
        return self.after.get(path, self.before[path])

    def put(self, path, data):
        self.read(path)
        if data != self.before[path]:
            self.after[path] = data
        else:
            self.after.pop(path, None)

    def commit(self):
        applied = []
        try:
            for path, data in self.after.items():
                if (
                    path.is_symlink()
                    or (path.read_bytes() if path.exists() else None)
                    != self.before[path]
                ):
                    raise ValueError("安装期间文件发生变化 · " + str(path))
                if data is None:
                    path.unlink()
                else:
                    _atomic(path, data)
                applied.append(path)
                if path == self.executable:
                    path.chmod(0o700)
        except Exception:
            for path in reversed(applied):
                if (path.read_bytes() if path.exists() else None) == self.after[path]:
                    if self.before[path] is None:
                        path.unlink()
                    else:
                        _atomic(path, self.before[path])
            raise


def _hook_entries(data, detail):
    if "groups" in detail:
        keys, groups = detail["path"], detail["groups"]
    else:
        # Manifests written before the per-client configuration paths.
        groups, keys = detail, ["hooks"]
        if any(
            g.get("hooks", [{}])[0].get("type") == "process" for g in groups.values()
        ):
            keys.append("events")
    config = data
    for key in keys:
        config = config.get(key, {})
        if not isinstance(config, dict):
            raise TypeError("钩子结构已变化，请先核对原配置")
    return config, groups


def _strip_hooks(raw, detail):
    data = json.loads(raw)
    config, groups = _hook_entries(data, detail)
    for event, group in groups.items():
        entries = config.get(event, [])
        if not isinstance(entries, list):
            raise TypeError("钩子结构已变化，请检查 " + event)
        if group in entries:
            entries.remove(group)
            if not entries:
                config.pop(event, None)
    if not config and detail.get("path") == [PRODUCT]:
        data.pop(PRODUCT, None)
    return _json(data)


def _json(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()


def _restore(tx, root, rel, item):
    path = _path(root, rel)
    raw = tx.read(path)
    if raw is None:
        return True
    if _hash(raw) == item["sha256"]:
        restored = (
            bytes.fromhex(item["original"])
            if item.get("original") is not None
            else None
        )
    elif item["kind"] == "hooks":
        restored = _strip_hooks(raw, item["detail"])
    elif item["kind"] == "block" and item["detail"].encode() in raw:
        restored = raw.replace(item["detail"].encode(), b"", 1)
    else:
        return False
    tx.put(path, restored)
    return True


def _remove(tx, root, user, product, m, switching=False):
    changed, preserved = [], []
    for rel, item in reversed(list(m["files"].items())):
        if (rel == "." + product + "/.gitignore" and preserved) or not _restore(
            tx, root, rel, item
        ):
            preserved.append(rel)
        elif _path(root, rel) in tx.after:
            changed.append(rel)
    if preserved and switching:
        raise ValueError(
            "旧版本受管文件已有改动，切换已取消 · " + str(root / preserved[0])
        )
    dest = manifest_path(root, user, product)
    if preserved:
        m.update(partial=True, files={rel: m["files"][rel] for rel in preserved})
        tx.put(dest, _json(m))
    else:
        tx.put(dest, None)
    return {
        "status": "partial" if preserved else "uninstalled",
        "changed": changed,
        "preserved": preserved,
    }


def uninstall(root, user=False, dry_run=False):
    root = _root(root)
    m = _load(root, user)
    if not m:
        return {"status": "not-installed", "changed": [], "preserved": []}
    tx = Changes()
    result = _remove(tx, root, user, PRODUCT, m)
    if dry_run:
        result["status"] = "planned"
    else:
        tx.commit()
    return result


def _registered(product):
    # Local install records only. Do not search workspaces or infer project ownership.
    home = Path.home().resolve()
    base = state_dir(home, product).parent
    if base.is_symlink():
        raise ValueError("状态目录不能是符号链接")
    if manifest_path(home, True, product).exists():
        yield home, True
    for p in base.glob("*/install.json"):
        if p.is_symlink() or p.parent.is_symlink() or len(p.parent.name) != 64:
            continue
        record = json.loads(p.read_bytes())
        if "root" not in record:
            continue  # Legacy hash-only records can be migrated in the selected directory.
        root = Path(record["root"])
        if not root.is_dir():
            continue
        if (
            root.resolve() != root
            or manifest_path(root, False, product) != p
            or root in (home, Path(root.anchor))
        ):
            raise ValueError("旧版本安装位置发生变化，请核对 " + str(root))
        yield root, False


def has_bundle(user_only=False):
    scopes = [(Path.home().resolve(), True)] if user_only else _registered(PRODUCT)
    return any(
        (_load(root, user) or {}).get("edition") == "bundle" for root, user in scopes
    )


def _switches(root, user):
    previous = {}
    for place, scope in set(_registered(PRODUCT)) | {(root, user)}:
        m = _load(place, scope)
        if not m or m.get("edition", "public") == hosts.EDITION:
            continue
        if m.get("partial"):
            raise ValueError("旧版清单存在冲突 · " + str(place))
        previous[place, scope] = m
    return previous


def _protect_runtime(root):
    # A public runtime can have been committed. .gitignore cannot hide tracked files.
    if not any((p / ".git").exists() for p in (root, *root.parents)):
        return
    check = subprocess.run(
        [
            "git",
            "--no-optional-locks",
            "-c",
            "core.fsmonitor=false",
            "ls-files",
            "--",
            ".java-warden/runtime/edition.py",
        ],
        cwd=root,
        capture_output=True,
        timeout=10,
        check=False,
    )
    if check.returncode or check.stdout:
        raise ValueError("无法确认规则文件未被 Git 跟踪，请先核对项目或使用 --global")


def install(
    root,
    agents="auto",
    hooks=None,
    dry_run=False,
    *,
    overwrite=False,
    preview=None,
    user=False,
    launcher=None,
    replace_agents=False,
    inherit_hooks=False,
):
    root = _root(root)
    home = Path.home().resolve()
    if user and root != home or not user and root in (home, Path(root.anchor)):
        raise ValueError("不能将主目录或文件系统根目录当作项目，请使用 --global")
    tx = Changes()
    other = _switches(root, user)
    if (user or (home, True) in other) and not launcher:
        raise ValueError("全局接入需要发行包和 warden 命令")
    if launcher:
        path, content = launcher
        tx.executable = path
        tx.put(path, content)
    for (place, scope), m in sorted(other.items()):
        _remove(tx, place, scope, PRODUCT, m, True)
    prior = other.get((root, user))
    result = _stage(
        tx,
        root,
        user,
        agents,
        hooks,
        overwrite,
        prior,
        preview,
        dry_run,
        replace_agents,
        inherit_hooks,
    )
    if result["status"] == "unavailable":
        return result
    for (place, scope), m in other.items():
        if (place, scope) == (root, user):
            continue
        migrated = _stage(
            tx, place, scope, ",".join(m["agents"]), None, False, m, None, dry_run
        )
        if migrated["status"] == "unavailable":
            raise ValueError("无法迁移旧版客户端 · " + str(place))
    if other:
        result["replaced"] = next(iter(other.values())).get("edition", "public")
        result["migrated"] = [str(p) for p, _ in sorted(other)]
    if not dry_run:
        tx.commit()
    return result


def _stage(
    tx,
    root,
    user,
    agents,
    hooks,
    overwrite,
    prior,
    preview,
    dry_run,
    replace_agents=False,
    inherit_hooks=False,
):
    previous = None if prior else _load(root, user)
    if previous and previous.get("partial"):
        raise ValueError("上次卸载有冲突，请先检查 doctor 中保留的文件")
    existing = previous or prior
    clients = discover(root, agents, None if replace_agents else existing)
    selected = [
        n
        for n, how in clients.items()
        if how not in ("未选择", "未检测到") and hosts.supported(user, n)
    ]
    if inherit_hooks and (user or hooks is not None):
        raise ValueError("--inherit-hooks 仅限项目且不能与 --hooks 或 --no-hooks 同用")
    mode = (
        "inherit"
        if inherit_hooks
        else ("on" if hooks else "off")
        if hooks is not None
        else existing.get("hook_mode", "on" if existing["hooks"] else "off")
        if existing
        else ("on" if user else "inherit")
    )
    hooks = mode == "on"
    requested = bool(hooks)
    active = [
        n
        for n in selected
        if n in hosts.HOOKS
        and hosts.hook_file(n, user)
        and requested
        and os.name != "nt"
    ]
    if not user:
        for regional, shared in hosts.REGIONAL.items():
            if shared in active and regional in active:
                active.remove(regional)
    info = {
        "agents": selected,
        "detected": clients,
        "hooks": bool(active),
        "hook_clients": active,
        "upgrade": bool(existing),
        "selection": "replace" if replace_agents else "append",
        "removed_agents": sorted(
            set((existing or {}).get("agents", [])) - set(selected)
        ),
        "hook_mode": mode,
        "scope": "global" if user else "project",
        "edition": hosts.EDITION,
    }
    if prior:
        info["switch"] = True
    if requested and os.name == "nt":
        info["hook_warning"] = (
            "Windows 原生安装仅接入指令与 Skill，自动钩子可在 WSL 中单独启用。"
        )
    if not selected:
        if preview:
            preview(info)
        return {
            **info,
            "status": "unavailable",
            "reason": "此范围内没有可用客户端，可用 --agents 显式指定或改用项目接入",
        }
    drift = {}
    records = {}
    prev_files = previous["files"] if previous else {}

    def read(rel):
        return tx.read(_path(root, rel))

    def add(rel, data, kind="owned", detail=None):
        if rel in records:
            return
        old = read(rel)
        prev = prev_files.get(rel)
        changed = prev and old is not None and _hash(old) != prev["sha256"]
        original = (
            prev.get("original") if prev else (old.hex() if old is not None else None)
        )
        if changed:
            if not overwrite and kind != "hooks":
                raise ValueError(
                    "受管文件有改动，请确认后用 --overwrite 备份并覆盖 · " + rel
                )
            if kind == "hooks":
                original = _strip_hooks(old, prev["detail"]).hex()
            else:
                drift[rel] = old.hex()
                if kind == "block":
                    block = prev["detail"].encode()
                    if block not in old and BEGIN.encode() in old:
                        raise ValueError(
                            "自有指令块也被编辑，请保留用户文本并先核对 · " + rel
                        )
                    original = old.replace(block, b"", 1).hex()
                elif not rel.startswith("." + PRODUCT + "/"):
                    original = old.hex()
        if old is not None and not prev and kind == "owned":
            if old != data:
                raise ValueError("同名文件不属于本工具，已保留 · " + rel)
            return
        records[rel] = {
            "kind": kind,
            "sha256": _hash(data),
            "original": original,
            "detail": detail,
        }
        tx.put(_path(root, rel), data)

    source = Path(__file__).resolve().parent
    skill = source / "SKILL.md"
    guide = (
        "python" if os.name == "nt" else "python3"
    ) + " .java-warden/runtime/warden.py"
    if not skill.is_file() or not (source / "warden.py").is_file():
        raise ValueError("发行包缺少 SKILL.md 或 warden.py")
    content = skill.read_bytes()
    if user:
        import command

        executable = [sys.executable, "-I", str(command.target())]
        standalone = shlex.join(executable) if os.name != "nt" else "warden"
        content = content.replace(
            b"python3 .java-warden/runtime/warden.py", standalone.encode()
        )
    elif os.name == "nt":
        content = content.replace(b"python3 ", b"python ")
    if not user:
        executable = ["python3", str(root / ".java-warden/runtime/warden.py")]
        if edition.PROTECTED:
            _protect_runtime(root)
            add(".java-warden/.gitignore", b"*\n")
    if not user or edition.PROTECTED:
        for name in components.RUNTIME:
            src = source / name
            if src.is_symlink():
                raise ValueError("运行时文件不能是符号链接")
            if not src.is_file():
                raise ValueError("运行时不完整 · " + name)
            add(
                ".java-warden/runtime/" + name,
                content
                if src == skill
                else components.frozen()
                if name == "components.py"
                else src.read_bytes(),
            )
    if not user:
        _instructions(selected, read, add, prev_files, guide)
    for name in selected:
        folder = hosts.skill_dir(name, user)
        if folder:
            add(folder + "/skills/java-warden/SKILL.md", content)
        if name == "codex":
            add(
                ".agents/skills/java-warden/agents/openai.yaml",
                'interface:\n  display_name: "Java 守望者"\n  short_description: "根据项目约定设计、编码，交付前自动检查、修复并复验"\n'.encode(),
            )
        if name not in active:
            continue
        rel = hosts.hook_file(name, user)
        if name in hosts.PLUGINS:
            add(rel, hosts.plugin(source, executable, user, name))
            continue
        raw = read(rel)
        if name == "kimi":
            old = (raw or b"").decode("utf-8")
            if rel in prev_files:
                old = old.replace(prev_files[rel]["detail"], "", 1)
            try:
                import tomllib

                settings = tomllib.loads(old)
            except (ImportError, ValueError):
                settings = {} if not old else None
            if settings is None or not isinstance(settings.get("hooks", []), list):
                active.remove(name)
                info.setdefault("skipped_hooks", []).append(name)
                continue
            block = hosts.kimi_block(executable)
            if block in old:
                raise ValueError("Kimi 已有来源不明的同名钩子")
            add(rel, (old + block).encode(), "block", block)
            continue
        groups = hosts.groups(name, executable, user)
        if name in ("copilot", "kiro", "grok"):
            doc = {"hooks": {k: [v] for k, v in groups.items()}}
            if name == "kiro":
                doc = {"version": "v1", "hooks": list(groups.values())}
            if name == "copilot":
                doc["version"] = 1
            add(rel, _json(doc))
            continue
        if rel in prev_files and raw:
            raw = _strip_hooks(raw, prev_files[rel]["detail"])
        try:
            data = json.loads(raw if raw is not None else b"{}")
        except ValueError as exc:
            raise ValueError("钩子配置不是有效 JSON，请先检查 " + rel) from exc
        if not isinstance(data, dict):
            raise TypeError("钩子配置需要 JSON 对象 · " + rel)
        keys = ["hooks"]
        if name == "droid" or (name == "devin" and not user):
            keys = []
        elif name == "antigravity":
            keys = [PRODUCT]
            if PRODUCT in data and rel not in prev_files:
                raise ValueError("已有同名钩子，已保留 · " + rel)
        config = data
        for key in keys:
            config = config.setdefault(key, {})
        if (
            config is False
            or data.get("disableAllHooks")
            or data.get("disable_all_hooks")
            or isinstance(config, dict)
            and (
                config.get("enabled") is False
                or (
                    name == "zcode"
                    and config.get("events")
                    and not config.get("enabled")
                )
            )
        ):
            active.remove(name)
            info.setdefault("skipped_hooks", []).append(name)
            continue
        if not isinstance(config, dict):
            raise TypeError("钩子结构无效 · " + rel)
        if name == "cursor" and data.setdefault("version", 1) != 1:
            raise ValueError("不支持的 Cursor hooks 版本，已保留原文件")
        if name == "zcode":
            config["enabled"] = True
            keys.append("events")
            config = config.setdefault("events", {})
        if not isinstance(config, dict):
            raise TypeError("事件配置无效 · " + rel)
        for event, group in groups.items():
            entries = config.setdefault(event, [])
            if not isinstance(entries, list):
                raise TypeError("事件配置无效 · " + rel)
            if group not in entries:
                entries.append(group)
        add(rel, _json(data), "hooks", {"path": keys, "groups": groups})
    for rel, record in prev_files.items():
        if rel not in records and not _restore(tx, root, rel, record):
            raise ValueError("无法安全移除已编辑的文件 · " + rel)
    info["hooks"] = bool(active)
    info["effective"] = effective(root, info, user)
    if preview:
        preview(info)
    manifest = {
        "schema": 1,
        "root": str(root),
        "edition": hosts.EDITION,
        "agents": selected,
        "hooks": bool(active),
        "hook_clients": active,
        "files": records,
        "hook_mode": mode,
    }
    dest = manifest_path(root, user)
    if (
        previous
        and not any(_path(root, r) in tx.after for r in records)
        and previous.get("version_id")
    ):
        manifest["version_id"] = previous["version_id"]
    else:
        manifest["version_id"] = time.time_ns()
    tx.put(dest, _json(manifest))
    if drift:
        backup = state_dir(root) / ("backup-" + str(time.time_ns()) + ".json")
        tx.put(backup, _json(drift))
        info["backup"] = str(backup)
    all_files = set(records) | set(prev_files) | set((prior or {}).get("files", {}))
    return {
        **info,
        "drift": list(drift),
        "status": "planned" if dry_run else "installed",
        "changed": sorted(rel for rel in all_files if _path(root, rel) in tx.after),
        "local_manifest": dest in tx.after,
    }


def _instructions(selected, read, add, prev_files, guide):
    body = (
        "For Java work, read existing project guidance and .java-warden/runtime/SKILL.md first. "
        f"For development in trusted projects use `{guide} plan --intent develop` before edits and `{guide} verify --run --task <id>` when builds are authorized. Preserve any task id supplied by this turn. Keep read-only requests read-only. "
        "Fix issues in scope and verify the final change. Never run untrusted project scripts. Report any missing checks."
    )
    block = BEGIN + "\n" + body + "\n" + END
    instructions = {"AGENTS.md"} | {
        hosts.INSTRUCTIONS[n] for n in selected if n in hosts.INSTRUCTIONS
    }
    for rel in sorted(instructions):
        old = (read(rel) or b"").decode("utf-8")
        if (
            old.count(BEGIN) != old.count(END)
            or old.count(BEGIN) > 1
            or old.find(END) < old.find(BEGIN)
        ):
            raise ValueError("指令标记不完整 · " + rel)
        if BEGIN in old and rel not in prev_files:
            raise ValueError("已有来源未知的指令块 · " + rel)
        if BEGIN in old:
            text = old[: old.index(BEGIN)] + block + old[old.index(END) + len(END) :]
        else:
            text = old + ("\n\n" if old else "") + block + "\n"
        add(rel, text.encode(), "block", block)
    for name in selected:
        if name in hosts.RULES:
            prefix = "---\ntrigger: always_on\n---\n" if name == "windsurf" else ""
            add(hosts.RULES[name] + PRODUCT + ".md", (prefix + body + "\n").encode())


def evidence_id(root, user=False):
    path = manifest_path(Path.home().resolve(), True) if user else manifest_path(root)
    if not path.exists():
        path = manifest_path(Path.home().resolve(), True)
    if not path.exists():
        return ""
    return _hash(path.read_bytes() + str(path.stat().st_mtime_ns).encode())


def hook_events(root, manifest, user=False):
    events = {}
    if not manifest.get("hooks"):
        return events
    key = evidence_id(root, user)
    for client in manifest["agents"]:
        if client not in manifest.get("hook_clients", ("codex", "claude")):
            continue
        events[client] = {}
        path = state_dir(root) / ("observed-" + client + ".json")
        if path.is_file() and not path.is_symlink():
            observation = json.loads(path.read_bytes())
            if observation.get("fingerprint") == key:
                events[client] = {
                    k: observation[k]
                    for k in (
                        "SessionStart",
                        "UserPromptSubmit",
                        "Stop",
                        "paired",
                        "blocked",
                        "delivery",
                        "requests",
                        "snapshot",
                        "progress",
                        "history",
                        "task_id",
                        "verdict",
                        "intent",
                        "ambiguous",
                        "updated_ns",
                        "would_request",
                        "continued",
                    )
                    if k in observation
                }
    return events


def _matches(data, record):
    if _hash(data) == record["sha256"]:
        return True
    if record["kind"] == "block":
        return data.count(record["detail"].encode()) == 1
    if record["kind"] != "hooks":
        return False
    try:
        settings = json.loads(data)
        hooks, groups = _hook_entries(settings, record["detail"])
        if settings.get("disableAllHooks") or hooks.get("enabled") is False:
            return False
        if record["detail"].get("path") == ["hooks", "events"] and not settings[
            "hooks"
        ].get("enabled"):
            return False
        return all(
            isinstance(hooks[event], list) and hooks[event].count(group) == 1
            for event, group in groups.items()
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def doctor(root: Path, user=False, project=None):
    root = _root(root)
    m = _load(root, user)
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
                if _matches(data, record)
                else "modified",
            }
        )
    clean = not m.get("partial") and all(f["status"] == "unchanged" for f in files)
    events = hook_events(project or root, m, user) if clean else {}
    return {
        "status": "installed" if clean else "attention",
        "hook_events": events,
        "modes": {n: hosts.mode(n) if n in events else "guidance" for n in m["agents"]},
        "scope": "global" if user else "project",
        "edition": hosts.EDITION,
        "effective": effective(root, m, user, project),
        "agents": m["agents"],
        "files": files,
        "hooks_requested": m["hooks"],
        "hook_mode": m.get("hook_mode", "on" if m["hooks"] else "off"),
        "runtime_verified": bool(events)
        and all(info.get("paired", False) for info in events.values()),
        "hook_trust": "not-verified",
    }


def same_host(a, b):
    return hosts.REGIONAL.get(a, a) == hosts.REGIONAL.get(b, b)


def project_shadows(manifest, client):
    return (
        any(same_host(client, n) for n in manifest.get("agents", []))
        and manifest.get("hook_mode", "off") != "inherit"
    )


def effective(root, manifest, user=False, project=None):
    """Resolve install source separately from the observed capabilities of a client."""
    personal = manifest if user else _load(Path.home().resolve(), True) or {}
    local = (_load(project) or {} if project else {}) if user else manifest
    out = {}
    for n in manifest.get("agents", []):
        if project_shadows(local, n):
            source = (
                "project"
                if any(same_host(n, h) for h in local.get("hook_clients", []))
                else "off"
            )
        elif n in personal.get("hook_clients", []):
            source = "global"
        else:
            source = "guidance"
        out[n] = {
            "source": source,
            "mode": hosts.mode(n) if source in ("project", "global") else "guidance",
        }
    return out


def detach(root, agents, user=False, dry_run=False):
    """Reconcile shared hooks and instructions in a single installation transaction."""
    root = _root(root)
    m = _load(root, user)
    if not m:
        return {"status": "not-installed", "agents": []}
    if agents == "auto" or m["edition"] != hosts.EDITION:
        raise ValueError("请在原安装范围显式指定要移除的客户端")
    requested = {n for n, how in discover(root, agents, None).items() if how == "指定"}
    if not requested or not requested.issubset(m["agents"]):
        raise ValueError("指定客户端未在本范围接入")
    remaining = [n for n in m["agents"] if n not in requested]
    tx = Changes()
    if remaining:
        result = _stage(
            tx, root, user, ",".join(remaining), None, False, None, None, dry_run, True
        )
        result["status"] = "planned" if dry_run else "uninstalled"
        result["preserved"] = []
    else:
        result = _remove(tx, root, user, PRODUCT, m)
        if dry_run:
            result["status"] = "planned"
        result["removed_agents"] = sorted(requested)
    if not dry_run:
        tx.commit()
    return result
