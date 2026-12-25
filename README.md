# ![Java Warden · Java 守望者](docs/assets/hero.svg)

<p align="center">
  <a href="https://github.com/bevelic/java-warden/releases/latest"><img alt="最新版本" src="https://img.shields.io/github/v/release/bevelic/java-warden?color=008a79"></a>
  <a href="https://github.com/bevelic/java-warden/actions/workflows/release.yml"><img alt="发布检查" src="https://github.com/bevelic/java-warden/actions/workflows/release.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="MIT 许可证" src="https://img.shields.io/badge/core-MIT-3264a8"></a>
</p>

<p align="center">
  <a href="#快速安装">安装</a> · <a href="#实际效果">看例子</a> · <a href="#客户端支持">支持的工具</a> · <a href="#工作流程">实现原理</a> · <a href="#测试选择与复验">测试</a> · <a href="#规范覆盖范围">规则</a> · <a href="#确认接入生效">诊断</a> · <a href="#常见问题">维护</a>
</p>

**Java Warden 让编程 Agent 在交付 Java 改动前检查代码、修复问题，并验证最后一次修改。** 你照常描述需求，Agent 按项目约定开发。Warden 根据实际差异选择检查和测试，核对本次构建产生的报告。如果 Agent 漏了验证，支持续做的客户端可以把原因交回原会话。

- **按改动选择测试**。改一个类优先找对应的回归用例，只改 Markdown 不启动 JVM。
- **高风险改动扩大检查**。命中权限、接口、数据库或构建等风险特征时，提示 Agent 核对拒绝路径、兼容性和调用方。
- **交付看最终代码**。测试全跳过、必测类没跑、验证中途代码又变了，都不会得到通过结论。

检查器在本机运行，复用项目的 Maven 或 Gradle，无需额外配置模型、API Key、MCP 服务或 CI。代码由当前 Agent 修改，Warden 不自行调用模型。

## 快速安装

在 **macOS、Linux 或 WSL** 上准备 Python 3.9+ 和 curl。Git 工程还需 Git，运行测试时需项目对应的 JDK 和构建工具。执行一次即可为当前用户接入已检测到的客户端。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh \
  | sh -s -- --global
```

[审阅安装脚本](install.sh) · [下载单文件安装包](https://github.com/bevelic/java-warden/releases/latest/download/java-warden.pyz) · [发行文件与 SHA-256](https://github.com/bevelic/java-warden/releases/latest)

安装后，输入 `warden` 打开菜单。输入 `warden help` 查看命令，或用 `warden help install` 查看单个命令的选项。

1. 运行 `warden clients`，确认你使用的 Agent 已被发现。缺少的客户端会跳过，需要手动选择时运行 `warden install --global -i`。
2. 按客户端提示审核钩子。使用 Codex 时，在 `/hooks` 中核对 Warden 的 `SessionStart`、`UserPromptSubmit` 和 `Stop`。审核后**新开一个本地代码会话**。
3. 在可信 Java 工程里请 Agent 完成一次代码修改。回复后立即在同一工程执行 `warden doctor`，查看[实际触发和检查结果](#确认接入生效)。

> [!IMPORTANT]
> 检测到应用、安装了 Skill、收到结束事件、最终代码通过检查，是四件不同的事。需要自动补验时，先看[你的客户端支持哪种方式](#客户端支持)。

<details>
<summary><strong>只装一个工程、指定客户端，或先预览安装内容</strong></summary>

只接入当前工程时，在可信项目根目录执行下面的命令。项目模式默认不开钩子，示例显式启用。安装器会写入项目指令、Skill、运行时及所选客户端的配置，提交前请检查 Git 差异。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh \
  | sh -s -- --project . --agents codex,claude --hooks
```

将 `codex,claude` 改成下表的参数，或用 `auto` 自动识别。安装命令末尾加 `--dry-run` 可在写入前查看计划。若只想安装 `warden` 命令，暂不改客户端或项目配置，可执行以下命令。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh \
  | sh -s -- --cli-only
```

</details>

<details>
<summary><strong>Windows、离线安装和远程开发</strong></summary>

先从[发行页](https://github.com/bevelic/java-warden/releases/latest)下载 `java-warden.pyz`，核对同一版本的 `SHA256SUMS`，再到文件所在目录运行。Windows PowerShell 使用下面的命令。

```powershell
python -I .\java-warden.pyz install --global
$env:Path = "$HOME\.local\bin;$env:Path"
warden clients
```

macOS 和 Linux 离线安装用 `python3 -I java-warden.pyz install --global`。实际构建仍可能需要下载依赖。

Windows 原生支持命令、指令与 Skill。需要 Hooks 或插件时，在 WSL 里运行客户端并安装 Warden。SSH、容器和远程 IDE 也应在**实际运行 Agent 和构建工具的环境**安装。不要让 Windows 和 WSL 交替管理同一工作树。

</details>

## 实际效果

> 订单价格等于上限时也应该允许通过，帮我修复这个边界问题。

上限是 `3`，只测价格 `2`，无论代码写成 `<` 还是 `<=` 都会通过。真正能区分两种行为的断言是 `assertTrue(new Price().within(3, 3))`。

![价格边界回归。旧实现使用小于，PriceTest.java 第 5 行失败。改成小于等于后，一个测试通过，零个跳过。相同输入再次检查时复用结果。](docs/assets/boundary.svg)

**Agent 可以这样交付**

> 已修复价格等于上限时被拒绝的问题。`PriceTest` 在旧实现上复现了问题，修复后 1 个用例通过，0 个跳过。

如果 Agent 随后又改了 `Price.java`，刚才的通过记录就不再适用于新代码。若它直接结束，会话钩子可以要求它再验证一次。若缺少 JDK 或构建依赖，Agent 应说明哪些行为还没验证。

<details>
<summary>在临时 Maven 工程中复现</summary>

在本仓库根目录运行，需要 Python 3.9+、Git、JDK 17+ 和 Maven。首次运行可能下载依赖。

```sh
python3 tools/smoke_maven.py
```

[样例脚本](tools/smoke_maven.py)先触发真实的 JUnit 失败，应用预设修复，核对新报告、缓存命中和代码变化后的记录失效。脚本负责修改样例。客户端能否把补验要求传回模型，见[独立的客户端实测](docs/04-validation.md)。

</details>

## 客户端支持

**先看谁在执行代码。** 在 VS Code 里使用 Copilot 会话就选 `copilot`，用 Codex 扩展就选 `codex`。在 IntelliJ IDEA 里用 AI Assistant 可选 `idea` 写项目规则。使用独立 Agent 时，应选择实际执行任务的后端。

下列 **18 个适配目标**都可以安装 Skill。能读指令、运行本地命令的 Agent 可以主动验证，有写入权限时可以修复。自动补验还依赖客户端的会话事件和继续执行能力。国内外区域配置合并计数，TRAE IDE 与 TraeCode CLI 使用独立事件入口。

[常用工具](#常用工具快速指南) · [国内客户端](#国内客户端与区域版) · [其他 CLI 与插件](#其他命令行与插件) · [IDE 与基础接入](#编辑器与基础接入)

### 常用工具快速指南

优先列出 [Stack Overflow 2026 开发者调查](https://survey.stackoverflow.co/2026/ai/data/ai-code-agent)中使用较多且有对应适配器的工具。该题有 12,255 人作答，可多选，统计过去一年用过的编码助手。比例只用于安排介绍顺序，不能推算市场份额或自动补验成功率。

| 工具与参数 | 接入方式、补验行为与实测范围 |
|---|---|
| **Claude Code** · 65.5%<br>`claude` | CLI 或 Claude Desktop 本地 Code 页。项目另写 `CLAUDE.md`。`Stop` 返回 `block` 和原因。**CLI 已实测续做**，桌面需加载相同配置。 |
| **GitHub Copilot** · 58.7%<br>`copilot` | Copilot CLI 或 VS Code 中的 Copilot 会话。项目另写 Copilot 指令。`agentStop` 返回 `block`。已测协议，旧版 VS Code 本地会话可能使用不同事件。 |
| **OpenAI Codex** · 29.5%<br>`codex` | CLI、Codex App、IDE 或 ChatGPT.app 本地 Codex 工程。先在 `/hooks` 审核。`Stop` 返回 `block` 和原因。**CLI 已实测续做**，普通聊天不执行项目钩子。 |
| **Cursor** · 25.5%<br>`cursor` | 对应 Cursor / Grok Build Agents Window。独立终端另选 `grok`。正常完成时用 `followup_message` 请求下一轮。已测协议，终端仅记录状态。 |
| **Google Antigravity** · 16.0%<br>`antigravity` | IDE 或 CLI。首次 `PreInvocation` 记录任务起点。正常空闲的 `Stop` 返回 `continue`。已测协议，后台仍有任务时跳过。 |
| **OpenCode** · 13.6%<br>`opencode` | CLI 或桌面端的本地服务需加载插件。在 `experimental.idle` 进入空闲前注入补验消息。**CLI 2.6.7 已实测续做**，缺少实验接口时保留 Skill。 |

<details>
<summary><strong>桌面端、VS Code 和 IntelliJ IDEA 应该选哪个参数</strong></summary>

- **桌面端**。`chatgpt`、`claude-desktop`、`opencode.app` 分别归入 `codex`、`claude`、`opencode`。别名共用接入文件。请打开可操作本地工程的代码会话，普通对话窗口不会因安装 Warden 获得文件或命令权限。
- **VS Code / Insiders**。`vscode` 本身提供 Skill。安装器也会检查已识别编辑器的扩展目录。选择当前会话实际使用的 Agent，确认其工作目录、工作区信任与钩子开关。
- **IntelliJ IDEA / Android Studio**。仅使用 IDE 的 AI Assistant 时，在项目根执行 `warden install --project . --agents idea`。这会写项目规则。使用独立 Agent 时，按实际后端选择下列参数，检查它是否读取同一目录的配置。
- **OpenCode 桌面端**。确认运行会话的本地服务能读取插件，随后在同一工程检查 `hook_events.opencode`。能看到 Skill 只说明发现了指令。

```sh
# 手动指定同一用户下的多个 Agent
warden install --global --agents claude,copilot,codex,cursor,antigravity,opencode

# 预览 IDEA 项目规则和 Codex 钩子
warden install --project . --agents idea,codex --hooks --dry-run
```

</details>

### 国内客户端与区域版

| 工具与参数 | 接入方式、补验行为与实测范围 |
|---|---|
| **Qwen Code** · `qwen` | `Stop` 用 `block` 反馈原因。**CLI 0.31.0 已实测续做**，同一请求按任务标识配对。 |
| **ZCode** · `zcode` | 通过 `process` 执行钩子，`Stop` 返回 `block`。已实测 Skill 发现与样例事件。使用自研 Agent，启用并审核钩子，原生完整会话待验证。 |
| **Kimi Code CLI** · `kimi` | 用户级 TOML 钩子把原因写到标准错误流并退出 2，最多一次。项目级仅 Skill 和指令。2.10.2 非交互模式实测收到启动与提交事件，未观察到 `Stop`。 |
| **Qoder CLI** · `qoder` / `qoder-cn` | `Stop` 退出 2，标准错误流说明原因。已测协议。两地用户配置分开，项目钩子共享并去重。 |
| **TRAE IDE** · `trae` / `trae-cn` | `Stop` 返回 `block` 请求继续。按国内版协议测试。用户配置分开，项目钩子共享，国际版实际调度待验证。 |
| **TraeCode CLI 2.0** · `trae-cli` | 独立于 IDE 的 CLI 钩子，`Stop` 返回 `block`。已测协议。面向 2.x，需审核钩子。 |
| **WorkBuddy / CodeBuddy Code** · `codebuddy` 或 `workbuddy` | `Stop` 返回 `continue=false` 并附原因。实验接入，已测协议。面向 v1.16+，需在 `/hooks` 审核。 |

### 其他命令行与插件

| 工具与参数 | 接入方式、补验行为与实测范围 |
|---|---|
| **Kilo Code** · `kilo` | 正常 `session.idle` 后通过 `promptAsync` 向原会话追加一次请求。**7.10.0 常驻服务已实测续做**。单次 `kilo run` 可能提前退出，VS Code 扩展待验证。 |
| **Devin Local** · `devin` | 本地 CLI / Desktop 的 `Stop` 返回 `block`。已测协议。项目和用户配置结构不同，未覆盖云端任务。 |
| **Factory Droid** · `droid` | `Stop` 返回 `block`，原因供下一轮处理。已测协议。事件缺少工作目录时取钩子进程目录。 |
| **Kiro** · `kiro` | v1 钩子文件发送一次结束反馈。实验接入。CLI V3 支持用户和项目范围，IDE 1.x 仅项目钩子。主 Agent 是否自动继续待验证。 |
| **Gemini CLI** · `gemini` | `AfterAgent` 返回 `deny` 和原因，项目另写 `GEMINI.md`。已测协议，保留兼容。此入口适用于 Gemini CLI。 |

**实测范围**　“已实测续做”表示真实客户端连接本机固定响应服务，后续请求确实带回了补验原因。“已测协议”表示已核对配置或模拟事件输出。真实模型的修复质量、不同桌面版本和 IDE 扩展仍需在实际环境验证。[查看实测记录](docs/04-validation.md)

### 编辑器与基础接入

这些入口可以给 Agent 提供开发指引。单独使用它们时，Warden 不会在任务结束时要求继续。

| 编辑器或客户端 | 接入范围与选择参数 |
|---|---|
| VS Code / Insiders、Zed<br>`vscode`、`zed` | 用户和项目均提供 Skill |
| IntelliJ IDEA、Android Studio 等 JetBrains IDE<br>`jetbrains` 或 `idea` | 仅项目级提供 `.aiassistant/rules/` |
| Junie<br>`junie` | 用户和项目均提供 Skill |
| Windsurf<br>`windsurf` | 用户级提供 Skill，项目另有 `.windsurf/rules/` |
| Cline<br>`cline` | 仅项目级提供 Skill |
| Roo Code<br>`roo` | 仅项目级提供 `.roo/rules/` |
| Grok Build Terminal<br>`grok` | 用户和项目均提供 Skill 和事件记录 |

所有项目接入都会在 `AGENTS.md` 合并一段受管指令。`warden clients --json` 可查看每个入口的 `detected`、`source`、`global`、`project` 和 `mode`。要逐个核对配置文件，请看[客户端路径与事件对照表](docs/03-clients.md)和[适配器源码](warden/clients.py)。

## 工作流程

一次任务有两次检查机会。**第一步由 Agent 主动验证**，尽量在回复前修好问题。**第二步由客户端在结束时核对记录**，发现漏验再把原因交回同一会话。主动验证一次就通过时，无需再多一轮对话。

```mermaid
flowchart TD
    A["收到任务 · 记录起点"] --> B["Agent 按项目约定开发"]
    B --> C{"交付前自检"}
    C -->|未通过| D["修复并复验"]
    D --> C
    C -->|通过| E{"结束时仍有有效记录？"}
    B -.->|遗漏检查| E
    E -->|有| F["交付结果"]
    E -->|可补验| G["原会话继续验证"]
    G --> C
    E -->|受限| H["说明未验证范围"]
    classDef work fill:#112942,stroke:#456889,color:#f2f7ff
    classDef pass fill:#144c50,stroke:#29988e,color:#eefffb
    classDef wait fill:#493322,stroke:#c68c52,color:#fff4de
    class A,B,D work
    class C,E,F pass
    class G,H wait
```

上图展示启用了自动补验的开发任务。只读问答和评审按指令保持只读。没有结束事件的客户端依靠 Agent 主动执行验证。

### 每一部分负责什么

| 组件 | 工作方式 |
|---|---|
| [安装器](warden/adapters.py) | 识别命令、应用、部分项目配置和扩展，合并 Skill、指令和钩子。通过本机清单记录受管内容，支持预览和卸载 |
| [Skill](warden/SKILL.md) | 指导 Agent 阅读相邻代码、明确失败行为、复用现有实现、补有效断言，并在修复后复验 |
| [工作区](warden/workspace.py)与[检查引擎](warden/engine.py) | 比较文件差异，读取项目策略，识别风险，计算快照摘要，决定是否需要新的验证 |
| [静态规则](warden/checks.py)与[手册索引](warden/standards.py) | 标注新增问题的文件、行号和规则编号，按主题提供少量需要结合业务判断的提示 |
| [构建验证器](warden/builds.py) | 选择 Maven 或 Gradle 任务，按授权执行，检查本次 XML 报告，核对目标模块、类和用例 |
| [结束钩子](warden/delivery.py)与[插件](warden/opencode.js) | 根据任务起点、最终工作区和近期验证记录决定是否请求续做。[Kilo 插件](warden/kilo.js)在正常空闲后追加请求 |

### 为什么能发现漏验

1. **找到工程**。用户级钩子从会话目录向上找 Maven、Gradle 或标准 Java 源码目录，到 Git 根、用户主目录或文件系统根停止。未识别到 Java 工程就退出。项目可继承用户钩子、独立启用或显式关闭。作用域按客户端判断，避免重复处理。
2. **记住任务起点**。常规钩子使用 `SessionStart`、`UserPromptSubmit`、`Stop`，分别对应启动、新需求和结束。客户端有不同事件名时由适配器转换。能识别新需求时，在同一会话中重新记录起点，自动补验消息沿用原任务。
3. **区分有没有动过代码和要检查哪些文件**。结束时比较任务前后的开发文件变化。实际运行 `verify` 时，Git 工程检查 `HEAD` 与最终工作区的差异，包含已暂存、未暂存和未忽略的新文件。之前未提交的修改也可能影响结果。没有 Git 时遍历工程，排除常见构建与缓存目录。
4. **比对最终记录**。只读问答、评审和归属不明的任务不会因其他人保存代码而收到自动补验。要求核验存量补丁时，即使没有新写入也要检查。缺少必要证据或遇到可修问题时，支持续做的客户端会收到一个有界的补验请求。钩子本身不启动构建、不改源码，也不会代替 Agent 调用模型。

<details>
<summary><strong>如何避免反复重试和额外消耗</strong></summary>

- 同一任务中，开发文件状态与缺口类型相同时只请求一次。代码修改或缺口变化后才有机会再次请求。通常最多三次，Kimi、Kiro 和 Kilo 最多一次。客户端自身可能更早停止。
- 已知缺少工具、包装器不可执行、依赖无法解析或验证超时时，保留未完成状态。能识别出的取消、中断、子会话和仍有后台任务的结束事件会跳过。
- `plan --focus` 按主题读取手册，每次最多附加两条复核提示。终端报告默认最多显示六条静态问题，完整结果用 `--json` 查看。构建失败只提取必要诊断，不整段回传构建日志。
- 续做会使用当前 Agent 的模型和上下文。工具无法撤回已显示的流式回复，也无法保证客户端一定接受续做请求。

</details>

### 一次任务怎样结束

```mermaid
flowchart LR
  A[收到需求] --> B{任务意图}
  B -->|只读或评审| R[直接答复，不自动构建]
  B -->|核验已有修改| V[核对现有补丁]
  B -->|开发| D[确定范围与起始版本]
  D --> C[实现并选择必要用例]
  C --> V
  V --> E{最终证据}
  E -->|有效| F[交付已验证的行为]
  E -->|可修复且有进展| C
  E -->|缺条件或无进展| G[停止并说明缺口]
```

任务编号由本机生成，供 Agent 在计划和验证间复用。它能保留开发起点，覆盖任务期间已经提交的修改。同一会话中不同请求各有独立记录。客户端提供的文字只帮助识别任务，不构成执行权限。项目没有启用钩子时，Agent 仍能通过 Skill 主动完成验证。

## 测试选择与复验

普通任务由 Agent 按需运行以下命令。你也可以在项目根目录手动复核。

| 命令 | 何时使用 |
|---|---|
| `warden plan --focus java --focus test` | 看规则提示、现有问题和拟执行的测试。计划不会产生通过记录 |
| `warden plan --intent develop --path core` | 在修改前记录开发起点。按实际目标重复指定 `--path`，不指定时按任务差异检查 |
| `warden verify --run --task "$TASK" --expect PriceTest.inclusive` | 用计划返回的编号核对实际执行的测试方法。`TASK` 代表本次编号 |
| `warden verify --staged` | 单独检查暂存内容，保留暂存区与工作区原样，不把工作区测试当成暂存版证据 |
| `warden verify` | 执行静态检查，按需复用有效的本机验证记录。不会启动构建，也不会导入手动跑测试留下的旧报告 |
| `warden verify --run` | 授权按计划运行项目构建，检查新报告。已有匹配的成功记录时可以复用 |
| `warden verify --run --refresh` | 跳过记录复用，适用于外部数据库、依赖仓库或工具链已变化的情况 |

### 改动怎样决定测试范围

| 变更 | 实际选择 |
|---|---|
| 只改普通 Markdown 等文档 | 不生成 JVM 构建计划，由 Agent 检查内容、链接和示例 |
| 修改 `Price.java` | 优先找同模块或共享 `tests` 模块中的 `PriceTest`、`PriceTests`。记录实际包名与模块，避免另一个同名类替代 |
| Java 公共签名、接口或可内联常量变化 | 使用独立源码副本构建工程，排除旧编译产物，检查当前工程内调用方。项目外消费者需另外核验 |
| 改动测试本身 | 常规 `*Test`、`*Tests` 加入必测列表，`*IT` 触发更宽的验证。删除断言、改变预期、停用或改变选择条件均可能导致缺少证据 |
| 常规 Maven 多模块修改 | 能定位受影响模块时用 `-pl` 和 `-am` 连同前置依赖构建。按类筛选用 `-Dtest`，Gradle 用 `test --tests` |
| 没有匹配用例 | 未配置必测类时可能扩大到模块或整个工程。Agent 仍需确认用例能覆盖这次行为 |
| 改了 SQL、构建、配置，或命中权限、事务、接口等风险特征 | 扩大验证，Maven 选 `verify`，Gradle 选 `check`。执行前确认集成测试和构建插件的副作用 |
| 只有前端文件 | 仅做局部静态检查。项目的 lint、类型检查和交互测试需要另行验证 |

选择依据是目录、命名约定、项目策略和改动特征。自定义任务、非标准测试目录和跨服务调用还需 Agent 核对。根目录同时存在两种构建入口或两种都没有时，需要明确正确的构建目录。优先使用项目 Wrapper，否则使用本机工具。

### 测试真的跑了吗

`verify --run` 先记录报告文件状态，构建结束后只检查本次新增或元数据发生变化的 `TEST-*.xml`。支持 Maven Surefire、Failsafe 和 Gradle 的常规报告目录。

- **确认跑对了**。必测类要有通过用例。能从源码定位时，报告里的模块和完整类名都要匹配。
- **确认结果可信**。没有新报告、零用例、必测类含跳过用例、重试后才通过，都会影响验收。仅凭构建退出码为零不会判为通过。
- **确认代码没变**。验证前后重新计算摘要。若输入变化，返回 `stale`。策略、运行时、构建相关文件、工具环境和测试计划一致时，成功的测试记录可复用 **5 分钟**。默认构建超时也为 300 秒，可用 `--timeout` 调整。

Gradle 沿用旧结果而没有生成新报告时，Warden 最多追加一次针对目标测试的重跑。普通说明文档变化可以复用有效的 Java 测试证据。资源目录、检测到的文档构建输入和策略变化会使相关记录失效。遇到无法识别的自定义输入，使用 `--refresh`。

### 如何看检查结果

先看 `warden verify --json` 的 `task.verdict`。`ready` 表示本次适用检查和显式要求的用例通过，`needs_work` 表示仍要修复或补验，`blocked` 表示有外部条件或范围限制，`not_applicable` 表示没有适用的自动验收。`coverage` 单独列出局部检测、必验行为、待复核和未覆盖范围。仍需 Agent 对照需求检查遗漏。

`decision` 表示这次机器检查如何结束。已取得的测试证据在 `evidence` 中，处理建议和缺少的条件分别见 `review`、`gaps`。

| 结果 | 退出码 | Agent 下一步 |
|---|---|---|
| `checked` | 0 | 已启用的机器检查通过。核对剩余警告、用户需求及未覆盖行为 |
| `repair` | 1 | 修复阻断项、失败用例或已定位的编译问题，再验证 |
| `incomplete` | 2 | 补齐测试、报告或运行条件。无法补齐时明确说明范围 |
| `stale` | 2 | 验证时输入发生改变，对最终工作区重验 |

环境或配置异常也可能直接报错并返回 3。仅在可信且已授权的项目里执行 `--run`。项目包装器、构建插件和测试可能下载依赖或访问外部服务。

## 规范覆盖范围

Java Warden 在本地按改动选择检查和参考资料。三类内容各有用途，数量有重合。

| 内容 | 什么时候用 |
|---|---|
| [93 条检测规则](docs/07-rules.md) | 比对新旧代码，定位可疑写法。按项目策略提示或阻断 |
| [64 条实践指南](docs/07-rules.md#实践指南) | 按 11 个主题查设计取舍、边界用例和验证方法 |
| [324 条手册复核提示](warden/handbook.tsv) | 按《Java 开发手册（黄山版）》的章节和强度检索，63 条关联局部检测 |

`plan` 最多附两条相关提示，`verify` 最多附一条。阅读提示不会触发额外构建，也不会改变项目的阻断策略。

| 场景 | 机器可以提示或拦截 | Agent 仍需核实 |
|---|---|---|
| 架构与模块 | 分层项目中的服务角色、读写依赖、越层访问 | 真实依赖方向、职责归属、事务边界和调用方 |
| Java 编码 | 命名、金额比较、集合操作、线程池、异常处理 | 精度、资源上限、空值和业务失败语义 |
| 接口与安全 | 请求体直接绑定实体、排序参数、SQL 拼接 | 允许写入的字段、资源归属、权限拒绝路径 |
| 数据库与持久化 | 破坏性迁移、必填列默认值、Mapper 绑定和显式置空 | 存量回填、唯一范围、并发写入、回滚兼容 |
| 日志与异常 | 直接记录凭据、疑似敏感实参、空 catch、打印堆栈 | 最终渲染、脱敏是否有效、异常链是否完整 |
| 构建与测试 | 无效 POM、重复依赖、跳过测试、空测试体 | 实际生效版本、断言能否区分修复前后 |
| 前端协作 | 显式调试断点、类型抑制、部分检查入口被移除 | 类型检查、界面交互与接口契约 |

默认阻断直接记录指定凭据变量、POM XML 解析失败和显式前端调试断点。断言削弱、测试选择变化等会产生独立的验证缺口。其他命中多为提示。检查器按文件、规则编号与命中文本的出现次数扣除已有匹配，减少存量问题干扰。文本检测无法还原完整类型和跨文件调用关系，代码重排也可能影响结果。

### 按需查规则

```sh
warden rules BigDecimal
warden rules --topic security
warden rules JW-SEC-02
warden rules TEST.ASSERTION_REMOVED
warden rules --contracts
warden rules 并发 --strength 强制
warden plan --focus api --focus security
```

例如，给资料更新接口增加 `@RequestBody` 时，`JW-SEC-02` 提醒 Agent 复核可写字段。可在正常请求里附加一个无权修改的属性，检查服务是否拒绝或忽略该值，再核对数据库中的原值。仅凭请求类的名称无法证明接口安全。

`JAVA.MONEY.EQUALS` 会提醒 Agent 确认 `BigDecimal` 的比较语义。业务认为 `3.0` 和 `3.00` 等价时，可用 `a.compareTo(b) == 0`。若业务需要区分小数位数，改成数值比较反而会改变行为。

`--focus` 可重复，支持 `architecture`、`java`、`build`、`api`、`query`、`database`、`logging`、`security`、`test`、`review`、`frontend`。它只调整本次复核提示。机器检查范围仍由实际变更和项目策略决定。

### 让项目约定参与验收

| 项目策略 | 适合的工程 | 复核重点 |
|---|---|---|
| `general` | 默认，沿用现有结构 | 输入、异常、日志和关键回归 |
| `layered` | 已明确服务分层的工程 | 服务角色、领域读写边界和基础访问 |
| `modular` | 已有模块和映射约定的工程 | 枚举编码、查询构造、持久化和测试命名 |

如果团队确认高层服务不能直接依赖持久层，并要求 `PriceTest` 参加回归，在该工程运行以下命令。请将示例类名换成实际存在的测试类。

```sh
warden configure --profile layered \
  --block JAVA.ARCH.PERSISTENCE_BOUNDARY --require PriceTest
```

策略按工作区保存在本机。`--block` 使用检测编号，`--require` 使用简单测试类名，两者可以重复并累加。请先用正反例核对规则的适用性，再由项目负责人决定是否升级为阻断项。[查看重置选项](docs/usage.md#绑定项目约定)

## 确认接入生效

在实际开发的工程运行 `warden doctor`，先看本次任务和有效配置来源。使用 `warden doctor --details` 查看技术层级与历史。下面示例中，Codex 收到了补验要求并再次结束，Claude Code 还没触发过钩子。

```text
  ✓ Codex · L4 · 同一会话已收到 SessionStart 和 Stop，曾请求补验
  › 最近任务 · 结束时的代码快照已有通过记录 · 16cee5393054
  › Claude Code · L1 · 已配置钩子，等待新会话触发
```

| 记录 | 可以确认什么 |
|---|---|
| **L0** | 接入文件不完整或需要检查，先处理诊断提示 |
| **L1** | 受管配置完整，尚无足够的运行记录 |
| **L2** | 当前工程快照已有近期检查记录，需另看是否通过 |
| **L3** | 已观察到客户端续做后的结束事件，仍可能存在失败或缺口 |
| **L4** | 续做结束时检查通过，当前快照仍匹配该通过记录 |

**首次就通过的任务停在 L2 很正常。** 验收要结合 `task.verdict` 与实际覆盖范围。判断具体客户端是否工作看 `hook_events`。一份工程检查记录可以被多个客户端看到，不能据此认定每个客户端都触发过钩子。

<details>
<summary><strong>如何解读 warden doctor --json</strong></summary>

| 字段 | 读法 |
|---|---|
| `verification` | 当前工程的有效结论。`none` 表示没有记录，`expired` 表示记录过期或快照不同 |
| `paired` | 在 `hook_events.codex` 下查看是否已在同一会话收到启动与结束事件 |
| `blocked` / `continued` | 前者说明曾发出补验要求，后者说明收到带续做标记的结束事件 |
| `delivery` | `requested` 表示已请求补验，`stalled` 表示没有进展，`limit` 表示达到上限，`unavailable` 表示缺少构建条件 |
| `runtime_verified` | 所有已配置自动入口都出现过配对记录时才为真。若只常用一个客户端，优先查看其单独记录 |

事件来自本机回调，无法证明客户端身份、用户授权或模型已经理解需求。机器检查通过也不能代替业务验收。

</details>

## 常见问题

<details>
<summary><strong>安装成功，为什么没有自动检查</strong></summary>

1. 运行 `~/.local/bin/warden --version`，若能找到命令，将 `~/.local/bin` 加入当前终端的 `PATH`。Windows 使用 `warden.cmd`。
2. 运行 `warden clients` 确认 Agent，运行 `warden doctor --global` 检查用户接入。若该 Agent 也接入了项目，请在工程中执行 `warden doctor` 核对项目范围。项目可用 `--inherit-hooks` 恢复对用户级钩子的继承。
3. 检查钩子信任和插件开关，然后打开新会话。若显示自动检查休眠，进入含 `pom.xml`、Gradle 构建文件或标准 Java 源码目录的工程。深层独立模块从模块目录打开。
4. 如果客户端缺少续做能力，仍可让 Agent 读取 `java-warden` Skill，在交付前执行 `warden verify --run` 并处理结果。

</details>

<details>
<summary><strong>如何更新、添加客户端或关闭自动补验</strong></summary>

运行 `warden update` 查看新版本和更新范围，确认后安装。也可以用 `warden upgrade`。更新保留已选客户端、自动检查开关和项目规则。旧版若提示没有此命令，先重新执行[安装命令](#快速安装)。

重复安装时无需先卸载。安装器会显示版本变化、配置调整或修复结果。多个客户端通过目录链接共用 `~/.agents/skills/java-warden` 时，全局安装保留原链接，只更新一份 Skill。使用 v0.1.9 时如果遇到共享链接报错或更新查询超时，可直接重跑[全局安装命令](#快速安装)。

| 目的 | 命令 |
|---|---|
| 只查版本 | `warden update --check` |
| 交互选择并预览 | `warden install --global -i` |
| 仅移除一个客户端，先预览 | `warden uninstall --global --agents claude --dry-run` |
| 用指定名单替换现有名单 | `warden install --global --agents codex,claude --replace-agents` |
| 项目继承用户钩子 | `warden install --project . --inherit-hooks` |
| 项目只观察，保留主动验证 | `warden configure --delivery observe` |
| 添加两个客户端 | `warden install --global --agents codex,claude` |
| 保留 Skill，移除用户级 Warden 钩子 | `warden install --global --no-hooks` |
| 为当前工程启用钩子 | `warden install --project . --hooks` |
| 预览重新安装的影响 | `warden install --global --dry-run` |

受管内容被手动编辑后，先核对冲突。确认可以替换时用 `--overwrite` 备份后覆盖。要减少客户端数量，可用 `warden uninstall --global --agents claude --dry-run` 预览仅移除 Claude 的影响。确认后去掉 `--dry-run`。

</details>

<details>
<summary><strong>哪些信息留在本机，哪些可能进入模型上下文</strong></summary>

安装记录、策略、备份和验证记录默认在 `~/.local/state/java-warden/`，按工作区目录摘要区分。可用绝对路径 `XDG_STATE_HOME` 改变状态根。会话记录保存事件、摘要和状态，不保留对话原文或源码。配置备份可能含原设置，请妥善保管。

Warden 的检查器不额外上传代码。当前 Agent 读取的代码、诊断和补验提示仍受该客户端的数据处理方式影响。遇到符号链接、子模块、合并冲突或超过 2 MiB 的待检查文件，应核对报告中的缺口。

</details>

<details>
<summary><strong>如何卸载并保留个人配置</strong></summary>

| 移除范围 | 命令 |
|---|---|
| 当前项目 | `warden uninstall` |
| 用户级 Skill 和钩子 | `warden uninstall --global` |
| 命令本身 | `warden uninstall --cli-only` |

先移除接入，最后移除命令。在原工程目录执行项目卸载，保留本机状态直到卸载完成。遇到用户后续编辑，卸载器会保留冲突内容并报告 `partial`。

</details>

## 开发与贡献

欢迎提交误报、漏检、测试范围过大或客户端兼容问题的最小复现。请移除凭据和真实项目数据。开发与测试步骤见[贡献指南](CONTRIBUTING.md)。

[命令参考](docs/usage.md) · [检测清单](docs/07-rules.md) · [设计文档](docs/README.md) · [发布流程](.github/workflows/release.yml) · [安全反馈](SECURITY.md)

源代码与项目文档采用 [MIT](LICENSE)。[许可范围与第三方声明](distribution/NOTICE.md)
