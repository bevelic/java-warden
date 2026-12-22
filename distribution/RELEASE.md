## Java 守望者

新增中文终端界面、可独立安装的 `warden` 命令、覆盖备份、客户端预检和实际钩子记录。通用版包含 90 条检测，内部版再增加 32 条。可用 `warden rules` 查询 324 项黄山版复核提示。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --cli-only
warden
```

两个版本来自同一次构建。请在可信项目中任选一个版本安装。

| 文件 | 用途 |
|---|---|
| `java-warden.pyz` | 通用版，下载后执行 `python3 -I java-warden.pyz install --project . --agents auto --hooks` |
| `java-warden-fincone.pyz` | 内部版，下载后执行 `python3 -I java-warden-fincone.pyz install --project . --agents auto --hooks`，在终端输入访问码 |
| `install.sh`、`bootstrap.py` | 通用版和内部版的在线引导器，指向最新发行版 |
| `SHA256SUMS` | 对应两个安装包和两个引导器的 SHA-256 |

[项目首页与一键安装](https://github.com/bevelic/java-warden#readme) · [通用版 MIT 许可](https://github.com/bevelic/java-warden/blob/main/LICENSE) · [内部规则许可边界](https://github.com/bevelic/java-warden/blob/main/distribution/NOTICE.md)
