# 07 · 检测清单

[使用说明](../README.md) · [检测代码](../warden/checks.py) · [自动化样本](../tests/test_checks.py)

对 Git 工作区与 HEAD 比较，按规则编号与命中行文本的出现次数扣除已有匹配。未跟踪源码按新增处理。检测关注局部源码模式，不解析真实 Java 类型或跨文件调用。相同的首行可能隐藏多行调用后面的变化，重排和格式化也可能改变结果。保留对最终差异的人工或 Agent 复核。

| 规则编号 | 适用策略 | 默认处理 | 检查目的与行动 |
|---|---|---|---|
| `BUILD.INVALID_POM` | 全部 | 阻断 | POM XML 无法解析，请先修复结构再运行构建验证 |
| `BUILD.TEST_BYPASS` | 全部 | 提示 | 构建配置允许跳过或忽略测试，请确认本次验收实际执行且失败会被报告 |
| `DB.DESTRUCTIVE_MIGRATION` | 全部 | 提示 | 迁移包含破坏性操作，请确认兼容窗口、数据保留与回退验证 |
| `DB.REQUIRED_COLUMN_DEFAULT` | 全部 | 提示 | 新增必填列请核对默认值和存量回填，避免旧数据或旧版本写入失败 |
| `FRONTEND.DEBUGGER` | 全部 | 阻断 | 移除调试断点并复验相关行为 |
| `FRONTEND.EXPLICIT_ANY` | 全部 | 提示 | 显式 any 缺少类型约束，请使用实际类型、unknown 与收窄或项目批准的例外 |
| `FRONTEND.TYPE_SUPPRESSION` | 全部 | 提示 | 类型检查被抑制，请修正类型或说明必要且有期限的例外 |
| `JAVA.API.ENTITY_BINDING` | 全部 | 提示 | 请求体直接绑定实体，请核实允许写入的字段和受保护属性，必要时使用独立请求对象 |
| `JAVA.API.NULL_OPTIONAL` | 全部 | 提示 | Optional 返回路径使用 null，请返回空包装或明确的业务异常 |
| `JAVA.ARCH.PERSISTENCE_BOUNDARY` | layered | 提示 | 高层服务直接声明持久化依赖，请通过项目基础服务访问 |
| `JAVA.ARCH.READ_WRITE_DEPENDENCY` | layered | 提示 | 领域读写服务出现相互依赖，请通过用例编排或基础访问能力协调 |
| `JAVA.ARCH.SERVICE_ROLE` | layered | 提示 | 当前分层模式限制服务角色，请按职责选择基础、领域读写或用例服务 |
| `JAVA.CONCURRENCY.EXECUTORS` | 全部 | 提示 | 线程池工厂可能使用无界队列或线程数，请核对容量并采用有界资源配置 |
| `JAVA.CONCURRENCY.RAW_THREAD` | 全部 | 提示 | 直接创建线程，请确认生命周期并优先复用项目受控执行器 |
| `JAVA.DATA.REQUEST_SORT` | 全部 | 提示 | 排序条件直接取自请求，请确认按服务端允许字段映射，并限制排序方向 |
| `JAVA.EXCEPTION.EMPTY_CATCH` | 全部 | 提示 | 异常分支没有可观察处理，请记录必要上下文、恢复或继续传播 |
| `JAVA.EXCEPTION.PRINT_STACK` | 全部 | 提示 | 直接输出异常堆栈，请使用项目日志与脱敏机制 |
| `JAVA.EXCEPTION.RETURN_FINALLY` | 全部 | 提示 | finally 中返回可能覆盖原有结果或异常，保留异常传播与资源清理语义 |
| `JAVA.LOG.CONCATENATION` | 全部 | 提示 | 日志参数出现拼接，请优先使用占位符并检查是否包含敏感值 |
| `JAVA.LOG.DIRECT_SECRET` | 全部 | 阻断 | 禁止直接记录凭据变量，请移除并用非敏感定位字段替代 |
| `JAVA.LOG.FLUENT_SECRET` | 全部 | 提示 | 链式日志含敏感值，请核对参数、键值及异常原因链的最终输出 |
| `JAVA.LOG.SENSITIVE_ARGUMENT` | 全部 | 提示 | 日志实参包含疑似敏感字段，请移除或经确认的脱敏函数处理，并验证最终输出 |
| `JAVA.LOG.STANDARD_OUTPUT` | 全部 | 提示 | 直接写标准输出，请确认用途并优先使用项目结构化日志 |
| `JAVA.MODEL.ENUM_FIELD` | modular | 提示 | 核对持久化枚举值字段是否应标注在 code 上，不擅自改变存量编码 |
| `JAVA.ORM.BATCH` | 全部 | 提示 | 验证首条与后续记录的字段差异，检查最终行值和数据库默认值 |
| `JAVA.ORM.EXPLICIT_NULL` | 全部 | 提示 | 按 setter 是否调用区分未传值与显式置空，验证真实行值 |
| `JAVA.ORM.LAMBDA_QUERY` | modular | 提示 | 当前持久层约定使用生成的字段引用，请核对框架版本并替换查询构造方式 |
| `JAVA.ORM.RAW_EXPRESSION` | 全部 | 提示 | 确认原生表达式只来自受控常量，不拼接请求输入，核对审计列更新 |
| `JAVA.QUERY.COLLECTION_GET` | layered | 提示 | 当前查询约定将集合读取归为条件查询，请核对角色后采用项目查询动词 |
| `JAVA.QUERY.GET_OPTIONAL` | layered | 提示 | 当前查询约定将 get 用于必然存在对象，请核对缺失语义并选择匹配的命名与返回类型 |
| `JAVA.TRANSACTION.PRIVATE` | 全部 | 提示 | 私有方法上的事务声明在代理模式下可能无效，请核对实际织入方式与回滚行为 |
| `TEST.CLASS_SUFFIX` | modular | 提示 | 核对当前工程是否要求 Test 单数后缀及同包发现规则 |
| `TEST.DISABLED` | 全部 | 提示 | 发现被停用的测试，请确认本次必需用例实际执行，不能以跳过结果作为证据 |
| `FRONTEND.GUARD_REMOVED` | 全部 | 提示 | ESLint 或 Husky 入口删除或清空时检查等效替代 |

## 黄山版逐条复核

把独立标注强度的子项分别计数，合计 324 项，含 192 条强制、96 条推荐、36 条参考。[复核清单](../warden/handbook.tsv)按条目编号、强度、章节、核对动作排列。已有 63 项与局部检测相连，其他 261 项通过设计评审、上下文判断或行为证据复核。每条检测只提示一种或几种可观察的写法。下表列出新增的 56 项检查，对应[执行逻辑](../warden/standards.py)和[正反用例](../tests/test_standards.py)。

| 编号 | 手册参考 | 需核对的行为 |
|---|---|---|
| `BUILD.DUPLICATE_DEPENDENCY` | ALI-HS-六-二-8 | 同一模块坐标不得声明相互冲突版本，核对父子 POM 的生效关系。 |
| `BUILD.SNAPSHOT_DEPENDENCY` | ALI-HS-六-二-3 | 生产依赖避免快照版本，例外安全包按批准流程，已发布版本不可覆盖。 |
| `CONFIG.PLAIN_PASSWORD` | ALI-HS-四-本章-10 | 配置中的凭据按组织批准机制加密或托管，避免明文进入版本历史。 |
| `DB.FLOAT_COLUMN` | ALI-HS-五-一-6 | 数据库精确小数采用 decimal，明确精度、标度及应用转换。 |
| `DB.FOREIGN_KEY` | ALI-HS-五-三-6 | 采用无外键约定时由应用维护关联一致性，验证删除与并发写入。 |
| `DB.NULL_COMPARE` | ALI-HS-五-三-4 | 在 MySQL 空值判断中使用正确空值谓词，核对比较及统计的三值逻辑。 |
| `DB.PHYSICAL_DELETE` | ALI-HS-五-一-10 | 采用逻辑删除约定时确保普通读写正确过滤，物理清理须另行授权。 |
| `DB.PROCEDURE` | ALI-HS-五-三-7 | 按项目数据库约定避免存储过程，把需测试与迁移的逻辑放在可维护位置。 |
| `DB.SELECT_STAR` | ALI-HS-五-四-1 | 查询投影只列所需字段，避免 SELECT * 随表变化泄露或增加传输。 |
| `JAVA.API.NULL_LIST` | ALI-HS-一-十-2 | 列表无结果时按约定返回空容器，区分资源不存在与结果为空。 |
| `JAVA.COLLECTION.ARRAY_CAST` | ALI-HS-一-六-9 | 集合转数组时提供正确元素类型，按项目 JDK 选用兼容的类型化 API。 |
| `JAVA.COLLECTION.EMPTY_MUTATION` | ALI-HS-一-六-7 | 对空集合或单元素工厂结果修改前，确认是否需要复制为可变集合。 |
| `JAVA.COLLECTION.FIXED_SIZE` | ALI-HS-一-六-11 | Arrays.asList 的结果长度固定，增删元素前转换为合适的可变集合。 |
| `JAVA.COLLECTION.FOREACH` | ALI-HS-一-六-14 | 遍历中结构性删改使用受支持的迭代方式，并核实并发访问策略。 |
| `JAVA.COLLECTION.SIZE` | ALI-HS-一-六-2 | 判断集合无元素时使用其空集合语义，避免把元素可空与集合为空混淆。 |
| `JAVA.COLLECTION.SUBLIST` | ALI-HS-一-六-5 | 不要把 subList 返回视图强转为 ArrayList，需要独立列表时显式复制。 |
| `JAVA.COLLECTION.VIEW` | ALI-HS-一-六-6 | Map 返回的键、值或条目视图不支持新增条目，新增应操作原 Map。 |
| `JAVA.CONCURRENCY.DATE_FORMAT` | ALI-HS-一-七-5 | 发现共享 SimpleDateFormat 时检查并发安全，优先安全格式器或隔离实例。 |
| `JAVA.CONCURRENCY.THREAD_LOCAL` | ALI-HS-一-七-6 | 自定义 ThreadLocal 用后在退出路径清理，尤其核对线程池复用。 |
| `JAVA.CONCURRENCY.TIMER` | ALI-HS-一-七-12 | 定时任务共用 Timer 时核对单任务异常影响，可选择隔离的调度执行器。 |
| `JAVA.CONTROL.BRACES` | ALI-HS-一-八-3 | 控制语句即使只有一行也明确加块，防止后续修改改变作用域。 |
| `JAVA.CONTROL.SWITCH` | ALI-HS-一-八-1 | switch 各分支明确结束或有意贯穿，核对末尾 default 的兜底行为。 |
| `JAVA.DECIMAL.CONSTRUCTOR` | ALI-HS-一-四-12 | 从小数构造 BigDecimal 时避免 double 构造误差，选用明确十进制来源。 |
| `JAVA.EXCEPTION.NPE` | ALI-HS-二-二-1 | 可预检的参数和状态先判断，不把可避免的运行异常当校验流程。 |
| `JAVA.FORMAT.CONTROL` | ALI-HS-一-三-3 | 为控制关键字与括号之间保留可读空格。 |
| `JAVA.FORMAT.LINE_LENGTH` | ALI-HS-一-三-8 | 检查超过一百二十字符的行，按调用链和表达式结构换行。 |
| `JAVA.FORMAT.TAB` | ALI-HS-一-三-5 | 确认 Java 缩进采用四个空格，编辑器不混入制表符。 |
| `JAVA.LITERAL.FLOAT` | ALI-HS-一-二-3 | 检查浮点字面量后缀，按类型使用大写 D 或 F。 |
| `JAVA.LITERAL.LONG` | ALI-HS-一-二-2 | 检查长整数字面量后缀，使用容易识别的大写 L。 |
| `JAVA.LOG.BACKEND` | ALI-HS-二-三-1 | 业务代码依赖日志门面，避免绑定某个日志实现的公开调用。 |
| `JAVA.LOG.JSON` | ALI-HS-二-三-10 | 避免直接把对象整体 JSON 化写日志，选择字段并核对序列化副作用。 |
| `JAVA.MAPPING.BEAN_UTILS` | ALI-HS-一-十一-2 | 属性复制先核对类型转换与错误处理，避免直接使用未经验证的 Apache BeanUtils。 |
| `JAVA.MODEL.BOOLEAN_IS` | ALI-HS-一-一-9 | 检查 POJO 布尔字段，避免 is 前缀造成属性名与序列化名不一致。 |
| `JAVA.MODEL.DEFAULT` | ALI-HS-一-四-14 | 检查 POJO 属性初始化，避免默认值在部分更新时误写未传字段。 |
| `JAVA.MODEL.ENUM_MUTABLE` | ALI-HS-一-十一-6 | 枚举实例的状态字段保持封装和不可变，防止全局共享值被改写。 |
| `JAVA.MODEL.PRIMITIVE` | ALI-HS-一-四-13.1 | 定义 POJO 属性时考虑空值表达，按该模型约定选择包装类型。 |
| `JAVA.MONEY.EQUALS` | ALI-HS-一-四-10 | 比较 BigDecimal 数值时核对 scale 语义，数值相等使用 compareTo。 |
| `JAVA.NAME.ABSTRACT` | ALI-HS-一-一-7 | 核对抽象类、异常与测试的名称角色，存量测试同时确认发现配置。 |
| `JAVA.NAME.ARRAY` | ALI-HS-一-一-8 | 声明数组时把方括号放在类型旁，避免贴在变量名后。 |
| `JAVA.NAME.CONSTANT` | ALI-HS-一-一-6 | 检查常量是否以大写单词和下划线表达完整含义。 |
| `JAVA.NAME.EDGE` | ALI-HS-一-一-1 | 检查新增标识符首尾，去掉无框架依据的下划线或美元符号。 |
| `JAVA.NAME.METHOD` | ALI-HS-一-一-5 | 核对方法、参数和变量的驼峰命名，首字母保持小写。 |
| `JAVA.NAME.PACKAGE` | ALI-HS-一-一-10 | 新包名保持小写单数，核实每段语义并兼容既有公共包路径。 |
| `JAVA.NAME.TYPE` | ALI-HS-一-一-4 | 新类采用首字母大写的驼峰名称，保留 DTO、VO 等项目约定缩写。 |
| `JAVA.NUMBER.FLOAT_EQUALITY` | ALI-HS-一-四-9 | 浮点等值比较按业务容差处理，避免直接依赖二进制精确相等。 |
| `JAVA.NUMBER.IDENTITY` | ALI-HS-一-四-7 | 比较整型包装值时使用值语义，排除对象引用相等造成的边界错误。 |
| `JAVA.SECURITY.REDIRECT` | ALI-HS-四-本章-7 | 外部跳转目标按批准范围过滤，覆盖编码和地址解析绕过输入。 |
| `JAVA.SECURITY.SQL_CONCAT` | ALI-HS-四-本章-3 | SQL 值使用参数绑定，字段与排序等结构部分从服务端允许集合映射。 |
| `JAVA.TIME.MILLIS` | ALI-HS-一-五-3 | 只需当前纪元毫秒时直接取系统时间，避免创建临时 Date。 |
| `JAVA.TIME.SQL` | ALI-HS-一-五-4 | 业务代码避免引入 java.sql 日期类型，数据库边界需要时隔离转换。 |
| `JAVA.TIME.WEEK_YEAR` | ALI-HS-一-五-1 | 检查日期格式中的年字段，跨年日期采用符合意图的小写 y。 |
| `MYBATIS.RESULT_CLASS` | ALI-HS-五-四-3 | 采用该映射规范的表核对 resultMap，勿只靠名称巧合映射结果。 |
| `MYBATIS.TEXT_BINDING` | ALI-HS-五-四-4 | Mapper 值参数使用绑定语法，结构替换不得直接拼入不可信输入。 |
| `TEST.EMPTY_BODY` | ALI-HS-三-本章-6 | 核心增量行为对应有效断言，并核对目标测试实际运行与通过。 |
| `TEST.INTERACTIVE` | ALI-HS-三-本章-2 | 断言应能自动判定通过或失败，测试运行过程中不要求交互输入。 |
| `TEST.MAIN_SOURCE` | ALI-HS-三-本章-7 | 测试放在标准测试源码目录，跨模块测试也使用所属模块的 src/test/java。 |

这些提示默认不阻断。文件内类型推断只识别常见声明，无法可靠推断泛型、跨文件方法、反射和依赖注入。SQL、Mapper、配置文件和 POM 只检查常见语法。表字段、逻辑删除、分层约定必须核对项目适用条件。`warden rules` 可按检测编号查询对应复核项。

## 怎样使用结果

只有三条默认阻断。直接凭据指一组已知名称以直接参数形式出现在常见 logger 调用，嵌套对象、拼接、异常、链式日志需要再核对。POM 语法错误会阻断，重复依赖及快照版本仅提示，解析实际生效的版本仍需构建证据。断点检查覆盖 JS、JSX、TS、TSX 的显式语句。敏感参数静态命中不足以证明最终泄露，持久化规则也不会自动改方法或数据。

每个项目可用 `--block` 把当前策略下已验证的提示提升为错误。先准备能拦住的错误样本和应该放行的合法样本，再在真实模块试跑。勿将全部提示一次性升级。Agent 结合业务语义优先修复本次产生的问题，无法确认时说明影响。

测试报告判定、超时、证据过期和目标测试未运行由[验证器](../warden/builds.py)单独处理，不计入静态检测数量。测试类发现依赖常规源码布局，非标准目录、动态测试和跨模块专用测试工程应另核实报告与行为映射。

## 验证能力变化

引擎按任务起点比较测试，新增三个规则。它们检查验证依据是否变化，需要结合独立行为证据确认，不能仅凭测试进程退出为零消除缺口。

| 规则 | 检查内容 | 修复与验证 |
|---|---|---|
| `TEST.ASSERTION_REMOVED` | 原断言减少 | 恢复必要断言或提供可独立复核的等效覆盖 |
| `TEST.EXPECTATION_CHANGED` | 原预期、表达式或验证方式改变 | 确认新预期符合需求，并保留旧契约的必要回归 |
| `TEST.SELECTION_WEAKENED` | 新增禁用、跳过，或改测试选择和失败处理 | 证明必要用例实际执行且失败不会被忽略 |

比较允许重命名测试、调整空白、保留旧断言并增加边界，以及 `assertTrue(x)` 与 `assertEquals(true, x)` 等已知等价形式。自定义断言辅助方法、复杂链式断言和非局部测试重构需要独立复核。规则只处理可识别的语法变化，不能证明业务逻辑正确。

## 实践指南

[指南目录](../warden/guidance.tsv)记录编号、主题、标题、参考资料、复核动作、验证方法和关联线索。遇到版本、命名或框架差异，先核对项目实际契约。

| 主题 | 代表问题 | 查询示例 |
|---|---|---|
| architecture | 重试是否导致重复写入，重构怎样回退 | `warden rules 幂等` |
| java | 金额舍入、相等性、资源关闭和线程池容量 | `warden rules JW-JAVA-04` |
| build | 父 POM 与 BOM 最终选中了哪个版本 | `warden rules JW-BUILD-01` |
| api | 旧请求兼容性、状态码、媒体类型和分页 | `warden rules --topic api` |
| query | 省略条件、含端点的区间和稳定排序 | `warden rules JW-QUERY-02` |
| database | 未传字段、写入空值与默认值是否可区分 | `warden rules JW-DB-03` |
| logging | 异常链、MDC 和最终输出是否泄露原值 | `warden rules MDC` |
| security | 批量赋值、对象授权、Cookie 和 CORS | `warden rules JW-SEC-02` |
| test | 目标方法是否执行，是否需要完整 Spring 上下文 | `warden rules JW-TEST-03` |
| review | 评审依据、变更范围和合并冲突 | `warden rules --topic review` |
| frontend | 异步请求、类型和组件样式的影响范围 | `warden rules --topic frontend` |

`rules --json` 的 `guides` 返回匹配的指南，`handbook` 保留手册结果。`plan` 和 `verify` 的 `handbook` 只返回本次选中的编号和短提示。以 `JW-` 开头的是实践指南，以 `ALI-HS-` 开头的是手册条款。两种编号都仅供查阅。

优先选择命中检测项关联的条款和指南，再结合指定主题、改动中的词语和文件名。匹配只是阅读线索，注释和同名方法也可能触发。选择器不发送源码，不执行项目脚本，缓存中只记录匹配到的指南编号。新增指南不增加编译或测试次数。

## 项目契约

项目设置提供默认值，更具体的模块路径优先。工作区和暂存区使用相同的契约选择规则，暂存区不借用工作区的测试结果。

- `single_lookup` 可选择 `get_required_find_optional`、`query_by_id_required_nullable_explicit`、`query_nullable` 或 `existing`。第二项表示按 ID 查询默认必有，可空例外须显式声明。方法调用不会单独触发查询声明检查。仅对可识别的直接返回空值等情况报告冲突，跨方法返回值需另验。
- `null_update=presence_aware` 适合区分省略与显式清空的接口。核实请求绑定、持久化重载和数据库最终值。约定本身不会改变 ORM 行为。
- `audit_time_fields` 对新表的常见时间列名检查冲突。复杂 DDL、字段完整性及存量迁移仍需核实。分支保护和历史重写等流程约定不授予操作权限。

规则目录包含 13 类可显式选择的项目契约，覆盖时间字段、范围拼法、查询缺失语义、查询角色、查询参数、实体边界、空值更新、枚举与测试发现、任务权限、异常日志、保护分支、改动规模及历史重写。安装不会替项目选择这些约定。

策略通过 `contracts` 设置默认选项，通过 `modules` 中的相对目录配置覆盖。路径按目录边界匹配，最长目录优先，无通配符，不读取或执行脚本。`existing` 表示保留经核对的现有行为，不能据此宣称未确定的规范已通过。

```json
{
  "contracts": {"single_lookup": "existing"},
  "modules": [
    {"path": "api", "contracts": {"single_lookup": "query_nullable"}}
  ]
}
```

`registry.CONTRACTS` 列出各项选项与复核要求。`registry.rule(id)` 返回适用范围、原因、出处、修复原则、验证方法和证据失效条件，未知编号明确报错。单次提示最多两条，优先实际命中的规则，再按本次文件选择相关条目，无关条目不追加。

Kotlin 的局部异常、日志与通用模式可提示，Java 专有规范仍只分析 Java。Vue 检查限定脚本块，模板与样式不按 JavaScript 扫描。转换器依赖只有在导入明确指向转换命名空间时才从持久层提示中排除。自定义脱敏函数不会仅凭名称被信任，仍需验证最终输出。
