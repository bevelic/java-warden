"""Task-scoped local evidence. No model requests or automatic edits."""

import json
import os
import re
import time
from collections import Counter
from pathlib import Path

import adapters
import builds
import checks
import edition
import standards
import workspace as ws

PROFILES = {
    "general": "沿用项目契约，核对输入、异常、日志及关键回归。",
    "layered": "区分场景、领域读写、基础访问。确认单对象缺失语义与查询边界，禁止跨越持久层。",
    "modular": "核对模块依赖、边界 DTO、枚举编码、映射和测试模块。写入区分省略、显式空和数据库默认值。",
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


def load(root, file):
    path = adapters.state_dir(root) / file
    if not path.exists():
        return {}
    if path.is_symlink():
        raise ValueError("拒绝读取链接状态")
    value = json.loads(path.read_bytes())
    if not isinstance(value, dict):
        raise TypeError("本地状态格式异常")
    return value


def save(root, file, data):
    directory = adapters.state_dir(root)
    if directory.is_symlink():
        raise ValueError("拒绝写入链接状态")
    adapters._atomic(directory / file, json.dumps(data, ensure_ascii=True).encode())


def snapshot(root):
    base, files, errors = ws.scope(root)
    profile = load(root, "policy.json")
    managed = adapters._load(root) or {}
    for name, entry in managed.get("files", {}).items():
        token = files.get(name)
        if isinstance(token, list) and token[0] == entry["sha256"]:
            del files[name]
    runtime = {
        p.name: ws.digest(p.read_bytes()) for p in Path(__file__).parent.glob("*.py")
    }
    env = {
        k: os.getenv(k)
        for k in (
            "JAVA_HOME",
            "MAVEN_OPTS",
            "GRADLE_USER_HOME",
            "PATH",
            "JAVA_TOOL_OPTIONS",
        )
    }
    key = ws.identity([base, files, profile, runtime, env, errors])
    return key, base, files, errors, profile


def recent(record, key):
    return record.get("key") == key and 0 <= time.time() - record.get("time", 0) < 300


def findings(path, old, new, profile):
    """Subtract only identical findings on identical lines, with multiplicity."""

    def keys(text):
        lines = text.splitlines()
        for issue in checks.check(path, text, profile):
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


def assess(root, snap):
    key, base, files, errors, policy = snap
    profile = policy.get("profile", edition.PROFILE)
    if profile not in PROFILES:
        raise ValueError("未知项目策略")
    result = {
        "profile": profile,
        "guidance": PROFILES[profile],
        "snapshot": key[:12],
        "files": len(files),
        "issues": [],
        "gaps": list(errors),
        "review": [],
    }
    risky = False
    kinds = {ws.kind(name) for name in files}
    blocked = edition.BLOCK | set(policy.get("block", []))
    for name, token in files.items():
        if token == "unsupported" or ws.kind(name) == "docs":
            continue
        if ws.kind(name) == "other":
            result["review"].append("含未覆盖文件，核实其影响")
            continue
        try:
            new = ws.read_text(root, name)
        except (UnicodeError, ValueError):
            result["gaps"].append("无法读取 " + name)
            continue
        old = ws.previous(root, base, name)
        if token == "removed" and ws.kind(name) == "test":
            result["gaps"].append("测试被删除，需证明替代覆盖")
        if token == "removed" or sensitive_change(name, old, new):
            risky = True
        for finding in findings(name, old, new, profile):
            if finding["id"] in blocked:
                finding["level"] = "error"
            if finding["id"] in GUARDS:
                result["review"].append("核实测试或数据兼容性未被削弱")
            if finding["id"] in standards.REFERENCES:
                finding["ref"] = standards.REFERENCES[finding["id"]]
            result["issues"].append(finding)
    if "frontend" in kinds:
        result["review"].append(
            "前端仅静态提示，另核对工程 lint、类型与接口契约，不可据此宣称前端已验收"
        )
    if kinds & {"java", "test"} and not errors:
        result["review"].append("确认真实改动行为有对应断言，不以无关用例通过替代。")
    if "database" in kinds:
        result["review"].append("核对目标数据库、默认值、唯一范围与兼容窗口")
    if risky:
        result["review"].append("核对访问边界、拒绝路径、现有调用方与回归范围")
    if kinds == {"docs"}:
        result["review"].append("仅文档，检查链接和示例，无需启动 JVM")
    result["topics"] = sorted(kinds)
    result["review"] = list(dict.fromkeys(result["review"]))
    result["tests"] = builds.build_plan(root, files, risky, policy.get("require", []))
    return result


def verify(root, run=False, timeout=300, refresh=False, planning=False):
    snap = snapshot(root)
    key = snap[0]
    data = assess(root, snap)
    plan = data["tests"]
    current = load(root, "last.json") if not planning else {}
    errors = any(i["level"] == "error" for i in data["issues"])
    if planning:
        return {"decision": "plan", **data}, 0
    if plan and not errors:
        if "missing" in plan:
            data["gaps"].append(plan["missing"])
        elif (
            not refresh
            and recent(current, key)
            and current.get("tests") == plan
            and current.get("evidence", {}).get("passed")
            and not current["evidence"].get("problems")
        ):
            data["evidence"] = current["evidence"]
            data["cached"] = True
        elif not run:
            data["gaps"].append("缺少当前构建证据，可信工程可执行 verify --run")
        else:
            evidence = builds.execute(root, plan, timeout)
            data["evidence"] = evidence
            data["gaps"].extend(evidence["problems"])
            errors = bool(evidence.get("failed") or evidence.get("location"))
    if key != snapshot(root)[0]:
        data["decision"] = "stale"
        data["gaps"].append("验证期间输入发生变化，请重新检查")
        return data, 2
    data["decision"] = (
        "repair" if errors else "incomplete" if data["gaps"] else "checked"
    )
    if data.get("cached"):
        return data, 2 if data["gaps"] else 0
    if run or not plan or errors:
        external = bool(plan and "missing" in plan) or any(
            problem.startswith(
                (
                    "缺少构建工具",
                    "工程包装器没有执行权限",
                    "本地验证超时",
                    "构建依赖无法解析",
                )
            )
            for problem in data.get("evidence", {}).get("problems", [])
        )
        save(
            root,
            "last.json",
            {
                "key": key,
                "time": time.time(),
                "tests": plan,
                "external": external,
                "decision": data["decision"],
                "evidence": data.get("evidence", {}),
            },
        )
    return data, 1 if errors else 2 if data["gaps"] else 0
