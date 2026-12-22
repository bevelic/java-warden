# ![Java Warden · Java 守望者](docs/assets/hero.svg)

<p align="center">
  <a href="https://github.com/bevelic/java-warden/releases/latest"><img alt="最新版本" src="https://img.shields.io/github/v/release/bevelic/java-warden?color=008a79"></a>
  <a href="https://github.com/bevelic/java-warden/actions/workflows/release.yml"><img alt="发布检查" src="https://github.com/bevelic/java-warden/actions/workflows/release.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="通用代码和文档采用 MIT 许可" src="https://img.shields.io/badge/core-MIT-3264a8"></a>
</p>

<p align="center">
  <a href="#快速安装">安装</a> · <a href="#实际效果">示例</a> · <a href="#客户端支持">客户端</a> · <a href="#工作流程">工作流程</a> · <a href="#规范覆盖范围">规则</a> · <a href="#常见问题">常见问题</a>
</p>

**Java Warden 让 Agent 在交付前自检 Java 代码。** 它根据改动选择规则和测试，核对测试报告。发现问题由 Agent 修复并复验。如果 Agent 漏了验证，结束钩子可以请求它继续处理。

检查器在本地运行，无需另配模型、API Key、MCP 服务或 CI。

## 快速安装

macOS、Linux 或 WSL 需要 Python 3.9+ 和 curl。**任选一条命令**，为当前用户安装一次。安装器自动检测客户端，在支持的客户端启用钩子，无需逐个配置 Java 工程。

> [!IMPORTANT]
> 两版共用 `java-warden` 名称、Skill、目录和 `warden` 命令。每位用户只启用一个版本。加 `--dry-run` 可预览切换会影响哪些工程。切换时会迁移本机清单中能定位的所有接入，验码失败或文件冲突时保留原安装。

**通用版** · 默认沿用项目约定。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh \
  | sh -s -- --global --public
```

**内部版** · 在通用版上增加 32 条专项检测、分层约定和 Wind 构建适配。需 Node.js 18+ 和访问码。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh \
  | sh -s -- --global --internal
```

[审阅安装脚本](install.sh) · [下载通用包](https://github.com/bevelic/java-warden/releases/latest/download/java-warden.pyz) · [内部版验码下载](docs/internal.md) · [发行文件与 SHA-256](https://github.com/bevelic/java-warden/releases/latest)

<details>
<summary><strong>只接入一个项目、只装命令或使用 Windows</strong></summary>

若要**只接入一个项目**，请在可信项目根目录执行以下命令。内部版将 `--public` 换成 `--internal`。项目接入会写入项目指令、Skill、运行时和所选钩子，提交前请检查 Git 差异。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh \
  | sh -s -- --project . --hooks --public
```

若要**只装命令**，请使用下面的通用安装入口。它不会改动客户端和项目配置。之后可用 `warden install --global -i` 交互选择客户端。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh \
  | sh -s -- --cli-only
```

使用 **Windows PowerShell** 时，先下载通用包，再在文件所在目录执行。Windows 原生支持命令和 Skill。需要自动钩子时，请在 WSL 中运行客户端并安装 Warden。

```powershell
python -I .\java-warden.pyz install --global
```

更多选项见[分平台安装与命令参考](docs/usage.md)。

</details>

### 确认接入生效

1. 运行 `warden clients`，查看发现的桌面应用、命令行和编辑器扩展。安装器默认跳过缺失的客户端。
2. 按客户端提示审核新钩子。使用 Codex 时，在 `/hooks` 中核对并信任 Warden 的 `SessionStart`、`UserPromptSubmit` 和 `Stop` 命令。未信任的钩子会被跳过。
3. 在可信 Java 工程中**新开本地代码会话**，正常完成一次开发任务。等 Agent 回复后，在同一工程执行 `warden doctor`。

下面是两个客户端的诊断示例。

```text
  ✓ Codex · L4 · 同一会话已收到 SessionStart 和 Stop，曾请求补验
  › 最近任务 · 结束时的代码快照已有通过记录 · 16cee5393054
  › Claude Code · L1 · 已配置钩子，等待新会话触发
```

**文件完整**只说明配置已就绪。[L1 至 L4](docs/03-clients.md#读懂诊断) 表示观察到的证据。一次主动检查就通过的任务不需要为了升级而再跑。启动和结束事件配对才说明钩子运行过。代码是否通过检查，请看 [`warden verify` 的结果](#如何看检查结果)。

## 实际效果

> 订单价格等于上限时也应该允许通过，帮我修复这个边界问题。

上限是 `3` 时，测试价格 `2` 无法区分 `<` 和 `<=`。在 `PriceTest` 里断言 `within(3, 3)` 应为真，才能让旧实现暴露这个问题。

![价格上限回归测试。旧实现使用小于，PriceTest.java 第 5 行失败。改成小于等于后，一个测试通过，零个跳过。再次检查相同输入时复用结果。](docs/assets/boundary.svg)

**交付示例**

> 已修复价格等于上限时被拒绝的问题。`PriceTest` 在旧实现上复现了问题，修复后 1 个用例通过，0 个跳过。

<details>
<summary>复现这个 Maven 样例</summary>

在本仓库根目录运行，需要 Python 3.9+、JDK 17+ 和 Maven。样例使用临时工程，首次运行可能下载依赖。

```sh
python3 tools/smoke_maven.py
```

[样例脚本](tools/smoke_maven.py)先触发失败，再应用已知修复，核对测试报告和缓存失效。它证明检查器能区分修复前后的结果。客户端收到补验请求的实验见[验收记录](docs/04-validation.md)。

</details>

## 客户端支持

能读取 Skill 或项目指令、运行本地命令并修改代码的 Agent，就可以主动检查和修复。要在遗漏检查时自动补验，客户端还需提供会话事件，并允许同一个 Agent 继续执行。

**18 个适配目标**，同一客户端的桌面端、命令行和 IDE 扩展按实际执行环境判断。下表说明本项目已经验证到哪一步。

| 客户端 | 接入与实测 |
|---|---|
| Codex、Claude Code、Qwen Code | 真实 CLI 已在遗漏验证后收到补验要求。适用于本地代码会话，包括使用相应后端的 ChatGPT.app 和 Claude Desktop Code 页 |
| OpenCode | CLI 2.6.7 已实测进入空闲前继续执行，依赖实验插件接口 |
| Kilo Code | 7.10.0 常驻服务已实测在正常结束后追加请求。单次 `kilo run` 可能先退出 |
| ZCode、Kimi Code | 已核对 ZCode 技能发现、Kimi 启动事件。完整续跑待实测，Kimi 非交互试验未收到 Stop |
| GitHub Copilot、Cursor / Grok Build、Antigravity | 已验证协议。VS Code 取决于所选 Agent。Grok Build 新版终端仅记录结果 |
| TRAE IDE、TraeCode CLI 2.0、Qoder、Factory Droid、Devin Local | 已验证配置、任务事件和补验输出。支持 TRAE 和 Qoder 的国内版配置 |
| WorkBuddy / CodeBuddy Code、Kiro | 实验接入，需按版本核对钩子与反馈效果 |
| Gemini CLI | 保留 `AfterAgent` 续跑协议，兼容维护 |

回环实测使用真实客户端和本机固定响应，验证了宿主会把补验要求传回下一轮。真实模型能否正确修复、各桌面端和 IDE 能否触发，仍要看具体任务和环境。普通聊天、容器和云端任务不会自动继承本机配置。

[查看全部选择参数、配置位置和版本限制](docs/03-clients.md) · [核对各端实测记录](docs/04-validation.md)

## 工作流程

```mermaid
flowchart TD
    A["Agent 按项目约定开发"] --> B{"本地检查"}
    B -->|发现问题| C["修复代码"]
    C --> B
    B -->|检查通过| D["交付结果"]
    B -->|证据不足| E["补充验证"]
    E --> B
    E -->|无法继续| F["说明限制"]
    classDef agent fill:#112942,stroke:#456889,color:#f2f7ff
    classDef check fill:#144c50,stroke:#29988e,color:#eefffb
    classDef pending fill:#493322,stroke:#c68c52,color:#fff4de
    class A,C agent
    class B,D check
    class E,F pending
```

[Skill](warden/SKILL.md) 指导 Agent 选择规则、修复和复验。钩子只比对工作区变化和本地验证记录，不自行运行构建。相同代码和相同缺口只提醒一次。修复后若仍缺少验证，允许再次请求。多数客户端每个任务最多三次，Kimi、Kiro 和 Kilo 最多一次。用户取消或缺少权限时，Agent 应停止并说明限制。

### 怎样控制测试和上下文开销

| 场景 | 检查范围 |
|---|---|
| 只改文档 | 不启动 JVM，由 Agent 核对链接和示例 |
| 修改一个 Java 类 | 优先匹配同模块或共享 `tests` 模块的测试。找不到合适用例时，可能扩大到模块或整个工程 |
| 权限、数据库或构建变更 | 根据实际差异扩大验证范围，提醒核对拒绝路径、兼容性和调用方 |
| 重复检查 | 工作区、策略、环境与测试计划匹配时，可复用 5 分钟内的成功记录 |

外部依赖有变化时，用 `warden verify --run --refresh` 强制重验。Agent 按任务查询相关条款，终端默认最多列出六条问题。补验和修复仍会消耗当前 Agent 的上下文。

### 如何看检查结果

日常由 Agent 执行。手动复核时请进入工程根目录。运行测试需要项目对应的 JDK 和 Maven 或 Gradle，也可使用项目自带的 Maven Wrapper 或 Gradle Wrapper。

| 命令 | 作用 |
|---|---|
| `warden plan --focus java` | 查看检查重点、拟执行的测试和已有问题 |
| `warden verify` | 静态检查并核对已有报告，不启动构建 |
| `warden verify --run` | 允许按计划运行项目构建和测试，只在可信且已获授权的工程使用 |

`warden verify --json` 返回 `decision`。如果测试全部跳过、必测类未执行或报告没有更新，即使构建退出码为零，验证也不通过。

| `decision` | 退出码 | 下一步 |
|---|---|---|
| `checked` | 0 | 本次机器检查通过，仍需核对警告和需求行为 |
| `repair` | 1 | 修复阻断项或失败用例，再验证 |
| `incomplete` | 2 | 缺少必要证据，补验或说明限制 |
| `stale` | 2 | 验证期间输入改变，按最终工作区重新检查 |

Git 工程对比 `HEAD` 与最终工作区，包含未忽略的新文件和已有未提交改动。检查器无法单独证明架构、鉴权或业务语义正确。前端只做局部静态提示。

## 规范覆盖范围

通用版提供 [90 条静态检测](docs/07-rules.md)，覆盖 Java、构建、数据库、测试和前端。另按《Java 开发手册（黄山版）》整理了 [324 条复核提示](warden/handbook.tsv)，其中 63 条有局部模式检测。**手册中的“强制”是条款等级。是否阻断交付取决于检查规则和项目设置。**

例如，运行 `warden rules BigDecimal` 可以查到 `JAVA.MONEY.EQUALS`。这条规则提醒 Agent 核对 `a.equals(b)` 的意图。若业务认为 `3.0` 和 `3.00` 等价，可用 `a.compareTo(b) == 0`。若小数位数也有含义，就要保留这种差异。

<details>
<summary><strong>让项目约定参与验收</strong></summary>

通用版默认阻断直接记录指定凭据变量、POM 语法错误和前端调试断点。默认策略为 `general`。分层项目可选 `layered`，模块化项目可选 `modular`。如果团队要求高层服务不能直接依赖持久层，且项目已有 `PriceTest`，可以运行以下命令。

```sh
warden configure --profile layered \
  --block JAVA.ARCH.PERSISTENCE_BOUNDARY --require PriceTest
```

这会把对应检查提升为阻断项，并将 `PriceTest` 加入必测列表。自定义规则和必测类会累加，修改前请确认团队约定。[查看策略说明和重置选项](docs/usage.md)

</details>

## 常见问题

<details>
<summary><strong>装好了，但找不到 warden 或没有自动检查</strong></summary>

- 先运行 `~/.local/bin/warden --version`。能显示版本时，将 `~/.local/bin` 加入当前终端的 `PATH`。
- 运行 `warden doctor --global` 查看用户接入。若提示自动检查休眠，从含 `pom.xml`、Gradle 构建文件或标准 Java 源码目录的工程打开会话。深层独立模块可从模块目录打开。
- 若只有配置记录，检查当前客户端是否支持钩子，以及是否已审核。`warden doctor --json` 中的 `runtime_verified` 需要所有已配置自动钩子的客户端都完成配对。只用一个客户端时，请查看它自己的 `hook_events`。

</details>

<details>
<summary><strong>如何更新、切换版本或增加客户端</strong></summary>

更新到最新发行版时，重新执行顶部对应版本的安装命令。已有 `warden` 命令时，也可以直接管理本机接入。

| 目的 | 命令 |
|---|---|
| 交互选择客户端 | `warden install --global -i` |
| 保留 Skill，移除 Warden 用户级钩子 | `warden install --global --no-hooks` |
| 给指定工程添加项目钩子 | `warden install --project . --hooks` |
| 验码切换到内部版 | `warden install --global --internal` |
| 切回通用版 | `warden install --global --public` |

同一客户端已接入项目时，项目配置优先。若旧版只保存了目录摘要，请在原工程用 `--project .` 指定位置。同版升级遇到受管文件冲突，核对后可用 `--overwrite` 先备份再覆盖。

</details>

<details>
<summary><strong>如何卸载并保留个人配置</strong></summary>

| 移除范围 | 命令 |
|---|---|
| 当前项目 | `warden uninstall` |
| 用户级 Skill 和钩子 | `warden uninstall --global` |
| 命令本身 | `warden uninstall --cli-only` |

先移除用户级接入，再删除命令。卸载时会保留用户后续编辑，出现 `partial` 时请检查列出的冲突文件。卸载前请保留原工程路径与本机状态。

</details>

## 开发与贡献

欢迎提供误报、漏检、测试范围过大或客户端兼容问题的最小复现。请移除凭据及内部项目内容。开发和测试步骤见[贡献指南](CONTRIBUTING.md)。

[规则清单](docs/07-rules.md) · [命令参考](docs/usage.md) · [设计文档](docs/README.md) · [发布流程](.github/workflows/release.yml) · [安全反馈](SECURITY.md)

通用代码和文档采用 [MIT](LICENSE)。[内部规则](distribution/NOTICE.md)由原权利人保留权利。
