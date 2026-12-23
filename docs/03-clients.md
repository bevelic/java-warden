# 03 · 客户端与自动补验

[项目首页](../README.md) · [安装与命令](usage.md) · [实测记录](04-validation.md)

运行 `warden clients` 查看本机识别结果。选择实际执行任务的 Agent。例如，在 VS Code 使用 Codex 扩展时选 `codex`，使用 Copilot 会话时选 `copilot`。使用 Claude Desktop 时打开本地 Code 页，使用 ChatGPT.app 时进入本地 Codex 工程。普通聊天不会执行项目检查。

## 18 个适配目标

表中路径按「项目 / 用户」排列，用户路径相对主目录。两个范围路径相同时只写一次。路径指向自动化配置，Skill 另行安装。项目默认继承用户钩子。使用 `--hooks` 或 `--no-hooks` 显式覆盖，`--inherit-hooks` 恢复继承。用户模式默认启用。表中协议说明适用于 macOS、Linux 和 WSL 的本地客户端。Windows 原生提供命令、指令和 Skill，未写入 Shell 钩子。

| 目标与选择参数 | 配置路径 | 结束机制与验收范围 |
|---|---|---|
| [Codex](https://developers.openai.com/codex/hooks/) `codex` | `.codex/hooks.json` | Stop 请求继续。CLI 已实测，需在 `/hooks` 审核。桌面及 IDE 要使用同一执行环境 |
| [Claude Code](https://code.claude.com/docs/en/hooks) `claude` | `.claude/settings.local.json` / `.claude/settings.json` | Stop 请求继续。CLI 已实测，[桌面本地 Code](https://code.claude.com/docs/en/desktop#shared-configuration) 共享配置 |
| [OpenCode](https://github.com/anomalyco/opencode/blob/dev/packages/plugin/src/README.md) `opencode` | `.opencode/plugins/` / `.config/opencode/plugins/` | CLI 2.6.7 已实测。实验接口 `experimental.idle` 在进入空闲前接收合成消息，旧接口保留 Skill |
| [ZCode](https://zcode.z.ai/cn/docs/hooks) `zcode` | `.zcode/config.json` / `.zcode/cli/config.json` | 自研 Agent 的同步 Stop。已测 Skill 发现及事件处理，需启用并审核钩子 |
| [Kimi Code](https://moonshotai.github.io/kimi-code/en/customization/hooks) `kimi` | 仅用户 `.kimi-code/config.toml` | Stop 退出码 2，最多补验一次。2.10.2 非交互试验收到启动和提交提示事件，未观察到 Stop |
| [GitHub Copilot](https://docs.github.com/en/copilot/reference/hooks-reference) `copilot` | `.github/hooks/` / `.copilot/hooks/` | `agentStop` 请求继续。[VS Code](https://code.visualstudio.com/docs/agent-customization/hooks) 需选择 Copilot 会话，旧 Local 配置另有协议 |
| [Cursor / Grok Build](https://docs.grok.com/build/agents-window/hooks) `cursor` | `.cursor/hooks.json` | Agents Window 正常完成后接受 `followup_message`。[新版终端](https://docs.grok.com/build/features/hooks) 另选 `grok`，`.grok/hooks/` 只记录状态 |
| [Antigravity](https://antigravity.google/docs/hooks/?tab=cli) `antigravity` | `.agents/hooks.json` / `.gemini/config/hooks.json` | 按名称注册。只在首次调用建立任务基线，正常空闲的 Stop 使用 `decision=continue` |
| [Qwen Code](https://github.com/QwenLM/qwen-code-docs/blob/main/website/content/en/users/features/hooks.md) `qwen` | `.qwen/settings.json` | Stop 请求继续，0.31.0 真实 CLI 已实测 |
| [Qoder](https://docs.qoder.com/cli/hooks) `qoder` / [国内版](https://docs.qoder.cn/cli/hooks) `qoder-cn` | `.qoder/settings.json`，国内版用户为 `.qoder-cn/settings.json` | Stop 退出码 2，反馈写入 stderr。项目级配置去重 |
| [TRAE IDE](https://docs.trae.cn/ide_hook-configuration-reference) `trae` / `trae-cn` | `.trae/hooks.json`，国内版用户为 `.trae-cn/hooks.json` | Stop 阻断后接收下一条请求。按国内版协议实现，国际版本需单独确认 |
| [TraeCode CLI 2.0](https://docs.trae.cn/cli_hooks?lang=zh) `trae-cli` | `.trae/cli/hooks.json` | 独立于 IDE，Stop 返回 block。需审核钩子，旧版 CLI 请先确认兼容性 |
| [Factory Droid](https://docs.factory.com/harness/hooks) `droid` | `.factory/hooks.json` | 独立事件映射，Stop 的 reason 作为下一条指令 |
| [Devin Local](https://docs.devin.ai/cli/extensibility/hooks/overview) `devin` | `.devin/hooks.v1.json` / `.config/devin/config.json` | 本地 CLI 与 Desktop 的 Stop 请求继续。缺少 cwd 时按钩子进程的工作目录识别 |
| [WorkBuddy / CodeBuddy Code](https://www.codebuddy.ai/docs/cli/hooks) `codebuddy` 或 `workbuddy` | `.codebuddy/settings.json` | v1.16+ Beta。Stop 用 `continue=false` 和 reason，需在 `/hooks` 审核 |
| [Kiro](https://kiro.dev/docs/hooks/) `kiro` | `.kiro/hooks/` | CLI V3、IDE 1.x 采用 v1 独立文件。全局仅 CLI V3。主 Agent 收到反馈后能否自动继续须实测 |
| [Kilo Code](https://kilo.ai/docs/automate/extending/plugins) `kilo` | `.kilo/plugin/` / `.config/kilo/plugin/` | 7.10.0 常驻服务已实测。主会话正常结束后追加一次请求。单次 `kilo run` 可能先退出，`KILO_PURE=1` 会停用插件 |
| [Gemini CLI](https://geminicli.com/docs/hooks/reference/) `gemini` | `.gemini/settings.json` | `AfterAgent` 反馈 deny。保留兼容，新增接入可参考[迁移说明](https://geminicli.com/) |

未标注原生实测的项目已检查配置和协议样例，仍需在实际客户端确认调度。CLI、桌面、IDE、区域发行版和云端分别验收。自定义配置目录、WSL、容器、远程 SSH 和多根工作区可能指向另一套文件。请在执行代码的环境中安装和诊断。用户已禁用的钩子不会由安装器主动打开。

## 一次任务的验证

1. 启动时，适配器在本地 Java 工程建立初始快照。客户端提供用户提示事件时，每条新任务单独建立基线。插件使用自身的会话事件。状态文件不保存提示词、对话或源码。
2. Agent 根据 Skill 选择检查和必要测试。构建需要工程可信且已获授权。钩子自身不执行构建，不调用模型。
3. 准备结束时比对代码变化和当前验证证据。若修复后又有修改，可再次补验。工作区和缺口相同时停止重复请求。缺少构建工具、依赖无法解析或超时时保留未验证结论。
4. 一次任务通常最多请求三次。Kimi、Kiro 和 Kilo 最多一次，终端观察模式不发请求。客户端限制可以进一步减少次数。对取消、异常、后台任务和无法确定所属会话的事件采取保守处理。客户端已经展示的流式回复不能撤回。

只读、评审和无法判断的请求不会仅因其他进程保存文件而要求续做。客户端未提供可靠任务上下文时，Agent 仍可在开发前主动执行 `warden plan --intent develop`，使用返回编号验证。`warden configure --delivery observe` 用于只观察、不请求补验。

### 读懂诊断

运行 `warden doctor` 查看当前工程，`warden doctor --json` 提供 `levels`、`verification` 和 `hook_events`。`warden doctor --details` 展开历史记录。`runtime_verified` 反映已观察到的配对事件，当前任务还需单独核对。`blocked` 只说明曾经请求补验。`continued` 表示同一任务后来收到了带续做标记的结束事件。

| 证据 | 说明 |
|---|---|
| L1 | 受管配置完整，等待客户端执行 |
| L2 | 本项目当前快照有检查记录，仍需看 `verification` 的实际结论 |
| L3 | 已观察到补验后的续做回调，检查不一定通过 |
| L4 | 续做结束时通过，当前快照仍与有效记录匹配 |

等级描述可观察到的证据。主动一次通过的任务可以只有 L2，直接查看 `verification=checked`。无需为提高等级额外触发补验。五分钟后或代码、策略、环境变化后，旧证据不能证明当前结果。状态为 `stalled`、`limit`、`unavailable` 时请核实缺少的条件。事件可以模拟，检查器无法仅靠事件证明宿主身份、业务正确性或模型是否自主完成修复。

## 基础兼容

VS Code、Junie、Zed、Windsurf 支持用户级和项目级 Skill。Cline 只写项目 Skill，JetBrains 和 Roo Code 只写项目规则。Windsurf 项目另有规则。使用相应 Agent 的扩展时按上表选择。`--agents idea` 可为 IntelliJ IDEA 和 Android Studio 写入项目规则。仅安装编辑器不会启用其他 Agent 的钩子。

[返回首页](../README.md) · [命令参考](usage.md) · [验证记录](04-validation.md)
