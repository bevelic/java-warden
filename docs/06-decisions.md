# 06 · 第二轮技术选型与设计取舍

[项目](../README.md) · [交付流程](00-delivery.md) · [适配器](03-clients.md) · [可复现实验](../research/probe/README.md)

调研于 2026-12-22。表中标明已验证和拟采用的范围。上游版本会变化，安装时要核对宿主版本、所在环境和项目使用的工具链。

## 重新评估上一版

上一版把工作拆成项目指令、Skill、CLI 与钩子，方向可保留。现在最需要解决的是三个判断错误。

1. **任务被执行完了，用户要求却没被验证。** 构建成功和工具退出 0 都可能与本次变更无关。执行前先列出本次必需验证的行为。只有对应证据有效才能收尾。
2. **文字规则被当成项目事实。** 同一个 API 的重载、接收者类型和数据来源足以改变结果。候选规则要写明适用条件、反例和无法判断时的降级方式。源码模式匹配可以选测试，不能替代行为证据。
3. **客户端能继续工作，被误当成能控制最终答复。** 原生模式优先保留用户习惯，在主动验收和同会话纠错上投入。只有确实接管答复通道的模式才考虑缓冲最终结果。

**建议首个可用版本只做一条完整流程。** 一个本地命令行入口，一个运行时规则包，一个项目绑定，一种客户端的原生集成，先覆盖实际构建、指定测试与一条架构边界。支持全套适配器的接口可以先定义。先证明用户无需提醒也会拿到修复结果，再扩展规则和发行渠道。

## 可以复用什么

### Agent 工作流与评测

| 项目或实践 | 可借鉴的部分 | 取舍 |
|---|---|---|
| [Saguaro](https://github.com/mesa-dot-dev/saguaro) | 写前提醒、结束时复查差异和将问题交回当前会话 | 采用这两个时机。它可另启 Agent 做评审，不能默认继承该执行路径。首版不引入守护进程、额外推理或 API 密钥 |
| [Agent Quality Gates](https://github.com/deeppatternai/agent-quality-gates) | 生命周期适配器与分维度评审 | 借鉴能力矩阵。验收绑定项目行为与实际执行，避免多评审者、多厂商依赖成为日常成本 |
| [SonarQube CLI](https://www.sonarsource.com/products/sonarqube/cli/) | 已有组织可复用其分析和 Agent 配置 | 如组织已有批准的账户和数据策略再接入。项目本地验收不依赖该产品或外部服务 |
| [Vercel 项目指令实验](https://vercel.com/blog/agents-md-outperforms-skills-in-our-agent-evals) | 常驻短索引与按需调用的差别 | 其框架实验不能外推到 Java。保留短入口，用本项目同任务对照验证触发率 |
| [OpenAI Skill 评测](https://developers.openai.com/blog/eval-skills)、[SkillsBench](https://github.com/benchflow-ai/skillsbench) | 固定输入、独立判题、对比接入前后行为 | 用独立测试判断最终产物，不以 Agent 的自述评分。不复制外部任务数据，也不要求增加线上模型 |

### Java 工程与自动修复

| 选择 | 最适合的职责 | 限制与决定 |
|---|---|---|
| [ArchUnit](https://www.archunit.org/userguide/html/000_Index.html) | 从编译产物验证分层、依赖边和循环 | 实测可区分功能相同但分层不同的实现。首选作为独立检查器，仅导入受影响类和足够的依赖。检查目标数为零时不可放行。存量冻结功能会维护违规集合，首版不允许 Agent 自行写基线 |
| [JDK Compiler Tree API](https://docs.oracle.com/en/java/javase/25/docs/api/jdk.compiler/com/sun/source/util/JavacTask.html)、[PMD](https://docs.pmd-code.org/latest/pmd_languages_java.html)、[ast-grep](https://ast-grep.github.io/guide/introduction.html) | 解析签名、发现高风险调用、按需选择验证 | 优先复用项目已有静态工具。没有类型上下文时只做线索。必要时借助项目的 JDK 分析符号；暂不同时打包三套解析器 |
| [JUnit](https://docs.junit.org/current/running-tests/console-launcher.html)、[Surefire](https://maven.apache.org/surefire/maven-surefire-plugin/examples/rerun-failing-tests.html)、[Gradle Test](https://docs.gradle.org/current/userguide/java_testing.html) | 按任务识别实际运行的测试 | 试用版读取本次新增或更新的标准 XML 报告，不能抵抗并发伪造。重试可能写成 flakyFailure 或多条记录，不能只加总 tests。样例用 Console Launcher，生产优先项目原有构建，不能擅换框架版本 |
| [Spotless](https://github.com/diffplug/spotless/blob/main/plugin-maven/README.md#ratchet) | 与团队一致的格式检查与修复 | 仅在已有配置时采用。ratchet 限制到文件，仍可能触碰同文件的用户改动，必须复查实际补丁 |
| [OpenRewrite](https://docs.openrewrite.org/concepts-and-explanations/type-attribution) 与[配方测试](https://docs.openrewrite.org/authoring-recipes/recipe-testing) | 成熟、重复、可验证的类型感知改造 | 第二阶段再引入。只允许锁定、已测、可重复运行且第二次无差异的配方。类型不足、公共契约变化或跨模块副作用不自动应用 |
| [PIT](https://pitest.org/quickstart/) | 研究测试是否能识别被破坏的条件 | 只在关键边界或者规则研发时对目标类使用。首版先用手工反例和撤销修复实验，避免日常全量变异测试 |
| [CEL](https://cel.dev/overview/cel-overview)、[OPA](https://www.openpolicyagent.org/docs/policy-testing) | 将复杂条件表达为可测试策略 | 首版用有限条件和类型化数据。遇到大量跨条件组合时评估嵌入式 CEL；已有 OPA 策略的组织可适配。两者都不负责 Java 类型解析和业务验收 |

## 分工和成本

- **本地入口**负责项目识别、任务状态、执行范围、证据核验和错误归并。文档和仅前端修改不启动 JVM。Python 标准库单文件包已通过[集成回放](04-validation.md)。Java、构建、资源配置和数据库变更按影响选取项目任务。
- **项目构建**提供真实 classpath、编译结果、测试框架与报告。需要额外架构检查时，在独立进程中读取已生成的类，不向业务 POM 添加运行时依赖。检查器自己的 JDK 与项目编译目标分别记录。
- **Agent**负责语义、选取现有实现、修改、补充测试及复验。规则执行器只返回下一项有用动作。修改必须根治问题，如测试没有真正启动时应先找发现与环境原因，而非去改业务实现。
- **本地状态**使用按工作区和任务隔离的记录，原子写入。初版不引入集中数据库、RAG、通用工作流平台或队列。只有实测性能显示重复开销主导时才考虑进程复用。
- **按需扩大验证范围**。文档改动做链接和示例检查。私有方法修改优先跑局部回归。父构建或跨模块契约变化需要检查受影响消费者。只做局部快检不能替代已命中的强制回归。

## 一次开发的成本上限如何确定

在同机相同缓存状态下比较原项目直接执行验证与接入后的耗时，分开记录工具本身、必要构建、额外检查、模型返工。观察冷启动和热启动的中位数、长尾、无效重复执行和用户补充操作。数据不足时只列原始样本。不要把正常测试耗时包装成守望者的性能，也不通过省略必需测试降低指标。

每种候选工具先回答三个问题。它具体拦下了现有方案漏掉的哪条反例？会不会破坏已通过的正例或用户修改？能否在无账号、无额外模型、项目依赖已缓存的条件下完成日常检查？无法给出明确收益的工具保留在试验阶段。
