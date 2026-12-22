# 内部版

[首页](../README.md) · [最新发行版](https://github.com/bevelic/java-warden/releases/latest) · [许可说明](../distribution/NOTICE.md)

内部版和通用版来自同一次构建。内部版默认按分层项目处理，额外提供 32 条专项检测及按任务选取的提示。覆盖内部 API、身份和数据权限、分页排序、对象映射、持久化、日志和测试。碰到项目差异时以实际依赖和已确认的接口契约为准。

## 交互式安装

在任意目录执行一次即可跨 Java 工程使用。需要 Python 3.9+、Node.js 18+、Git 和 curl。Node.js 仅用于发行包验码与解密。无需使用 GitHub 账号。安装后日常验证无需输入访问码。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/install.sh | sh -s -- --global --internal
```

安装过通用命令后，也可直接运行 `warden install --global --internal`。用户命令本身不包含解密规则。默认分层模式也检查持久化枚举、查询构造和测试命名。访问码只在本地交互终端输入。在线安装会先验码，再下载、核对摘要并解密。若需审阅，可先阅读[在线引导器](../bootstrap.py)。切换时先验码和预检，再替换已登记的另一版。切回通用版运行 `warden install --global --public`。

## 先下载，再离线安装

在可联网的终端中执行下载，下列命令会在当前目录生成加密包。已存在的同名文件不会被覆盖，可在 download 后指定其他输出路径。

```sh
curl -fsSL https://github.com/bevelic/java-warden/releases/latest/download/bootstrap.py | python3 -I - download
```

将安装包交给已授权的内部使用者。单独安装时重新输入访问码。

```sh
python3 -I java-warden-internal.pyz install --global
```

GitHub 公开附件允许直接获取密文。访问码保护解密与安装，不能阻止复制密文。旧发行包不会因新版换码而失效。安装后本地运行时包含解密规则，全局接入的解密文件仅在用户目录。单独安装到项目时，工具为内部运行时目录写入 Git 忽略文件。若通用运行时中的规则文件已被 Git 跟踪，项目模式将取消安装，请使用全局模式。请核对项目变更，避免另行提交或分发解密文件。

## 验证与卸载

```sh
warden doctor --global
warden plan --focus query
```

可直接使用 `warden doctor` 查看受管文件和收到的事件。项目选择 Maven 或 Gradle 由实际构建入口决定。检测到 Wind Maven 项目时，验证命令会尝试关闭跳过测试和忽略失败设置，最终仍以新产生的报告为依据。跨模块测试会查找共享 tests 目录。仅在已授权的可信构建中运行验证。其他选项见[命令参考](usage.md)。

用户接入运行 `warden uninstall --global`。如果曾用 `--project` 单独接入，卸载时在项目根目录执行 `warden uninstall`，或运行 `python3 .java-warden/runtime/warden.py uninstall`。两版都使用 `java-warden` 作为 Skill 名和本机状态目录名。切换版本后旧验证记录不再适用。旧版用户请直接执行上方安装命令，由安装器移除原有受管文件并重新安装。

## 框架适配参考

以公开资料中的固定提交为校对基准。不同项目可能使用不同版本，现有接口无需为套用示例而改名。

- [Wind Middleware](https://github.com/fengwuxp/wind-middleware/tree/06118da4d54ab97842f166d3ccda0d4bceaa27f2/docs/development) 提供分层、内网接口和测试说明。
- [Wind Integration](https://github.com/fengwuxp/wind-integration/tree/3c6366d2197024d82b0fe82a1e63f8af323a217a/docs/guides) 用于核对 MyBatis-Flex、数据隔离及写入监听器。
- [Wind Security](https://github.com/fengwuxp/wind-security/tree/f41aec5a5cb20937b544c90510e86df904b759cb/docs/guides) 用于区分登录、功能权限和数据范围。
