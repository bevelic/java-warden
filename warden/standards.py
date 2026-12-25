"""Small, explainable changed-code signals. No handbook item is certified here."""

import re
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import edition


def clause(number):
    return "ALI-HS-" + number


# Each entry points to a human review, never a blanket compliance result.
JAVA = {
    "JAVA.NAME.EDGE": (
        "一-一-1",
        r"\b(?:class|enum|record|interface|int|long|String|void)\s+(?:[_$][\w$]+|[\w$]+[_$])(?=\W|$)",
        "标识符首尾的下划线或美元符号可能违反命名约定",
    ),
    "JAVA.NAME.TYPE": (
        "一-一-4",
        r"\b(?:class|enum|record|interface)\s+[a-z]\w*(?=[\s{(<])",
        "核对类型名的大驼峰拼写",
    ),
    "JAVA.NAME.CONSTANT": (
        "一-一-6",
        r"\bstatic\s+final\s+(?:int|long|short|float|double|char|boolean|String)\s+(?!serialVersionUID\b)[A-Za-z_]*[a-z]\w*\s*=",
        "核对常量是否应使用大写字母和下划线",
    ),
    "JAVA.NAME.ABSTRACT": (
        "一-一-7",
        r"\babstract\s+class\s+(?!(?:Abstract|Base))\w+",
        "核对抽象类前缀与已有类型的兼容性",
    ),
    "JAVA.NAME.ARRAY": (
        "一-一-8",
        r"\b(?:int|byte|char|double|boolean|long|short|float|[A-Z]\w*)\s+\w+\s*\[\s*\]",
        "把数组方括号放在类型后，避免混淆变量维度",
    ),
    "JAVA.NAME.PACKAGE": (
        "一-一-10",
        r"\bpackage\s+[\w.]*[A-Z][\w.]*\s*;",
        "包名中有大写字母，考虑大小写敏感文件系统与已有引用",
    ),
    "JAVA.LITERAL.LONG": (
        "一-二-2",
        r"\b(?:0[xX][\da-fA-F_]+|\d[\d_]*)l\b",
        "长整型后缀使用大写 L，避免与数字 1 混淆",
    ),
    "JAVA.LITERAL.FLOAT": (
        "一-二-3",
        r"\b\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?[df]\b",
        "核对浮点字面量后缀 D 或 F",
    ),
    "JAVA.FORMAT.CONTROL": (
        "一-三-3",
        r"\b(?:if|for|while|switch|catch)\(",
        "控制关键字与括号之间留空格，遵循项目格式器",
    ),
    "JAVA.DECIMAL.CONSTRUCTOR": (
        "一-四-12",
        r"\bnew\s+(?:java\.math\.)?BigDecimal\s*\(\s*[-+]?(?:\d+\.\d*|\.\d+|\d+[eE][+-]?\d+|\d+[DdFf])",
        "浮点构造可能丢失十进制精度，核对源值并选择字符串或 valueOf",
    ),
    "JAVA.TIME.MILLIS": (
        "一-五-3",
        r"\bnew\s+(?:java\.util\.)?Date\s*\(\s*\)\s*\.\s*getTime\s*\(",
        "仅取毫秒时优先使用系统时钟或项目注入的 Clock",
    ),
    "JAVA.TIME.SQL": (
        "一-五-4",
        r"\bjava\.sql\.(?:Date|Time|Timestamp)\b",
        "核对数据库时间类型是否被扩散到业务层及其时区语义",
    ),
    "JAVA.COLLECTION.SUBLIST": (
        "一-六-5",
        r"\(\s*ArrayList(?:<[^;{}]*>)?\s*\)\s*\w+\.subList\s*\(",
        "子列表视图不保证具体实现，需要独立副本时显式复制",
    ),
    "JAVA.COLLECTION.VIEW": (
        "一-六-6",
        r"\.(?:keySet|values|entrySet)\s*\(\s*\)\s*\.add(?:All)?\s*\(",
        "集合视图可能不支持添加操作，请从对应 Map 更新",
    ),
    "JAVA.COLLECTION.EMPTY_MUTATION": (
        "一-六-7",
        r"\bCollections\.empty(?:Map|List|Set)\s*\(\s*\)\s*\.(?:put|add)(?:All)?\s*\(",
        "空集合工厂返回不可变对象，需要修改时创建可变副本",
    ),
    "JAVA.COLLECTION.ARRAY_CAST": (
        "一-六-9",
        r"\(\s*\w+\s*\[\s*\]\s*\)\s*\w+\.toArray\s*\(\s*\)",
        "无参转换返回 Object[]，核对目标数组运行时类型",
    ),
    "JAVA.COLLECTION.FIXED_SIZE": (
        "一-六-11",
        r"\bArrays\.asList\s*\([^;()]*\)\s*\.(?:add|remove|clear)(?:All)?\s*\(",
        "数组视图不能改变长度，需要增删时复制到可变集合",
    ),
    "JAVA.CONCURRENCY.DATE_FORMAT": (
        "一-七-5",
        r"\bstatic\s+(?:final\s+)?(?:java\.text\.)?SimpleDateFormat\b",
        "检查共享日期格式器的并发安全，优先使用不可变格式器",
    ),
    "JAVA.CONCURRENCY.TIMER": (
        "一-七-12",
        r"\bnew\s+(?:java\.util\.)?Timer\s*\(",
        "检查单线程定时任务的阻塞与异常隔离，优先复用受控调度器",
    ),
    "JAVA.API.NULL_LIST": (
        "一-十-2",
        r"\bList\s*<[^;{}]+>\s+\w+\s*\([^)]*\)\s*\{[^{}]*?\breturn\s+null\s*;",
        "若对外约定列表，核对无结果时是否应返回空列表",
    ),
    "JAVA.MAPPING.BEAN_UTILS": (
        "一-十一-2",
        r"\b(?:import\s+org\.apache\.commons\.beanutils\.BeanUtils|org\.apache\.commons\.beanutils\.BeanUtils\.copyProperties)\b",
        "核对属性复制的转换成本、类型与敏感字段边界",
    ),
    "JAVA.LOG.BACKEND": (
        "二-三-1",
        r"\bimport\s+(?:org\.apache\.log4j|ch\.qos\.logback\.classic)\.Logger\s*;",
        "业务代码直接使用日志实现，优先使用项目统一门面",
    ),
    "JAVA.LOG.JSON": (
        "二-三-10",
        r"\b(?:log|logger|LOG|LOGGER)\s*\.\s*(?:info|debug|trace|warn|error)\s*\([^;{}]{0,400}\b(?:toJSONString|writeValueAsString)\s*\(",
        "整对象序列化可能泄露字段且增加开销，核对最终输出",
    ),
    "JAVA.SECURITY.SQL_CONCAT": (
        "四-本章-3",
        r"\.\s*(?:executeQuery|executeUpdate|prepareStatement)\s*\(\s*(?:[\w.]+\s*)?\+\s*(?:\+\s*)?\w",
        "SQL 拼接外部值时须参数绑定，动态标识符由允许列表映射",
    ),
    "JAVA.SECURITY.REDIRECT": (
        "四-本章-7",
        r"\.sendRedirect\s*\(\s*\w+\.getParameter\s*\(",
        "请求输入用于跳转，核验允许的目标和异常路径",
    ),
    "TEST.MAIN_SOURCE": (
        "三-本章-7",
        r"@(?:Test|ParameterizedTest)\b",
        "测试位于生产源码目录，确认构建是否会将其一起交付",
    ),
}
FIELDS = {
    "JAVA.MODEL.BOOLEAN_IS": (
        "一-一-9",
        r"\b(?:Boolean|boolean)\s+is[A-Z]\w*\s*[;=]",
        "布尔属性带 is 前缀，验证访问器、序列化和列映射",
    ),
    "JAVA.MODEL.PRIMITIVE": (
        "一-四-13.1",
        r"\b(?:private|protected|public)\s+(?:int|long|boolean|double|byte|float|short|char)\s+\w+\s*[;=]",
        "检查数据对象的基本类型能否区分未传、空值和默认值",
    ),
    "JAVA.MODEL.DEFAULT": (
        "一-四-14",
        r"\b(?:private|protected|public)\s+[\w.]+\s+\w+\s*=",
        "默认值可能覆盖显式空值或数据库默认值，确认构造和映射路径",
    ),
}
SQL = {
    "DB.SELECT_STAR": (
        "五-四-1",
        r"\bselect\s+(?:distinct\s+)?(?:\w+\.)?\*",
        "显式选择所需字段，检查字段暴露与映射稳定性",
    ),
    "DB.NULL_COMPARE": (
        "五-三-4",
        r"(?:!=|<>|(?<![=<>!])=)\s*NULL\b",
        "条件中与 NULL 比较应核对三值逻辑，使用方言支持的空值判断",
    ),
    "DB.PHYSICAL_DELETE": (
        "五-一-10",
        r"\bDELETE\s+FROM\b",
        "确认数据保留、删除方式与恢复策略，按项目约定选择逻辑或物理删除",
    ),
    "DB.FOREIGN_KEY": (
        "五-三-6",
        r"\bFOREIGN\s+KEY\s*\(",
        "按项目与方言复核外键、级联和事务影响",
    ),
    "DB.PROCEDURE": (
        "五-三-7",
        r"\bCREATE\s+PROCEDURE\b",
        "核对存储过程使用约束、可移植性和测试路径",
    ),
    "DB.FLOAT_COLUMN": (
        "五-一-6",
        r"\b(?:CREATE|ALTER)\s+TABLE\b[^;]{0,8000}?\b(?:FLOAT|DOUBLE)\b",
        "若字段需十进制精度，核实精度与范围后采用 DECIMAL",
    ),
}
EXTRA = {
    "JAVA.TIME.WEEK_YEAR": "一-五-1",
    "JAVA.COLLECTION.SIZE": "一-六-2",
    "JAVA.MONEY.EQUALS": "一-四-10",
    "JAVA.CONCURRENCY.THREAD_LOCAL": "一-七-6",
    "JAVA.CONTROL.SWITCH": "一-八-1",
    "JAVA.CONTROL.BRACES": "一-八-3",
    "JAVA.FORMAT.TAB": "一-三-5",
    "JAVA.FORMAT.LINE_LENGTH": "一-三-8",
    "JAVA.NAME.METHOD": "一-一-5",
    "JAVA.NUMBER.IDENTITY": "一-四-7",
    "JAVA.NUMBER.FLOAT_EQUALITY": "一-四-9",
    "JAVA.COLLECTION.FOREACH": "一-六-14",
    "JAVA.MODEL.ENUM_MUTABLE": "一-十一-6",
    "JAVA.EXCEPTION.NPE": "二-二-1",
    "TEST.INTERACTIVE": "三-本章-2",
    "TEST.EMPTY_BODY": "三-本章-6",
    "MYBATIS.TEXT_BINDING": "五-四-4",
    "MYBATIS.RESULT_CLASS": "五-四-3",
    "BUILD.DUPLICATE_DEPENDENCY": "六-二-8",
    "BUILD.SNAPSHOT_DEPENDENCY": "六-二-3",
    "CONFIG.PLAIN_PASSWORD": "四-本章-10",
}
RULES = set(JAVA) | set(FIELDS) | set(SQL) | set(EXTRA)
REFERENCES = {key: clause(row[0]) for key, row in {**JAVA, **FIELDS, **SQL}.items()}
REFERENCES.update({key: clause(ref) for key, ref in EXTRA.items()})
REFERENCES.update(
    {
        "JAVA.CONCURRENCY.RAW_THREAD": clause("一-七-3"),
        "JAVA.CONCURRENCY.EXECUTORS": clause("一-七-4"),
        "JAVA.EXCEPTION.EMPTY_CATCH": clause("二-二-4"),
        "JAVA.EXCEPTION.RETURN_FINALLY": clause("二-二-7"),
        "JAVA.LOG.CONCATENATION": clause("二-三-5"),
        "JAVA.LOG.STANDARD_OUTPUT": clause("二-三-8"),
        "JAVA.EXCEPTION.PRINT_STACK": clause("二-三-8"),
        "JAVA.LOG.DIRECT_SECRET": clause("二-三-14"),
        "JAVA.LOG.SENSITIVE_ARGUMENT": clause("二-三-14"),
        "JAVA.LOG.FLUENT_SECRET": clause("二-三-14"),
        "JAVA.DATA.REQUEST_SORT": clause("四-本章-3"),
    }
)


def java(path, content, code, literal, emit):
    def scan(key, pattern, text, source=code):
        for match in re.finditer(pattern, source):
            emit(key, match.start(), text)

    for key, (_, expression, text) in JAVA.items():
        if key == "TEST.MAIN_SOURCE" and "src/main/java/" not in path:
            continue
        scan(key, expression, text)
    # Only direct fields belong to a model. Nested types and helper classes
    # get their own scopes. String and comment braces have already been masked.
    owners = {
        m.end() - 1: (
            "enum"
            if m[1] == "enum"
            else "model"
            if m[2].endswith(("DTO", "DO", "VO", "PO", "Entity"))
            else ""
        )
        for m in re.finditer(r"\b(class|enum)\s+(\w+)[^;{}]*\{", code)
    }
    stack = []
    start = 0
    for brace in re.finditer(r"[{}]", code):
        if stack and stack[-1]:
            fragment = code[start : brace.start()]
            if stack[-1] == "model":
                for key, (_, expression, text) in FIELDS.items():
                    for m in re.finditer(expression, fragment):
                        emit(key, start + m.start(), text)
            else:
                for m in re.finditer(
                    r"\bprivate\s+(?!static\b|final\b)\w+\s+\w+\s*;", fragment
                ):
                    emit(
                        "JAVA.MODEL.ENUM_MUTABLE",
                        start + m.start(),
                        "枚举实例字段可能被修改，核对可见性和不可变性",
                    )
        if brace[0] == "{":
            stack.append(owners.get(brace.start(), ""))
        elif stack:
            stack.pop()
        start = brace.end()
    if re.search(r"@(?:Test|ParameterizedTest)\b", code):
        scan(
            "TEST.INTERACTIVE",
            r"\b(?:System\.in\b|System\.console\s*\()",
            "用例读取交互输入，请替换为可重复的测试数据",
        )
        scan(
            "TEST.EMPTY_BODY",
            r"@Test\s+(?:public\s+)?void\s+\w+\s*\([^)]*\)\s*\{\s*\}",
            "测试体为空，请验证本次预期行为和失败分支",
        )
    scan(
        "JAVA.NAME.METHOD",
        r"\b(?:public|private|protected)\s+(?:static\s+)?\w+\s+[A-Z]\w*\s*\(",
        "核对方法名的小驼峰拼写",
    )
    scan(
        "JAVA.EXCEPTION.NPE",
        r"\bcatch\s*\(\s*(?:final\s+)?NullPointerException\b",
        "避免通过捕获空指针异常分流，优先核对可空契约",
    )
    scan(
        "JAVA.FORMAT.TAB",
        r"(?m)^[ ]*\t(?=[ \t]*\S)",
        "行首使用 Tab，按工程格式器核对缩进",
        literal,
    )
    scan(
        "JAVA.FORMAT.LINE_LENGTH",
        r"(?m)^[^\n]{121,}",
        "单行超过 120 字符，核对项目格式器和例外",
        literal,
    )
    scan(
        "JAVA.CONTROL.BRACES",
        r"\b(?:if|for|while)\s*\([^(){}]*\)\s*(?:return|throw|break|continue)\b",
        "控制语句使用大括号，避免新增语句脱离控制范围",
    )
    scan(
        "JAVA.COLLECTION.FOREACH",
        r"\bfor\s*\([^:;()]+:\s*(\w+)\s*\)\s*\{[^{}]{0,500}?\b\1\.(?:add|remove)\s*\(",
        "遍历时结构修改可能使迭代失效，核对集合与删除方式",
    )
    for m in re.finditer(r"\bswitch\s*\([^{}]*\)\s*\{([^{}]*)\}", code):
        if re.search(r"\bcase\b[^:]+:", m[1]) and not re.search(r"\bdefault\b", m[1]):
            emit(
                "JAVA.CONTROL.SWITCH",
                m.start(),
                "传统 switch 缺少默认路径，检查枚举穷尽性和分支退出",
            )
    for m in re.finditer(
        r'\b(?:SimpleDateFormat|ofPattern|applyPattern)\s*\(\s*"([^"\n]+)"', literal
    ):
        if code[m.start()].strip() and re.search("Y+", re.sub("'[^']*'", "", m[1])):
            emit(
                "JAVA.TIME.WEEK_YEAR",
                m.start(),
                "Y 使用周所属年，若需日历年请核对跨年日期",
            )
    ranges = {}
    opened = []
    for token in re.finditer(r"[{}]", code):
        if token[0] == "{":
            opened.append(token.start())
        elif opened:
            ranges[opened.pop()] = token.end()
    # Keep local names and cleanup checks inside one method. Analyze field-only
    # snippets separately, carrying visible class fields into method scopes.
    methods = []
    outer = list(code)
    last = -1
    for m in re.finditer(
        r"\b(?:void|boolean|byte|char|long|int|float|double|short|[A-Z]\w*(?:<[^(){};]*>)?)\s+\w+\s*\([^;{}]*\)\s*(?:throws\s+[\w., ]+)?\{",
        code,
    ):
        end = ranges.get(m.end() - 1)
        if end and m.start() >= last:
            methods.append((m.start(), end))
            outer[m.start() : end] = " " * (end - m.start())
            last = end
    inherited = _typed("".join(outer), emit)
    for start, stop in methods:
        _typed(
            code[start:stop],
            lambda key, offset, text, start=start: emit(key, start + offset, text),
            inherited,
        )


def _typed(code, emit, fields=None):
    types = dict(fields or {})
    for m in re.finditer(
        r"\b(BigDecimal|Integer|Short|Long|Byte|double|float|ThreadLocal|List|Map|Set|Collection)\b\s*(?:<[^;{}]+>)?\s+(\w+)\s*(?=[,=;)])",
        code,
    ):
        types[m[2]] = m[1]
    for m in re.finditer(r"\b(\w+)\s*\.\s*(equals|size|set|remove)\s*\(", code):
        kind = types.get(m[1])
        if kind == "BigDecimal" and m[2] == "equals":
            emit(
                "JAVA.MONEY.EQUALS",
                m.start(),
                "确认是否关心小数位数，仅比较数值时使用 compareTo",
            )
        if (
            kind in ("List", "Map", "Set", "Collection")
            and m[2] == "size"
            and re.match(r"\s*\)\s*[!=]=\s*0\b", code[m.end() :])
        ):
            emit(
                "JAVA.COLLECTION.SIZE",
                m.start(),
                "仅判断集合是否为空时优先使用 isEmpty",
            )
        if (
            kind == "ThreadLocal"
            and m[2] == "set"
            and not re.search(r"\b" + re.escape(m[1]) + r"\s*\.\s*remove\s*\(", code)
        ):
            emit(
                "JAVA.CONCURRENCY.THREAD_LOCAL",
                m.start(),
                "当前作用域未见对应 remove，检查线程复用及 finally 清理路径",
            )
    for m in re.finditer(r"\b(\w+)\s*[!=]=\s*(\w+)\b", code):
        left = types.get(m[1])
        if left and left == types.get(m[2]):
            if left in ("Integer", "Long", "Byte", "Short"):
                emit(
                    "JAVA.NUMBER.IDENTITY",
                    m.start(),
                    "包装整数的引用比较可能错误，按可空契约比较值",
                )
            if left in ("float", "double"):
                emit(
                    "JAVA.NUMBER.FLOAT_EQUALITY",
                    m.start(),
                    "浮点等值比较需明确精度、容差和特殊值",
                )

    return types


def is_query_service(name, role):
    name = name.removesuffix("Impl")
    if role == "query":
        return name.endswith("QueryService") and not name.endswith("DomainQueryService")
    return name.endswith("DomainQueryService")


AUDIT_FIELDS = {
    "gmt": {"gmt_create", "gmt_modified"},
    "time": {"create_time", "update_time"},
    "at": {"created_at", "updated_at"},
}


def table_columns(table):
    """Read plain top-level column definitions, excluding names, keys and expressions."""
    columns = set()
    start = None
    depth = 0
    for i, char in enumerate(table):
        if char == "(":
            depth += 1
            if depth == 1:
                start = i + 1
        elif char in ",)" and depth:
            if depth == 1:
                m = re.match(r'\s*["\x60]?(\w+)["\x60]?\s+\w+', table[start:i])
                if m:
                    columns.add(m[1].lower())
                start = i + 1
            if char == ")":
                depth -= 1
                if depth == 0:
                    break
    return columns


def sql_mask(content):
    return re.sub(
        r"--[^\n]*|(?m:^[ \t]*#(?!\{)[^\n]*)|/\*[\s\S]*?\*/|'(?:''|[^'])*'",
        lambda m: " " * len(m.group()),
        content,
    )


def sql(source, emit):
    for key, (_, pattern, text) in SQL.items():
        for m in re.finditer(pattern, source, re.IGNORECASE):
            if key == "DB.NULL_COMPARE":
                prefix = source[max(0, m.start() - 300) : m.start()]
                if not re.search(
                    r"\b(?:where|having|on|when)\b[^;]*$", prefix, re.IGNORECASE
                ):
                    continue
            emit(key, m.start(), text)


def mapper(content, emit):
    text = re.sub(r"<!--[\s\S]*?-->", lambda m: " " * len(m.group()), content)
    if not re.search(r"<(?:mapper|sqlMap)\b", text):
        return
    for m in re.finditer(r"\$\{[^{}]+\}", text):
        emit(
            "MYBATIS.TEXT_BINDING",
            m.start(),
            "字符串替换可能绕过参数绑定，核对值参数和动态标识符允许列表",
        )
    for m in re.finditer(r"\bresultClass\s*=", text):
        emit("MYBATIS.RESULT_CLASS", m.start(), "核对显式结果映射、列别名和字段转换")
    sql(sql_mask(text), emit)


def pom(root, content, emit):
    for dependencies in root.iter():
        if dependencies.tag.split("}")[-1] != "dependencies":
            continue
        seen = set()
        for dep in dependencies:
            if dep.tag.split("}")[-1] != "dependency":
                continue
            fields = {e.tag.split("}")[-1]: (e.text or "").strip() for e in dep}
            name = fields.get("artifactId", "")
            key = tuple(
                fields.get(k, default)
                for k, default in [
                    ("groupId", ""),
                    ("artifactId", ""),
                    ("type", "jar"),
                    ("classifier", ""),
                ]
            )
            if not name or not key[0]:
                continue
            pos = content.find(">" + name + "<")
            if key in seen:
                emit(
                    "BUILD.DUPLICATE_DEPENDENCY",
                    max(0, content.rfind(">" + name + "<")),
                    "同一依赖列表出现重复坐标，请核对类型、分类器和生效版本",
                )
            seen.add(key)
            version = fields.get("version", "")
            if version.endswith("-SNAPSHOT"):
                emit(
                    "BUILD.SNAPSHOT_DEPENDENCY",
                    max(0, content.find(version, max(pos, 0))),
                    "核对发布环境是否允许快照依赖，检查有效 POM 与解析版本",
                )


def reviews(query="", strength=None):
    """Search local prompts only on request. Do not send the handbook to each session."""
    links = defaultdict(list)
    for key, ref in REFERENCES.items():
        links[ref].append(key)
    items = []
    for line in (
        Path(__file__)
        .with_name("handbook.tsv")
        .read_text(encoding="utf-8")
        .splitlines()
    ):
        ref, level, chapter, prompt = line.split("\t")
        if strength and strength != level:
            continue
        rules = sorted(links[ref])
        if query.casefold() in " ".join([line, *rules]).casefold():
            items.append(
                {
                    "ref": ref,
                    "strength": level,
                    "chapter": chapter,
                    "review": prompt,
                    "signals": rules,
                }
            )
    return items


@lru_cache(maxsize=1)
def _catalog():
    text = Path(__file__).with_name("guidance.tsv").read_text(encoding="utf-8")
    entries = {}
    fields = ("ref", "topic", "title", "source", "review", "validate", "signals")
    for line in (text + "\n" + getattr(edition, "GUIDANCE", "")).splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) != len(fields) or not all(parts) or parts[0] in entries:
            raise ValueError("规范索引损坏，请重新安装 Java Warden。")
        row = dict(zip(fields, parts))
        row["signals"] = row["signals"].split()
        entries[row["ref"]] = row
    return entries


def guides(query="", topic=None):
    key = query.strip().casefold()
    return [
        row
        for row in _catalog().values()
        if (not topic or row["topic"] == topic)
        and (
            not key
            or any(
                key in value.casefold()
                for value in (
                    row["ref"],
                    row["title"],
                    row["source"],
                    row["review"],
                    row["validate"],
                    row["topic"],
                    *row["signals"],
                )
            )
        )
    ]


def cues(before, after):
    """The static cache stores only matching reference IDs, never the source text."""
    delta = Counter(after.splitlines()) - Counter(before.splitlines())
    if not delta:
        return []
    text = re.sub(r"\s+", "_", "\n".join(delta).casefold())
    # Specific calls take precedence over broader signals such as @Test.
    scores = {
        ref: max(
            (len(signal) for signal in row["signals"] if signal.casefold() in text),
            default=0,
        )
        for ref, row in _catalog().items()
    }
    return sorted((ref for ref in scores if scores[ref]), key=scores.get, reverse=True)


def selected(topics, paths=(), issues=(), matches=(), limit=2):
    catalog = _catalog()
    ids = {issue["id"] for issue in issues}
    refs = list(
        dict.fromkeys(REFERENCES[x["id"]] for x in issues if x["id"] in REFERENCES)
    )
    linked = [ref for ref, row in catalog.items() if ids.intersection(row["signals"])]
    names = [str(path).casefold() for path in paths]
    hints = [
        ref
        for ref, row in catalog.items()
        if any(
            name.endswith(tuple(s.casefold() for s in row["signals"])) for name in names
        )
    ]
    preferred = list(dict.fromkeys(ref for ref in (*matches, *hints) if ref in catalog))
    chosen = {}
    for topic in dict.fromkeys(topics):
        candidates = [ref for ref in preferred if catalog[ref]["topic"] == topic]
        if candidates:
            chosen[topic] = candidates[0]
        elif topic != "java" or not paths:
            defaults = guides(topic=topic)
            if defaults:
                chosen[topic] = defaults[0]["ref"]
    refs = list(dict.fromkeys([*refs, *linked, *chosen.values(), *preferred]))[:limit]
    if not refs:
        return []
    prompts = {ref: catalog[ref]["review"] for ref in refs if ref in catalog}
    if len(prompts) != len(refs):
        prompts.update({r["ref"]: r["review"] for r in reviews() if r["ref"] in refs})
    return [{"ref": ref, "review": prompts[ref]} for ref in refs]
