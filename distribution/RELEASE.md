## Java 守望者

新增跨项目接入、桌面与 IDE 检测、自动切换版本。Fincone 继承通用版能力并增加专项规则。旧版用户可选下面一条命令更新。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --global --public
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --global --fincone
```

`warden clients` 查看本机发现的工具。按客户端提示审核钩子，开启 Java 工程新会话后运行 `warden doctor` 核对实际触发记录。已验证 Codex、Claude Code、OpenCode 命令行的本地补验流程，桌面和编辑器的生效情况取决于执行后端。详见[客户端说明](https://github.com/bevelic/java-warden/blob/main/docs/03-clients.md)。

| 文件 | 用途 |
|---|---|
| `java-warden.pyz` | 通用版，下载后执行 `python3 -I java-warden.pyz install --project . --agents auto --hooks` |
| `java-warden-fincone.pyz` | 内部版，下载后执行 `python3 -I java-warden-fincone.pyz install --project . --agents auto --hooks`，在终端输入访问码 |
| `install.sh`、`bootstrap.py` | 通用版和内部版的在线引导器，指向最新发行版 |
| `SHA256SUMS` | 对应两个安装包和两个引导器的 SHA-256 |

[项目首页与一键安装](https://github.com/bevelic/java-warden#readme) · [通用版 MIT 许可](https://github.com/bevelic/java-warden/blob/main/LICENSE) · [内部规则许可边界](https://github.com/bevelic/java-warden/blob/main/distribution/NOTICE.md)
