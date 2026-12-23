"""Java Warden: Java agent guidance and local evidence."""

import argparse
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


class ChineseParser(argparse.ArgumentParser):
    def format_help(self):
        return (
            super()
            .format_help()
            .replace("usage: ", "用法  ")
            .replace("options:", "选项")
            .replace("positional arguments:", "子命令")
            .replace("show this help message and exit", "显示帮助")
            .replace("show program's version number and exit", "显示版本")
        )

    def error(self, message):
        for old, new in (
            ("unrecognized arguments:", "无法识别的参数"),
            ("argument ", "参数 "),
            ("invalid choice:", "可选值不匹配"),
            ("choose from", "可选择"),
            ("expected one argument", "需要一个参数"),
            ("not allowed with argument", "不能同时使用"),
        ):
            message = message.replace(old, new)
        self.exit(
            2, "  × " + message + "\n  › 使用 " + self.prog + " --help 查看帮助\n"
        )


def parser():
    cli = ChineseParser(prog="warden", description="Java 守望者 · 本地项目检查")
    cli.add_argument(
        "--version",
        "-V",
        action="version",
        version="java-warden · Java 守望者 " + terminal.VERSION,
    )

    commands = cli.add_subparsers(dest="action", required=True)
    for name in (
        "install",
        "uninstall",
        "doctor",
        "plan",
        "rules",
        "verify",
        "hook",
        "configure",
        "clients",
    ):
        p = commands.add_parser(
            name,
            description={
                "install": "检测客户端并安装或更新项目接入",
                "doctor": "查看文件与钩子状态",
                "uninstall": "卸载项目或用户命令",
                "verify": "检查项目并按需运行验证",
                "plan": "制定检查计划",
                "rules": "按关键字、章节或检测编号查阅黄山版复核提示与适用规则",
                "hook": "客户端事件入口",
                "configure": "管理项目约束",
                "clients": "识别桌面应用、命令行和编辑器",
            }[name],
        )
        p.add_argument("--project", type=Path, help="项目目录，默认向上查找")
        p.add_argument("--json", action="store_true", help="输出机器可读的 JSON")
        if name in ("install", "uninstall", "doctor", "hook"):
            p.add_argument(
                "--global",
                dest="user",
                action="store_true",
                help="管理当前用户的跨项目接入",
            )
        if name in ("install", "uninstall"):
            p.add_argument(
                "--cli-only", action="store_true", help="只管理用户的 warden 命令"
            )
        if name == "uninstall":
            p.add_argument("--agents", help="仅移除指定客户端，多个用逗号分隔")
            p.add_argument("--dry-run", action="store_true", help="预览客户端移除操作")
        if name == "doctor":
            p.add_argument(
                "--details", action="store_true", help="显示接入层级与历史记录"
            )
        if name == "install":
            p.add_argument(
                "--replace-agents",
                action="store_true",
                help="用选择的客户端替换当前范围名单，默认追加",
            )
            p.add_argument(
                "--inherit-hooks",
                action="store_true",
                help="项目继承用户级钩子，不重复写入",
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
                help="启用或移除受支持客户端的钩子",
            )
            p.add_argument(
                "-i",
                "--interactive",
                action="store_true",
                help="在终端选择客户端，预览后确认安装",
            )
            editions = p.add_mutually_exclusive_group()
            editions.add_argument(
                "--bundle", action="store_true", help=argparse.SUPPRESS
            )
            editions.add_argument(
                "--public", action="store_true", help=argparse.SUPPRESS
            )
            p.add_argument(
                "--overwrite", action="store_true", help="备份并覆盖改动过的受管文件"
            )
            p.add_argument(
                "--no-cli", action="store_true", help="只接入项目，不安装用户命令"
            )
            p.add_argument("--dry-run", action="store_true", help="只预览变更，不写入")
        if name in ("install", "configure"):
            p.add_argument(
                "--proof",
                action="append",
                default=[],
                metavar="KEY=Test.method",
                help="契约涉及的文件变化时要求该行为测试实际通过，按项目设置",
            )
            p.add_argument(
                "--contract",
                action="append",
                default=[],
                metavar="KEY=VALUE",
                help="设置明确的项目契约，可重复",
            )
            p.add_argument(
                "--delivery", choices=["auto", "observe"], help="仅观察或按缺口自动补验"
            )
            p.add_argument("--module", help="只为指定模块配置契约")
            p.add_argument(
                "--clear-contracts", action="store_true", help="清除当前层级的契约选项"
            )
            p.add_argument(
                "--profile", choices=list(engine.PROFILES), help="选择项目策略"
            )
            p.add_argument(
                "--block", action="append", default=[], help="将规则提升为阻断，可重复"
            )
            p.add_argument(
                "--require", action="append", default=[], help="指定必测类，可重复"
            )
            p.add_argument(
                "--clear-blocks", action="store_true", help="重置自定义阻断项"
            )
            p.add_argument(
                "--clear-requirements", action="store_true", help="重置必测类"
            )
        if name == "rules":
            p.add_argument(
                "--contracts", action="store_true", help="查看项目可选契约与验证方法"
            )
            p.add_argument(
                "query",
                nargs="?",
                default="",
                help="例如 BigDecimal、日志、SQL 或规则编号",
            )
            p.add_argument(
                "--strength", choices=("强制", "推荐", "参考"), help="只看所选条款强度"
            )
            p.add_argument("--all", action="store_true", help="展开所有检索结果")
        if name in ("plan", "verify"):
            p.add_argument(
                "--intent",
                choices=tasks.INTENTS,
                help="任务类型。develop 需在修改前建立基线，verify 检查已有改动",
            )
            p.add_argument(
                "--staged", action="store_true", help="单独核对暂存区，不执行构建"
            )
            p.add_argument("--task", help="使用本地任务编号延续同一范围和基线")
            p.add_argument(
                "--path",
                action="append",
                default=[],
                help="明确目标文件或目录，相对于工程根目录，可重复",
            )
            p.add_argument(
                "--expect",
                action="append",
                default=[],
                help="必验行为，采用 测试类.方法，可重复",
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
        raise ValueError("只接受简单测试类名")
    if args.proof:
        if args.module:
            raise ValueError("--proof 为项目级行为要求，请单独设置模块选项")
        proofs = selected.setdefault("proofs", {})
        for pair in args.proof:
            k, _, name = pair.partition("=")
            if k not in registry.CONTRACTS or k in (
                "protected_branches",
                "history_rewrite",
                "change_size",
            ):
                raise ValueError("此契约不支持行为用例")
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
                raise ValueError("项目契约使用 KEY=VALUE")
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
            args.hooks = terminal.ask("启用自动钩子？[Y/n]").lower() in ("", "y", "yes")
    if not args.json:
        terminal.header(
            ("预览 · " if args.dry_run else "")
            + ("用户全局接入" if args.user else "项目接入"),
            None if args.user else root,
        )
    cli = launcher = None
    if packaged and not args.no_cli:
        cli = command.global_command(dry=True)
        if cli.get("problem"):
            raise ValueError(cli["problem"])
        launcher = command.launcher_data()

    def apply(dry, preview, overwrite):
        return adapters.install(
            root,
            args.agents,
            args.hooks,
            dry,
            overwrite=overwrite,
            preview=preview,
            user=args.user,
            launcher=launcher,
            replace_agents=args.replace_agents,
            inherit_hooks=args.inherit_hooks,
        )

    result = apply(
        args.dry_run or args.interactive,
        None if args.json else terminal.preflight,
        args.overwrite or args.interactive,
    )
    if result["status"] == "unavailable":
        return result
    if result.get("replaced") and not args.json:
        terminal.line(
            "info",
            "将替换原有版本 · " + "、".join(result["migrated"])
            if result["status"] == "planned"
            else "原有版本已替换 · " + "、".join(result["migrated"]),
        )
    if args.interactive and not args.dry_run:
        for rel in result.get("drift", []):
            terminal.line("warn", "将备份并覆盖受管文件 · " + rel)
        if launcher:
            terminal.line("info", "将同步用户命令 ~/.local/bin/warden")
        if terminal.ask(
            f"确认写入 {len(result['changed'])} 个文件？[y/N]"
        ).lower() not in ("y", "yes"):
            return None
        result = apply(False, None, bool(result["drift"]) or args.overwrite)
    if cli:
        if not args.dry_run:
            cli.update(
                preview=False,
                action="已就绪" if cli["action"] == "已就绪" else "已安装",
                not_in_path=Path(command.shutil.which("warden") or ".")
                != command.target(),
            )
        result["cli"] = cli
    if result["status"] == "installed":
        result["hook_events"] = adapters.doctor(root, args.user)["hook_events"]
    return result


def main():
    if len(sys.argv) == 1 or sys.argv[1:] in (["-h"], ["--help"]):
        terminal.intro()
        return 0
    args = parser().parse_args()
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
            terminal.inventory(result)
        return 0
    if (
        args.action == "install"
        and not user
        and not args.project
        and not args.cli_only
        and (args.public or args.bundle or edition.PROTECTED)
        and adapters.manifest_path(home, True).exists()
    ):
        # With no explicit project, an edition switch retains the existing user scope.
        user = args.user = True
    if args.action == "install":
        if args.public and edition.PROTECTED:
            raise ValueError("安装选项与当前安装包不兼容")
        if args.bundle and args.cli_only:
            raise ValueError("此安装包需要接入客户端，请使用 --global 或 --project")
        if not edition.PROTECTED:
            if args.bundle and not packaged:
                raise ValueError("请使用发行包安装")
            if args.bundle or (
                packaged
                and Path(sys._warden_archive) == command.target()
                and not args.public
                and not args.cli_only
                and adapters.has_bundle()
            ):
                return command.install_bundle()
        if edition.PROTECTED and not packaged:
            raise ValueError("重新安装须使用访问码保护的发行包")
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
                raise ValueError(
                    "只安装命令请使用 --cli-only，接入用户客户端请使用 --global"
                )
            if remove and adapters.manifest_path(home, True).exists():
                raise ValueError("全局钩子依赖命令，请先执行 warden uninstall --global")
            if not args.json:
                terminal.header("用户命令")
                if root == home and not args.cli_only:
                    terminal.line("warn", "当前位置是主目录，已跳过项目接入。")
            cli = command.global_command(getattr(args, "dry_run", False), remove)
            data = {"status": "cli-only", "cli": cli}
            if args.json:
                print(json.dumps(data, ensure_ascii=False))
            else:
                terminal.result(data, root, args.action)
            return 2 if cli.get("problem") else 0
    if packaged and not edition.PROTECTED and args.action != "install":
        # Global hooks never load an executable from the project.
        if (
            not user
            and args.action != "hook"
            and root != home
            and (found or args.project)
        ):
            delegated = command.bundle_runtime(root, sys.argv[1:])
            if delegated is not None:
                return delegated
        if user or (
            args.action not in ("hook", "uninstall")
            and adapters.has_bundle(user_only=True)
        ):
            delegated = command.bundle_runtime(home, sys.argv[1:], True)
            if delegated is not None:
                return delegated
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
                terminal.header("可选项目契约")
                for name, spec in registry.CONTRACTS.items():
                    terminal.line(
                        "info",
                        name
                        + " · "
                        + spec["title"]
                        + " · "
                        + " / ".join(spec["choices"]),
                    )
                    terminal.line("skip", spec["review"])
            return 0
        rows = standards.reviews(args.query, args.strength)
        extra = sorted(
            r
            for r in checks.RULES
            if r not in standards.REFERENCES
            and not args.strength
            and args.query.casefold() in r.casefold()
        )
        if args.json:
            print(
                json.dumps(
                    {
                        "handbook": rows,
                        "other_rules": extra,
                        "details": [
                            registry.rule(r)
                            for r in sorted(checks.RULES)
                            if args.query and args.query.casefold() in r.casefold()
                        ],
                        "edition": clients.EDITION,
                    },
                    ensure_ascii=False,
                )
            )
        else:
            terminal.rules(rows, extra, args.all, args.query)
            if args.query.upper() in checks.RULES:
                item = registry.rule(args.query.upper())
                for field in ("reason", "applies", "fix", "validate"):
                    terminal.line("info", item[field])
        return 0
    if not user and args.action not in ("doctor", "uninstall"):
        if root in (home, Path(root.anchor)):
            raise ValueError(
                "请进入实际项目或使用 --project 指定项目，不会扫描主目录或根目录。"
            )
        if implicit and not found and (packaged or edition.PROTECTED):
            raise ValueError(
                "没有识别到项目，请进入 Java 项目或使用 --project 明确指定目录"
            )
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
            raise ValueError("请在具体工程中用 warden configure 设置项目策略")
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
                terminal.line("ok", "命令可用 · " + str(sys._warden_archive))
                terminal.line(
                    "info",
                    "运行 warden clients 查看可接入的应用，warden install --global 启用跨项目接入。",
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
            state = adapters.state_dir(root)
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
    result.setdefault("edition", clients.EDITION)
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
