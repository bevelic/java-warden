"""Rule metadata and explicit per-module contracts. Never execute policy content."""

import ast
from functools import lru_cache
from pathlib import Path, PurePosixPath

import standards

# These choices describe project behavior. None is selected by installation.
CONTRACTS = {
    "audit_time_fields": {
        "title": "审计时间字段",
        "choices": ["gmt", "time", "at", "existing"],
        "review": "核对旧表、映射、迁移及新建表列名",
    },
    "range_field_names": {
        "title": "范围参数拼法",
        "choices": ["prefix", "suffix", "existing"],
        "review": "按已发布请求和客户端确定 min/max 的位置与包含边界",
    },
    "single_lookup": {
        "title": "单对象缺失语义",
        "choices": [
            "get_required_find_optional",
            "query_by_id_required_nullable_explicit",
            "query_nullable",
            "existing",
        ],
        "review": "分别验证存在与缺失。按项目区分必有、允许空值与显式标注可空，保留调用方契约",
    },
    "query_service": {
        "title": "查询服务角色",
        "choices": ["domain_query", "query", "existing"],
        "review": "按模块职责和依赖关系确认读服务角色",
    },
    "query_parameters": {
        "title": "查询条件封装",
        "choices": ["query_object", "scalar_allowed", "existing"],
        "review": "确认单条件标量是否例外，保留接口兼容",
    },
    "entity_boundary": {
        "title": "实体暴露边界",
        "choices": ["internal_only", "dto_only", "existing"],
        "review": "区分模块内部、跨模块及前端响应，验证允许字段",
    },
    "null_update": {
        "title": "空值写入",
        "choices": ["presence_aware", "explicit_null", "ignore_null", "existing"],
        "review": "区分未传、显式置空与非空赋值，核实 ORM 重载及数据库最终值",
    },
    "enum_and_test_names": {
        "title": "枚举编码与测试发现",
        "choices": ["confirmed", "existing"],
        "review": "保留已持久化编码，独立验证 Test/Tests 的真实发现",
    },
    "internal_trigger": {
        "title": "任务触发权限",
        "choices": ["authenticated", "signed", "project_defined"],
        "review": "按副作用和调用方验证身份、权限、拒绝与重放",
    },
    "exception_logging": {
        "title": "异常日志脱敏",
        "choices": ["sanitized", "project_defined"],
        "review": "用合成标记验证参数、异常原因链和最终渲染",
    },
    "protected_branches": {
        "title": "保护分支",
        "choices": ["pull_request", "project_defined"],
        "review": "遵循实际目标仓库保护与审批，不从文档取得提交授权",
    },
    "change_size": {
        "title": "提交规模",
        "choices": ["review_scope", "project_defined"],
        "review": "按需求与可审阅性拆分，不设置统一文件数硬阈值",
    },
    "history_rewrite": {
        "title": "历史重写",
        "choices": ["explicit_approval"],
        "review": "只有明确授权才清理历史，项目策略不产生额外权限",
    },
}


def validate_contracts(mapping):
    """Reject unknown choices. Return a normalized copy without changing policy."""
    if not isinstance(mapping, dict):
        raise TypeError("项目契约必须为对象")
    result = {}
    for key, value in mapping.items():
        if (
            key not in CONTRACTS
            or not isinstance(value, str)
            or value not in CONTRACTS[key]["choices"]
        ):
            raise ValueError("未知项目契约或选项 " + str(key))
        result[key] = value
    return result


def scoped_contracts(policy, path=""):
    """Module paths are literal prefixes, applied from shortest to longest."""
    result = validate_contracts(policy.get("contracts", {}))
    modules = policy.get("modules", [])
    if not isinstance(modules, list):
        raise TypeError("模块契约必须为列表")
    entries = []
    for item in modules:
        if not isinstance(item, dict) or set(item) - {"path", "contracts"}:
            raise ValueError("模块契约格式错误")
        prefix = item.get("path")
        if not isinstance(prefix, str) or not prefix or "\\" in prefix:
            raise ValueError("模块路径必须为相对目录")
        p = PurePosixPath(prefix)
        if p.is_absolute() or ".." in p.parts or any(c in prefix for c in "*?[]"):
            raise ValueError("模块路径必须为无通配符的相对目录")
        entries.append(
            (str(p).rstrip("/"), validate_contracts(item.get("contracts", {})))
        )
    target = PurePosixPath(path).as_posix()
    for prefix, values in sorted(entries, key=lambda x: len(PurePosixPath(x[0]).parts)):
        if prefix == "." or target == prefix or target.startswith(prefix + "/"):
            result.update(values)
    return result


@lru_cache(maxsize=1)
def _metadata():
    """Read constant detector metadata from the same installed runtime files."""
    result = {}
    for name in ("checks.py", "standards.py", "edition.py"):
        source = Path(__file__).with_name(name)
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            if node.func.id not in ("scan", "matches", "emit") or len(node.args) < 3:
                continue
            key, _, message = node.args[:3]
            if (
                not isinstance(key, ast.Constant)
                or not isinstance(key.value, str)
                or not isinstance(message, ast.Constant)
                or not isinstance(message.value, str)
            ):
                continue
            value = key.value
            if name == "edition.py" and node.func.id == "scan":
                import edition

                value = next(
                    (rule for rule in edition.RULES if rule.endswith("." + value)),
                    value,
                )
            result[value] = message.value
    for key, row in {**standards.JAVA, **standards.FIELDS, **standards.SQL}.items():
        result[key] = row[2]
    result.update(
        {
            "FRONTEND.GUARD_REMOVED": "静态检查或提交前质量检查入口被移除，需核对等效替代",
            "TEST.ASSERTION_REMOVED": "原验证断言减少，须恢复或证明等效覆盖",
            "TEST.EXPECTATION_CHANGED": "原断言预期或表达式改变，须独立确认新预期与旧契约",
            "TEST.SELECTION_WEAKENED": "测试发现、停用或失败处理改变，须确认必要测试实际执行",
        }
    )
    return result


def rule(identifier):
    """Return useful local detail for every active rule; unknown IDs stay explicit."""
    import checks

    if identifier not in checks.RULES:
        raise ValueError("未知规则 " + str(identifier))
    ref = standards.REFERENCES.get(identifier)
    clause = (
        next((item for item in standards.reviews() if item["ref"] == ref), None)
        if ref
        else None
    )
    reason = (
        _metadata().get(identifier)
        or (clause or {}).get("review")
        or "核对项目实际契约及相关行为，该检测仅提供局部线索"
    )
    family = identifier.split(".")[0]
    guides = [
        row for row in standards.guides(identifier) if identifier in row["signals"]
    ]
    return {
        "id": identifier,
        "guides": [row["ref"] for row in guides],
        "reason": reason,
        "review": (clause or {}).get("review", reason),
        "ref": ref,
        "strength": (clause or {}).get("strength", "项目约定"),
        "applies": "适用于受影响的 "
        + {
            "JAVA": "Java 代码",
            "BUILD": "构建配置",
            "TEST": "测试与发现配置",
            "DB": "数据库变更",
            "FRONTEND": "前端脚本",
            "MYBATIS": "MyBatis 映射",
            "CONFIG": "应用配置",
        }.get(family, "项目文件"),
        "evidence": "静态信号。须结合适用条件、最终代码和行为验证，未命中不代表合规",
        "fix": "按本条原因修复本次引入的问题，保留既有行为与用户改动，禁止降低检查要求",
        "validate": guides[0]["validate"]
        if guides
        else "选择能区分原错误与修复结果的最小回归。涉及权限、数据或日志时检查最终效果",
        "expires": "文件、规则版本、项目契约、构建输入或目标行为变化后重新验证",
    }


def obligations(settings, path, before, after):
    """Report provable contradictions separately from domain review obligations."""
    import re
    from collections import Counter

    from checks import _mask

    old, new = _mask(before), _mask(after)
    added = "\n".join(
        (Counter(new.splitlines()) - Counter(old.splitlines())).elements()
    )
    kinds = set()
    gaps = []

    def tables(sql):
        return Counter(
            re.findall(r"(?i)\bcreate\s+table\b[^;]*", standards.sql_mask(sql))
        )

    created = tables(after) - tables(before) if path.endswith(".sql") else {}
    if created:
        kinds.add("audit_time_fields")
        convention = settings.get("audit_time_fields")
        groups = standards.AUDIT_FIELDS
        if convention in groups:
            others = set().union(*groups.values()) - groups[convention]
            if any(standards.table_columns(table) & others for table in created):
                gaps.append("审计时间字段与所选项目契约 " + convention + " 冲突")
    if path.endswith((".java", ".kt")):
        if "Query" in path or "Request" in path:
            kinds.add("range_field_names")
            choice = settings.get("range_field_names")
            wrong = {"prefix": r"\w+(?:Min|Max)", "suffix": r"(?:min|max)[A-Z]\w+"}
            if choice in wrong and re.search(
                r"\b(?:private|public|protected)\s+[\w.<>]+\s+"
                + wrong[choice]
                + r"\s*;",
                added,
            ):
                gaps.append("范围字段拼法与所选项目契约 " + choice + " 冲突")

        # Compare declarations, not call sites such as log.info(order.getStatus()).
        def queries(text):
            return Counter(
                (" ".join(m[1].split()), " ".join((m[2] or "").split()))
                for m in re.finditer(
                    r"\b(?!(?:return|throw|new|yield)\b)(?:[\w.]+(?:<[^;{}()]+>)?|fun)\s+"
                    r"((?:get|query|find)[A-Z]\w*\s*\([^;{}()]*\))"
                    r"(?:\s+throws\s+[\w., ]+)?\s*(?:;|\{([^{}]*)\}|\{)",
                    text,
                )
            )

        previous, current = queries(old), queries(new)
        changed = current - previous
        if changed:
            kinds.update(("single_lookup", "query_parameters", "query_service"))

        def returns_null(records):
            return Counter(
                signature
                for signature, body in records.elements()
                if signature.startswith("get")
                and re.search(r"\breturn\s+null\s*;", body)
            )

        if (
            "Service" in path
            and settings.get("single_lookup") == "get_required_find_optional"
            and returns_null(current) - returns_null(previous)
        ):
            gaps.append("已约定 get 必有，新增实现直接返回空值")
        if re.search(r"\b(?:update|insert|save)\w*\s*\(", added):
            kinds.add("null_update")
        if re.search(r"\b(?:enum|Test|ParameterizedTest)\b", added):
            kinds.add("enum_and_test_names")
        if re.search(r"\b(?:log|logger)\s*\.|catch\s*\(", added):
            kinds.add("exception_logging")
        if re.search(
            r"Controller|@(?:Get|Post|Request|Put|Delete)Mapping", path + " " + added
        ):
            kinds.update(("internal_trigger", "entity_boundary"))
    return sorted(kinds & settings.keys()), gaps
