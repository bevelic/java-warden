## Java Warden · 交互菜单与在线更新

在终端输入 `warden` 即可查看安装状态、检测客户端、查询规范和检查更新。在 Java 项目中，菜单还提供代码检查和项目配置。通过管道调用或重定向输出时，无参命令直接显示帮助。

### 常用命令

| 操作 | 命令 |
|---|---|
| 查看帮助 | `warden help` 或 `warden --help` |
| 查看安装选项 | `warden help install` 或 `warden install --help` |
| 诊断全局安装 | `warden status -g` 或 `warden doctor --global` |
| 静态检查 | `warden check` 或 `warden verify` |
| 仅查询最新版本 | `warden update --check` |
| 更新到下一版 | `warden update` 或 `warden upgrade` |

安装和诊断页面按客户端归纳状态，支持窄终端。命令拼写有误时会提示相近命令。指定多个客户端时可以使用中文或英文逗号。

### 首次安装或从 v0.1.8 及更早版本升级

旧版本还没有 `update` 命令。macOS、Linux 和 WSL 用户准备好 Python 3.9+ 和 curl 后，按原安装范围重新安装。全局安装示例如下。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --global
```

只安装命令时，将 `--global` 换成 `--cli-only`。单独接入的项目可在项目根目录执行 `warden install` 刷新。安装后运行 `warden version` 核对版本。

从本版开始，运行 `warden update` 可查看新版本和更新范围。确认后，程序校验安装包并更新命令和已有配置，保留客户端名单、自动检查开关和项目规则。脚本可使用 `warden update --yes --json`。

离线安装可下载 `java-warden.pyz` 并核对同一版本的 `SHA256SUMS`，再执行 `python3 -I java-warden.pyz install --global`。Windows 原生使用 `python`，支持命令和 Skill，自动钩子请在 WSL 中接入。

[项目首页](https://github.com/bevelic/java-warden) · [命令参考](https://github.com/bevelic/java-warden/blob/main/docs/usage.md) · [许可范围](https://github.com/bevelic/java-warden/blob/main/distribution/NOTICE.md)
