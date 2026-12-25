# 安装和命令参考

[首页](../README.md) · [规则目录](07-rules.md)

## 菜单与帮助

在终端输入 `warden` 打开菜单。输入编号执行操作，输入 `m` 返回菜单，回车或 `q` 退出。检测到 Java 项目时，菜单还会提供代码检查和项目配置。菜单中的代码检查不会运行构建。输入或输出重定向时，无参命令直接显示帮助并退出。

| 操作 | 常用命令 | 其他写法 |
|---|---|---|
| 查看帮助 | `warden help` | `warden --help`、`warden -h` |
| 查看命令选项 | `warden help install` | `warden install --help`、`warden install help` |
| 查看版本 | `warden version` | `warden --version`、`warden -v`、`warden -V` |
| 查看全局状态 | `warden doctor --global` | `warden status -g` |
| 检查改动 | `warden verify` | `warden check` |
| 更新程序 | `warden update` | `warden upgrade` |

命令名和客户端名称不区分大小写。`--agents` 支持中英文逗号，例如 `--agents Codex，Claude`。`--json` 和 `--global` 也可以放在支持它们的子命令前。拼写错误时只提示相近的命令。

## 更新程序

运行 `warden update --check` 查询 GitHub 上的最新正式版，只获取版本信息。只有主动调用更新命令时才检查新版本。

默认查询 [GitHub Releases API](https://api.github.com/repos/bevelic/java-warden/releases/latest)。遇到 HTTP 504 等临时错误时重试一次。接口仍不可用时，从[最新发布页](https://github.com/bevelic/java-warden/releases/latest)的跳转地址读取版本号。两个入口都失败时会分别报告原因并保留本机安装。

运行 `warden update` 时，程序会列出更新范围。确认后，程序下载对应版本的安装包，核对 SHA-256 和版本号，再更新本机命令、已有全局配置和单独安装过的项目。未找到的项目目录会跳过。原客户端名单、自动检查开关和项目规则会保留。如果发现文件冲突，先解决冲突再重试。已安装的正式版不会降级。

脚本可用 `warden update --check --json` 查询，或用 `warden update --yes --json` 确认安装。需要确认时，非交互调用和 JSON 模式返回 `confirmation_required`，退出码为 2。旧版本没有 `update` 命令时，先按原安装方式安装新版。

## 安装范围

- `warden install --global` 给当前用户接入所有已检测到的适用客户端。`warden install --global -i` 支持选择客户端、钩子和最终确认。`--no-hooks` 保留 Skill，`--dry-run` 只看计划。
- `warden install --project . --hooks` 给一个可信项目添加指令和工具。新项目默认继承已有用户钩子，显式启用或关闭会覆盖对应客户端的用户钩子。`warden configure` 继续按工程保存策略。
- `warden uninstall --global` 移除用户接入。`warden uninstall` 只移除当前项目接入。最后可用 `warden uninstall --cli-only` 移除命令。用户接入存在时不能单独删除命令。

## 覆盖安装

直接按原安装范围重跑安装命令，无需先卸载。安装器先检查文件和配置，有冲突时停止写入。升级会显示原版本和新版本，同版本只更新有变化的内容。缺失文件会自动补齐，手动修改过的文件先用 `--dry-run` 检查，再决定是否用 `--overwrite` 备份并覆盖。

全局安装支持把各客户端的 `skills/java-warden` 目录链接到 `~/.agents/skills/java-warden`。多个客户端共用一份 Skill，安装器会保留链接。移除单个客户端时，其他已接入客户端仍需使用的文件会保留。项目目录、客户端根目录和单个文件上的符号链接不在此范围内。

## 只装命令，再选接入方式

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --cli-only
warden
warden doctor
```

安装后默认位置为 `~/.local/bin/warden`。如果 shell 找不到命令，先运行 `~/.local/bin/warden --version`。可在当前终端执行 `export PATH="$HOME/.local/bin:$PATH"`。安装器不会自行改 shell 启动文件，也不会替换其他同名程序或写入链接目录。

Windows 原生终端先[下载安装包](https://github.com/bevelic/java-warden/releases/latest/download/java-warden.pyz)，确认 `python` 是 Python 3.9 或更新版本。PowerShell 示例只为当前窗口补充 PATH。

```powershell
python -I .\java-warden.pyz install --cli-only
$env:Path = "$HOME\.local\bin;$env:Path"
warden --version
```

Windows 原生入口使用 `warden.cmd`，提供命令和 Skill。自动钩子请在 WSL 的项目和工具环境中单独配置。不要在 Windows 和 WSL 交替管理同一工作树。Linux、WSL 和 macOS 原生钩子要求宿主的 PATH 可运行 `python3`。

进入项目后选一种接入方式。`warden install -i` 支持终端交互，`--agents auto` 跳过未检测到的客户端。指定 `--agents codex,claude` 可以添加客户端。重复安装保留已接入项和原钩子开关，`--no-hooks` 移除本工具管理的钩子。用 `--replace-agents` 替换名单，交互安装的确认名单也按替换处理。`warden uninstall --agents claude --dry-run` 预览单端移除，去掉 `--dry-run` 后执行。`--inherit-hooks` 让项目继承已有用户钩子。

- 预览用 `warden install --dry-run --hooks`。`--overwrite` 对外部改过的受管内容先做本机备份。已有的其他钩子和标记块以外的指令继续保留。冲突标记或来源未知的同名文件会停止安装。
- 运行 `warden install` 调整客户端和项目配置时，使用本机已有版本。
- 在 Git、Maven、Gradle 或已接入的项目子目录可向上定位根。多层仓库或没有常规构建入口时用 `--project` 指定根目录。安装器不会将主目录和文件系统根目录当作工程。
- 默认以中文输出，交互终端自动着色。`NO_COLOR=1`、重定向和 `--json` 不带颜色。脚本读取结果请传 `--json`，交互模式和机器输出互斥。单独执行 `warden uninstall --cli-only` 删除用户命令，不影响工程配置。
- `warden rules` 查看目录，`warden rules 时区` 跨库检索，`warden rules --topic database` 只看数据库实践，`warden rules JW-DB-04` 查看具体做法和验证方法。`--all` 展开匹配项。
- `warden rules 并发 --strength 强制` 只查手册。主题和手册强度属于不同的筛选范围，不能同时使用。只有检测规则编号可用于 `--block`。
- `plan` 和 `verify` 根据检测结果、新增代码和文件名分别附最多两条和一条复核提示。`plan --focus` 可选主题。使用 `--staged` 时只从暂存内容选择提示，不运行构建。

## 从源码接入

在本仓库运行。需要 Python 3.9+ 和 Git。已在 macOS 验证，示例中的路径换成受信任的业务仓库根目录。首次使用可附加 `--dry-run` 预览。

```sh
python3 warden/warden.py install --project /path/to/project --agents auto --hooks
```

已有单文件包时将命令中的 `warden/warden.py` 换成该包路径即可，目标机无需克隆本仓库。用 `python3 tools/package.py` 可在本机生成 `local/java-warden.pyz`。源码入口只写项目文件和按项目隔离的本地状态。发行包还会安装用户命令，可用 `--no-cli` 跳过，同版项目安装不修改全局客户端配置或构建。

运行 `warden clients` 查看已发现客户端的用户级与项目级接入方式。用 `warden clients --details` 展开检测来源、兼容条件及未检测名单。`--agents auto` 也可改为 `--agents chatgpt,claude-desktop,opencode,idea`。别名会归并到同一客户端，桌面和命令行共用安装文件。参见[各端能力和适用条件](03-clients.md)。

用户接入在新会话的工作目录向上查找 Maven、Gradle 文件和标准 Java 源码目录，遇到 Git 根或用户主目录停止。没有顶层构建文件的 Git 工程，还会检查根目录的 Java 文件和最多 128 个直接子项中的构建入口。深层独立模块请从模块目录打开。非 Java 目录不建立会话检查记录。钩子只读取工作区和已有证据，不执行项目构建。

## 一次小改动

例如「订单价格上限也要包含等于上限的记录」。Agent 先查当前接口的省略语义和边界，补能区分 `<` 与 `<=` 的断言，验证受影响实现，再给出简短结果。它日常使用以下入口。用户无需逐项执行。

```sh
warden plan --focus query
warden verify --run
```

- `plan` 按任务选取短提示。支持 architecture、java、build、api、query、database、logging、security、test、review、frontend。已有改动时也列出拟执行的测试。静态报告默认最多展示六条问题，`--json` 返回详情。
- `verify` 检查工作区，不启动项目构建，不采纳手动构建遗留的 XML 报告。`--run` 才允许运行项目包装器或本机 Maven、Gradle，可能下载依赖并执行项目插件。仅限获准的可信构建。项目内安装的脚本也属于需信任的代码。收到只读请求时保持只读。
- 纯文档不启动 JVM。静态错误优先修复。常规 Java 小改优先匹配同模块的 Test 或 Tests 类，Maven 能识别子模块时选择模块及其前置依赖。未定位测试时扩大到模块或项目。构建、数据库、配置、删除或命中敏感改动时可扩大到 verify 或 check。大范围验证前核对集成测试副作用。
- 比较运行前后的 XML 报告。必需测试跳过、同名异包或异模块代替、测试数为零、重试不稳定或报告未更新时不能沿用成功。相同工作区、策略、运行时代码、选定环境与测试计划的有效成功记录最多复用 300 秒。`--refresh` 跳过复用，外部数据库、依赖或工具链变化时应使用它。默认超时 300 秒。
- 结束事件本身不执行构建。收到有效会话起点后，若出现待检查的代码变化或已知失败，会请求原会话继续处理。相同代码和相同缺口只请求一次。缺工具、用户取消、只读或授权不足时应说明限制，不能无限重试。

| 状态与退出码 | 含义与处理 |
|---|---|
| checked · 0 | 已启用的机器检查通过。Agent 仍需核对警告、需求行为和未覆盖部分 |
| repair · 1 | 本次新增阻断项、编译定位或用例失败。修复根因并复验 |
| incomplete / stale · 2 | 证据不足或验证期间输入变化。先查原因，禁止声称通过 |
| 错误 · 3 | 运行环境、配置或文件异常。排除后再验。参数语法错误由 argparse 返回 2 |

## 延续同一任务

```sh
warden plan --intent develop --path core --path billing --focus api
# 将 TASK 换成上一步返回的 16 位任务编号
warden verify --task "$TASK" --run --expect PriceTest.inclusive
warden verify --staged
warden doctor --details
```

开发从修改前的快照开始。指定 `--task` 后，期间的提交仍按起点核对，发生分支历史重写时需要重新确认。`--path` 可重复，路径相对工程根目录，绑定后新增选区采用并集。并行任务明确声明相同文件时先处理重叠。没有可靠写入事件时，工具无法仅靠差异分辨每一行的作者。任务可在 24 小时内续用，同会话新任务会关闭旧任务。

`--intent verify` 核验已有修改。只读评审用 `review` 或直接阅读，文档用 `docs`，普通问答用 `read`。只读意图不会启动构建。未识别任务只观察。`--expect` 可重复，绑定普通测试类和方法名，缺少对应报告时不会报通过。参数化、动态或自定义名称需要独立核实。`--staged` 单独读取索引，不切换分支、不暂存文件，代码的行为证明保持未完成。

`warden configure --delivery observe` 只记录潜在补验需求，`hook_events` 的 `would_request` 供本地对照。`warden configure --delivery auto` 恢复适用客户端的有界补验。两种方式都保留 `verify` 主动检查。

脚本读取 `--json` 时，`decision` 表示检查执行结果，`coverage` 列出范围和证据，`task.verdict` 区分 `ready`、`needs_work`、`blocked`、`not_applicable`。只交付已证实的部分。`review` 项需要结合业务判断，`delivery` 相关诊断用于排查客户端有没有续做，不能用来证明业务正确。构建证据的五分钟有效期从实际检查计时，命中缓存不会延长有效期。

## 绑定项目约定

默认 `general`。按项目可选择 `layered` 关注分层及查询契约，或 `modular` 关注枚举、持久层与测试命名。一个工作区选一个策略。示例将该项目确认的两条要求升级为阻断，并指定必须实际运行的回归类。测试类名仅为示例。

```sh
python3 .java-warden/runtime/warden.py configure --profile layered \
  --block JAVA.ARCH.PERSISTENCE_BOUNDARY --block TEST.DISABLED --require PriceTest
```

`--block` 和 `--require` 可重复且累加，也能在安装时使用。显式 `--clear-blocks` 或 `--clear-requirements` 才会清空对应自定义清单。切换策略前确认规则在新策略下仍适用。策略调整需项目所有者授权，Agent 不得以修改策略绕过失败。

例如，工程采用 `created_at` 和 `updated_at`，`api` 模块约定 `get` 必有、`find` 可缺。以下命令还把“账号缺失”绑定到实际测试。请先确认项目使用这些约定和用例名。

```sh
warden configure --contract audit_time_fields=at
warden configure --module api --contract single_lookup=get_required_find_optional
warden configure --proof single_lookup=AccountTest.missing
```

更具体的模块选项优先。`--proof` 在项目层设置，相关变更命中已选契约时才要求提供该方法的执行证据。`warden configure --module api --clear-contracts` 恢复该模块的继承，`warden configure --clear-contracts` 清空项目层选项和行为用例，保留模块覆盖。分支保护、改动规模和历史重写留给团队流程核实。

[检查清单](07-rules.md)标明适用条件与局限。默认阻断直接记录指定凭据变量、POM 语法错误和显式调试断点。其他匹配由 Agent 结合上下文判断。前端目前只有局部静态检测，须另外核对工程 lint、类型与接口契约。Java 文本匹配不能证明真实依赖图、鉴权或运行时脱敏。未找到行为对应测试时，全套构建通过也不能证明需求已满足。

## 状态、范围与撤销

```sh
python3 warden/warden.py doctor --project /path/to/project
python3 warden/warden.py uninstall --project /path/to/project
```

- 诊断核对受管文件及实际收到的事件。同一会话出现 SessionStart 和 Stop 才计入配对记录，配置更改后重新观察。事件来自本机标准输入，不能证明宿主身份或授权，也不能证明 Agent 已修复问题。安装写入 .java-warden/runtime、项目指令标记块、各端技能及所选钩子。钩子涉及 .codex/hooks.json、.claude/settings.local.json，命令含本机绝对路径。检查 Git 差异，勿将本机路径带入共享配置。
- 备份、策略和记录默认存于 `~/.local/state/java-warden/<工作区摘要>/`，可用绝对路径 XDG_STATE_HOME 改变状态根。备份可能含原有设置，保持私有。不要在卸载前移动工程或清除状态。受管文件有外部编辑时拒绝覆盖。卸载保留后续用户修改，冲突时报告 partial。备份文件 backup-*.json 按相对路径保存十六进制原始字节。
- Git 根目录按 HEAD 与最终工作区比较，包含未跟踪且未忽略的文件。未提交的已有修改可能同时影响检查，禁止顺手改用户代码。无 Git 时检查非构建目录中的文件。无法代替提交区验证、独立评审或针对恶意客户端的隔离。暂不接管最终回复通道。
- 完整复现见[验收记录](04-validation.md)与[四组 Java 实验](../research/probe/README.md)。设计文档还包含长期目标，当前接口以命令帮助为准。
