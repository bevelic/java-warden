"""Plan bounded project-native tests. No project code runs unless verify --run is used."""

import hashlib
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import edition
import impact
from workspace import SKIP, kind

TEST_NAME = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*$")
REPORT_LIMIT = 12 * 1024 * 1024


def public_change(path, old, new):
    return impact.public_change(path, old, new)


def _module(path):
    path = Path(path)
    if "src" not in path.parts:
        return "."
    return Path(*path.parts[: path.parts.index("src")]).as_posix()


def _test_sources(root, names):
    """Bind conventional test classes to their actual package and build module."""
    if not names:
        return
    for directory, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP and d != ".java-warden"]
        for filename in files:
            if (
                not filename.endswith((".java", ".kt", ".groovy"))
                or Path(filename).stem not in names
            ):
                continue
            path = Path(directory) / filename
            rel = path.relative_to(root)
            if kind(str(rel)) != "test" or "test" not in rel.parts or path.is_symlink():
                continue
            if path.stat().st_size > 2 * 1024 * 1024:
                raise ValueError("目标测试过大，无法确认测试包")
            text = path.read_text(encoding="utf-8", errors="replace")
            match = re.search(r"(?m)^\s*package\s+([\w.$]+)", text)
            yield path.stem, _module(rel), (match[1] + "." if match else "") + path.stem


def build_plan(root, files, risky, suites=(), public=(), explicit=False):
    items = [
        p for p in files if kind(p) in {"java", "test", "database", "build", "config"}
    ]
    if not items and not (explicit and suites):
        return None
    maven = (root / "pom.xml").is_file()
    gradle = any(
        (root / n).is_file()
        for n in (
            "build.gradle",
            "build.gradle.kts",
            "settings.gradle",
            "settings.gradle.kts",
        )
    )
    if maven == gradle:
        return {
            "missing": "未找到唯一的 Maven 或 Gradle 构建入口，需核实项目实际构建根目录"
        }
    wrapper = "mvnw" if maven else "gradlew"
    if os.name == "nt":
        wrapper += ".cmd" if maven else ".bat"
    if (root / wrapper).is_symlink():
        return {"missing": "构建入口为符号链接，需人工核实"}
    executable = (
        "./" + wrapper if (root / wrapper).is_file() else ("mvn" if maven else "gradle")
    )
    required = set(suites)
    if any(not TEST_NAME.fullmatch(s) for s in required):
        raise ValueError("必需测试须为简单类名")
    broad = risky or any(kind(p) in {"build", "database", "config"} for p in items)
    full = broad or bool(public)
    candidates = {}
    modules = {_module(n) for n in items}
    for name in items:
        p = Path(name)
        if kind(name) == "test":
            if (root / name).is_file() and p.stem.endswith(("Test", "Tests", "IT")):
                required.add(p.stem)
                if p.stem.endswith("IT"):
                    broad = full = True
            else:
                full = True
        elif kind(name) == "java":
            candidates[name] = {p.stem + suffix for suffix in ("Test", "Tests")}
    query = required.union(*candidates.values())
    origins = {}
    for stem, module, cls in _test_sources(root, query):
        if stem in required or any(
            stem in names and module in (_module(name), "tests")
            for name, names in candidates.items()
        ):
            origins.setdefault(stem, []).append([module, cls])
    for name, names in candidates.items():
        found = {
            stem
            for stem in names
            if any(m in (_module(name), "tests") for m, _ in origins.get(stem, []))
        }
        if not found and not suites:
            full = True
        required.update(found)
    if any(not TEST_NAME.fullmatch(name) for name in required):
        return {"missing": "无法安全生成测试类选择器"}
    if any(name.endswith("IT") for name in required):
        broad = full = True
    targets = sorted(required) if not full else []
    if "tests" in {m for ids in origins.values() for m, _ in ids}:
        modules.add("tests")
    narrowed = False
    if maven:
        args = [executable, "-B", "-ntp", *edition.maven_args(root, items)]
        # Restrict ordinary multi-module tasks to the reactor subtree and its prerequisites.
        if (
            not broad
            and not public
            and "." not in modules
            and not suites
            and all(
                re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_./-]*", m)
                and (root / m / "pom.xml").is_file()
                for m in modules
            )
            and all(m in modules for ids in origins.values() for m, _ in ids)
        ):
            args += ["-pl", ",".join(sorted(modules)), "-am"]
            narrowed = True
        if targets:
            args += [
                "-Dtest=" + ",".join(targets),
                "-Dsurefire.failIfNoSpecifiedTests=false",
            ]
        args.append("verify" if broad else "test")
    else:
        args = [executable, "--console=plain"]
        if targets and origins:
            for module in sorted({m for ids in origins.values() for m, _ in ids}):
                task = (
                    ":"
                    + (module.replace("/", ":") + ":" if module != "." else "")
                    + "test"
                )
                args.append(task)
                for name in targets:
                    for origin, cls in origins.get(name, []):
                        if origin == module:
                            args += ["--tests", cls]
        else:
            args.append("check" if full else "test")
            for test in targets:
                args += ["--tests", "*" + test]
    return {
        "command": args,
        "scope": "focused" if targets else "modules" if narrowed else "project",
        "origins": origins,
        "required": sorted(required),
        "engine": "maven" if maven else "gradle",
        **(
            {
                "isolate": True,
                "reason": "公共契约变化，使用无旧产物的完整工程验证调用方",
            }
            if public
            else {}
        ),
    }


def reports(root):
    out = {}
    for folder, dirs, names in os.walk(root):
        d = Path(folder)
        dirs[:] = [n for n in dirs if n not in SKIP and n != ".java-warden"]
        for pattern in (
            "target/surefire-reports",
            "target/failsafe-reports",
            "build/test-results",
        ):
            directory = d / pattern
            if not directory.is_dir() or not directory.resolve().is_relative_to(root):
                continue
            for p in directory.rglob("TEST-*.xml"):
                if (
                    p.is_symlink()
                    or not p.is_file()
                    or not p.resolve().is_relative_to(root)
                ):
                    continue
                st = p.stat()
                out[p] = (st.st_mtime_ns, st.st_size, st.st_ino)
    return out


def evaluate(paths, required, exit_code, root=None, origins=None):
    origins = origins or {}
    expected = {(m, cls) for ids in origins.values() for m, cls in ids}
    actual = set()
    unbound = {}

    evidence = {"passed": 0, "skipped": 0, "failed": 0, "flaky": 0}
    seen, missing, problems = set(), set(required), []
    for p in paths:
        module = "."
        if root is not None:
            for folder in p.parents:
                if folder == root:
                    break
                if folder.name in ("target", "build"):
                    module = folder.parent.relative_to(root).as_posix()
                    break
        if p.stat().st_size > REPORT_LIMIT:
            problems.append("报告过大")
            continue
        try:
            raw = p.read_bytes()
            if b"<!DOCTYPE" in raw.upper():
                raise ValueError()
            xml = ET.fromstring(raw)
        except (ET.ParseError, ValueError):
            problems.append("报告无法安全解析")
            continue
        for case in xml.iter("testcase"):
            cls = case.get("classname", "")
            simple = cls.rsplit(".", 1)[-1].split("$", 1)[0]
            identity = (module, cls.split("$", 1)[0])
            if simple in required and simple not in origins:
                unbound.setdefault(simple, set()).add(identity)
            key = (module, cls, case.get("name"))
            nodes = {n.tag for n in case}
            if nodes & {"failure", "error", "rerunFailure", "rerunError"}:
                evidence["failed"] += 1
                missing.discard(simple)
                problems.append("用例失败")
                if TEST_NAME.fullmatch(simple):
                    frame = re.search(
                        r"\(" + re.escape(simple) + r"\.java:(\d+)\)",
                        "".join(case.itertext()),
                    )
                    evidence.setdefault(
                        "location", simple + (".java:" + frame[1] if frame else "")
                    )
            elif "skipped" in nodes:
                evidence["skipped"] += 1
                if simple in required:
                    problems.append("目标类含跳过的用例")
            elif nodes & {"flakyFailure", "flakyError"}:
                evidence["flaky"] += 1
                problems.append("目标存在重试后通过的用例")
            elif key not in seen:
                evidence["passed"] += 1
                missing.discard(simple)
                seen.add(key)
                actual.add(identity)
                case_id = simple + "." + (case.get("name") or "").split("(")[0]
                evidence.setdefault("case_ids", []).append(
                    hashlib.sha256(case_id.encode()).hexdigest()
                )
    if any(len(ids) > 1 for ids in unbound.values()):
        problems.append("存在同名测试，缺少模块与包名绑定")
    if expected - actual:
        problems.append(
            "未证明目标模块和测试类通过 "
            + ", ".join(m + "/" + c for m, c in sorted(expected - actual)[:5])
        )
    if exit_code:
        problems.append(f"构建退出码 {exit_code}")
    if not evidence["passed"] and not evidence["failed"]:
        problems.append("没有本次运行成功的测试证据")
    if missing:
        problems.append("未证明执行 " + ", ".join(sorted(missing)[:5]))
    evidence["problems"] = list(dict.fromkeys(problems))
    return evidence


def execute(root, plan, timeout, refresh=False):
    if plan.get("isolate"):
        with tempfile.TemporaryDirectory(prefix="java-warden-compile-") as folder:
            target = Path(folder).resolve() / "project"
            try:
                # Do not carry stale compiled consumers or modify the user's outputs.
                def ignored(directory, names):
                    private = {
                        ".java-warden",
                        ".env",
                        ".env.local",
                        ".aws",
                        ".ssh",
                        ".codex",
                        ".claude",
                        ".kimi",
                        ".kimi-code",
                        ".zcode",
                        ".opencode",
                        ".agents",
                    }
                    skip = {n for n in names if n in SKIP or n in private}
                    if any(
                        (Path(directory) / n).is_symlink()
                        for n in names
                        if n not in skip
                    ):
                        raise ValueError("隔离构建含链接输入，需核实真实构建范围")
                    return skip

                shutil.copytree(root, target, ignore=ignored)
            except (OSError, ValueError):
                return {"problems": ["无法建立无旧产物的隔离构建"], "isolated": False}
            result = execute(
                target,
                {k: v for k, v in plan.items() if k != "isolate"},
                timeout,
                refresh,
            )
            result["isolated"] = True
            return result
    args = list(plan["command"])
    if refresh and plan.get("engine") == "gradle":
        args = _gradle_refresh(root, plan, args)
    return _execute(root, plan, timeout, args, allow_retry=not refresh)


def _gradle_refresh(root, plan, args):
    """Rerun test tasks only, retaining cached prerequisite compilation."""
    tasks = set()
    focused = {a for a in args[1:] if a.startswith(":") and a.endswith("test")}
    for report in reports(root):
        rel = report.relative_to(root)
        parts = rel.parts
        if "build" not in parts:
            continue
        index = parts.index("build")
        if parts[index + 1 : index + 2] != ("test-results",) or len(parts) <= index + 3:
            continue
        project, task = parts[:index], parts[index + 2]
        if all(
            re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", x) for x in (*project, task)
        ):
            candidate = ":" + ":".join((*project, task))
            if not focused or candidate in focused:
                tasks.add(candidate)
    for ids in plan.get("origins", {}).values():
        for module, _ in ids:
            tasks.add(
                ":" + (module.replace("/", ":") + ":" if module != "." else "") + "test"
            )
    if not tasks:
        tasks.add(":test")
    out = list(args)
    for task in sorted(tasks):
        if task in out:
            out.insert(out.index(task) + 1, "--rerun")
        else:
            out.extend([task, "--rerun"])
    return out


def _execute(root, plan, timeout, args, allow_retry):
    started = time.monotonic()
    if args[0].startswith("./"):
        if not os.access(root / args[0], os.X_OK):
            return {"problems": ["工程包装器没有执行权限"]}
    elif not shutil.which(args[0]):
        return {"problems": ["缺少构建工具 " + args[0]]}
    if os.name == "nt":
        executable = (
            str(root / args[0]) if args[0].startswith("./") else shutil.which(args[0])
        )
        args = [executable, *args[1:]]
    before = reports(root)
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen(
            args,
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            code = proc.wait(timeout=timeout)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as e:
            if os.name == "posix":
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            else:
                proc.kill()
            proc.wait()
            if isinstance(e, KeyboardInterrupt):
                raise
            return {"problems": ["本地验证超时"]}
        changed = [p for p, token in reports(root).items() if before.get(p) != token]
        result = evaluate(changed, plan["required"], code, root, plan.get("origins"))
        log.seek(0)
        states = set()
        for line in log:
            match = re.search(
                rb"> Task ([^ ]+) (UP-TO-DATE|FROM-CACHE|NO-SOURCE|SKIPPED)", line
            )
            if match and re.search(rb"(?:^|:)[^:]*[Tt]ests?$", match[1]):
                states.add(match[2].decode("ascii"))
        if states:
            result["task_states"] = sorted(states)
        if (
            plan.get("engine") == "gradle"
            and code == 0
            and not changed
            and allow_retry
            and states & {"UP-TO-DATE", "FROM-CACHE"}
            and "NO-SOURCE" not in states
        ):
            retry = _gradle_refresh(root, plan, args)
            remaining = timeout - (time.monotonic() - started)
            if retry != args and remaining > 0:
                second = _execute(root, plan, remaining, retry, allow_retry=False)
                second["retried"] = True
                return second
        if not changed and plan.get("engine") == "gradle":
            if "NO-SOURCE" in states:
                result["problems"].append("目标任务没有可执行测试源")
            elif states & {"UP-TO-DATE", "FROM-CACHE"}:
                result["problems"].append("构建工具复用了旧结果，未证明本次测试执行")
        if code:
            log.seek(0)
            # Only pass a small allow-listed diagnostic to the agent, never the build output.
            for line in log:
                if b"COMPILATION ERROR" in line or b"Compilation failure" in line:
                    result["problems"].append("编译错误")
                    break
                if b"Could not resolve" in line or b"could not be resolved" in line:
                    result["problems"].append("构建依赖无法解析")
                    break
            log.seek(0)
            for line in log:
                found = re.search(rb"([A-Za-z_$][\w$]*\.java):(?:\[)?(\d+)", line)
                if found and "location" not in result:
                    result["location"] = ":".join(
                        x.decode("ascii") for x in found.groups()
                    )
                    break
    return result
