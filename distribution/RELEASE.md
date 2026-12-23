## Java Warden · Java 守望者

在 Java 工程里照常向 Agent 提出需求。Java Warden 按改动选择规则和测试，检查最新测试报告，并在客户端支持时提醒 Agent 补验。

### 本次更新

- 开发、核验已有改动和只读任务分别处理。支持跨提交跟踪、并行会话隔离、暂存内容检查和单任务诊断。
- 公共接口变化时检查下游编译，识别删除断言、改变预期和缩小测试范围。可绑定必须运行的测试方法。
- 重用有效的构建证据，减少无关文档触发的构建。对可识别的 Gradle 未执行任务最多补跑一次。
- 新增模块契约、单端卸载、接入名单替换、钩子继承与观察模式。详见[任务与命令参考](https://github.com/bevelic/java-warden/blob/main/docs/usage.md)。
- [验证记录](https://github.com/bevelic/java-warden/blob/main/docs/04-validation.md)区分真实构建、客户端回放和仍需业务验证的范围。

### 安装或更新

macOS、Linux 和 WSL 需要 Python 3.9+ 和 curl。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --global
```

用 `warden clients` 确认本机工具，按客户端提示审核钩子。打开新的本地代码会话，在 Java 工程完成一次开发后运行 `warden doctor`。

离线安装可下载 `java-warden.pyz` 并核对同一版本的 `SHA256SUMS`，再执行 `python3 -I java-warden.pyz install --global`。Windows 原生使用 `python`，支持命令和 Skill，自动钩子请在 WSL 中接入。

[项目首页](https://github.com/bevelic/java-warden) · [命令参考](https://github.com/bevelic/java-warden/blob/main/docs/usage.md) · [许可范围](https://github.com/bevelic/java-warden/blob/main/distribution/NOTICE.md)
