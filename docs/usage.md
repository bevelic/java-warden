# 安装和命令参考

[首页](../README.md) · [内部版](internal.md) · [规则目录](07-rules.md)

## 安装范围与版本

- `warden install --global` 给当前用户接入所有已检测到的适用客户端。`warden install --global -i` 支持选择客户端、钩子和最终确认。`--no-hooks` 保留 Skill，`--dry-run` 只看计划。
- `warden install --project . --hooks` 给一个可信项目添加指令和工具。该项目已经接入的客户端由项目配置接管，避免与用户钩子重复处理。`warden configure` 继续按工程保存策略。
- `--internal` 与 `--public` 二选一。使用同一个 `warden` 命令。安装内部版时先验码，切换到通用版无需访问码。普通 `plan`、`verify`、`rules` 和 `doctor` 不需要重新验码。
- 切换会同时迁移同一状态目录下已有路径记录的接入，保留已接入客户端和钩子开关。工程无需按公司归属分类。若旧版仅留目录摘要，请在原位置用 `--project` 指定。旧接入无法安全移除时保留原状。两版使用同一个 `java-warden` 目录和命令。版本切换会卸载旧接入并重新安装，保留用户维护的配置。运行时参与快照计算，切换后需要重新验证。
- `warden uninstall --global` 移除用户接入。`warden uninstall` 只移除当前项目接入。最后可用 `warden uninstall --cli-only` 移除命令。用户接入存在时不能单独删除命令。

## 只装命令，再选接入方式

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --cli-only
warden
warden doctor
```

安装后默认位置为 `~/.local/bin/warden`。如果 shell 找不到命令，先运行 `~/.local/bin/warden --version`。可在当前终端执行 `export PATH="$HOME/.local/bin:$PATH"`。安装器不会自行改 shell 启动文件，也不会替换其他同名程序或写入链接目录。

Windows 原生终端先[下载通用包](https://github.com/bevelic/java-warden/releases/latest/download/java-warden.pyz)，确认 `python` 是 Python 3.9 或更新版本。PowerShell 示例只为当前窗口补充 PATH。

```powershell
python -I .\java-warden.pyz install --cli-only
$env:Path = "$HOME\.local\bin;$env:Path"
warden --version
```

Windows 原生入口使用 `warden.cmd`，提供命令和 Skill。自动钩子请在 WSL 的项目和工具环境中单独配置。不要在 Windows 和 WSL 交替管理同一工作树。Linux、WSL 和 macOS 原生钩子要求宿主的 PATH 可运行 `python3`。

进入项目后选一种接入方式。`warden install -i` 支持终端交互，`--agents auto` 跳过未检测到的客户端。指定 `--agents codex,claude` 可以添加客户端。重复安装保留已接入项和原钩子开关，`--no-hooks` 移除本工具管理的钩子。需要删减客户端时先卸载该项目再选择。`warden install --internal --hooks` 走内部版验码流程。

- 预览用 `warden install --dry-run --hooks`。`--overwrite` 对外部改过的受管内容先做本机备份。已有的其他钩子和标记块以外的指令继续保留。冲突标记或来源未知的同名文件会停止安装。
- 更新命令请重新执行上方下载脚本。再从项目内运行 `warden install` 更新通用版，或 `warden install --internal` 验码更新内部版。只重复执行本机命令时使用当前命令已有的版本。
- 在 Git、Maven、Gradle 或已接入的项目子目录可向上定位根。多层仓库或没有常规构建入口时用 `--project` 指定根目录。安装器不会将主目录和文件系统根目录当作工程。
- 默认以中文输出，交互终端自动着色。`NO_COLOR=1`、重定向和 `--json` 不带颜色。脚本读取结果请传 `--json`，交互模式和机器输出互斥。单独执行 `warden uninstall --cli-only` 删除用户命令，不影响工程配置。
- `warden rules` 查看复核章节，`warden rules 并发 --strength 强制` 检索条款，`warden rules --all` 显示全部。`plan --focus` 按主题附带最多两条额外复核提示。检测器编号可用于 `--block`，手册编号仅用于查阅。

## 从源码接入

在本仓库运行。需要 Python 3.9+ 和 Git。已在 macOS 验证，示例中的路径换成受信任的业务仓库根目录。首次使用可附加 `--dry-run` 预览。

```sh
python3 warden/warden.py install --project /path/to/project --agents auto --hooks
```

已有单文件包时将命令中的 `warden/warden.py` 换成该包路径即可，目标机无需克隆本仓库。用 `python3 tools/package.py` 可在本机生成 `local/java-warden.pyz`。源码入口只写项目文件和按项目隔离的本地状态。发行包还会安装用户命令，可用 `--no-cli` 跳过，同版项目安装不修改全局客户端配置或构建。

运行 `warden clients` 查看命令行、桌面应用和编辑器扩展的检测结果。`--agents auto` 也可改为 `--agents chatgpt,claude-desktop,opencode,idea`。别名会归并到同一客户端，桌面和命令行共用安装文件。参见[各端能力和适用条件](03-clients.md)。

用户接入在新会话的工作目录向上查找 Maven、Gradle 文件和标准 Java 源码目录，遇到 Git 根或用户主目录停止。没有顶层构建文件的 Git 工程，还会检查根目录的 Java 文件和最多 128 个直接子项中的构建入口。深层独立模块请从模块目录打开。非 Java 目录不建立会话检查记录。钩子只读取工作区和已有证据，不执行项目构建。

## 一次小改动

例如「订单价格上限也要包含等于上限的记录」。Agent 先查当前接口的省略语义和边界，补能区分 `<` 与 `<=` 的断言，验证受影响实现，再给出简短结果。它日常使用以下入口。用户无需逐项执行。

```sh
warden plan --focus query
warden verify --run
```

- `plan` 按任务选取短提示。支持 architecture、java、build、api、query、database、logging、security、test、review、frontend。已有改动时也列出拟执行的测试。静态报告默认最多展示六条问题，`--json` 返回详情。
- `verify` 检查工作区，不启动项目构建。`--run` 才允许运行项目包装器或本机 Maven、Gradle，可能下载依赖并执行项目插件。仅限获准的可信构建。项目内安装的脚本也属于需信任的代码。收到只读请求时保持只读。
- 纯文档不启动 JVM。静态错误优先修复。常规 Java 小改优先匹配同模块的 Test 或 Tests 类，Maven 能识别子模块时选择模块及其前置依赖。未定位测试时扩大到模块或项目。构建、数据库、配置、删除或命中敏感改动时可扩大到 verify 或 check。大范围验证前核对集成测试副作用。
- 比较运行前后的 XML 报告。必需测试跳过、同名异包或异模块代替、测试数为零、重试不稳定或报告未更新时不能沿用成功。相同工作区、策略、运行时代码、选定环境与测试计划的有效成功记录最多复用 300 秒。`--refresh` 跳过复用，外部数据库、依赖或工具链变化时应使用它。默认超时 300 秒。
- 结束事件本身不执行构建。收到有效会话起点后，若出现待检查的代码变化或已知失败，会请求原会话继续处理。相同代码和相同缺口只请求一次。缺工具、用户取消、只读或授权不足时应说明限制，不能无限重试。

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

- 诊断核对受管文件及实际收到的事件。同一会话出现 SessionStart 和 Stop 才计入配对记录，配置更改后重新观察。事件来自本机标准输入，不能证明宿主身份或授权，也不能证明 Agent 已修复问题。安装写入 .java-warden/runtime、项目指令标记块、各端技能及所选钩子。钩子涉及 .codex/hooks.json、.claude/settings.local.json，命令含本机绝对路径。检查 Git 差异，勿将本机路径带入共享配置。
- 备份、策略和记录默认存于 `~/.local/state/java-warden/<工作区摘要>/`，可用绝对路径 XDG_STATE_HOME 改变状态根。备份可能含原有设置，保持私有。不要在卸载前移动工程或清除状态。受管文件有外部编辑时拒绝覆盖。卸载保留后续用户修改，冲突时报告 partial。备份文件 backup-*.json 按相对路径保存十六进制原始字节。
- Git 根目录按 HEAD 与最终工作区比较，包含未跟踪且未忽略的文件。未提交的已有修改可能同时影响检查，禁止顺手改用户代码。无 Git 时检查非构建目录中的文件。无法代替提交区验证、独立评审或针对恶意客户端的隔离。暂不接管最终回复通道。
- 完整复现见[验收记录](04-validation.md)与[四组 Java 实验](../research/probe/README.md)。设计文档还包含长期目标，当前接口以命令帮助为准。
