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

CLIENTS = hosts.SPECS
desktop = hosts.desktop
PRODUCT = hosts.PRODUCT
BEGIN = "<!-- java-warden:begin -->"
END = "<!-- java-warden:end -->"
MANIFEST = ".java-warden/install.json"
SHARED_SKILL = ".agents/skills/java-warden/SKILL.md"


def _root(root):
    root = Path(root).absolute()
    if root.is_symlink() or not root.is_dir():
        raise ValueError("项目目录不存在或为符号链接，请指定实际目录")
    return root.resolve()


def state_dir(root, product=PRODUCT):
    base = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local/state"))
    if not base.is_absolute():
        raise ValueError("XDG_STATE_HOME 必须为绝对路径")
    return base / product / _hash(os.fsencode(root.resolve()))


def runtime_dir(root):
    """Only installation records are shared between sets of project rules."""
    directory = state_dir(root)
    if directory.parent.is_symlink() or directory.is_symlink():
        raise ValueError("配置目录不能是符号链接")
    if hosts.edition_name() != "public":
        directory = directory / "extended"
        if directory.is_symlink():
            raise ValueError("配置目录不能是符号链接")
    return directory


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
            raise ValueError(
                f"无法写入符号链接 {path.relative_to(root)}，请检查链接指向。"
            )
    if path.exists() and not path.is_file():
        raise ValueError("目标不是普通文件 · " + str(rel))
    return path


def _skill_key(root, rel):
    """Map only user-level Skill directory aliases to one physical file."""
    if rel == SHARED_SKILL or not rel.endswith("/skills/java-warden/SKILL.md"):
        return rel
    folder = (root / rel).parent
    if not folder.is_symlink():
        return rel
    # A link through a symlinked client or skills directory is not a local alias.
    for parent in folder.parents:
        if parent == root:
            break
        if parent.is_symlink():
            raise ValueError(f"请检查客户端目录链接 {parent.relative_to(root)}。")
    shared = _path(root, SHARED_SKILL).parent
    target = folder.parent / os.readlink(folder)
    # macOS may expose the same home via /var and /private/var.
    if (
        Path(os.path.normpath(target))
        not in (shared, (Path.home() / SHARED_SKILL).parent)
        or target.resolve() != shared
    ):
        raise ValueError(
            f"未更改 {folder.relative_to(root)}。请确认该链接指向 ~/.agents/skills/java-warden。"
        )
    return SHARED_SKILL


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
            raise ValueError("目标为符号链接，未覆盖")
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
    if not isinstance(m.get("shared_skills", {}), dict):
        raise TypeError("共享 Skill 记录无效。")
    for rel, item in list(m["files"].items()):
        if rel not in allowed and Path(rel).parent != Path("." + product + "/runtime"):
            raise ValueError("安装清单路径无效")
        if item["kind"] not in ("owned", "block", "hooks"):
            raise ValueError("安装清单类型无效")
        if user and _skill_key(root, rel) != rel:
            # Older records predate sharing. Never transfer ownership from an
            # alias to a target the installer did not originally own.
            m.setdefault("shared_skills", {})[rel] = item["sha256"]
            del m["files"][rel]
            continue
        _path(root, rel)
    for rel in m.get("shared_skills", {}):
        if (
            not user
            or rel not in allowed
            or not rel.endswith("/skills/java-warden/SKILL.md")
        ):
            raise ValueError("共享 Skill 记录无效。")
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
        if data != self.before[path] or (
            path == self.executable and not os.access(path, os.X_OK)
        ):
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
                    raise ValueError("安装期间文件被修改，请重试 · " + str(path))
                if data is None:
                    path.unlink()
                else:
                    _atomic(path, data)
                applied.append(path)
                if path == self.executable:
                    path.chmod(0o700)
        except (Exception, KeyboardInterrupt):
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
            raise TypeError("钩子配置已变更，请检查原配置")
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
            "原安装文件已修改，版本切换已取消 · " + str(root / preserved[0])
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


def _registered(product, *, missing=None):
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
            if missing is not None:
                missing.append(str(root))
            continue
        if (
            root.resolve() != root
            or manifest_path(root, False, product) != p
            or root in (home, Path(root.anchor))
        ):
            raise ValueError("原安装目录已变更，请检查 " + str(root))
        yield root, False


def _switches(root, user):
    previous = {}
    for place, scope in set(_registered(PRODUCT)) | {(root, user)}:
        m = _load(place, scope)
        if not m or m.get("edition", "public") == hosts.edition_name():
            continue
        if m.get("partial"):
            raise ValueError("原安装记录存在冲突 · " + str(place))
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
        raise ValueError("全局安装请使用安装包或 warden 命令")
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
            raise ValueError("无法更新原客户端配置 · " + str(place))
    if other:
        result["replaced"] = next(iter(other.values())).get("edition", "public")
        result["migrated"] = [str(p) for p, _ in sorted(other)]
    if not dry_run:
        tx.commit()
    return result


def refresh(launcher, expected):
    """Stage every registered installation before replacing the installed command."""
    tx = Changes()
    path, content = launcher
    if _hash(tx.read(path) or b"") != expected["command"]:
        raise ValueError("本机命令已更改，请重新运行 warden update。")
    locations = sorted(_registered(PRODUCT))
    if {str(r) for r, _ in locations} != set(expected["installs"]):
        raise ValueError("安装目录已更改，请重新运行 warden update。")
    for root, user in locations:
        manifest = manifest_path(root, user)
        if _hash(tx.read(manifest) or b"") != expected["installs"].get(str(root)):
            raise ValueError("安装配置已更改，请重新运行 warden update。")
        record = _load(root, user)
        if not record or record.get("edition", "public") != hosts.edition_name():
            raise ValueError("安装记录不一致，请检查 " + str(root))
        try:
            result = _stage(
                tx,
                root,
                user,
                ",".join(record["agents"]),
                None,
                False,
                None,
                None,
                False,
            )
        except ValueError as exc:
            raise ValueError(f"{root} · {exc}") from exc
        if (
            result["status"] != "installed"
            or set(result["agents"]) != set(record["agents"])
            or set(result["hook_clients"]) != set(record.get("hook_clients", []))
        ):
            raise ValueError("无法保留现有客户端设置，请检查 " + str(root))
    tx.executable = path
    tx.put(path, content)
    tx.commit()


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
    import command
    import edition
    import terminal

    previous = None if prior else _load(root, user)
    if previous and previous.get("partial"):
        raise ValueError("上次卸载未完成，请运行 warden doctor 查看保留文件")
    existing = previous or prior
    previous_version = (existing or {}).get("version")
    if existing and not user and not previous_version:
        rel = ".java-warden/runtime/terminal.py"
        old = _read(root, rel) if rel in existing["files"] else None
        if old and _hash(old) == existing["files"][rel]["sha256"]:
            previous_version = command.version_from(old)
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
        "previous_version": previous_version,
        "version": terminal.VERSION,
        "added_agents": [
            n for n in selected if existing and n not in existing["agents"]
        ],
        "previous_hook_mode": (existing or {}).get("hook_mode"),
        "previous_hook_clients": (existing or {}).get("hook_clients", []),
        "selection": "replace" if replace_agents else "append",
        "removed_agents": sorted(
            set((existing or {}).get("agents", [])) - set(selected)
        ),
        "hook_mode": mode,
        "scope": "global" if user else "project",
        "edition": hosts.edition_name(),
    }
    if prior:
        info["switch"] = True
    if requested and os.name == "nt":
        info["hook_warning"] = "Windows 支持项目指令和 Skill。自动检查需在 WSL 中安装。"
    if not selected:
        if preview:
            preview(info)
        return {
            **info,
            "status": "unavailable",
            "reason": "未找到可安装的客户端，请用 --agents 指定，或在项目中安装",
        }
    drift = {}
    records = {}
    shared_skills = {}
    repaired = []
    prev_files = previous["files"] if previous else {}

    def read(rel):
        return tx.read(_path(root, rel))

    def add(rel, data, kind="owned", detail=None):
        if rel in records:
            return
        old = read(rel)
        prev = prev_files.get(rel)
        if prev and old is None:
            repaired.append(rel)
        changed = prev and old is not None and _hash(old) != prev["sha256"]
        original = (
            prev.get("original") if prev else (old.hex() if old is not None else None)
        )
        if changed:
            if not overwrite and kind != "hooks":
                raise ValueError("安装文件已修改。需要覆盖时使用 --overwrite · " + rel)
            if kind == "hooks":
                original = _strip_hooks(old, prev["detail"]).hex()
            else:
                drift[rel] = old.hex()
                if kind == "block":
                    block = prev["detail"].encode()
                    if block not in old and BEGIN.encode() in old:
                        raise ValueError("Warden 指令段已修改，请检查后重试 · " + rel)
                    original = old.replace(block, b"", 1).hex()
                elif not rel.startswith("." + PRODUCT + "/"):
                    original = old.hex()
        if old is not None and not prev and kind == "owned":
            if old != data:
                if user and rel == SHARED_SKILL:
                    raise ValueError(
                        f"{rel} 不在原安装记录中，内容也与安装包不同。请先移走该文件再重试。"
                    )
                raise ValueError("已有同名文件，未覆盖 · " + rel)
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
                raise ValueError("缺少程序文件 · " + name)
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
            rel = folder + "/skills/java-warden/SKILL.md"
            key = _skill_key(root, rel) if user else rel
            if key != rel:
                shared_skills[rel] = _hash(content)
                info.setdefault("shared_clients", []).append(name)
            add(key, content)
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
            raise ValueError("钩子配置的 JSON 格式错误 · " + rel) from exc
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
            raise ValueError("Cursor 钩子版本不受支持，未修改原配置")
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
            raise ValueError("文件已修改，未删除 · " + rel)
    info["hooks"] = bool(active)
    info["effective"] = effective(root, info, user)
    if preview:
        preview(info)
    manifest = {
        "schema": 1,
        "root": str(root),
        "version": terminal.VERSION,
        "shared_skills": shared_skills,
        "edition": hosts.edition_name(),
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
        "repaired": repaired,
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
            raise ValueError("Warden 指令的起止标记不完整 · " + rel)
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
        path = runtime_dir(root) / ("observed-" + client + ".json")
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
    for rel, digest in m.get("shared_skills", {}).items():
        key = _skill_key(root, rel)
        data = _read(root, key) if key == SHARED_SKILL else None
        files.append(
            {
                "path": rel,
                "status": "missing"
                if data is None
                else "unchanged"
                if _hash(data) == digest
                else "modified",
                "shared": True,
            }
        )
    clean = not m.get("partial") and all(f["status"] == "unchanged" for f in files)
    events = hook_events(project or root, m, user) if clean else {}
    return {
        "status": "installed" if clean else "attention",
        "hook_events": events,
        "modes": {n: hosts.mode(n) if n in events else "guidance" for n in m["agents"]},
        "scope": "global" if user else "project",
        "edition": hosts.edition_name(),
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
    if agents == "auto" or m["edition"] != hosts.edition_name():
        raise ValueError("请在原安装位置用 --agents 指定要移除的客户端")
    requested = {n for n, how in discover(root, agents, None).items() if how == "指定"}
    if not requested or not requested.issubset(m["agents"]):
        raise ValueError("指定客户端未在当前范围安装")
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
