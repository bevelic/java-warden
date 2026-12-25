## Java Warden · 覆盖安装与更新修复

- 修复全局安装遇到共享 Skill 目录链接时中断的问题。Claude Code、ZCode、OpenCode 等客户端可以继续共用 `~/.agents/skills/java-warden`，原有链接会保留。
- 安装完成后显示版本变化、新增或移除的客户端、补齐的文件等实际改动。同版本且配置一致时，直接提示无需更改。
- `warden update` 遇到 HTTP 504 等临时错误时会重试。GitHub API 仍不可用时，改从项目发布页查询版本。下载安装包后仍会校验版本与 SHA-256。

### 更新

已有 `warden` 命令时运行 `warden update`。如果旧版遇到链接错误或版本查询失败，直接重新运行安装命令，无需先卸载。

### 安装

macOS、Linux 和 WSL 需要 Python 3.9+ 和 curl。全局安装请运行以下命令。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --global
```

只安装命令时，将 `--global` 换成 `--cli-only`。单独接入的项目可在项目根目录执行 `warden install` 刷新。安装后运行 `warden version` 核对版本。

仅查询版本可运行 `warden update --check`。如需查看安装状态，运行 `warden doctor --global`。

离线安装可下载 `java-warden.pyz` 并核对同一版本的 `SHA256SUMS`，再执行 `python3 -I java-warden.pyz install --global`。Windows 原生使用 `python`，支持命令和 Skill，自动钩子请在 WSL 中接入。

[项目首页](https://github.com/bevelic/java-warden) · [命令参考](https://github.com/bevelic/java-warden/blob/main/docs/usage.md) · [许可范围](https://github.com/bevelic/java-warden/blob/main/distribution/NOTICE.md)
