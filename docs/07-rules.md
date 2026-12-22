# 07 · 试用版检测清单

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

## 怎样使用结果

只有三条默认阻断。直接凭据指一组已知名称以直接参数形式出现在常见 logger 调用，嵌套对象、拼接、异常、链式日志需要再核对。POM 检查仅覆盖 XML 语法。断点检查覆盖 JS、JSX、TS、TSX 的显式语句。敏感参数静态命中不足以证明最终泄露，持久化规则也不会自动改方法或数据。

每个项目可用 `--block` 把当前策略下已验证的提示提升为错误。先准备能拦住的错误样本和应该放行的合法样本，再在真实模块试跑。勿将全部提示一次性升级。Agent 结合业务语义优先修复本次产生的问题，无法确认时说明影响。

测试报告判定、超时、证据过期和目标测试未运行由[验证器](../warden/builds.py)单独处理，不计入静态检测数量。测试类发现依赖常规源码布局，非标准目录、动态测试和跨模块专用测试工程应另核实报告与行为映射。
