"""Java Warden: Java agent guidance and local evidence."""

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.dont_write_bytecode = True

import adapters
import checks
import clients
import command
import edition
import engine
import standards
import terminal
import workspace as ws

HERE = Path(__file__).resolve().parent


def hook(root, event, client, payload, user=False):
    if root in (Path.home().resolve(), Path(root.anchor)):
        return {}
    output = _handle(root, event, client, payload)
    # Only record lifecycle-shaped inputs. Hand-run protocol smoke tests omit these fields.
    expected = "SessionStart" if event == "start" else "Stop"
    if (
        isinstance(payload, dict)
        and payload.get("session_id")
        and payload.get("hook_event_name") == expected
        and isinstance(payload.get("cwd"), str)
        and Path(payload["cwd"]).is_absolute()
        and Path(payload["cwd"]).resolve().is_relative_to(root)
    ):
        path = "observed-" + client + ".json"
        key = adapters.evidence_id(root, user)
        sid = ws.identity([client, payload["session_id"]])
        record = engine.load(root, path)
        if record.get("fingerprint") != key:
            record = {"fingerprint": key}
        now = int(time.time())
        if event == "start":
            record.update({"SessionStart": now, "start_sid": sid})
        else:
            record["Stop"] = now
            if record.get("start_sid") == sid:
                record["paired"] = True
                if output.get("decision") == "block":
                    record["blocked"] = True
        engine.save(root, path, record)
        if user and record.get("paired") and event == "stop":
            engine.save(Path.home().resolve(), path, record)
    return output


def _handle(root, event, client, payload):
    """Never run repository builds, relay raw output or authorize anything from a hook."""
    if not isinstance(payload, dict) or not payload.get("session_id"):
        return {}
    sid = ws.identity([client, payload["session_id"]])
    filename = "session-" + sid + ".json"
    key, _, files, _, _ = engine.snapshot(root)
    # Ignore documentation churn and environment-only changes in a pre-dirtied worktree.
    relevant = {f: v for f, v in files.items() if ws.kind(f) not in ("docs", "other")}
    delta = ws.identity(relevant)
    if event == "start":
        engine.save(root, filename, {"initial": delta})
        return {
            "hookSpecificOutput": {
                "hookEventName": "SessionStart",
                "additionalContext": "Java 开发任务按项目 java-warden 指引执行。最终回复前自检、修复、复验；普通问答与只读任务不改代码。",
            }
        }
    session = engine.load(root, filename)
    if (
        not session
        or not files
        or session.get("initial") == delta
        or session.get("requested") == delta
    ):
        return {}
    if payload.get("stop_hook_active") or payload.get("background_tasks"):
        return {}
    if not any(ws.kind(f) not in ("docs", "other") for f in files):
        return {}
    last = engine.load(root, "last.json")
    valid = engine.recent(last, key)
    if valid and last.get("decision") in ("checked", "incomplete"):
        engine.save(root, filename, {"initial": delta})
        return {}
    session["requested"] = delta
    engine.save(root, filename, session)
    return {
        "decision": "block",
        "reason": "当前工作区有开发改动尚未验证或需要修复。仅在原任务范围内按 java-warden 指引运行验证、"
        "修复本次缺陷并复验。已取消、只读、缺少授权或无法继续时停止并说明限制，不可声称通过。",
    }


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
        "--version", "-V", action="version", version="Java 守望者 " + terminal.VERSION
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
        if name == "install":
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
                "--fincone", action="store_true", help="验码切换到内部版"
            )
            editions.add_argument("--public", action="store_true", help="切换到通用版")
            p.add_argument(
                "--overwrite", action="store_true", help="备份并覆盖改动过的受管文件"
            )
            p.add_argument(
                "--no-cli", action="store_true", help="只接入项目，不安装用户命令"
            )
            p.add_argument("--dry-run", action="store_true", help="只预览变更，不写入")
        if name in ("install", "configure"):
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
                "query",
                nargs="?",
                default="",
                help="例如 BigDecimal、日志、SQL 或规则编号",
            )
            p.add_argument(
                "--strength", choices=("强制", "推荐", "参考"), help="只看所选条款强度"
            )
            p.add_argument("--all", action="store_true", help="展开所有检索结果")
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
            p.add_argument("--event", required=True, choices=("start", "stop"))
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
    if args.client in local.get("agents", []):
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
    return selected


def _install(root, args, packaged):
    if args.interactive and args.json:
        raise ValueError("交互安装不能与 --json 同时使用")
    if args.user and (not packaged or args.no_cli):
        raise ValueError(
            "请用发行包或 warden install --global 安装，不能与 --no-cli 同时使用"
        )
    if args.interactive:
        previous = adapters._load(root, args.user) or adapters._load(
            root, args.user, adapters.OTHER
        )
        candidates = adapters.discover(root, args.agents, previous)
        choice = terminal.choose(
            {n: v for n, v in candidates.items() if clients.supported(args.user, n)}
        )
        if not choice:
            return None
        args.agents = choice
        if args.hooks is None and set(choice.split(",")) & set(clients.HOOKS):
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
        and (args.public or args.fincone or edition.PROTECTED)
        and any(
            adapters.manifest_path(home, True, p).exists()
            for p in (adapters.PRODUCT, adapters.OTHER)
        )
    ):
        # With no explicit project, an edition switch retains the existing user scope.
        user = args.user = True
    if args.action == "install":
        if args.public and edition.PROTECTED:
            raise ValueError("请使用 warden install --public 或通用版安装包")
        if args.fincone and args.cli_only:
            raise ValueError("内部版需要接入客户端，请使用 --global 或 --project")
        if not edition.PROTECTED:
            if args.fincone and not packaged:
                raise ValueError("请使用 warden install --fincone 或内部版安装包")
            if args.fincone or (
                packaged
                and Path(sys._warden_archive) == command.target()
                and not args.public
                and not args.cli_only
                and next(adapters._registered(adapters.OTHER), None)
            ):
                return command.install_internal()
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
        if only:
            if getattr(args, "no_cli", False) or (edition.PROTECTED and not remove):
                raise ValueError(
                    "只安装命令请使用通用包 --cli-only，接入用户客户端请使用 --global"
                )
            if remove and any(
                adapters.manifest_path(home, True, p).exists()
                for p in (adapters.PRODUCT, adapters.OTHER)
            ):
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
            delegated = command.internal_project(root, sys.argv[1:])
            if delegated is not None:
                return delegated
        if user or (
            args.action not in ("hook", "uninstall")
            and adapters.manifest_path(home, True, adapters.OTHER).exists()
        ):
            delegated = command.internal_project(home, sys.argv[1:], True)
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
                        "edition": "fincone" if edition.PROTECTED else "public",
                    },
                    ensure_ascii=False,
                )
            )
        else:
            terminal.rules(rows, extra, args.all, args.query)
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
        if args.action == "plan":
            result, code = engine.verify(root, planning=True)
            result["handbook"] = standards.selected(args.focus)
            result["guidance"] += "".join(
                " " + engine.FOCUS[item] for item in dict.fromkeys(args.focus)
            )
        else:
            if not 1 <= args.timeout <= 3600:
                raise ValueError("超时应在 1–3600 秒之间")
            result, code = engine.verify(root, args.run, args.timeout, args.refresh)
    elif args.action in ("install", "configure"):
        custom = (
            args.action == "configure"
            or args.profile
            or args.block
            or args.require
            or args.clear_blocks
            or args.clear_requirements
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
        if result["status"] != "installed":
            code = 2
        if result.get("scope") != "global" or project:
            result["policy"] = engine.load(project or root, "policy.json") or {
                "profile": edition.PROFILE
            }
    else:
        result = adapters.uninstall(root, user)
        if result["status"] == "partial":
            code = 2
        elif not user and result["status"] == "uninstalled":
            state = adapters.state_dir(root)
            for file in [
                state / "policy.json",
                state / "last.json",
                *state.glob("session-*.json"),
                *state.glob("observed-*.json"),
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
