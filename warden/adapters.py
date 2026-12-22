"""Project-only client integration. No global config or model calls."""

import hashlib
import json
import os
import shlex
import shutil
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
        raise ValueError("Project root must be an existing non-symlink directory")
    return root.resolve()


def state_dir(root):
    base = Path(os.environ.get("XDG_STATE_HOME") or (Path.home() / ".local/state"))
    if not base.is_absolute():
        raise ValueError("XDG_STATE_HOME must be absolute")
    return base / "java-warden" / _hash(os.fsencode(root.resolve()))


def _path(root, rel):
    if rel == MANIFEST:
        directory = state_dir(root)
        if directory.is_symlink() or (directory / "install.json").is_symlink():
            raise ValueError("Refusing linked state")
        return directory / "install.json"
    rel = Path(rel)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("Unsafe project path: " + str(rel))
    path = root
    for part in rel.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("Symlinks are not supported in managed paths: " + str(rel))
    if path.exists() and not path.is_file():
        raise ValueError("Expected a file: " + str(rel))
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
        raise ValueError("Temporary file collision: " + str(temp))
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
        raise ValueError("Unsupported install manifest")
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
            raise ValueError("Unsupported managed path")
        _path(root, rel)
    return m


def _agents(root, agents):
    if agents == "auto":
        names = [n for n in CLIENTS if shutil.which(n) or (root / CLIENTS[n]).is_dir()]
        return names
    names = list(dict.fromkeys(x.strip() for x in agents.split(",") if x.strip()))
    if not names or any(x not in CLIENTS for x in names):
        raise ValueError(
            "Agents must be auto or a comma-separated list of " + ",".join(CLIENTS)
        )
    return names


def install(
    root: Path, agents: str = "auto", hooks: bool = False, dry_run: bool = False
):
    root = _root(root)
    if (root / edition.OTHER_RUNTIME / "runtime" / "warden.py").is_file():
        raise ValueError("请先卸载同一项目内的另一版本，避免重复检查")
    selected = _agents(root, agents)
    if not selected:
        return {
            "status": "unavailable",
            "reason": "No clients detected; provide --agents explicitly",
            "agents": [],
        }
    previous = _load(root)
    if previous and (previous["agents"] != selected or previous["hooks"] != hooks):
        raise ValueError("Changing installed targets requires uninstall first")
    plan = {}
    records = {}

    def add(rel, data, kind="owned", detail=None):
        old = _read(root, rel)
        prev = previous["files"].get(rel) if previous else None
        if prev and (old is None or _hash(old) != prev["sha256"]):
            raise ValueError("Managed file has user changes: " + rel)
        if old is not None and not prev and kind == "owned" and old != data:
            raise ValueError("Refusing to replace existing file: " + rel)
        if kind == "owned" and old == data and not prev:
            return  # Pre-existing identical file remains user-owned.
        original = (
            prev.get("original") if prev else (old.hex() if old is not None else None)
        )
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
        raise ValueError("Distribution is missing SKILL.md")
    if edition.PROTECTED:
        add(".java-warden/.gitignore", b"*\n")
    runtime = [
        source / name
        for name in (
            "adapters.py",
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
        raise ValueError("Distribution is missing warden.py")
    for src in runtime:
        if src.is_symlink():
            raise ValueError("Runtime source may not be a symlink")
        add(".java-warden/runtime/" + src.name, src.read_bytes())
    invocation = shlex.join(["python3", str(root / ".java-warden/runtime/warden.py")])
    guide = "python3 .java-warden/runtime/warden.py"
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
        old = (_read(root, rel) or b"").decode("utf-8")
        if old.count(BEGIN) != old.count(END) or old.count(BEGIN) > 1:
            raise ValueError("Malformed managed instruction markers in " + rel)
        if BEGIN in old and (not previous or rel not in previous["files"]):
            raise ValueError("Unowned instruction block already exists in " + rel)
        if BEGIN in old:
            a, b = old.index(BEGIN), old.index(END) + len(END)
            text = old[:a] + block + old[b:]
        else:
            text = old + ("\n\n" if old else "") + block + "\n"
        add(rel, text.encode(), "block", block)
    for name in selected:
        rel = CLIENTS[name] + "/skills/java-warden/SKILL.md"
        add(rel, skill.read_bytes())
        if name == "codex":
            add(
                ".agents/skills/java-warden/agents/openai.yaml",
                'interface:\n  display_name: "Java 守望者"\n  short_description: "根据项目约定设计、编码，交付前自动检查、修复并复验"\n'.encode(),
            )
        if not hooks or name not in ("codex", "claude"):
            continue
        rel = ".codex/hooks.json" if name == "codex" else ".claude/settings.local.json"
        data = json.loads((_read(root, rel) or b"{}").decode())
        if not isinstance(data, dict) or not isinstance(data.get("hooks", {}), dict):
            raise TypeError("Invalid hook object in " + rel)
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
                raise TypeError("Invalid event entries in " + rel)
            if group not in entries:
                entries.append(group)
        add(
            rel,
            (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode(),
            "hooks",
            groups,
        )
    manifest = {"schema": 1, "agents": selected, "hooks": hooks, "files": records}
    payload = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
    if _read(root, MANIFEST) != payload:
        plan[MANIFEST] = payload
    if not dry_run:
        before = {rel: _read(root, rel) for rel in plan}
        applied = []
        try:
            for rel, data in plan.items():
                if _read(root, rel) != before[rel]:
                    raise ValueError("Concurrent change: " + rel)
                _atomic(_path(root, rel), data)
                applied.append(rel)
        except Exception:
            for rel in reversed(applied):
                path = _path(root, rel)
                if path.read_bytes() == plan[rel]:
                    if before[rel] is None:
                        path.unlink()
                    else:
                        _atomic(path, before[rel])
            raise
    return {
        "status": "planned" if dry_run else "installed",
        "agents": selected,
        "changed": [rel for rel in plan if rel != MANIFEST],
        "local_manifest": MANIFEST in plan,
        "hooks": hooks,
        "limitations": [
            "Client discovery and actual hook execution require runtime verification.",
            "Codex project hooks require trust. Kimi, ZCode and OpenCode hooks are not installed.",
        ],
    }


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
                data = json.loads(raw)
                for event, group in item["detail"].items():
                    entries = data.get("hooks", {}).get(event, [])
                    if group in entries:
                        entries.remove(group)
                    if not entries:
                        data.get("hooks", {}).pop(event, None)
                replacement = (
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n"
                ).encode()
            else:
                preserved.append(rel)
                continue
        path = _path(root, rel)
        if replacement is None:
            path.unlink()
        else:
            _atomic(path, replacement)
        changed.append(rel)
    if not preserved:
        _path(root, MANIFEST).unlink()
    else:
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
    return {
        "status": "installed"
        if all(f["status"] == "unchanged" for f in files)
        else "attention",
        "agents": m["agents"],
        "files": files,
        "hooks_requested": m["hooks"],
        "runtime_verified": False,
        "hook_trust": "not-verified",
    }
