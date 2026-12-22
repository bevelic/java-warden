# 安装和命令参考

[首页](../README.md) · [内部版](fincone.md) · [规则目录](07-rules.md)

## 从源码接入

在本仓库运行。需要 Python 3.9+ 和 Git。已在 macOS 验证，示例中的路径换成受信任的业务仓库根目录。首次使用可附加 `--dry-run` 预览。

```sh
python3 warden/warden.py install --project /path/to/project --agents auto --hooks
```

已有单文件包时将命令中的 `warden/warden.py` 换成该包路径即可，目标机无需克隆本仓库。用 `python3 tools/package.py` 可在本机生成 `local/java-warden.pyz`。安装只写项目文件和按项目隔离的本地状态，不修改全局客户端配置或构建。建议先在试点工作树使用。

| 客户端 | 项目入口 | 当前交付前保障 |
|---|---|---|
| Codex | AGENTS.md 与 .agents/skills | 可选 SessionStart 和 Stop。隔离环境中实际发现中文名，仍须客户端信任项目和钩子 |
| Claude Code | CLAUDE.md 与 .claude/skills | 可选 SessionStart 和 Stop。已验证配置合并与模拟事件 |
| Kimi Code、ZCode、OpenCode | AGENTS.md 与各自的 .kimi、.zcode、.opencode 下的 skills | 通过指令主动执行，暂未安装原生结束钩子 |

`auto` 根据 PATH 及项目目录初选。可以明确指定 `--agents codex,claude,kimi,zcode,opencode` 或其中一部分。安装后开启新会话并按客户端提示确认信任。多端共享工程时还需核对兼容目录和同名技能的实际优先级。安装包不会代替用户信任项目。

## 一次小改动

例如「订单价格上限也要包含等于上限的记录」。Agent 先查当前接口的省略语义和边界，补能区分 `<` 与 `<=` 的断言，验证受影响实现，再给出简短结果。它日常使用以下入口。用户无需逐项执行。

```sh
python3 .java-warden/runtime/warden.py plan --focus query
python3 .java-warden/runtime/warden.py verify --run
```

- `plan` 按任务选取短提示。支持 architecture、java、build、api、query、database、logging、security、test、review、frontend。已有改动时也列出拟执行的测试。静态报告默认最多展示六条问题，`--json` 返回详情。
- `verify` 检查工作区，不启动项目构建。`--run` 才允许运行项目包装器或本机 Maven、Gradle，可能下载依赖并执行项目插件。仅限获准的可信构建。项目内安装的脚本也属于需信任的代码。收到只读请求时保持只读。
- 纯文档不启动 JVM。静态错误优先修复。常规 Java 小改优先匹配同模块的 Test 或 Tests 类，Maven 能识别子模块时选择模块及其前置依赖。未定位测试时扩大到模块或项目。构建、数据库、配置、删除或命中敏感改动时可扩大到 verify 或 check。大范围验证前核对集成测试副作用。
- 比较运行前后的 XML 报告。必需测试跳过、同名异包或异模块代替、测试数为零、重试不稳定或报告未更新时不能沿用成功。相同工作区、策略、运行时代码、选定环境与测试计划的有效成功记录最多复用 300 秒。`--refresh` 跳过复用，外部数据库、依赖或工具链变化时应使用它。默认超时 300 秒。
- 结束事件本身不执行构建。收到有效会话起点后，若出现待检查的代码变化或已知失败，会请求原会话继续处理。相同快照只请求一次。缺工具、用户取消、只读或授权不足时应说明限制，不能无限重试。

| 状态与退出码 | 含义与处理 |
|---|---|
| checked · 0 | 已启用的机器检查通过。Agent 仍需核对警告、需求行为和未覆盖部分 |
| repair · 1 | 本次新增阻断项、编译定位或用例失败。修复根因并复验 |
| incomplete / stale · 2 | 证据不足或验证期间输入变化。先查原因，禁止声称通过 |
| 错误 · 3 | 运行环境、配置或文件异常。排除后再验。参数语法错误由 argparse 返回 2 |

## 绑定项目约定

默认 `general`。按项目可选择 `layered` 关注分层及查询契约，或 `modular` 关注枚举、持久层与测试命名。一个工作区选一个策略。示例将该项目确认的两条要求升级为阻断，并指定必须实际运行的回归类。测试类名仅为示例。

```sh
python3 .java-warden/runtime/warden.py configure --profile layered \
  --block JAVA.ARCH.PERSISTENCE_BOUNDARY --block TEST.DISABLED --require PriceTest
```

`--block` 和 `--require` 可重复且累加，也能在安装时使用。显式 `--clear-blocks` 或 `--clear-requirements` 才会清空对应自定义清单。切换策略前确认规则在新策略下仍适用。策略调整需项目所有者授权，Agent 不得以修改策略绕过失败。

[检查清单](07-rules.md)标明适用条件与局限。默认阻断直接记录指定凭据变量、POM 语法错误和显式调试断点。其他匹配由 Agent 结合上下文判断。前端目前只有局部静态检测，须另外核对工程 lint、类型与接口契约。Java 文本匹配不能证明真实依赖图、鉴权或运行时脱敏。未找到行为对应测试时，全套构建通过也不能证明需求已满足。

## 状态、范围与撤销

```sh
python3 warden/warden.py doctor --project /path/to/project
python3 warden/warden.py uninstall --project /path/to/project
```

- 诊断只确认受管文件，不能代替客户端实际运行。安装写入 .java-warden/runtime、项目指令标记块、各端技能及所选钩子。钩子涉及 .codex/hooks.json、.claude/settings.local.json，命令含本机绝对路径。检查 Git 差异，勿将本机路径带入共享配置。
- 备份、策略和记录默认存于 `~/.local/state/java-warden/<工作区摘要>/`，可用绝对路径 XDG_STATE_HOME 改变状态根。备份可能含原有设置，保持私有。不要在卸载前移动工程或清除状态。受管文件有外部编辑时拒绝覆盖。卸载保留后续用户修改，冲突时报告 partial。改变客户端组合或钩子开关前先记下配置，卸载后重新安装。
- Git 根目录按 HEAD 与最终工作区比较，包含未跟踪且未忽略的文件。未提交的已有修改可能同时影响检查，禁止顺手改用户代码。无 Git 时检查非构建目录中的文件。无法代替提交区验证、独立评审或针对恶意客户端的隔离。暂不接管最终回复通道。
- 完整复现见[验收记录](04-validation.md)与[四组 Java 实验](../research/probe/README.md)。设计文档还包含长期目标，当前接口以命令帮助为准。
