"""Task-scoped local evidence. No model requests or automatic edits."""

import os
import re
import time
from collections import Counter
from pathlib import Path

import adapters
import builds
import checks
import edition
import impact
import registry
import standards
import tasks
import workspace as ws
from tasks import load, save

PROFILES = {
    "general": "检查输入、异常处理、日志和相关测试。",
    "layered": "按项目分层访问数据，检查查询边界和记录不存在时的处理。",
    "modular": "检查模块依赖、DTO、枚举和字段映射。写入时区分未传值、空值和数据库默认值。",
}
FOCUS = {
    "architecture": "只改承担该职责的层。先找同层用例、依赖方向、事务边界和对外类型，不给小改动增加空层。跨模块改动查编译消费者。",
    "java": "沿用项目的命名和异常语义。核对可空性、资源释放、集合修改及并发容量。修缺陷要有能区分修复前后的断言。",
    "build": "检查父构建、BOM、实际依赖树与作用域。保留现有插件约束，核实受影响模块和消费者，避免随手升级。",
    "api": "先读已有请求、响应和调用端。核对可写字段、身份、状态码、分页上限和排序白名单。变更契约要回归旧请求。",
    "query": "查项目的单对象缺失约定、租户条件与排序白名单。范围验证只选有区别的省略、等于边界和刚越界，注意精度与时区。",
    "database": "区分省略、显式置空与默认值。确认唯一约束范围、受影响行和回滚兼容。ORM 写入看实际重载与最终行值，不凭方法名判断。",
    "logging": "用非敏感定位字段和占位符。检查异常原因链、MDC 与最终渲染是否泄露。保留诊断能力，避免重复记同一异常。",
    "security": "按真实身份来源和资源归属检查拒绝路径，覆盖越权、跨租户或越界字段。不得以路由名称代替授权。",
    "test": "复用最小可证明行为的测试，优先同模块同包。核对测试发现、关键断言和依赖隔离。全跳过、吞错、只验非空都不足以证明关键分支。",
    "review": "按需求差异检查行为、异常、影响范围与回归缺口。只读评审只报明确问题和位置。未经授权不提交、推送或重写历史。",
    "frontend": "比对接口字段、空态、失败态、分页和排序映射。复用已有类型与组件，按项目运行必要的类型或交互验证。",
}
FOCUS.update(edition.FOCUS)
RISK = re.compile(
    r"(?i)(?:authoriz|permission|tenant|password|credential|sensitive|security|"
    r"transactional|/api/|/inc/|controller|@(?:get|post|request)mapping|\bpublic\s+interface\b)"
)
GUARDS = {"TEST.DISABLED", "BUILD.TEST_BYPASS", "DB.DESTRUCTIVE_MIGRATION"}


def runtime_hashes():
    return {
        p.name: ws.digest(p.read_bytes())
        for p in Path(__file__).parent.iterdir()
        if p.suffix in (".py", ".tsv") and p.is_file()
    }


def snapshot(root, baseline=None):
    index = {}
    base, files, errors = ws.scope(root, baseline, index)
    profile = load(root, "policy.json")
    managed = adapters._load(root) or {}
    for name, entry in managed.get("files", {}).items():
        token = files.get(name)
        if isinstance(token, list) and token[0] == entry["sha256"]:
            del files[name]
    runtime = runtime_hashes()
    env = {
        k: os.getenv(k)
        for k in (
            "JAVA_HOME",
            "MAVEN_OPTS",
            "GRADLE_USER_HOME",
            "PATH",
            "JAVA_TOOL_OPTIONS",
            "MAVEN_ARGS",
            "JAVA_OPTS",
            "GRADLE_OPTS",
            "JDK_JAVA_OPTIONS",
            "CLASSPATH",
        )
    }
    key = ws.identity(
        [
            base,
            files,
            profile,
            runtime,
            env,
            errors,
            index,
            ws.index_digest(root) if index else None,
        ]
    )
    return key, base, files, errors, profile


def recent(record, key):
    return record.get("key") == key and 0 <= time.time() - record.get("time", 0) < 300


def findings(path, old, new, profile, contracts=None):
    """Subtract only identical findings on identical lines, with multiplicity."""

    def keys(text):
        lines = text.splitlines()
        for issue in checks.check(path, text, profile, contracts):
            number = issue["line"]
            line = lines[number - 1].strip() if 0 < number <= len(lines) else ""
            if issue["id"].startswith("JAVA.LOG.") and "(" in line:
                line = (
                    "\n".join(lines[number - 1 : number + 12]).split(";", 1)[0].strip()
                )
            yield (issue["id"], line), issue

    if ws.frontend_guard(path) and old.strip() and not new.strip():
        yield {
            "file": path,
            "id": "FRONTEND.GUARD_REMOVED",
            "line": 1,
            "level": "warn",
            "message": "ESLint 或 Husky 检查入口被移除，确认等效替代已生效",
        }
    for issue in checks.regressions(path, old, new):
        yield {"file": path, **issue}
    prev = Counter(k for k, _ in keys(old)) if old else Counter()
    for key, issue in keys(new):
        if prev[key]:
            prev[key] -= 1
        else:
            yield {"file": path, **issue}


def sensitive_change(path, old, new):
    # Compare added and removed lines. An existing @Controller alone should not
    # force a project build for an unrelated local change.
    before, after = Counter(old.splitlines()), Counter(new.splitlines())
    delta = (before - after) + (after - before)
    return bool(
        RISK.search(path)
        and re.search(r"(?i)security|permission|tenant|authoriz", path)
    ) or any(RISK.search(line) for line in delta)


WEAKENED = {
    "TEST.ASSERTION_REMOVED",
    "TEST.EXPECTATION_CHANGED",
    "TEST.SELECTION_WEAKENED",
}
EXTERNAL = (
    "缺少构建工具",
    "工程包装器没有执行权限",
    "本地验证超时",
    "构建依赖无法解析",
    "无法建立无旧产物",
    "未找到唯一的",
    "存在其他任务",
    "检查范围不完整",
)
CASE = re.compile(r"[A-Za-z_$][\w$]*\.[A-Za-z_$][\w$]*")


def requirements(values):
    if any(not CASE.fullmatch(name) for name in values):
        raise ValueError("行为验证需使用 测试类.方法，例如 PriceTest.inclusive")
    return sorted(set(values))


def assess(root, snap, task=None):
    key, base, all_files, errors, policy = snap
    files = tasks.select(task, all_files)
    if task and task["intent"] == "develop":
        files.update(
            {
                n: v
                for n, v in all_files.items()
                if ws.kind(n) in ("build", "test") and v != task["initial"].get(n)
            }
        )
    profile = policy.get("profile", edition.PROFILE)
    if profile not in PROFILES:
        raise ValueError("未知项目策略")
    registry.scoped_contracts(policy)
    result = {
        "schema": 2,
        "profile": profile,
        "guidance": PROFILES[profile],
        "snapshot": key[:12],
        "files": len(files),
        "issues": [],
        "gaps": list(errors),
        "review": [],
        "coverage": [],
        "task": {
            "intent": task["intent"] if task else "verify",
            "id": task.get("id") if task else None,
        },
    }
    if task:
        result["outside_scope"] = len(all_files) - len(files)
        if tasks.overlaps(root, task, files):
            result["gaps"].append("存在其他任务声明的同一文件，请核对并发修改")
        if task["intent"] == "develop" and any(
            name in task["initial"] and token != task["initial"][name]
            for name, token in files.items()
        ):
            result["review"].append(
                "部分目标在任务开始前已有修改，保留原有工作并逐段核实归属。"
            )
    mandatory = set(requirements(task.get("required", []))) if task else set()
    proofs = policy.get("proofs", {})
    applied = set()
    risky = False
    public = []
    kinds = {ws.kind(name) for name in files}
    blocked = edition.BLOCK | set(policy.get("block", []))
    names = [
        name
        for name, token in files.items()
        if token != "unsupported" and ws.kind(name) not in ("docs", "other")
    ]
    old_files = ws.previous_many(root, base, names)
    renames = []
    for name in names:
        if ws.kind(name) == "java" and old_files.get(name):
            try:
                change = impact.simple_rename(
                    name, old_files[name], ws.read_text(root, name)
                )
                if change:
                    renames.append(change)
            except (UnicodeError, ValueError):
                continue
    contracts = {}
    previous = load(root, "static-cache.json") if names else {}
    cache = {}
    version = ws.identity(runtime_hashes()) if names else None
    matches = {}
    for name in names:
        token = files[name]
        local = registry.scoped_contracts(policy, name)
        if local:
            contracts.setdefault(ws.identity(local), {"values": local, "files": []})[
                "files"
            ].append(name)
        old = old_files.get(name, "")
        if (
            task
            and task.get("assertions", {}).get(name)
            and token != task["initial"].get(name)
        ):
            before = Counter(task["assertions"][name])
            if before - Counter(tasks.assertions(root, name)):
                result["gaps"].append(
                    name + " · 任务开始时已存在的测试断言变化，需确认等效覆盖"
                )
        if ws.kind(name) == "test" and renames:
            old = impact.renamed_calls(old, renames)
        if local:
            try:
                obligations, gaps = registry.obligations(
                    local, name, old, ws.read_text(root, name)
                )
                applied.update(obligations)
                result["gaps"].extend(name + " · " + gap for gap in gaps)
            except (ValueError, UnicodeError):
                result["gaps"].append("无法读取契约目标 " + name)
        if token == "removed" and ws.kind(name) == "test":
            result["gaps"].append("测试被删除，需证明替代覆盖")
        item_key = ws.identity(
            [version, profile, local, name, ws.digest(old.encode()), token]
        )
        item = previous.get(item_key)
        if not item:
            try:
                new = ws.read_text(root, name)
            except (UnicodeError, ValueError):
                result["gaps"].append("无法读取 " + name)
                continue
            item = {
                "public": builds.public_change(name, old, new),
                "risky": token == "removed" or sensitive_change(name, old, new),
                "issues": list(findings(name, old, new, profile, local)),
                "matches": standards.cues(old, new),
            }
        cache[item_key] = item
        matches.update(dict.fromkeys(item["matches"]))
        if item["public"]:
            public.append(name)
        risky |= item["risky"]
        for finding in item["issues"]:
            finding = dict(finding)
            if finding["id"] in blocked:
                finding["level"] = "error"
            if finding["id"] in GUARDS | WEAKENED:
                result["review"].append("核实测试或数据兼容性未被削弱")
            if finding["id"] in standards.REFERENCES:
                finding["ref"] = standards.REFERENCES[finding["id"]]
            result["issues"].append(finding)
    if cache and cache != previous:
        save(root, "static-cache.json", cache)
    if contracts:
        result["contracts"] = list(contracts.values())
    for contract in sorted(applied):
        cases = requirements(proofs.get(contract, []))
        if cases:
            mandatory.update(cases)
        result["coverage"].append(
            {
                "id": "contract:" + contract,
                "status": "required" if cases else "review",
                "cases": cases,
            }
        )
        result["review"].append(registry.CONTRACTS[contract]["review"])
    if "frontend" in kinds:
        result["review"].append(
            "前端仅完成静态检查，请另行检查类型、接口和 lint 结果。"
        )
    if "other" in kinds:
        result["review"].append("含未覆盖文件，核实其影响")
    if kinds & {"java", "test"} and not errors:
        result["review"].append("确认测试断言覆盖本次改动。")
    if "database" in kinds:
        result["review"].append("核对目标数据库、默认值、唯一范围与兼容窗口")
    if risky:
        result["review"].append("核对访问边界、拒绝路径、现有调用方与回归范围")
    if kinds == {"docs"}:
        result["review"].append("仅文档改动，请检查链接和示例。")
    result["topics"] = sorted(kinds)
    result["review"] = list(dict.fromkeys(result["review"]))
    suites = set(policy.get("require", [])) | {v.split(".")[0] for v in mandatory}
    result["_paths"] = names[:64]
    result["_matches"] = list(matches)
    result["tests"] = builds.build_plan(
        root,
        files,
        risky,
        sorted(suites),
        public=public,
        explicit=bool(mandatory and not files),
    )
    if public:
        result["public_changes"] = public
    for kind in sorted(kinds):
        state = (
            "uncovered"
            if kind == "other"
            else "not_applicable"
            if kind == "docs"
            else "static"
        )
        result["coverage"].append({"id": kind, "status": state})
    result["coverage"] += [
        {"id": name, "status": "missing"} for name in sorted(mandatory)
    ]
    return result


def build_key(root, snap, plan):
    """Exclude prose only when it isn't a resource or named as a build input."""
    key, base, files, errors, policy = snap
    docs = [
        n
        for n in files
        if ws.kind(n) == "docs" and (n.startswith("docs/") or "/" not in n)
    ]
    if errors:
        return key
    if docs:
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in ws.SKIP and d != ".java-warden"]
            for name in names:
                if name not in ws.BUILDS and not name.endswith(
                    (".gradle", ".gradle.kts")
                ):
                    continue
                path = (Path(folder) / name).relative_to(root)
                if _reads_docs(root, path):
                    return key
    return cache_digest(
        root, base, {n: v for n, v in files.items() if n not in docs}, policy, plan
    )


def _reads_docs(root, path):
    if (root / path).is_file():
        try:
            body = ws.read_text(root, path).lower()
        except (UnicodeError, ValueError):
            return True
        return any(
            s in body
            for s in (
                ".md",
                ".adoc",
                ".rst",
                "docs/",
                "asciidoctor",
                "markdown",
                "readme",
                "filetree(",
                "fileset",
                "include **",
                "basedir}</directory>",
                "apply from",
                "apply(from",
                "exec-maven-plugin",
                "antrun-plugin",
            )
        )
    return True


def cache_digest(root, base, files, policy, plan):
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in (
            "PATH",
            "JAVA_HOME",
            "JAVA_OPTS",
            "CLASSPATH",
            "JDK_JAVA_OPTIONS",
            "JAVA_TOOL_OPTIONS",
        )
        or k.startswith(("MAVEN_", "GRADLE_", "ORG_GRADLE_PROJECT_"))
    }
    runtime = runtime_hashes()
    return ws.identity([str(root), base, files, env, runtime, policy, plan])


def outcome(data, planning, stale=False):
    defects = [
        i for i in data["issues"] if i["level"] == "error" and i["id"] not in WEAKENED
    ]
    weakened = any(i["id"] in WEAKENED for i in data["issues"])
    evidence = data.get("evidence", {})
    if weakened:
        data["gaps"].append("测试断言或测试范围已更改，请确认仍覆盖原有行为。")
    if data.get("tests"):
        data["coverage"].append(
            {
                "id": "build",
                "status": "verified"
                if evidence.get("passed") and not evidence.get("problems") and not stale
                else "missing",
            }
        )
    for entry in data["coverage"]:
        if "." in entry["id"] and entry["status"] == "missing":
            if ws.digest(entry["id"].encode()) in evidence.get("case_ids", []):
                entry["status"] = "verified"
            elif not planning:
                data["gaps"].append("缺少行为用例 " + entry["id"])
    for entry in data["coverage"]:
        if entry["status"] == "required":
            entry["status"] = (
                "verified"
                if not stale
                and not evidence.get("problems")
                and all(
                    ws.digest(name.encode()) in evidence.get("case_ids", [])
                    for name in entry["cases"]
                )
                else "missing"
            )
    evidence.pop("case_ids", None)
    if (
        data["files"]
        and "other" in data["topics"]
        and len(set(data["topics"]) - {"other", "docs"})
    ):
        data["gaps"].append("检查范围不完整，含未覆盖文件")
    errors = defects or evidence.get("failed") or evidence.get("location")
    external = any(s.startswith(EXTERNAL) for s in data["gaps"])
    limited = not data.get("tests") and not set(data["topics"]) - {"docs", "other"}
    intent = data["task"]["intent"]
    if stale:
        decision, verdict, reason, action = (
            "stale",
            "needs_work",
            "workspace_changed",
            "按最终改动重新验证。",
        )
    elif planning:
        decision, verdict, reason, action = (
            "plan",
            "not_applicable" if limited else "needs_work",
            "planned",
            "完成修改后运行检查。",
        )
    elif errors:
        decision, verdict, reason, action = (
            "repair",
            "needs_work",
            "violation" if defects else "regression",
            "修复后重新运行检查。",
        )
    elif data["gaps"]:
        decision, verdict = "incomplete", "blocked" if external else "needs_work"
        reason = (
            "assertion_changed"
            if weakened
            else "environment"
            if external
            else "missing_proof"
        )
        action = (
            "解决上述问题后重试。"
            if external
            else "恢复测试范围和断言后重试。"
            if weakened
            else "请重新运行相关测试。"
        )
    elif limited:
        decision, verdict, reason, action = (
            "checked",
            "not_applicable",
            "no_applicable_inputs",
            "未执行 Java 验证。",
        )
    elif "frontend" in data["topics"]:
        decision, verdict, reason, action = (
            "incomplete",
            "blocked",
            "frontend_review",
            "按项目已有工具核实前端行为。",
        )
        data["gaps"].append("前端行为未验证")
    else:
        decision, verdict, reason, action = (
            "checked",
            "ready",
            "verified",
            "已完成本次检查。",
        )
    if intent in tasks.READ_ONLY:
        verdict = "not_applicable"
    data.update(decision=decision, reason=reason, next=action)
    data["task"]["verdict"] = verdict
    return 0 if planning or decision == "checked" else 1 if decision == "repair" else 2


def verify(
    root,
    run=False,
    timeout=300,
    refresh=False,
    planning=False,
    *,
    task_id=None,
    intent=None,
    paths=(),
    expect=(),
    staged=False,
    focus=(),
):
    if staged and (task_id or intent or paths or expect or run or refresh):
        raise ValueError("--staged 只检查暂存内容，不执行构建或与任务选区混用")
    if not planning and intent == "develop" and not task_id:
        raise ValueError(
            "开发任务须在修改前用 plan --intent develop 建立范围。验证已有修改请直接用 verify。"
        )
    expected = requirements(expect)
    task = None
    if task_id:
        task = (
            tasks.bind(root, task_id, intent, paths, expected)
            if intent or paths or expected
            else tasks.read(root, task_id)
        )
    if task and task.get("closed"):
        raise ValueError("先前任务已结束，不能沿用其验证范围")
    snap = snapshot(root, task["base"] if task else None)
    if task is None and (intent or paths or expected):
        task = tasks.create(root, snap, intent or "verify", paths, expected)
    if staged:
        return assess_staged(root, snap, planning, focus)
    key = snap[0]
    data = assess(root, snap, task)
    plan = data["tests"]
    hints = data.pop("_paths", [])
    data["handbook"] = standards.selected(
        focus,
        paths=paths or hints,
        issues=data["issues"],
        matches=data.pop("_matches", ()),
        limit=2 if planning else 1,
    )
    if planning:
        return data, outcome(data, True)
    if task and task["intent"] in tasks.READ_ONLY:
        data["tests"] = None
        return data, outcome(data, False)
    errors = any(i["level"] == "error" for i in data["issues"])
    proof_at = None
    if plan and not errors and not data["gaps"]:
        if "missing" in plan:
            data["gaps"].append(plan["missing"])
        else:
            digest = build_key(root, snap, plan)
            cachefile = "run-" + ws.identity([digest, plan]) + ".json"
            with tasks.lock(root, "build", timeout):
                current = load(root, cachefile)
                if (
                    not refresh
                    and recent(current, digest)
                    and current.get("tests") == plan
                    and current.get("evidence", {}).get("passed")
                    and not current["evidence"].get("problems")
                ):
                    data["evidence"] = current["evidence"]
                    data["cached"] = True
                    proof_at = current["time"]
                elif not run:
                    data["gaps"].append(
                        "尚未运行当前版本的测试。确认项目可信后执行 warden verify --run"
                    )
                else:
                    if key != snapshot(root, task["base"] if task else None)[0]:
                        data["gaps"].append("等待构建期间输入已改变")
                        return data, outcome(data, False, True)
                    save(root, cachefile, {})
                    evidence = builds.execute(
                        root, plan, timeout, **({"refresh": True} if refresh else {})
                    )
                    data["evidence"] = evidence
                    data["gaps"].extend(evidence["problems"])
                    if (
                        evidence.get("passed")
                        and not evidence["problems"]
                        and key == snapshot(root, task["base"] if task else None)[0]
                    ):
                        proof_at = time.time()
                        save(
                            root,
                            cachefile,
                            {
                                "key": digest,
                                "tests": plan,
                                "time": proof_at,
                                "evidence": evidence,
                            },
                        )
    if key != snapshot(root, task["base"] if task else None)[0]:
        data["gaps"].append("验证期间输入发生变化，请重新检查")
        return data, outcome(data, False, True)
    code = outcome(data, False)
    if run or not plan or errors or data.get("cached") or (plan and "missing" in plan):
        tid = task["id"] if task else ""
        record = {
            "key": key,
            "time": proof_at if proof_at is not None else time.time(),
            "observed_at": time.time(),
            "decision": data["decision"],
            "verdict": data["task"]["verdict"],
            "external": data["task"]["verdict"] == "blocked",
            "reason": data["reason"],
            "task_id": tid,
            "generation": task.get("generation") if task else None,
        }
        with tasks.lock(root):
            if task and tasks.read(root, tid)["generation"] != task["generation"]:
                data["gaps"].append("任务范围发生变化，请重新检查")
                return data, outcome(data, False, True)
            if task and data["task"]["verdict"] == "ready":
                task["released"] = True
                save(root, "task-" + tid + ".json", task)
            save(root, "receipt-" + (tid or key) + ".json", record)
            save(root, "last.json", record)
    return data, code


def assess_staged(root, snap, planning, focus=()):
    key, base, _, errors, policy = snap
    staged = ws.index_view(root)
    originals = ws.previous_many(root, base, staged)
    profile = policy.get("profile", edition.PROFILE)
    data = {
        "schema": 2,
        "profile": profile,
        "guidance": PROFILES[profile],
        "snapshot": key[:12],
        "files": len(staged),
        "topics": sorted({ws.kind(n) for n in staged}),
        "issues": [],
        "gaps": list(errors),
        "review": ["仅检查暂存内容。工作区测试结果不会作为暂存区的证明。"],
        "task": {"intent": "verify", "id": None},
        "scope": "index",
        "tests": None,
        "coverage": [],
    }
    applied = set()
    matches = {}
    targets = []
    registry.scoped_contracts(policy)
    for name, content in staged.items():
        old = originals.get(name, "")
        local = registry.scoped_contracts(policy, name)
        if ws.kind(name) not in ("docs", "other"):
            targets.append(name)
            matches.update(dict.fromkeys(standards.cues(old, content)))
            if local:
                obligations, gaps = registry.obligations(local, name, old, content)
                applied.update(obligations)
                data["gaps"].extend(name + " · " + gap for gap in gaps)
        for issue in findings(name, old, content, profile, local):
            if issue["id"] in standards.REFERENCES:
                issue["ref"] = standards.REFERENCES[issue["id"]]
            if issue["id"] in edition.BLOCK | set(policy.get("block", [])):
                issue["level"] = "error"
            data["issues"].append(issue)
    data["coverage"] = [
        {"id": k, "status": "static" if k not in ("other", "docs") else "uncovered"}
        for k in data["topics"]
    ]
    for contract in sorted(applied):
        cases = requirements(policy.get("proofs", {}).get(contract, []))
        data["coverage"].append(
            {
                "id": "contract:" + contract,
                "status": "required" if cases else "review",
                "cases": cases,
            }
        )
        data["review"].append(registry.CONTRACTS[contract]["review"])
    data["handbook"] = standards.selected(
        focus,
        targets,
        data["issues"],
        matches,
        limit=2 if planning else 1,
    )
    if set(data["topics"]) - {"other", "docs"}:
        data["gaps"].append("仅检查暂存内容，尚未运行测试。")
    return data, outcome(data, planning, stale=snapshot(root)[0] != key)
