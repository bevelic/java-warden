"""Java Warden: Java agent guidance and local evidence."""

import argparse
import difflib
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

import adapters
import checks
import clients
import command
import edition
import engine
import registry
import standards
import tasks
import terminal
import workspace as ws
from delivery import assess_delivery, hook

HERE = Path(__file__).resolve().parent

COMMANDS = {
    "install": "安装或更新客户端配置",
    "update": "检查并安装最新正式版（也可用 upgrade）",
    "doctor": "查看安装状态和自动检查记录",
    "uninstall": "卸载项目或用户命令",
    "verify": "检查代码，使用 --run 运行测试",
    "plan": "查看检查计划",
    "rules": "按关键字、章节或规则编号查询开发规范",
    "hook": "客户端事件入口",
    "configure": "设置项目规则",
    "clients": "检测已安装的客户端",
}


class ChineseParser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, allow_abbrev=False, **kwargs)

    def format_help(self):
        return terminal.help_page(self)

    def error(self, message):
        if any(flag in message.lower() for flag in ("--bundle", "--public")):
            message = "安装参数无效，请检查命令。"
        elif message == "the following arguments are required: action":
            message = "请指定命令，例如 warden doctor。"
        for old, new in (
            ("the following arguments are required:", "缺少必填参数"),
            ("invalid int value:", "需要整数，当前值为"),
            ("unrecognized arguments:", "无法识别的参数"),
            ("argument ", "参数 "),
            ("invalid choice:", "可选值不匹配"),
            ("choose from", "可选择"),
            ("expected one argument", "需要一个参数"),
            ("not allowed with argument", "不能同时使用"),
        ):
            message = message.replace(old, new)
        if "--json" in sys.argv or sys.argv[1:2] == ["hook"]:
            self.exit(2, json.dumps({"error": message}, ensure_ascii=False) + "\n")
        terminal.write(message, mark="error", stream=sys.stderr)
        prog = self.prog
        if prog == "warden" and sys.argv[1:2] and sys.argv[1] in COMMANDS:
            prog += " " + sys.argv[1]
        terminal.write(prog + " --help", indent=4, style="36", stream=sys.stderr)
        self.exit(2)


def parser():
    cli = ChineseParser(prog="warden", description="Java 守望者 · 本地项目检查")
    cli.add_argument(
        "--version",
        "-V",
        action="version",
        version="Java Warden "
        + ("本地构建" if terminal.VERSION == "dev" else terminal.VERSION),
    )

    commands = cli.add_subparsers(dest="action", required=True)
    for name, description in COMMANDS.items():
        p = commands.add_parser(name, description=description)
        p.add_argument("--json", action="store_true", help="输出机器可读的 JSON")
        if name == "update":
            p.add_argument(
                "--check",
                "--dry-run",
                action="store_true",
                help="只查版本，不下载安装包",
            )
            p.add_argument(
                "-y",
                "--yes",
                action="store_true",
                help="跳过确认，更新命令、全局配置和已接入的项目",
            )
            continue
        p.add_argument("--project", type=Path, help="项目目录，默认向上查找")
        if name in ("install", "uninstall", "doctor", "hook"):
            p.add_argument(
                "-g",
                "--global",
                dest="user",
                action="store_true",
                help="使用当前用户的全局配置",
            )
        if name in ("install", "uninstall"):
            p.add_argument(
                "--cli-only", action="store_true", help="只管理用户的 warden 命令"
            )
        if name == "uninstall":
            p.add_argument("--agents", help="仅移除指定客户端，多个用逗号分隔")
            p.add_argument("--dry-run", action="store_true", help="预览客户端移除操作")
        if name in ("doctor", "clients"):
            p.add_argument(
                "--details",
                action="store_true",
                help="显示安装详情和历史记录"
                if name == "doctor"
                else "显示检测来源、版本要求和未发现的客户端",
            )
        if name == "install":
            p.add_argument(
                "--replace-agents",
                action="store_true",
                help="替换已配置的客户端，默认保留并添加",
            )
            p.add_argument(
                "--inherit-hooks",
                action="store_true",
                help="使用全局钩子配置",
            )
            p.add_argument(
                "--agents",
                default="auto",
                help="auto 自动检测，也可指定 codex,claude 等",
            )
            p.add_argument(
                "--hooks",
                action=argparse.BooleanOptionalAction,
                default=None,
                help="启用或关闭自动检查",
            )
            p.add_argument(
                "-i",
                "--interactive",
                action="store_true",
                help="选择客户端并确认安装",
            )
            editions = p.add_mutually_exclusive_group()
            editions.add_argument(
                "--bundle", action="store_true", help=argparse.SUPPRESS
            )
            editions.add_argument(
                "--public", action="store_true", help=argparse.SUPPRESS
            )
            p.add_argument(
                "--overwrite", action="store_true", help="备份并覆盖已修改的安装文件"
            )
            p.add_argument(
                "--no-cli", action="store_true", help="只配置项目，不安装 warden 命令"
            )
            p.add_argument("--dry-run", action="store_true", help="只预览变更，不写入")
        if name in ("install", "configure"):
            p.add_argument(
                "--proof",
                action="append",
                default=[],
                metavar="KEY=Test.method",
                help="指定项目规则要求通过的测试方法",
            )
            p.add_argument(
                "--contract",
                action="append",
                default=[],
                metavar="KEY=VALUE",
                help="设置项目约定，可重复",
            )
            p.add_argument(
                "--delivery",
                choices=["auto", "observe"],
                help="只记录结果或自动提示 Agent 完成检查",
            )
            p.add_argument("--module", help="仅设置指定模块的约定")
            p.add_argument(
                "--clear-contracts",
                action="store_true",
                help="清除当前项目或模块的约定",
            )
            p.add_argument(
                "--profile", choices=list(engine.PROFILES), help="选择项目策略"
            )
            p.add_argument(
                "--block",
                action="append",
                default=[],
                help="将指定规则设为必须通过，可重复",
            )
            p.add_argument(
                "--require",
                action="append",
                default=[],
                help="指定必须运行的测试类，可重复",
            )
            p.add_argument(
                "--clear-blocks", action="store_true", help="清除自定义必过规则"
            )
            p.add_argument(
                "--clear-requirements", action="store_true", help="清除指定的测试类"
            )
        if name == "rules":
            p.add_argument(
                "--contracts", action="store_true", help="查看可用的项目约定和测试要求"
            )
            p.add_argument(
                "query",
                nargs="?",
                default="",
                help="例如 BigDecimal、日志、SQL 或规则编号",
            )
            filters = p.add_mutually_exclusive_group()
            filters.add_argument(
                "--strength",
                choices=("强制", "推荐", "参考"),
                help="按手册条款强度筛选",
            )
            filters.add_argument(
                "--topic", choices=list(engine.FOCUS), help="按主题查看实践指南"
            )
            p.add_argument("--all", action="store_true", help="展开所有检索结果")
        if name in ("plan", "verify"):
            p.add_argument(
                "--intent",
                choices=tasks.INTENTS,
                help="任务类型。develop 需在修改前建立基线，verify 检查已有改动",
            )
            p.add_argument(
                "--staged", action="store_true", help="只检查暂存区，不运行构建"
            )
            p.add_argument("--task", help="继续检查指定任务")
            p.add_argument(
                "--path",
                action="append",
                default=[],
                help="指定文件或目录，使用项目内相对路径，可重复",
            )
            p.add_argument(
                "--expect",
                action="append",
                default=[],
                help="指定必须运行的测试方法，格式为 测试类.方法",
            )
        if name == "plan":
            p.add_argument(
                "--focus", choices=list(engine.FOCUS), action="append", default=[]
            )
        if name == "verify":
            p.add_argument(
                "--run", action="store_true", help="仅在获准的可信项目执行构建"
            )
            p.add_argument(
                "--timeout", type=int, default=300, help="测试超时秒数，默认 300"
            )
            p.add_argument("--refresh", action="store_true", help="不复用已有结果")
        if name == "hook":
            p.add_argument(
                "--event", required=True, choices=("start", "prompt", "stop")
            )
            p.add_argument("--client", required=True, choices=tuple(clients.HOOKS))
    return cli


def _global_hook(args, home, payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("cwd"), str):
        return {}
    folder = Path(payload["cwd"])
    if not folder.is_absolute() or not folder.is_dir():
        return {}
    root = command.locate(folder.resolve(), java_only=True)
    if not root:
        return {}
    enabled = adapters._load(home, True) or {}
    if args.client not in enabled.get("hook_clients", []):
        return {}
    local = adapters._load(root) or {}
    if adapters.project_shadows(local, args.client):
        return {}
    return hook(root, args.event, args.client, payload, True)


def _policy(root, args):
    selected = {
        "profile": edition.PROFILE,
        "block": [],
        "require": [],
        **engine.load(root, "policy.json"),
    }
    if args.profile:
        selected["profile"] = args.profile
    for field, clear in (
        ("block", args.clear_blocks),
        ("require", args.clear_requirements),
    ):
        selected[field] = sorted(
            set(getattr(args, field)) | (set() if clear else set(selected[field]))
        )
    invalid = set(selected["block"]) - checks.RULES
    if invalid:
        raise ValueError("未知规则 " + ", ".join(sorted(invalid)))
    if any(
        not re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", c) for c in selected["require"]
    ):
        raise ValueError("请输入测试类名，不含包名或通配符")
    if args.proof:
        if args.module:
            raise ValueError("--proof 仅用于项目，不能与 --module 同时使用")
        proofs = selected.setdefault("proofs", {})
        for pair in args.proof:
            k, _, name = pair.partition("=")
            if k not in registry.CONTRACTS or k in (
                "protected_branches",
                "history_rewrite",
                "change_size",
            ):
                raise ValueError("此项目约定不支持指定测试方法")
            proofs[k] = engine.requirements([*proofs.get(k, []), name])
    if args.delivery:
        selected["delivery"] = args.delivery
    if args.module and not (args.contract or args.clear_contracts):
        raise ValueError("--module 需与 --contract 或 --clear-contracts 一起使用")
    if args.contract or args.clear_contracts:
        selected["schema"] = 2
        target = selected
        if args.module:
            path = tasks.selection([args.module])[0]
            modules = selected.setdefault("modules", [])
            target = next((m for m in modules if m.get("path") == path), None)
            if target is None:
                target = {"path": path}
                modules.append(target)
        settings = {} if args.clear_contracts else target.get("contracts", {}).copy()
        for pair in args.contract:
            k, sep, v = pair.partition("=")
            if not sep:
                raise ValueError("项目约定格式应为 KEY=VALUE")
            settings[k] = v
        target["contracts"] = registry.validate_contracts(settings)
        registry.scoped_contracts(selected)
    if args.clear_contracts and not args.module:
        selected.pop("proofs", None)
    return selected


def _install(root, args, packaged):
    if args.interactive and args.json:
        raise ValueError("交互安装不能与 --json 同时使用")
    if args.user and (not packaged or args.no_cli):
        raise ValueError(
            "请用发行包或 warden install --global 安装，不能与 --no-cli 同时使用"
        )
    if args.interactive:
        previous = adapters._load(root, args.user)
        candidates = adapters.discover(root, args.agents, previous)
        choice = terminal.choose(
            {n: v for n, v in candidates.items() if clients.supported(args.user, n)}
        )
        if not choice:
            return None
        args.agents = choice
        args.replace_agents = True
        if (
            not args.inherit_hooks
            and args.hooks is None
            and set(choice.split(",")) & set(clients.HOOKS)
        ):
            args.hooks = terminal.ask("启用自动检查？[Y/n]").lower() in ("", "y", "yes")
    if not args.json:
        terminal.header(
            ("预览 · " if args.dry_run else "")
            + ("全局安装" if args.user else "项目安装"),
            None if args.user else root,
            show_version=False,
        )
    cli = launcher = None
    if packaged and not args.no_cli:
        cli = command.global_command(dry=True)
        if cli.get("problem"):
            raise ValueError(cli["problem"])
        launcher = command.launcher_data()

    def apply(dry, overwrite):
        data = adapters.install(
            root,
            args.agents,
            args.hooks,
            dry,
            overwrite=overwrite,
            user=args.user,
            launcher=launcher,
            replace_agents=args.replace_agents,
            inherit_hooks=args.inherit_hooks,
        )
        if cli:
            data["cli"] = cli
            if args.user and cli.get("previous_version"):
                data["previous_version"] = cli["previous_version"]
        return data

    result = apply(
        args.dry_run or args.interactive,
        args.overwrite or args.interactive,
    )
    if result["status"] == "unavailable":
        return result
    if args.interactive and not args.dry_run:
        terminal.install_preview(result, files=False)
        if terminal.ask("确认安装？[y/N]").lower() not in ("y", "yes", "是"):
            return None
        result = apply(False, bool(result["drift"]) or args.overwrite)
    if cli and not args.dry_run:
        cli.update(
            preview=False,
            action="已就绪" if cli["action"] == "已就绪" else "已安装",
            not_in_path=not command.on_path(),
        )
    if result["status"] == "installed":
        result["hook_events"] = adapters.doctor(root, args.user)["hook_events"]
    return result


def menu():
    # Re-enter the same launcher so each choice uses its own project and rules.
    archive = getattr(sys, "_warden_archive", None)
    entry = (
        [sys.executable, "-I", str(archive)]
        if archive
        else [sys.executable, "-E", "-s", str(HERE / "warden.py")]
    )
    project = command.locate(Path.cwd().resolve(), java_only=True)
    try:
        for choice in terminal.menu(project, bool(archive)):
            status = subprocess.run([*entry, *choice], check=False).returncode
            if status in (130, -2):
                return 130
    except EOFError:
        print()
    return 0


def main():
    if not hasattr(sys, "_warden_archive"):
        sys.argv[1:] = command.arguments(sys.argv[1:])
    if len(sys.argv) == 1 and terminal.interactive():
        return menu()
    if len(sys.argv) == 1 or sys.argv[1:] == ["--help"]:
        terminal.intro()
        return 0
    cli = parser()
    name = sys.argv[1]
    if name not in COMMANDS and not name.startswith("-"):
        choices = [*COMMANDS, *command.ALIASES, "help", "version"]
        match = difflib.get_close_matches(name, choices, n=1, cutoff=0.65)
        hint = f"。相近命令为 warden {match[0]}。" if match else ""
        cli.error(f"未知命令 {name[:48]}{hint}")
    args = cli.parse_args()
    if args.action == "update":
        import updater

        return updater.run(args)
    installed = HERE.name == "runtime" and HERE.parent.name == ".java-warden"
    home = Path.home().resolve()
    packaged = hasattr(sys, "_warden_archive")
    user = getattr(args, "user", False)
    if user and (args.project or getattr(args, "cli_only", False)):
        raise ValueError("--global 不能与 --project 或 --cli-only 同时使用")
    if args.action == "clients":
        detected = adapters.discover(
            ws.target(args.project or Path.cwd()), "auto", None
        )
        result = {
            n: {
                "detected": why != "未检测到",
                "source": why,
                "mode": clients.mode(n),
                "note": clients.NOTES.get(n, ""),
                "global": clients.capabilities(n, True),
                "project": clients.capabilities(n, False),
            }
            for n, why in detected.items()
        }
        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            terminal.inventory(result, args.details)
        return 0
    if (
        args.action == "install"
        and not user
        and not args.project
        and not args.cli_only
        and (
            args.public
            or args.bundle
            or (edition.PROTECTED and not getattr(sys, "_warden_reusing", False))
        )
        and adapters.manifest_path(home, True).exists()
    ):
        # With no explicit project, an edition switch retains the existing user scope.
        user = args.user = True
    if args.action == "install":
        if args.public and edition.PROTECTED:
            raise ValueError("安装选项与当前安装包不兼容")
        if args.bundle and args.cli_only:
            raise ValueError("请用 --global 安装，或用 --project 指定项目")
        if args.bundle and not args.dry_run and not edition.PROTECTED:
            if not packaged:
                raise ValueError("请使用安装包或已安装的 warden 命令。")
            return command.install_bundle()
        if edition.PROTECTED and not packaged:
            if installed and command.target().is_file():
                return subprocess.run(
                    [sys.executable, "-I", str(command.target()), *sys.argv[1:]],
                    check=False,
                ).returncode
            raise ValueError("请使用安装包或已安装的 warden 命令。")
    cwd = Path.cwd().resolve()
    implicit = not user and not args.project and not installed
    root = (
        home
        if user
        else ws.target(args.project or (HERE.parent.parent if installed else cwd))
    )
    found = command.locate(root) if implicit and args.action != "hook" else None
    root = found or root
    if args.action in ("install", "uninstall"):
        remove = args.action == "uninstall"
        only = args.cli_only or (
            not user and not remove and root == home and packaged and not args.no_cli
        )
        if remove and only and args.agents:
            raise ValueError("--agents 不能与 --cli-only 同用")
        if only:
            if getattr(args, "no_cli", False) or (edition.PROTECTED and not remove):
                raise ValueError("仅安装命令使用 --cli-only，全局安装使用 --global")
            if remove and adapters.manifest_path(home, True).exists():
                raise ValueError("全局钩子依赖命令，请先执行 warden uninstall --global")
            if not args.json:
                terminal.header("用户命令", show_version=remove)
                if root == home and not args.cli_only:
                    terminal.line("warn", "当前目录为主目录，仅安装 warden 命令。")
            cli = command.global_command(getattr(args, "dry_run", False), remove)
            data = {"status": "cli-only", "cli": cli}
            if args.json:
                print(json.dumps(data, ensure_ascii=False))
            else:
                terminal.result(data, root, args.action)
            return 2 if cli.get("problem") else 0
    if args.action == "hook":
        payload = json.loads(sys.stdin.read(1024 * 1024))
        payload = clients.normalize(args.client, args.event, payload)
        output = (
            _global_hook(args, home, payload)
            if user
            else hook(root, args.event, args.client, payload)
        )
        return clients.respond(args.client, output)
    if args.action == "rules":
        if args.contracts:
            if args.json:
                print(json.dumps(registry.CONTRACTS, ensure_ascii=False))
            else:
                terminal.contracts(registry.CONTRACTS)
            return 0
        rows = [] if args.topic else standards.reviews(args.query, args.strength)
        guides = [] if args.strength else standards.guides(args.query, args.topic)
        extra = sorted(
            r
            for r in checks.RULES
            if r not in standards.REFERENCES
            and not args.strength
            and not args.topic
            and args.query.casefold() in r.casefold()
        )
        if args.json:
            print(
                json.dumps(
                    {
                        "handbook": rows,
                        "guides": guides,
                        "other_rules": extra,
                        "details": [
                            registry.rule(r)
                            for r in sorted(checks.RULES)
                            if not args.topic
                            and not args.strength
                            and args.query
                            and args.query.casefold() in r.casefold()
                        ],
                        "edition": clients.edition_name(),
                    },
                    ensure_ascii=False,
                )
            )
        else:
            detail = (
                registry.rule(args.query.upper())
                if not args.topic
                and not args.strength
                and args.query.upper() in checks.RULES
                else None
            )
            terminal.rules(
                rows, extra, args.all, args.query or args.topic, detail, guides
            )
        return 0
    if not user and args.action not in ("doctor", "uninstall"):
        if root in (home, Path(root.anchor)):
            raise ValueError("请进入项目目录，或用 --project 指定项目。")
        if implicit and not found and (packaged or edition.PROTECTED):
            raise ValueError("未找到 Java 项目，请切换目录或用 --project 指定。")
    code = 0
    if args.action in ("plan", "verify"):
        options = {
            "staged": args.staged,
            "task_id": args.task,
            "intent": args.intent,
            "paths": args.path,
            "expect": args.expect,
        }
        if args.action == "plan":
            result, code = engine.verify(
                root, planning=True, focus=args.focus, **options
            )
            result["guidance"] += "".join(
                " " + engine.FOCUS[item] for item in dict.fromkeys(args.focus)
            )
        else:
            if not 1 <= args.timeout <= 3600:
                raise ValueError("超时应在 1–3600 秒之间")
            result, code = engine.verify(
                root, args.run, args.timeout, args.refresh, **options
            )
    elif args.action in ("install", "configure"):
        custom = (
            args.action == "configure"
            or args.profile
            or args.block
            or args.require
            or args.clear_blocks
            or args.clear_requirements
            or args.proof
            or args.delivery
            or args.contract
            or args.module
            or args.clear_contracts
        )
        if user and custom:
            raise ValueError("请在项目目录中运行 warden configure 设置规则。")
        selected = _policy(root, args) if custom else None
        result = (
            _install(root, args, packaged)
            if args.action == "install"
            else {"status": "configured"}
        )
        if result is None:
            terminal.line("info", "已取消，未写入文件")
            return 0
        if result["status"] == "unavailable":
            code = 2
        if selected:
            result["policy"] = selected
            if result["status"] in ("installed", "configured"):
                engine.save(root, "policy.json", selected)
    elif args.action == "doctor":
        project = command.locate(cwd if user else root, java_only=True)
        if user or (
            not adapters._load(root) and adapters.manifest_path(home, True).exists()
        ):
            result = adapters.doctor(home, True, project)
            result.update(
                scope="global", active_project=str(project) if project else None
            )
        elif implicit and not found and packaged:
            detected = adapters.discover(root, "auto", None)
            if args.json:
                print(
                    json.dumps(
                        {
                            "status": "cli-only",
                            "detected": detected,
                            "runtime_verified": False,
                        },
                        ensure_ascii=False,
                    )
                )
            else:
                terminal.header("本机诊断")
                terminal.line("ok", "warden 命令可用")
                terminal.write(sys._warden_archive, style="2")
                terminal.line(
                    "info",
                    "运行 warden clients 查看客户端，运行 warden install --global 安装。",
                )
            return 0
        else:
            result = adapters.doctor(root)
        if result.get("scope") == "project" and result.get("hook_mode") == "inherit":
            personal = adapters.doctor(home, True, root)
            inherited = {
                k: v
                for k, v in personal.get("hook_events", {}).items()
                if k in result["agents"]
            }
            result["hook_events"].update(inherited)
            result["modes"].update({k: clients.mode(k) for k in inherited})
            result["runtime_verified"] = bool(inherited) and all(
                e.get("paired") for e in inherited.values()
            )
        assess_delivery(result, project if result.get("scope") == "global" else root)
        result["details"] = args.details
        if result["status"] != "installed":
            code = 2
        if result.get("scope") != "global" or project:
            result["policy"] = engine.load(project or root, "policy.json") or {
                "profile": edition.PROFILE
            }
    else:
        result = (
            adapters.detach(root, args.agents, user, args.dry_run)
            if args.agents
            else adapters.uninstall(root, user, args.dry_run)
        )
        if result["status"] == "partial":
            code = 2
        elif (
            not user and result["status"] == "uninstalled" and not result.get("agents")
        ):
            state = adapters.runtime_dir(root)
            for file in [
                state / "policy.json",
                state / "last.json",
                *state.glob("session-*.json"),
                *state.glob("observed-*.json"),
                *(
                    p
                    for prefix in ("static-", "receipt-", "run-", "task-")
                    for p in state.glob(prefix + "*.json")
                ),
                state / "cleanup.json",
            ]:
                file.unlink(missing_ok=True)
    if result.get("replaced"):
        result["replaced"] = True
    result.setdefault("edition", clients.edition_name())
    if user:
        result["scope"] = "global"
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    elif "decision" in result:
        terminal.report(result)
    else:
        terminal.result(result, root, args.action)
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("  已取消", file=sys.stderr)
        sys.exit(130)
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        if "--json" in sys.argv or sys.argv[1:2] == ["hook"]:
            print(
                json.dumps({"error": str(exc)[:250]}, ensure_ascii=False),
                file=sys.stderr,
            )
        else:
            terminal.failure(exc)
        sys.exit(3)
