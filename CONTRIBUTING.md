# 参与 Java Warden

欢迎提交可复现的误报、漏检、测试范围过大或宿主兼容问题。请提供最小虚构样例、版本、预期结果和实际结果。不要上传真实项目文件、凭据或未脱敏的日志。安全问题请阅读[安全反馈说明](SECURITY.md)。

## 本地开发

核心使用 Python 标准库，插件测试需要 Node.js。在仓库根目录运行以下命令。

```sh
PYTHONPATH=warden python3 -m unittest discover -s tests -q
python3 tools/package.py
node tests/kilo.mjs
python3 tools/smoke_portable.py
```

默认构建产物为 `local/java-warden.pyz`。不要提交 `local/` 目录、个人配置或本地运行记录。新增文件时核对打包白名单和可复现构建。

若改动涉及测试选择、报告解析或缓存，可运行 `python3 tools/smoke_maven.py`。它会在临时目录启动 Maven 及 JDK 17+ 编译样例，可能下载依赖。其他技术实验见[实验说明](research/probe/README.md)。

## 提交前自检

- 一条新规则至少给出一个应命中的反例和一个应放行的正例，说明适用项目及误报边界。默认先做提醒，更新[规则目录](docs/07-rules.md)。
- 修改适配器时检查重复安装、原配置恢复、带空格路径、用户后续编辑和钩子重入。
- 修改测试策略时检查同名测试、跳过和无报告场景，并说明是否增加额外构建或模型请求。
- 提交请求说明用户可见变化、实测证据和未测试范围。推送 main 会自动创建 Release，贡献请使用主题分支发起 Pull Request。
