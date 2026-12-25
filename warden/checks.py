"""Local, dependency-free checks. Heuristics are warnings, never semantic proofs."""

import re
import xml.etree.ElementTree as ET
from bisect import bisect_right
from pathlib import PurePath

import edition
import standards

RULES = (
    edition.RULES
    | standards.RULES
    | {
        "JAVA.API.ENTITY_BINDING",
        "JAVA.DATA.REQUEST_SORT",
        "JAVA.EXCEPTION.RETURN_FINALLY",
        "JAVA.TRANSACTION.PRIVATE",
        "BUILD.INVALID_POM",
        "BUILD.TEST_BYPASS",
        "DB.DESTRUCTIVE_MIGRATION",
        "DB.REQUIRED_COLUMN_DEFAULT",
        "FRONTEND.DEBUGGER",
        "FRONTEND.GUARD_REMOVED",
        "FRONTEND.EXPLICIT_ANY",
        "FRONTEND.TYPE_SUPPRESSION",
        "JAVA.API.NULL_OPTIONAL",
        "JAVA.ARCH.PERSISTENCE_BOUNDARY",
        "JAVA.ARCH.READ_WRITE_DEPENDENCY",
        "JAVA.ARCH.SERVICE_ROLE",
        "JAVA.CONCURRENCY.EXECUTORS",
        "JAVA.CONCURRENCY.RAW_THREAD",
        "JAVA.EXCEPTION.EMPTY_CATCH",
        "JAVA.EXCEPTION.PRINT_STACK",
        "JAVA.LOG.CONCATENATION",
        "JAVA.LOG.DIRECT_SECRET",
        "JAVA.LOG.FLUENT_SECRET",
        "JAVA.LOG.SENSITIVE_ARGUMENT",
        "JAVA.LOG.STANDARD_OUTPUT",
        "JAVA.MODEL.ENUM_FIELD",
        "JAVA.ORM.BATCH",
        "JAVA.ORM.EXPLICIT_NULL",
        "JAVA.ORM.LAMBDA_QUERY",
        "JAVA.ORM.RAW_EXPRESSION",
        "JAVA.QUERY.COLLECTION_GET",
        "JAVA.QUERY.GET_OPTIONAL",
        "TEST.CLASS_SUFFIX",
        "TEST.DISABLED",
        "TEST.ASSERTION_REMOVED",
        "TEST.EXPECTATION_CHANGED",
        "TEST.SELECTION_WEAKENED",
    }
)


def _mask(text, strings=True):
    """Blank comments and optionally literals without changing positions or lines."""
    pattern = r'//[^\n]*|/\*[\s\S]*?\*/|"""[\s\S]*?"""|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|`(?:\\.|[^`\\])*`'

    def replace(m):
        token = m.group()
        if not strings and not token.startswith(("//", "/*")):
            return token
        return "".join("\n" if c == "\n" else " " for c in token)

    return re.sub(pattern, replace, text)


def check(path, content, profile="general", contracts=None):
    """Return findings. Profiles are general, layered, modular. Unknowns fail explicitly."""
    if profile not in ("general", "layered", "modular"):
        raise ValueError("unknown profile")
    if not isinstance(content, str):
        raise TypeError("content must be text")
    contracts = contracts or {}
    suffix = PurePath(path).suffix.lower()
    code = _mask(content)
    findings = []
    breaks = [m.start() for m in re.finditer("\n", content)]

    def emit(rule, offset, message, level="warn"):
        findings.append(
            {
                "id": rule,
                "line": bisect_right(breaks, offset - 1) + 1,
                "level": level,
                "message": message,
            }
        )

    def matches(rule, expression, message, source=None, flags=0, level="warn"):
        for m in re.finditer(expression, code if source is None else source, flags):
            emit(rule, m.start(), message, level)

    if edition.PROTECTED:
        args = path, content, code, _mask(content, strings=False), emit
        if hasattr(edition, "inspect_scoped"):
            edition.inspect_scoped(*args, contracts)
        else:
            edition.inspect(*args)
    if suffix in (".java", ".kt", ".kts"):
        if suffix == ".java":
            standards.java(
                str(path), content, code, _mask(content, strings=False), emit
            )
        matches(
            "JAVA.API.ENTITY_BINDING",
            r"@RequestBody(?:\s*\([^)]*\))?\s+(?:@Valid\s+)?[\w.]+(?:Entity|DO)\s+\w+",
            "请求体直接绑定实体，请核实允许写入的字段和受保护属性，必要时使用独立请求对象",
        )
        matches(
            "JAVA.DATA.REQUEST_SORT",
            r"\.\s*(?:orderBy|orderByAsc|orderByDesc)\s*\(\s*(?:req|request|query|dto)\s*\.\s*get\w*\(",
            "排序条件直接取自请求，请确认按服务端允许字段映射，并限制排序方向",
        )
        matches(
            "JAVA.EXCEPTION.RETURN_FINALLY",
            r"\bfinally\s*\{[^{}]*?\breturn\b",
            "finally 中返回可能覆盖原有结果或异常，保留异常传播与资源清理语义",
        )
        matches(
            "JAVA.TRANSACTION.PRIVATE",
            r"@Transactional(?:\s*\([^)]*\))?\s+private\b",
            "私有方法上的事务声明在代理模式下可能无效，请核对实际织入方式与回滚行为",
        )
        matches(
            "JAVA.LOG.FLUENT_SECRET",
            r"\b(?:log|logger|LOGGER|LOG)\s*\.\s*at(?:Info|Error|Debug|Trace|Warn)\s*\(\s*\)[^;{}]{0,600}\b(?:password|accessToken|refreshToken|secret|authorization)\b",
            "链式日志含敏感值，请核对参数、键值及异常原因链的最终输出",
        )
        matches(
            "JAVA.LOG.DIRECT_SECRET",
            r"\b(?:log|logger|LOGGER|LOG)\s*\.\s*(?:error|info|warn|debug|trace)\s*\([^;{}]{0,500}?,\s*(?:password|accessToken|refreshToken|secret)\s*(?=[,)])",
            "禁止直接记录凭据变量，请移除并用非敏感定位字段替代",
            level="error",
        )
        matches(
            "JAVA.ORM.RAW_EXPRESSION",
            r"\.setRaw\s*\(",
            "确认原生表达式只来自受控常量，不拼接请求输入，核对审计列更新",
        )
        matches(
            "JAVA.ORM.EXPLICIT_NULL",
            r"\bUpdateEntity\s*\.\s*of\s*\(",
            "按 setter 是否调用区分未传值与显式置空，验证真实行值",
        )
        matches(
            "JAVA.ORM.BATCH",
            r"\.insertBatch\s*\(",
            "验证首条与后续记录的字段差异，检查最终行值和数据库默认值",
        )
        matches(
            "JAVA.CONCURRENCY.EXECUTORS",
            r"\bExecutors\s*\.\s*new(?:FixedThreadPool|CachedThreadPool|ScheduledThreadPool|SingleThreadExecutor|SingleThreadScheduledExecutor)\s*\(",
            "线程池工厂可能使用无界队列或线程数，请核对容量并采用有界资源配置",
        )
        matches(
            "JAVA.CONCURRENCY.RAW_THREAD",
            r"\bnew\s+Thread\s*\(",
            "直接创建线程，请确认生命周期并优先复用项目受控执行器",
        )
        matches(
            "JAVA.EXCEPTION.EMPTY_CATCH",
            r"\bcatch\s*\([^)]*\)\s*\{\s*\}",
            "异常分支没有可观察处理，请记录必要上下文、恢复或继续传播",
        )
        matches(
            "JAVA.EXCEPTION.PRINT_STACK",
            r"\b\w+\s*\.\s*printStackTrace\s*\(",
            "直接输出异常堆栈，请使用项目日志与脱敏机制",
        )
        matches(
            "JAVA.LOG.STANDARD_OUTPUT",
            r"\bSystem\s*\.\s*(?:out|err)\s*\.\s*print(?:ln|f)?\s*\(",
            "直接写标准输出，请确认用途并优先使用项目结构化日志",
        )
        matches(
            "JAVA.API.NULL_OPTIONAL",
            r"\bOptional\s*<[^;{}]+>\s+\w+\s*\([^)]*\)\s*\{[^{}]*?\breturn\s+null\s*;",
            "Optional 返回路径使用 null，请返回空包装或明确的业务异常",
        )
        # Inspect literal-bearing, comment-free logger calls only. A bounded parenthesis
        # scanner handles nested arguments and ignores literal parentheses.
        for m in re.finditer(
            r"\b(?:log|logger|LOGGER|LOG)\s*\.\s*(?:trace|debug|info|warn|error)\s*\(",
            code,
        ):
            end = _close_paren(code, m.end() - 1)
            if end is None:
                continue
            args = code[m.end() : end]
            if not any(
                i["id"] == "JAVA.LOG.DIRECT_SECRET"
                and i["line"] == content.count("\n", 0, m.start()) + 1
                for i in findings
            ) and re.search(
                r"\b(?:password|passwd|secret|accessToken|refreshToken|authorization|creditCard|cardNumber)\b",
                args,
                re.IGNORECASE,
            ):
                emit(
                    "JAVA.LOG.SENSITIVE_ARGUMENT",
                    m.start(),
                    "日志实参包含疑似敏感字段，请移除或经确认的脱敏函数处理，并验证最终输出",
                )
            if re.search(r"[+]\s*\w", args):
                emit(
                    "JAVA.LOG.CONCATENATION",
                    m.start(),
                    "日志参数出现拼接，请优先使用占位符并检查是否包含敏感值",
                )
        if (
            profile == "layered"
            and contracts.get("single_lookup") in (None, "get_required_find_optional")
            and (
                re.search(r"\b(?:interface|class)\s+\w+Service(?:Impl)?\b", code)
                or not re.search(r"\b(?:class|interface|record)\b", code)
            )
        ):
            matches(
                "JAVA.QUERY.GET_OPTIONAL",
                r"\bOptional\s*<[^;{}]+>\s+get\w*\s*\(",
                "当前查询约定将 get 用于必然存在对象，请核对缺失语义并选择匹配的命名与返回类型",
            )
            matches(
                "JAVA.QUERY.COLLECTION_GET",
                r"\b(?:List|Set|Collection|Page)\s*<[^;{}]+>\s+(?:get|find)\w*\s*\(",
                "当前查询约定将集合读取归为条件查询，请核对角色后采用项目查询动词",
            )
        if profile == "layered":
            roles = list(re.finditer(r"\b(?:class|interface)\s+(\w+)\b", code))
            for i, m in enumerate(roles):
                name = m.group(1).removesuffix("Impl")
                stop = roles[i + 1].start() if i + 1 < len(roles) else len(code)
                body = code[m.end() : stop]
                if name.endswith(("Manager", "Facade", "BizService")):
                    emit(
                        "JAVA.ARCH.SERVICE_ROLE",
                        m.start(),
                        "当前分层模式限制服务角色，请按职责选择基础、领域读写或用例服务",
                    )
                role = contracts.get("query_service")
                is_query = standards.is_query_service(name, role)
                is_write = name.endswith("DomainService")
                is_app = name.endswith("ApplicationService")
                if role == "existing":
                    forbidden = r"(?!)"
                elif is_query:
                    forbidden = r"\b\w+DomainService\b"
                elif is_write:
                    forbidden = (
                        r"\b\w+QueryService\b"
                        if role == "query"
                        else r"\b\w+DomainQueryService\b"
                    )
                else:
                    forbidden = r"(?!)"
                for n in re.finditer(forbidden, body):
                    emit(
                        "JAVA.ARCH.READ_WRITE_DEPENDENCY",
                        m.end() + n.start(),
                        "领域读写服务出现相互依赖，请通过用例编排或基础访问能力协调",
                    )
                if is_query or is_write or is_app:
                    for n in re.finditer(
                        r"\b(\w+(?:Repository|Mapper))\s+\w+\s*[;,)]", body
                    ):
                        if _conversion_mapper(n[1], code):
                            continue
                        emit(
                            "JAVA.ARCH.PERSISTENCE_BOUNDARY",
                            m.end() + n.start(),
                            "高层服务直接声明持久化依赖，请通过项目基础服务访问",
                        )
        if profile == "modular" or edition.PROTECTED:
            if PurePath(path).stem.endswith("Tests") and re.search(r"@Test\b", code):
                emit(
                    "TEST.CLASS_SUFFIX",
                    0,
                    "核对当前工程是否要求 Test 单数后缀及同包发现规则",
                )
            matches(
                "JAVA.MODEL.ENUM_FIELD",
                r"@EnumValue\s+(?:private|public|protected)\s+(?:final\s+)?\w+\s+(?!code\b)\w+\s*;",
                "核对持久化枚举值字段是否应标注在 code 上，不擅自改变存量编码",
            )
            matches(
                "JAVA.ORM.LAMBDA_QUERY",
                r"\bnew\s+LambdaQueryWrapper\s*(?:<[^>]*>)?\s*\(",
                "当前持久层约定使用生成的字段引用，请核对框架版本并替换查询构造方式",
            )
        for m in re.finditer(r"@(?:Disabled|Ignore)\b", code):
            emit(
                "TEST.DISABLED",
                m.start(),
                "发现被停用的测试，请确认本次必需用例实际执行，不能以跳过结果作为证据",
            )
    if suffix == ".vue":
        # Keep original positions while excluding templates and styles.
        pieces = list(code)
        spans = [
            m.span(1)
            for m in re.finditer(
                r"<script\b[^>]*>([\s\S]*?)</script\s*>", content, re.IGNORECASE
            )
        ]
        for index, char in enumerate(pieces):
            if not any(start <= index < end for start, end in spans):
                pieces[index] = "\n" if char == "\n" else " "
        code = "".join(pieces)
    if suffix in (".ts", ".tsx", ".js", ".jsx", ".vue"):
        matches(
            "FRONTEND.DEBUGGER",
            r"\bdebugger\s*;",
            "移除调试断点并复验相关行为",
            level="error",
        )
        if suffix in (".ts", ".tsx", ".vue"):
            matches(
                "FRONTEND.EXPLICIT_ANY",
                r"(?::|\bas)\s*any\b",
                "显式 any 缺少类型约束，请使用实际类型、unknown 与收窄或项目批准的例外",
            )
        matches(
            "FRONTEND.TYPE_SUPPRESSION",
            r"(?m)^\s*//\s*@ts-(?:ignore|nocheck)\b",
            "类型检查被抑制，请修正类型或说明必要且有期限的例外",
            source=content,
        )
    if suffix == ".sql":
        sql = standards.sql_mask(content)
        standards.sql(sql, emit)
        matches(
            "DB.DESTRUCTIVE_MIGRATION",
            r"\b(?:DROP\s+(?:TABLE|COLUMN)|TRUNCATE\s+TABLE)\b",
            "迁移包含破坏性操作，请确认兼容窗口、数据保留与回退验证",
            source=sql,
            flags=re.IGNORECASE,
        )
        for match in re.finditer(
            r"(?i)\bADD\s+(?:COLUMN\s+)?(?!CONSTRAINT\b|INDEX\b|KEY\b)((?:[^,;()]|\([^()]*\))*)",
            sql,
        ):
            if re.search(r"\bNOT\s+NULL\b", match[1], re.IGNORECASE) and not re.search(
                r"\bDEFAULT\b", match[1], re.IGNORECASE
            ):
                emit(
                    "DB.REQUIRED_COLUMN_DEFAULT",
                    match.start(),
                    "新增必填列请核对默认值和存量回填，避免旧数据或旧版本写入失败",
                )
    if suffix == ".xml":
        standards.mapper(content, emit)
    if suffix in (".properties", ".yaml", ".yml"):
        for m in re.finditer(
            r"(?im)^[ \t]*[\w.-]*password[ \t]*[:=][ \t]*([^#\n]+)", content
        ):
            value = m[1].strip().strip(chr(34) + chr(39))
            if (
                value
                and not value.startswith(("$" + "{", "ENC(", "{{", "*", "!", "|", ">"))
                and value not in ("null", "~")
            ):
                emit(
                    "CONFIG.PLAIN_PASSWORD",
                    m.start(),
                    "疑似在配置中直接填写密码，请核实凭据来源与安全存储，避免在输出中复述",
                )
    if PurePath(path).name == "pom.xml":
        try:
            root = ET.fromstring(content)
        except ET.ParseError:
            emit(
                "BUILD.INVALID_POM",
                0,
                "POM XML 无法解析，请先修复结构再运行构建验证",
                "error",
            )
        else:
            standards.pom(root, content, emit)
            for element in root.iter():
                local = element.tag.rsplit("}", 1)[-1]
                if (
                    local in ("skipTests", "maven.test.skip", "testFailureIgnore")
                    and (element.text or "").strip().lower() == "true"
                ):
                    emit(
                        "BUILD.TEST_BYPASS",
                        _xml_offset(content, local),
                        "构建配置允许跳过或忽略测试，请确认本次验收实际执行且失败会被报告",
                    )
    return sorted(findings, key=lambda x: (x["line"], x["id"]))


def _close_paren(code, start):
    depth = 0
    for i in range(start, len(code)):
        if code[i] == "(":
            depth += 1
        elif code[i] == ")":
            depth -= 1
            if depth == 0:
                return i
    return None


def _xml_offset(content, name):
    m = re.search(r"<(?:\w+:)?" + re.escape(name) + r"\b", content)
    return m.start() if m else 0


def _conversion_mapper(name, code):
    """Only positively identified conversion namespaces avoid persistence hints."""
    imports = re.findall(r"\bimport\s+([\w.]+)\s*;", code)
    return any(
        value.rsplit(".", 1)[-1] == name
        and re.search(
            r"(?:^|\.)(?:mapping|transform|converter|conversion|mapstruct)(?:\.|$)",
            value,
            re.IGNORECASE,
        )
        for value in imports
    )


def _assertions(text):
    """A bounded syntactic comparison. Unknown helper semantics stay unproven."""
    code = _mask(text)
    literal = _mask(text, strings=False)
    result = []
    for m in re.finditer(r"\b(assert\w*|verify|expect|fail|should\w*)\s*\(", code):
        end = _close_paren(code, m.end() - 1)
        if end is None:
            continue
        raw = literal[m.end() : end]
        name = m[1]
        if name in ("assertThat", "expect", "verify"):
            # Fluent terminal operations are part of the assertion, not just
            # the asserted receiver. Keep literal expected values intact.
            terminal = literal.find(";", end)
            if terminal >= 0:
                raw += literal[end + 1 : terminal]
        args = re.sub(
            r'"(?:\\.|[^"\\])*"|\s+',
            lambda token: token[0] if token[0].startswith(chr(34)) else "",
            raw,
        )
        # Known equivalent JUnit forms. No arbitrary helper is assumed equivalent.
        if name == "assertEquals" and args.startswith("true,"):
            name, args = "assertTrue", args[5:]
        elif name == "assertEquals" and args.startswith("false,"):
            name, args = "assertFalse", args[6:]
        result.append((name, args))
    return result


def regressions(path, old, new):
    """Compare verification strength with the task baseline, using no executable input."""
    if old == new or not old:
        return []
    findings = []

    def emit(key, message):
        findings.append({"id": key, "line": 1, "level": "error", "message": message})

    suffix = PurePath(path).suffix.lower()
    is_test = (
        "/test/" in "/" + str(path)
        or bool(
            re.search(r"(?:Test|Tests|Spec)\.(?:java|kt|kts|js|ts|tsx)$", str(path))
        )
        or bool(re.search(r"@(?:Test|ParameterizedTest)\b", _mask(old)))
    )
    if is_test and suffix in (".java", ".kt", ".kts", ".js", ".ts", ".tsx"):
        before, after = _assertions(old), _assertions(new)
        if len(after) < len(before):
            emit(
                "TEST.ASSERTION_REMOVED",
                "关键断言数量减少，请恢复或提供独立可复核的等效覆盖，不能据此宣称任务达标",
            )
        elif before and sorted(before) != sorted(after):
            # Added assertions preserve all original obligations.
            from collections import Counter

            if Counter(before) - Counter(after):
                emit(
                    "TEST.EXPECTATION_CHANGED",
                    "原测试的预期或被测表达式改变，请独立证明新预期符合需求并保留旧契约的必要回归",
                )
        old_code, new_code = _mask(old), _mask(new)
        disabled = (
            r"@(?:Disabled|Ignore)\b|\b(?:it|test|describe)\s*\.\s*(?:skip|todo)\s*\("
        )
        if len(re.findall(disabled, new_code)) > len(re.findall(disabled, old_code)):
            emit(
                "TEST.SELECTION_WEAKENED",
                "新增测试停用或跳过，请证明必要行为由实际执行的替代用例覆盖",
            )
    if PurePath(path).name == "pom.xml" or suffix in (".gradle", ".kts"):
        # Literal-bearing, comment-free comparisons retain actual selection values.
        before, after = _mask(old, False), _mask(new, False)
        selection = r"<(?:exclude|excludedGroups|groups|includes|excludes)\b[\s\S]*?</(?:exclude|excludedGroups|groups|includes|excludes)>|\b(?:excludeTestsMatching|includeTestsMatching|exclude|include|enabled|ignoreFailures|failOnNoMatchingTests)\b[^\n;]*"
        from collections import Counter

        normalize = lambda value: re.sub(r"\s+", "", value)
        added = Counter(map(normalize, re.findall(selection, after))) - Counter(
            map(normalize, re.findall(selection, before))
        )
        if added:
            emit(
                "TEST.SELECTION_WEAKENED",
                "测试选择或失败处理配置改变，请证明原必要用例仍执行且失败会导致验收失败",
            )
    return findings
