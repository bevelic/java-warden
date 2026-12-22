![Java Warden · Java 守望者。让 Agent 在交付前完成检查、修复与复验。](docs/assets/hero.svg)

<p align="center">
  <a href="https://github.com/bevelic/java-warden/actions/workflows/release.yml"><img alt="发布检查" src="https://github.com/bevelic/java-warden/actions/workflows/release.yml/badge.svg"></a>
  <a href="https://github.com/bevelic/java-warden/releases/latest"><img alt="最新版本" src="https://img.shields.io/github/v/release/bevelic/java-warden?color=008a79"></a>
  <a href="LICENSE"><img alt="公共代码 MIT" src="https://img.shields.io/badge/core-MIT-3264a8"></a>
  <img alt="Python 3.9+" src="https://img.shields.io/badge/Python-3.9%2B-3264a8">
</p>

<p align="center">
  <a href="#快速安装">快速安装</a> · <a href="#实际效果">实际效果</a> · <a href="#工作流程">工作流程</a> · <a href="docs/07-rules.md">规则目录</a> · <a href="docs/usage.md">命令参考</a> · <a href="CONTRIBUTING.md">参与贡献</a>
</p>

# Java Warden

**Java Warden 让编程 Agent 在回复前检查自己的改动。** 你照常提需求，Agent 按项目约定设计和编码，运行必要的回归测试，定位问题、修复并复验。交付时只需告诉你结果，以及仍然没能验证的部分。

它把项目指令、[Agent Skill](warden/SKILL.md) 和本地检查器装进同一个工程。不额外调用模型，不需要新的 API Key，也不要求业务仓库接入 CI。

## 快速安装

在**已信任的业务项目根目录**打开终端，选择一个版本。需要 Python 3.9+、Git 和 curl。运行 Java 测试时复用工程原有的 JDK 和构建工具。

| 版本 | 适用场景 | 单文件下载 |
|---|---|---|
| **通用版** | 任意 Java 项目。33 条静态检测，可选择分层或模块化项目约定 | [java-warden.pyz](https://github.com/bevelic/java-warden/releases/latest/download/java-warden.pyz) |
| **Fincone 内部版** | 同一核心，增加 21 条专项检测、内部开发约定和 Wind 构建适配。需要访问码及 Node.js 18+ | [验码下载](docs/fincone.md) |

**通用版**

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --project "$PWD" --agents auto --hooks
```

**Fincone 内部版**

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/bootstrap.py | python3 -I - install --project "$PWD" --agents auto --hooks
```

首次试用可在命令末尾添加 `--dry-run` 预览。安装只改项目入口和本机状态，不写全局客户端配置。请检查安装产生的文件，按客户端提示确认信任，再开新会话。

> [!TIP]
> 已下载通用包时，执行 `python3 -I java-warden.pyz install --project . --agents auto --hooks`。如需先审阅代码，可查看[安装脚本](install.sh)、[内部版引导器](bootstrap.py)与[发行文件及摘要](https://github.com/bevelic/java-warden/releases/latest)。

## 实际效果

假设你只告诉 Agent「订单价格等于上限时也应允许通过」。一个能识别该缺陷的测试需要覆盖恰好等于上限的输入。

![价格上限示例。小于条件在 PriceTest.java 第 5 行失败，改成小于等于后 1 个测试通过，相同输入再次检查时复用结果。](docs/assets/boundary.svg)

[可复现的 Maven 样例](tools/smoke_maven.py)实际触发了这次失败，验证器只返回项目内的失败位置和测试计数。样例脚本提供已知修复，日常开发由当前 Agent 修改代码。这个实验验证了检查和复验流程，尚未验证五个客户端都能自主完成修复。

## 工作流程

```mermaid
flowchart TD
    A["你提出开发需求"] --> B["Agent 查看项目约定与相关实现"]
    B --> C["按任务选取规则，修改代码"]
    C --> D["本地检查最终工作区"]
    D --> E{"发现需要修复的问题？"}
    E -->|是| F["Agent 定位原因并修复"]
    F --> D
    E -->|否| G{"必要验证是否充分？"}
    G -->|是| H["交付结果与质量结论"]
    G -->|能补验| I["执行必要测试或复用有效证据"]
    I --> D
    G -->|条件不足| J["说明缺口，停止重复尝试"]
```

### 如何控制测试和上下文开销

| 本次改动 | 守望者怎样处理 |
|---|---|
| 只改文档 | 不启动 JVM。Agent 检查相关说明和示例 |
| 修复一个 Java 类 | 优先查找同模块或共享 tests 模块中的目标测试。先处理静态错误，避免已知失败还启动构建 |
| 修改授权、数据库或构建配置 | 根据实际差异扩大验证范围。核对拒绝路径、数据兼容或受影响的消费者 |
| 相同输入再次验收 | 五分钟内可复用成功记录。代码、策略或测试计划变化会使原结果失效 |
| 测试全跳过、必需类没有执行或报告过期 | 标记证据不足，不能仅凭构建退出码宣称通过 |

默认只显示前六条问题。项目长文、原始测试输出和完整堆栈不会被检查器自动塞进对话。实际 token 开销取决于宿主 Agent 和任务，项目没有承诺固定节省比例。

### 客户端支持

| 宿主 | 安装内容 | 交付前能力 |
|---|---|---|
| Codex | AGENTS.md、.agents/skills | 可选启动与结束钩子。已实测技能发现 |
| Claude Code | CLAUDE.md、.claude/skills | 可选启动与结束钩子。已验证配置合并和模拟事件 |
| Kimi Code | AGENTS.md、.kimi/skills | 项目指令和 Skill 引导自主验收 |
| ZCode | AGENTS.md、.zcode/skills | 项目指令和 Skill 引导自主验收 |
| OpenCode | AGENTS.md、.opencode/skills | 项目指令和 Skill 引导自主验收 |

`auto` 通过可执行文件和已有项目目录选择客户端。也可指定 `--agents codex,claude`。安装成功仅说明文件就位。钩子需要宿主支持与授权，无法保证客户端一定拦住最终答复。[查看客户端差异](docs/03-clients.md)

## 项目约定与验收

默认 `general` 适合初次试用。`layered` 关注服务职责和查询语义，`modular` 关注枚举、持久化与测试布局。下面的通用版示例将已确认的持久化边界升级为阻断，并指定项目实际存在的回归测试。

```sh
python3 .java-warden/runtime/warden.py configure --profile layered \
  --block JAVA.ARCH.PERSISTENCE_BOUNDARY --require PriceTest
```

| 结果 | 如何理解 |
|---|---|
| `checked` | 已启用的机器检查通过。仍需核对需求语义与警告 |
| `repair` | 发现阻断项或失败用例，交回当前 Agent 修复 |
| `incomplete` / `stale` | 缺少证据或验证过程中发生变化，不能沿用旧结论 |

只有可信项目中获准执行的 `verify --run` 会启动项目构建。检查覆盖 Git 最终工作区，可能包含你尚未提交的其他修改。静态检测无法独立证明鉴权、架构和业务语义。Gradle 目前验证到命令选择与报告解析，前端仅有局部静态提示。[查看实测范围](docs/04-validation.md)

<details>
<summary><strong>诊断、切换版本与卸载</strong></summary>

在项目根目录执行。内部版将路径中的 `.java-warden` 换为 `.java-warden-fincone`。

```sh
python3 .java-warden/runtime/warden.py doctor
python3 .java-warden/runtime/warden.py uninstall
```

切换版本前先卸载原版。卸载会尝试恢复原有配置，保留后续用户编辑。若出现 `partial`，请核对列出的冲突文件。勿提前移除本机状态或移动项目。[完整命令参考](docs/usage.md)

</details>

## 开发与贡献

```sh
git clone https://github.com/bevelic/java-warden.git
cd java-warden
PYTHONPATH=warden python3 -m unittest discover -s tests -q
python3 tools/package.py
python3 tools/package_fincone.py
```

推送到 `main` 后，[GitHub Actions](.github/workflows/release.yml) 会测试共享核心，分别构建两个安装包并核对可重复性，最后在同一个 Release 发布两版和 SHA-256 清单。内部规则仅以密文参与构建。

[贡献指南](CONTRIBUTING.md) · [安全反馈](SECURITY.md) · [设计文档](docs/README.md) · [技术选型](docs/06-decisions.md) · [Java 实验](research/probe/README.md)

## 许可证

公开代码和文档采用 [MIT](LICENSE)。Fincone 内部规则由原权利人保留权利，详见[内部规则许可说明](distribution/NOTICE.md)。
