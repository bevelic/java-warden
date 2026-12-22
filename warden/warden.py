"""Java Warden: project-only agent guidance and local evidence."""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

import adapters
import checks
import edition
import engine
import workspace as ws

HERE = Path(__file__).resolve().parent


def hook(root, event, client, payload):
    """Never run repository builds, relay raw output or authorize anything from a hook."""
    if not isinstance(payload, dict) or not payload.get("session_id"):
        return {}
    sid = ws.identity([client, payload["session_id"]])
    filename = "session-" + sid + ".json"
    key, _, files, _, _ = engine.snapshot(root)
    if event == "start":
        engine.save(root, filename, {"initial": key})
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
        or session.get("initial") == key
        or session.get("requested") == key
    ):
        return {}
    if payload.get("stop_hook_active") or payload.get("background_tasks"):
        return {}
    if not any(ws.kind(f) not in ("docs", "other") for f in files):
        return {}
    last = engine.load(root, "last.json")
    valid = engine.recent(last, key)
    if valid and last.get("decision") in ("checked", "incomplete"):
        engine.save(root, filename, {"initial": key})
        return {}
    session["requested"] = key
    engine.save(root, filename, session)
    return {
        "decision": "block",
        "reason": "当前工作区有开发改动尚未验证或需要修复。仅在原任务范围内按 java-warden 指引运行验证、"
        "修复本次缺陷并复验。已取消、只读、缺少授权或无法继续时停止并说明限制，不可声称通过。",
    }


def parser():
    cli = argparse.ArgumentParser(description="Java 守望者 · 本地项目检查")
    commands = cli.add_subparsers(dest="action", required=True)
    for name in (
        "install",
        "uninstall",
        "doctor",
        "plan",
        "verify",
        "hook",
        "configure",
    ):
        p = commands.add_parser(name)
        p.add_argument("--project", type=Path)
        p.add_argument("--json", action="store_true")
        if name == "install":
            p.add_argument("--agents", default="auto")
            p.add_argument("--hooks", action="store_true")
            p.add_argument("--dry-run", action="store_true")
        if name in ("install", "configure"):
            p.add_argument("--profile", choices=list(engine.PROFILES))
            p.add_argument("--block", action="append", default=[])
            p.add_argument("--require", action="append", default=[])
            p.add_argument("--clear-blocks", action="store_true")
            p.add_argument("--clear-requirements", action="store_true")
        if name == "plan":
            p.add_argument(
                "--focus", choices=list(engine.FOCUS), action="append", default=[]
            )
        if name == "verify":
            p.add_argument(
                "--run", action="store_true", help="仅在获准的可信项目执行构建"
            )
            p.add_argument("--timeout", type=int, default=300)
            p.add_argument("--refresh", action="store_true")
        if name == "hook":
            p.add_argument("--event", required=True, choices=("start", "stop"))
            p.add_argument("--client", required=True, choices=("codex", "claude"))
    return cli


def render(result):
    if "decision" not in result:
        print(json.dumps(result, ensure_ascii=False))
        return
    print(
        result["decision"],
        result["profile"],
        str(result["files"]) + " 个变更文件",
        " ".join(result["topics"]),
    )
    if result["decision"] == "plan":
        print(result["guidance"])
        if result["tests"]:
            print(
                " ".join(result["tests"].get("command", []))
                or result["tests"]["missing"]
            )
    issues = sorted(result["issues"], key=lambda x: x["level"])
    for i in issues[:6]:
        print(
            i["level"],
            i["id"],
            json.dumps(i["file"], ensure_ascii=False),
            i["line"],
            i["message"],
        )
    if len(issues) > 6:
        print("另有", len(issues) - 6, "项，完整结果见 --json")
    if "evidence" in result:
        e = result["evidence"]
        print(
            "复用" if result.get("cached") else "本次",
            "成功",
            e.get("passed", 0),
            "跳过",
            e.get("skipped", 0),
            "失败",
            e.get("failed", 0),
            "不稳定",
            e.get("flaky", 0),
            e.get("location", ""),
        )
    for s in (result["gaps"] + result["review"])[:5]:
        print(json.dumps(s, ensure_ascii=False))


def main():
    args = parser().parse_args()
    installed = HERE.name == "runtime" and HERE.parent.name == ".java-warden"
    root = ws.target(args.project or (HERE.parent.parent if installed else Path.cwd()))
    if edition.PROTECTED and installed and args.action == "install":
        raise ValueError("重新安装须使用访问码保护的发行包")
    if args.action == "hook":
        payload = json.loads(sys.stdin.read(1024 * 1024))
        print(
            json.dumps(hook(root, args.event, args.client, payload), ensure_ascii=False)
        )
        return 0
    code = 0
    if args.action in ("plan", "verify"):
        if args.action == "plan":
            result, code = engine.verify(root, planning=True)
            result["guidance"] += "".join(
                " " + engine.FOCUS[item] for item in dict.fromkeys(args.focus)
            )
        else:
            if not 1 <= args.timeout <= 3600:
                raise ValueError("超时应在 1–3600 秒之间")
            result, code = engine.verify(root, args.run, args.timeout, args.refresh)
    elif args.action in ("install", "configure"):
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
            not re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", c)
            for c in selected["require"]
        ):
            raise ValueError("只接受简单测试类名")
        result = {"status": "configured"}
        if args.action == "install":
            result = adapters.install(root, args.agents, args.hooks, args.dry_run)
            if result["status"] == "unavailable":
                code = 2
        if (
            args.action == "configure"
            or args.profile
            or args.block
            or args.require
            or args.clear_blocks
            or args.clear_requirements
        ):
            result["policy"] = selected
            if result["status"] in ("installed", "configured"):
                engine.save(root, "policy.json", selected)
    elif args.action == "doctor":
        result = adapters.doctor(root)
        result["policy"] = engine.load(root, "policy.json") or {
            "profile": edition.PROFILE
        }
        if result["status"] != "installed":
            code = 2
    else:
        result = adapters.uninstall(root)
        if result["status"] == "partial":
            code = 2
        elif result["status"] == "uninstalled":
            state = adapters.state_dir(root)
            for file in [
                state / "policy.json",
                state / "last.json",
                *state.glob("session-*.json"),
            ]:
                file.unlink(missing_ok=True)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        render(result)
    return code


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        subprocess.SubprocessError,
    ) as exc:
        print(
            json.dumps({"error": str(exc)[:250]}, ensure_ascii=False), file=sys.stderr
        )
        sys.exit(3)
