## Java Warden · 按改动查规范

- 新增 64 条实践指南，覆盖 11 个主题。用 `warden rules --topic security` 按主题筛选，或用 `warden rules JW-SEC-02` 查询可写字段的验证方法。
- `plan` 最多显示两条相关提示，`verify` 最多显示一条。查询和提示不增加构建次数。
- 普通检查和暂存检查都按文件应用项目与模块约定。修复表名误判为审计列、调用 getter 误触发查询约定，以及部分 SQL 拼接未提示的问题。
- 保留共享 Skill 链接覆盖安装和 GitHub 查询临时失败时的重试与备用查询。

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
