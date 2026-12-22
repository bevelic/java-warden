## Java Warden · Java 守望者

在 Java 工程里照常向 Agent 提出需求。Java Warden 按改动选择规则和测试，检查最新测试报告，并在客户端支持时提醒 Agent 补验。

### 本次更新

- 新增 [18 个适配目标的使用指南](https://github.com/bevelic/java-warden#客户端支持)，逐项说明 CLI、桌面应用和 IDE 入口，区分真实续做与协议测试。
- 用价格边界示例解释[测试选择、缓存与最终复验](https://github.com/bevelic/java-warden#测试选择与复验)，补充 [L1–L4 诊断说明](https://github.com/bevelic/java-warden#确认接入生效)。
- 简化安装帮助和用户级诊断输出。升级时请重新运行下方安装脚本，避免依赖旧版附件路径。

### 安装或更新

macOS、Linux 和 WSL 需要 Python 3.9+ 和 curl。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --global
```

用 `warden clients` 确认本机工具，按客户端提示审核钩子。打开新的本地代码会话，在 Java 工程完成一次开发后运行 `warden doctor`。

离线安装可下载 `java-warden.pyz` 并核对同一版本的 `SHA256SUMS`，再执行 `python3 -I java-warden.pyz install --global`。Windows 原生使用 `python`，支持命令和 Skill，自动钩子请在 WSL 中接入。

[项目首页](https://github.com/bevelic/java-warden) · [命令参考](https://github.com/bevelic/java-warden/blob/main/docs/usage.md) · [许可范围](https://github.com/bevelic/java-warden/blob/main/distribution/NOTICE.md)
