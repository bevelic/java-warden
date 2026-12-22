# 四组本地实验 · 如何判断一项改动可以交付

[设计结论](../../docs/06-decisions.md) · [实验入口](replay.py) · [依赖与摘要](artifacts.lock)

研究样例使用虚构数据和独立 JVM，没有读取业务仓库、调用模型或修改开发工具配置。两种依赖模式均已在本机运行。实验验证的是局部工程判断能力，未验证模型自己修复代码或五端联动。

## 实际观察

| 实验 | 控制变量与结果 | 因此改变的设计 |
|---|---|---|
| [边界检查](common/lab/BoundaryTest.java) | [前](before/lab/read/Search.java)直接访问存储，[后](after/lab/read/Search.java)通过已有访问层。两次使用完全相同的测试，功能断言均通过。ArchUnit 在前者发现违规，后者通过。JUnit 进程分别退出 1、0 | 功能通过不能抵消架构违规。用真实类依赖验证边界。检测同一调用处的构造与方法引用时，合并为一条修复建议 |
| [空值与批量写入](common/lab/WriteTest.java) | 5 个用例通过。普通对象设空、更新代理未触及字段均保留 seed。代理显式设空写入 SQL NULL。普通插入为 NULL，选择性插入使用数据库默认值 fallback。批量插入首项为空，第二项实际为 second | 先区分意图、对象来源和重载，再查数据库最终行值。不能把首行字段为空推导成后续数据必然丢失 |
| [日志输出](common/lab/LogTest.java) | 日志模板没有敏感参数。带嵌套异常的 fluent 日志在 stderr 中出现合成标记和栈帧。不带嵌套原因的对照组仍有栈帧及定位字段，未出现标记 | 还需覆盖异常原因链和最终输出。对照组只用来定位传播途径，丢弃异常原因不能当作通用修复 |
| [全部跳过](common/lab/EmptyTest.java) | 启用 JUnit 的无测试失败选项，唯一的必需测试用 Disabled 标记。报告中发现 1、跳过 1、实际执行 0，进程依然退出 0 | 应对必需行为逐项匹配执行证据。此样例的功能验收必须记为缺证据，即使实验回放成功 |

MyBatis-Flex 的[官方说明](https://mybatis-flex.com/zh/base/add-delete-update.html)提到批量列构造与 setter 跟踪。实验只说明特定版本、表结构和普通对象的行为。H2 的 MySQL 兼容模式不证明生产数据库驱动、约束、锁和方言行为。SLF4J Simple 的结果也不能代替项目日志编码器、MDC 或异步输出验证。参见 [SLF4J](https://www.slf4j.org/manual.html)、[ArchUnit](https://www.archunit.org/userguide/html/000_Index.html) 与 [JUnit Console](https://docs.junit.org/current/running-tests/console-launcher.html)。

## 怎样重放

本次使用 macOS arm64、OpenJDK 27.0.1.1，编译目标 17，关闭注解处理。固定 ArchUnit 1.5.1、JUnit Platform Console 6.1.3、MyBatis-Flex 1.11.8、MyBatis 3.5.19、H2 2.4.240 与 SLF4J 2.0.19。需要 Python 3.9+ 和可用的 java、javac 命令。以下在本目录执行，任选一种。

```sh
python3 replay.py --jars /path/to/local-jars
python3 replay.py --fetch
```

第一种只读已有的八个 JAR。第二种从 Maven Central 下载到临时目录。两者都逐个核对锁定的 SHA-256，临时目录退出后清理。回放对照确切用例名、失败类型与预期跳过项。返回 0 表示四组观察均与预期一致，其中包含一次故意的架构违规和一次故意的全部跳过。before 与 after 是手写的对照实现，不能据此宣称已有自动修复器。

生产检查还要解析参数化用例、嵌套套件、重试与动态测试。实验脚本仅处理自己生成的固定样例，不能指向外部工程当通用验收工具。
