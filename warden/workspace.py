"""Read a worktree without changing the index, branches or the user's files."""

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path

SKIP = {
    ".git",
    ".gradle",
    ".idea",
    "__pycache__",
    "node_modules",
    ".venv",
    "target",
    "build",
    "out",
    "dist",
    ".next",
    ".cache",
}
CODE = {
    ".java",
    ".kt",
    ".groovy",
    ".sql",
    ".xml",
    ".gradle",
    ".kts",
    ".yaml",
    ".yml",
    ".properties",
    ".json",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".vue",
    ".css",
    ".scss",
    ".jsp",
}
DOC = {".md", ".mdx", ".rst", ".adoc"}
FRONT = {".ts", ".tsx", ".js", ".jsx", ".vue", ".css", ".scss"}
BUILDS = {
    "pom.xml",
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
    "gradle.properties",
    "mvnw",
    "gradlew",
}
MAX_SOURCE = 2 * 1024 * 1024


def digest(value):
    return hashlib.sha256(value).hexdigest()


def identity(data):
    return digest(json.dumps(data, sort_keys=True, ensure_ascii=True).encode())


def _git_env():
    # Some hosts scrub *_KEY_* without removing the corresponding Git env
    # tuples. Git then refuses even read-only queries. Keep all intact pairs.
    count = os.environ.get("GIT_CONFIG_COUNT", "")
    if not count.isdecimal() or len(count) > 4:
        return None
    entries = [
        (os.environ.get(f"GIT_CONFIG_KEY_{i}"), os.environ.get(f"GIT_CONFIG_VALUE_{i}"))
        for i in range(int(count))
    ]
    valid = [pair for pair in entries if None not in pair]
    if len(valid) == len(entries):
        return None
    env = os.environ.copy()
    env["GIT_CONFIG_COUNT"] = str(len(valid))
    for i, (k, v) in enumerate(valid):
        env[f"GIT_CONFIG_KEY_{i}"], env[f"GIT_CONFIG_VALUE_{i}"] = k, v
    return env


def git(root, *args, optional=False, data=None):
    result = subprocess.run(
        [
            "git",
            "--no-optional-locks",
            "-c",
            "core.fsmonitor=false",
            "-C",
            str(root),
            *args,
        ],
        env=_git_env(),
        input=data,
        capture_output=True,
        check=False,
        timeout=20,
    )
    if result.returncode:
        if optional:
            return None
        raise ValueError("无法可靠读取 Git 差异，检查仓库权限、索引和合并状态")
    return result.stdout


def target(start):
    start = Path(start).resolve(strict=True)
    if not start.is_dir():
        raise ValueError("目标必须是项目目录")
    return start


def frontend_guard(name):
    p = Path(name)
    return ".husky" in p.parts or p.name.startswith((".eslintrc", "eslint.config."))


def kind(name):
    p = Path(name)
    if p.name in BUILDS or ".mvn" in p.parts or "gradle" in p.parts:
        return "build"
    if (
        frontend_guard(name)
        or p.suffix.lower() in FRONT
        or p.name
        in {
            "package.json",
            "tsconfig.json",
            "package-lock.json",
        }
    ):
        return "frontend"
    if p.suffix.lower() in DOC and "resources" not in p.parts:
        return "docs"
    if p.suffix.lower() == ".sql":
        return "database"
    if p.suffix in {".java", ".kt", ".groovy"}:
        return (
            "test"
            if "test" in p.parts or p.stem.endswith(("Test", "Tests", "IT", "Spec"))
            else "java"
        )
    if p.suffix.lower() in CODE or "resources" in p.parts:
        return "config"
    return "other"


def read_text(root, name):
    p = root / name
    if not p.exists() and not p.is_symlink():
        return ""
    if p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(root):
        raise ValueError("未跟随链接或特殊文件")
    if p.stat().st_size > MAX_SOURCE:
        raise ValueError("文件超出静态检查大小限制")
    return p.read_text(encoding="utf-8")


def _ignore(name, tracked):
    p = Path(name)
    if name.startswith((".java-warden/runtime/", ".java-warden/.")):
        return True
    return not tracked and (
        any(part in SKIP for part in p.parts) or p.name == ".DS_Store"
    )


def scope(root, baseline=None, index=None):
    """The baseline is HEAD, not the staged index. Include untracked inputs."""
    paths, base, errors = {}, None, []
    if any((p / ".git").exists() for p in (root, *root.parents) if p != Path.home()):
        ref = git(root, "rev-parse", "--verify", "HEAD", optional=True)
        if ref:
            base = ref.decode().strip()
            if baseline and baseline != base:
                if (
                    not re.fullmatch(r"[a-f0-9]{40,64}", baseline)
                    or git(
                        root,
                        "merge-base",
                        "--is-ancestor",
                        baseline,
                        base,
                        optional=True,
                    )
                    is None
                ):
                    raise ValueError("任务起点已不在当前提交历史中，请重新确认范围")
                base = baseline
        elif git(root, "rev-list", "--all", "--max-count=1").strip():
            raise ValueError("HEAD 不可解析，请确认本地基准")
        # Porcelain v1 always uses repository-relative paths, even from a submodule directory.
        repo = next(p for p in (root, *root.parents) if (p / ".git").exists())
        prefix = root.relative_to(repo).as_posix() + "/" if repo != root else ""
        entries = git(
            root,
            "status",
            "--porcelain=v1",
            "--no-renames",
            "-z",
            "--untracked-files=all",
            "--ignore-submodules=none",
            "--",
            ".",
        )
        for raw in entries.split(b"\0"):
            if not raw:
                continue
            name = os.fsdecode(raw[3:])
            if not name.startswith(prefix):
                raise ValueError("Git 返回的路径超出当前工程")
            name = name[len(prefix) :]
            tracked = raw[:2] != b"??"
            if raw[:2] in (b"DD", b"AA") or b"U" in raw[:2]:
                errors.append("存在未解决的合并冲突")
            if not _ignore(name, tracked):
                paths[name] = tracked
                if index is not None and tracked and raw[:1] != b" ":
                    index[name] = raw[:2].decode()
        if baseline and ref and ref.decode().strip() != baseline:
            for raw in git(
                root,
                "diff",
                "--relative",
                "--no-ext-diff",
                "--no-textconv",
                "--no-renames",
                "--name-only",
                "-z",
                baseline,
                "HEAD",
                "--",
                ".",
            ).split(b"\0"):
                if raw and not _ignore(os.fsdecode(raw), True):
                    paths[os.fsdecode(raw)] = True
    else:
        for parent, folders, names in os.walk(root, onerror=lambda e: _raise(e)):
            folders[:] = [n for n in folders if n not in SKIP and n != ".java-warden"]
            for n in names:
                name = (Path(parent) / n).relative_to(root).as_posix()
                if not _ignore(name, False):
                    paths[name] = False
    fingerprints = {}
    for name in sorted(paths):
        p = root / name
        if (
            p.is_symlink()
            or not p.resolve().is_relative_to(root)
            or (p.exists() and not p.is_file())
        ):
            errors.append(name + " 含链接、子模块或特殊文件，需单独确认")
            fingerprints[name] = "unsupported"
        elif not p.exists():
            fingerprints[name] = "removed"
        else:
            stat = p.stat()
            if stat.st_size > MAX_SOURCE:
                fingerprints[name] = [stat.st_size, stat.st_mtime_ns]
                errors.append(name + " 超出检查上限")
            else:
                fingerprints[name] = [digest(p.read_bytes()), stat.st_mode]
    return base, fingerprints, errors


def _raise(error):
    raise error


def previous(root, base, name):
    if not base:
        return ""
    content = git(root, "show", base + ":./" + name, optional=True)
    if content is None or len(content) > MAX_SOURCE:
        return ""
    return content.decode("utf-8", "replace")


def previous_many(root, base, names):
    """Batch blobs by object id. Never interpolate file names into line protocols."""
    wanted = set(names)
    if not base or not wanted:
        return {}
    if len(wanted) == 1:
        name = next(iter(wanted))
        return {name: previous(root, base, name)}
    tree = git(
        root,
        "--literal-pathspecs",
        "ls-tree",
        "-r",
        "-z",
        "-l",
        base,
        "--",
        *(sorted(wanted) if sum(len(n) for n in wanted) < 20000 else ["."]),
    )
    objects = {}
    for row in tree.split(b"\0"):
        if not row:
            continue
        meta, raw = row.split(b"\t", 1)
        name = os.fsdecode(raw)
        if name not in wanted:
            continue
        _, typ, oid, size = meta.split()
        if typ == b"blob" and int(size) <= MAX_SOURCE:
            objects[name] = oid
    output = {}
    items = list(objects.items())
    for pos in range(0, len(items), 16):
        group = items[pos : pos + 16]
        content = git(
            root, "cat-file", "--batch", data=b"".join(oid + b"\n" for _, oid in group)
        )
        offset = 0
        for name, oid in group:
            end = content.index(b"\n", offset)
            blob, kind_, size = content[offset:end].split()
            if blob != oid or kind_ != b"blob":
                raise ValueError("Git 基线内容与对象不符")
            start = end + 1
            offset = start + int(size) + 1
            output[name] = content[start : offset - 1].decode("utf-8", "replace")
    return output


def staged(root, base):
    if not base:
        return []
    return [
        os.fsdecode(x)
        for x in git(
            root,
            "diff",
            "--cached",
            "--no-ext-diff",
            "--no-textconv",
            "--no-renames",
            "--relative",
            "--name-only",
            "-z",
            base,
            "--",
        ).split(b"\0")
        if x
    ]


def index_digest(root):
    return digest(
        git(
            root,
            "diff",
            "--cached",
            "--raw",
            "--no-abbrev",
            "--no-renames",
            "--no-ext-diff",
            "--relative",
            "-z",
            "--",
            ".",
        )
    )


def index_view(root):
    """Read staged blobs only. Do not check out or run the caller's partial index."""
    if not any((p / ".git").exists() for p in (root, *root.parents)):
        raise ValueError("暂存检查需要 Git 工程")
    paths = git(
        root,
        "diff",
        "--cached",
        "--relative",
        "--no-ext-diff",
        "--no-textconv",
        "--no-renames",
        "--name-only",
        "-z",
        "--",
        ".",
    )
    names = [os.fsdecode(x) for x in paths.split(b"\0") if x]
    return {name: index_text(root, name) for name in names if not _ignore(name, True)}


def index_text(root, name):
    content = git(root, "show", ":./" + name, optional=True)
    if content is None:
        if git(root, "--literal-pathspecs", "ls-files", "-z", "--", name):
            raise ValueError("暂存内容无法可靠读取")
        return ""
    if len(content) > MAX_SOURCE:
        raise ValueError("暂存文件超出静态检查上限")
    return content.decode("utf-8")
