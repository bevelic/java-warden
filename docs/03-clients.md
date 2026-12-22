# 03 · 五种客户端怎样做到一次接入

[项目](../README.md) · [无感交付](00-delivery.md) · [本地验收](04-validation.md)

> 本篇描述目标设计与约束。已实现的命令、状态和限制见[试用版说明](../README.md)，实测范围见[验收记录](04-validation.md)。

## 调研结论

公共入口用 [Agent Skills 的 SKILL.md 格式](https://agentskills.io/specification)。加载技能、执行工具、在回复前要求继续，是三种分开的能力。某客户端能读一份 Skill，仍需验证它能否在无人提醒时做完自检。客户端变化快，适配承诺必须绑定到实测版本、运行方式与信任状态。

本次调研查阅官方资料，并在当前机器通过 CLI 版本或帮助信息核对了 Codex CLI 0.179.0、Claude Code 2.1.326 和 OpenCode 2.6.7。当前 shell 没有找到 kimi 与 zcode 命令，macOS 检测到 ZCode 桌面应用。已在隔离工程写入五端入口并验证卸载。隔离工程中已观察 Codex 和 Claude Code 的启动、结束与补验回调，OpenCode 也实际发现 Skill。模型响应由本机测试服务提供，五端均未做真实模型自修复验收。下表是设计依据，不能当成实测兼容清单。

**已做的发现实验。** 用隔离的临时用户目录、空 Git 工程和子模块，仅在工程根的 .agents/skills/java-warden 下写入最小测试说明。通过 [Codex App Server 的 skills/list](https://developers.openai.com/codex/app-server/) 强制重新发现。初始设置与临时工程显式信任两种条件下，根目录及子模块四次查询均返回一份 repo 范围、enabled 为 true 的 java-warden，解析错误为零。没有调用模型。这个结果仅证明本机此版本可以发现该目录，不能证明隐式触发、钩子已获信任或会完成修复。

| 宿主 | 推荐工程入口 | 在 Agent 执行中做什么 | 结束时的边界 |
|---|---|---|---|
| Codex | [项目指令](https://developers.openai.com/codex/guides/agents-md/) 与 [`.agents/skills/java-warden/`](https://developers.openai.com/codex/skills/) | 检查指令覆盖与起始目录。[Hooks](https://developers.openai.com/codex/hooks/) 可处理受支持的 Shell、补丁等工具。新钩子要取得信任 | Stop 的 block 加 reason 可请求继续。须识别续做轮次及主动中断。反馈只用受控文本，不能把源码或测试输出作为新的用户指令 |
| Claude Code CLI | [项目指令](https://code.claude.com/docs/en/memory) 与 [`.claude/skills/java-warden/`](https://code.claude.com/docs/en/skills) | 检查现有 CLAUDE.md、个人覆盖与 AGENTS.md 的实际加载模式，避免新建文件使旧指令失效。[Hooks](https://code.claude.com/docs/en/hooks) 可在调用前拒绝 | Stop 支持 block，请求补做；区分 SubagentStop、终止和连续续做限制。禁用 Skill 或最小模式时重新探测 |
| Kimi Code CLI | [分层指令](https://moonshotai.github.io/kimi-cli/en/customization/agents.html) 与 [`.kimi/skills/java-warden/`](https://moonshotai.github.io/kimi-cli/en/customization/skills.html) | 检测同名兼容目录和合并设置。[Hooks 仍为 Beta](https://moonshotai.github.io/kimi-cli/en/customization/hooks.html)，超时和崩溃可能放行 | Stop 仅可再触发一次。一次传回完整待修复清单，主流程负责剩余修复并复验 |
| 智谱 ZCode 自研 Agent | [根 AGENTS.md](https://zcode.z.ai/cn/docs/agents) 与 [`.zcode/skills/java-warden/`](https://zcode.z.ai/cn/docs/skill) | 不依赖子目录指令、导入展开或持续同步 CLAUDE.md。[Hooks](https://zcode.z.ai/cn/docs/hooks) 需启用并信任；后台钩子不控制当前操作 | 文档记载可连续要求继续三次，自身出错可能放行。若 ZCode 使用其他执行后端，按实际后端另测 |
| OpenCode | [AGENTS.md](https://opencode.ai/docs/instructions/) 与 [`.opencode/skills/java-warden/`](https://opencode.ai/docs/skills/) | 通过 [插件](https://opencode.ai/docs/plugins/) 和 [权限](https://opencode.ai/docs/permissions/)接入已有能力；按主版本匹配配置，避免复用不兼容的旧配置 | [服务端插件接口](https://opencode.ai/docs/build/plugins/server/)可扩展工具。[v2.6.6 的 idle 接口](https://github.com/anomalyco/opencode/blob/v2.6.6/packages/plugin/src/README.md#L126-L145)与[调用位置](https://github.com/anomalyco/opencode/blob/v2.6.6/packages/core/src/session/runner/llm.ts#L218)支持正常空闲前注入后续消息。已流出的回复不能撤回，本版仅用主动验收 |

当前版本按显式选择、命令、应用和配置探测为每端写入技能，尚未实现跨端来源去重。长期目标如下。路径均相对项目根，目录内入口为 SKILL.md。表中路径是候选选择，安装器先查实际已加载来源。多客户端共用项目时优先复用已经有效的路径，禁止仅因兼容目录存在就安装多份同名 Skill。单仓库多模块的规则定位由本地工具独立完成。

## 交给 Agent 的最短入口

实际安装使用[运行时 Skill](../warden/SKILL.md)。以下为早期提示词设计。跨客户端只依赖标准字段，中文显示名通过各端原生元数据呈现。Codex 的界面元数据可放在 agents/openai.yaml 中，其他端不依赖它。

```yaml
---
name: java-warden
description: 在 Java 项目的设计、实现、修复、测试和评审中应用当前项目的开发约定。开发任务在回复前完成本地检查、修复和复验。
---
```

项目常驻提示只写工作约定，避免依赖用户记住命令。

> Java 开发任务先取得本项目适用规则。用项目已有工具和已批准的本地检查器验证最终工作区，主动修复本次引入的问题并重新验证。功能与质量都满足后再简述结果。缺少证据时说明具体限制。只读任务保持只读。

常驻入口要在没有显式调用 Skill 时也有意义。选中的规则才进入当前上下文。长文、截图、项目原始包名及完整报告不会随入口注入。设计时只读；调用者请求修复才允许写。主动检查的目标来自本地可信要求集合，不能让模型靠省略某个主题改变结果。

## 原生续做与代理协议

[ACP 的 prompt turn](https://agentclientprotocol.com/protocol/v1/prompt-turn) 提供回合结束原因。`end_turn` 仅表示 Agent 完成了当前回合。若未来需要在展示前强制验证，可在明确选择的宿主中缓冲最终答复，收到结束事件后核对本地证据。取消、超时、权限拒绝直接结束。此方案改变用户的展示通道，暂不引入日常客户端。

在本地试用版中，Codex 和 Claude 的启动事件登记会话初值。结束时仅检查工作区与本地记录，未启动过的会话、没有新代码变化、正在续做、已经请求过的相同快照均不重复拦截。若当前记录表明证据不足，Agent 应明确披露，避免无限要求重跑。钩子不会执行项目构建，也无法替代用户取消或宿主自身的权限判断。

## 一键安装的定义

`warden install -i` 提供交互式接入，`warden install --hooks` 自动检测，`warden doctor` 核对受管文件和已观察到的事件。`warden plan`、`warden verify --run` 与 `warden rules` 分别用于计划、检查和复核。详见[命令参考](usage.md)。当前只检查工作区，不接管提交或最终回复通道。

### 安装事务与故障恢复的设计目标

1. 明确目标工程、客户端、版本和运行环境。只读解析，默认不执行仓库脚本。根据项目授权选择可信规则包，核对锁定版本、完整性与发行来源。默认不采集遥测。
2. 保存受管理文件的原内容、权限和摘要。仅合并自有字段或标记区块。现有指令、Husky、pre-commit 和用户钩子不覆盖，不全局改 hooksPath，不顺手修改工程构建。
3. 预检配置语法、同名遮蔽和路径边界，防止符号链接越界。按适配器原子替换受管文件。失败时撤销本次拥有的修改，遇并发编辑留存冲突，不能覆盖用户更改。
4. 用合成样例自测本地规则引擎。客户端有可靠接口时再查技能发现、事件触发和失败续做。需要重启会话或授权时给一次性提示；不能模拟用户同意。验证不充分时显示真实能力。
5. 升级沿用项目锁，先回放再切换；钩子定义变化时重新检查信任。卸载用三方比较剥离自有块。重新安装同版不产生额外差异。完全离线时允许使用已验证的本地包，不暗中下载构建依赖。

### 适配器只负责翻译事件

把开始、写入、主动验收、准备结束、中断、子任务结束翻译成统一的本地事件。输入采用最少字段，包括任务标识、真实根路径、事件类型、快照和客户端版本。输出是放行、反馈、续做或阻塞说明，由各端按各自协议转换。CLI 退出码不能原封不动用作所有 Hook 的退出码。适配器只传递经过净化的诊断，避免不受信任文本进入高权限提示。

一台机器上同一个项目可能同时被两个客户端打开。检查读同一快照可复用，修复按任务和文件归属协调。检测到另一端修改同一区域时重读并保留改动；不能自动覆盖或把别人的验证记录当成自己的。新客户端只需增加路径发现、指令接入、事件转换、能力探测和同一批验收样例。
