## Java 守望者

两版统一使用 `java-warden` 名称、Skill 和目录，均通过 `warden` 操作。内部版继续提供专项规则并需要访问码。旧用户请使用下方对应命令更新，旧版专用附件地址已变更。

- 适配 18 个目标，新增国内版配置识别、Kilo 常驻插件和多种原生钩子。
- 同一会话按新任务建立基线。代码或验证结果有变化时再请求补验，无进展时停止重试。
- `warden doctor` 区分接入、检查、续做和最终快照通过四种证据。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --global --public
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --global --internal
```

`warden clients` 查看本机发现的工具。按客户端提示审核钩子，开启 Java 工程新会话后运行 `warden doctor` 核对实际触发记录。已用固定响应验证 Codex、Claude Code、Qwen Code、OpenCode 命令行和 Kilo 常驻服务的本地补验流程，桌面和编辑器的生效情况取决于执行后端。详见[客户端说明](https://github.com/bevelic/java-warden/blob/main/docs/03-clients.md)。

| 文件 | 用途 |
|---|---|
| `java-warden.pyz` | 通用版，下载后执行 `python3 -I java-warden.pyz install --project . --agents auto --hooks` |
| `java-warden-internal.pyz` | 内部版，下载后执行 `python3 -I java-warden-internal.pyz install --project . --agents auto --hooks`，在终端输入访问码 |
| `install.sh`、`bootstrap.py` | 通用版和内部版的在线引导器，指向最新发行版 |
| `SHA256SUMS` | 对应两个安装包和两个引导器的 SHA-256 |

[项目首页与一键安装](https://github.com/bevelic/java-warden#readme) · [通用版 MIT 许可](https://github.com/bevelic/java-warden/blob/main/LICENSE) · [内部规则许可边界](https://github.com/bevelic/java-warden/blob/main/distribution/NOTICE.md)
