"""Small Chinese terminal views. JSON and the hook protocol never use this renderer."""

import os
import shutil
import sys

VERSION = "dev"
import clients

NAMES = clients.NAMES
HOOKS = tuple(clients.HOOKS)
MODE = {"general": "通用", "layered": "分层", "modular": "模块化"}


def color(value, style):
    if (
        "NO_COLOR" in os.environ
        or os.environ.get("TERM") == "dumb"
        or not sys.stdout.isatty()
    ):
        return value
    return f"\033[{style}m{value}\033[0m"


def safe(value):
    return "".join(c if c.isprintable() else "?" for c in str(value))


def header(title, project=None):
    name = "java-warden · Java 守望者"
    print(
        "\n  "
        + color(name, "1;36")
        + "  "
        + color(VERSION, "2")
        + "   "
        + color(title, "1")
    )
    print(
        color(
            "  " + "─" * max(12, min(60, shutil.get_terminal_size().columns - 4)), "2"
        )
    )
    if project is not None:
        print("  项目  " + safe(project))


def line(kind, text):
    mark, palette = {
        "ok": ("✓", "32"),
        "info": ("›", "36"),
        "skip": ("–", "2"),
        "warn": ("!", "33"),
        "error": ("×", "31"),
    }[kind]
    print("  " + color(mark + " " + safe(text), palette), flush=True)


def intro():
    header("命令指南")
    print("  进入可信 Java 项目后，选择要执行的操作。\n")
    for cmd, desc in [
        ("clients", "识别本机应用、编辑器和可用接入方式"),
        ("install --global", "跨 Java 工程自动接入，默认启用钩子"),
        ("install -i", "交互选择客户端，确认后安装"),
        ("install --hooks", "自动接入，启用项目钩子"),
        ("rules BigDecimal", "按关键字查规范与检查依据"),
        ("doctor", "查看安装状态与钩子触发记录"),
        ("plan --focus query", "按任务选择规范和测试范围"),
        ("verify", "本地检查，不启动项目构建"),
        ("verify --run", "执行已授权的项目测试并核对报告"),
        ("configure --help", "设置项目策略和必测类"),
        ("uninstall --global", "移除用户接入，保留命令"),
        ("uninstall", "卸载当前项目，保留 warden 命令"),
        ("--version", "查看版本"),
    ]:
        print("  " + color(f"warden {cmd:<21}", "36") + desc)
    print("\n  " + color("使用 warden install --help 查看安装选项。", "2") + "\n")


def inventory(result):
    header("客户端检测")
    absent = []
    for key, item in result.items():
        if not item["detected"]:
            absent.append(NAMES[key])
            continue
        line("ok", NAMES[key] + " · " + item["source"])
        line(
            "info",
            ("全局 " + item["global"] + "   " if item["global"] != "仅项目规则" else "")
            + "项目 "
            + item["project"],
        )
        if item.get("note"):
            line("info", item["note"])
    if absent:
        line("skip", "未检测到 · " + "、".join(absent))
    line(
        "info",
        "检测到宿主不代表插件已启用。仅支持本机代码会话，普通聊天不执行项目钩子。",
    )
    line("info", "运行 warden doctor --global 查看配置与实际触发记录。")


def preflight(result):
    print("\n  " + color("客户端预检", "1"))
    if result.get("upgrade"):
        line(
            "info",
            "替换本范围名单"
            if result.get("selection") == "replace"
            else "追加名单，保留已接入客户端",
        )
    if result.get("removed_agents"):
        line(
            "warn", "将移除 · " + "、".join(NAMES[x] for x in result["removed_agents"])
        )
    absent = []
    user = result.get("scope") == "global"
    for key, why in result["detected"].items():
        if why == "未选择":
            continue
        if why == "未检测到":
            absent.append(NAMES[key])
            continue
        if key not in result["agents"]:
            line("skip", NAMES[key] + " · 仅支持项目规则，跳过全局安装")
            continue
        feature = clients.capabilities(key, user)
        if key not in result.get("hook_clients", []):
            feature = feature.replace(" + Hooks", "").replace(" + 插件", "")
        line("ok", NAMES[key].ljust(16) + feature.ljust(20) + why)
        if key in clients.NOTES and key in result.get("hook_clients", []):
            line("info", clients.NOTES[key])
        if key in result.get("skipped_hooks", []):
            line("warn", "保留原有设置，未启用该客户端钩子")
    if absent:
        line("skip", "未检测到，跳过 · " + "、".join(absent))
    if result.get("hook_warning"):
        line("warn", result["hook_warning"])
    if result.get("switch"):
        line("info", "将重新安装受管文件，请核对影响范围")
    elif result["upgrade"]:
        line("info", "已有安装，将更新受管内容并保留用户设置")
    print()


def events(result):
    for client, info in result.get("hook_events", {}).items():
        found = [k for k in ("SessionStart", "Stop") if k in info]
        level = result.get("levels", {}).get(client) if result.get("details") else None
        label = NAMES[client] + (f" · L{level}" if level is not None else "")
        if result.get("details") and info.get("history", {}).get("paired"):
            line("info", label + " · 过去收到过完整回调，仅作历史参考")
        if info.get("paired"):
            line(
                "ok",
                label
                + " · 同一会话已收到 SessionStart 和 Stop"
                + ("，曾请求补验" if info.get("blocked") else ""),
            )
        elif found:
            line("warn", label + " · 已收到 " + "、".join(found) + "，尚未记录完整会话")
        else:
            line("info", label + " · 已配置钩子，等待新会话触发")
        status = info.get("delivery")
        verdicts = {
            "pending": "正在等待本次任务结束",
            "read_only": "只读或纯文档，无需补验",
            "checked": "结束时的代码快照已有通过记录",
            "unchanged": "没有新增待验代码",
            "requested": "已请求补验，等待新的检查结果",
            "unavailable": "构建条件不足，未通过验收",
            "stalled": "未取得新证据，已停止重复请求",
            "limit": "已到补验上限，验证仍未完成",
            "observe": "仅观察，未自动继续。核对意图、作用域或客户端能力",
        }
        if status in verdicts:
            line(
                "warn"
                if status in ("unavailable", "stalled", "limit", "observe")
                else "info",
                "最近任务 · "
                + verdicts[status]
                + (" · " + info["snapshot"] if info.get("snapshot") else ""),
            )
        if client in clients.NOTES:
            line("info", clients.NOTES[client])
        if client == "codex" and not info.get("paired"):
            line("info", "请在 Codex 的 /hooks 中审核钩子")


def result(data, root, action):
    status = data["status"]
    user = data.get("scope") == "global"
    if action != "install" and status != "cli-only":
        header(
            {"doctor": "安装诊断", "configure": "项目设置", "uninstall": "卸载"}.get(
                action, "检查结果"
            ),
            None if user else root,
        )
        if action == "doctor" and data.get("task"):
            task = data["task"]
            verdict = task.get("verdict")
            text = {
                "ready": "已取得本次验证证据",
                "blocked": "存在未验证范围",
                "needs_work": "仍需修复或补验",
                "not_applicable": "无适用检查",
                "expired": "原证据已失效",
            }.get(verdict, "等待本次任务结束")
            line(
                "ok"
                if verdict == "ready"
                else "warn"
                if verdict in ("blocked", "needs_work", "expired")
                else "info",
                "本次任务 · " + text,
            )
        if user:
            line("info", "用户全局接入")
            if status in ("installed", "attention"):
                line(
                    "info",
                    "当前 Java 工程 · " + data["active_project"]
                    if data.get("active_project")
                    else "当前目录未识别为 Java 工程，自动检查休眠",
                )
    if data.get("cli"):
        cli = data["cli"]
        if cli.get("problem"):
            line("warn", cli["problem"])
        else:
            line(
                "info" if cli["preview"] else "ok",
                "warden 命令 · " + cli["action"] + "  " + cli["path"],
            )
            if cli.get("not_in_path"):
                line(
                    "warn",
                    "PATH 中未找到新命令或存在同名程序，请使用上方完整路径",
                )
    if status == "cli-only":
        line("info", "未改动项目和客户端配置。")
        if action == "install" and not cli.get("problem") and not cli["preview"]:
            line(
                "info",
                "使用 warden install --global 跨项目接入"
                if not cli.get("not_in_path")
                else "将上面的命令目录加入 PATH 后，再进入项目执行 warden install。",
            )
    elif status == "not-installed":
        line("info", "尚未接入。可执行 warden install --global 或在项目内安装。")
    elif status == "unavailable":
        line("warn", data["reason"])
    elif status == "planned":
        line("info", f"仅预览 · 将变更 {len(data['changed'])} 个文件，未写入")
        for file in data["changed"]:
            line("skip", file)
    elif status == "installed" and action == "install":
        n = len(data["changed"])
        wording = (
            ("更新完成" if data["upgrade"] else "安装完成")
            if n
            else "已是最新，无需重复写入"
        )
        line("ok", f"{wording} · {len(data['agents'])} 个客户端 · 变更 {n} 个文件")
        if data.get("backup"):
            line("info", "受管文件备份 · " + data["backup"])
        events(data)
        if data.get("hook_mode") == "inherit":
            line("info", "项目继承已启用的用户级钩子，未重复写入。")
        elif not data.get("hooks"):
            line("info", "已使用 Skill 与项目指令，未启用自动结束钩子。")
        next_cmd = (
            "warden doctor"
            if data.get("cli")
            and not data["cli"].get("problem")
            and not data["cli"].get("not_in_path")
            else ("python" if os.name == "nt" else "python3")
            + " .java-warden/runtime/warden.py doctor"
        )
        if user:
            next_cmd = (
                cli["path"] if cli.get("not_in_path") else "warden"
            ) + " doctor --global"
        line(
            "info",
            "请打开新会话，结束后运行 " + next_cmd + " 查看记录。"
            if data.get("hooks")
            else "运行 " + next_cmd + " 检查文件。",
        )
    elif status in {"installed", "attention"}:
        line(
            "ok" if status == "installed" else "warn",
            "文件完整" if status == "installed" else "安装需要检查",
        )
        line("info", "接入客户端 · " + "、".join(NAMES[n] for n in data["agents"]))
        for file in data["files"]:
            if file["status"] != "unchanged":
                line(
                    "warn",
                    ("缺失" if file["status"] == "missing" else "有改动")
                    + " · "
                    + file["path"],
                )
        for n, entry in data.get("effective", {}).items():
            source = {
                "off": "项目已停用",
                "guidance": "仅指引",
                "global": "用户级",
                "project": "项目级",
            }[entry["source"]]
            line("info", NAMES[n] + " · " + source)
        if not data.get("hooks_requested") and not data.get("hook_events"):
            line("skip", "当前没有配置结束钩子")
        events(data)
        if data.get("levels") and data.get("details"):
            line(
                "info",
                "L1 已接入  L2 有本次检查记录  L3 已观察到续做  L4 续做后当前快照通过",
            )
        if data.get("verification") in ("expired", "incomplete", "repair"):
            line(
                "warn",
                {
                    "expired": "验证记录已过期或代码有变化",
                    "incomplete": "缺少有效验证证据",
                    "repair": "仍有待修复项",
                }[data["verification"]],
            )
    elif status in {"uninstalled", "partial"}:
        line(
            "ok" if status == "uninstalled" else "warn",
            ("卸载完成" if status == "uninstalled" else "部分文件需要确认")
            + f" · 处理 {len(data['changed'])} 个文件",
        )
        for file in data["preserved"]:
            line("warn", "保留用户修改 · " + file)
    elif status == "configured":
        line("ok", "项目设置已保存")
    if "policy" in data:
        policy = data["policy"]
        line(
            "info",
            "项目策略 · "
            + MODE[policy["profile"]]
            + "   自定义阻断 "
            + str(len(policy.get("block", [])))
            + "   必测类 "
            + str(len(policy.get("require", []))),
        )
    print()


def failure(error):
    if isinstance(error, FileNotFoundError):
        message = "找不到目录或命令 · " + str(error.filename)
    elif isinstance(error, PermissionError):
        message = "没有读写权限 · " + str(error.filename)
    else:
        message = str(error)[:280]
    print(color("  × " + safe(message), "31"), file=sys.stderr)


def ask(question):
    # curl | sh may own stdin. Read exclusively from the controlling terminal.
    try:
        with open(
            "CONIN$" if os.name == "nt" else "/dev/tty", "r", encoding="utf-8"
        ) as keyboard:
            print("  " + color("? " + question, "1;36") + " ", end="", flush=True)
            answer = keyboard.readline()
            if not answer:
                raise ValueError("输入结束，已取消")
            return answer.strip()
    except OSError as exc:
        raise ValueError("当前终端无法交互，请移除 -i 并直接指定安装参数") from exc


def choose(candidates):
    options = [
        key for key, label in candidates.items() if label not in ("未选择", "未检测到")
    ]
    header("选择客户端")
    for key, why in candidates.items():
        if key in options:
            line("info", f"{options.index(key) + 1}  {NAMES[key]} · {why}")
        else:
            line("skip", f"{NAMES[key]} · {why}，跳过")
    if not options:
        raise ValueError("未检测到客户端，请用 --agents 显式指定")
    while True:
        answer = ask("输入编号，用逗号分隔。回车全选，q 取消").replace("，", ",")
        if answer.lower() == "q":
            return None
        if not answer:
            return ",".join(options)
        indexes = [s.strip() for s in answer.split(",")]
        if all(s in {str(i + 1) for i in range(len(options))} for s in indexes):
            return ",".join(options[int(s) - 1] for s in indexes)
        line("warn", "请使用上方列表中的编号")


def report(data):
    names = {
        "plan": "检查计划",
        "checked": "已通过机器检查",
        "repair": "需要修复",
        "incomplete": "验证不完整",
        "stale": "验证期间发生改动",
    }
    kinds = {
        "build": "构建",
        "test": "测试",
        "java": "Java",
        "config": "配置",
        "database": "数据库",
        "frontend": "前端",
        "docs": "文档",
        "other": "其他",
    }
    state = data["decision"]
    task = data.get("task", {})
    if task.get("id"):
        line("info", "任务 " + task["id"] + " · " + task["intent"])
    if (
        not data["files"]
        and not data["gaps"]
        and not data.get("tests")
        and state == "checked"
    ):
        line("info", "没有待验证的文件变更，未启动构建。")
        return
    style = {"checked": "32", "repair": "31", "incomplete": "33", "stale": "33"}.get(
        state, "36"
    )
    if state == "checked" and task.get("verdict") == "not_applicable":
        names[state] = "无适用的自动验收"
        style = "36"
    heading = (
        color(names[state], style)
        + "  ·  "
        + MODE[data["profile"]]
        + f"  ·  {data['files']} 个变更文件"
    )
    print("\n  " + heading + "  " + " / ".join(kinds.get(k, k) for k in data["topics"]))
    if data.get("outside_scope"):
        line("info", f"本任务范围之外 {data['outside_scope']} 个文件，未纳入达标结论")
    if data.get("contracts"):
        for values in data["contracts"][:3]:
            line(
                "info",
                "适用契约 · "
                + "、".join(k + "=" + v for k, v in values["values"].items()),
            )
    if state == "plan":
        line("info", data["guidance"])
        for row in data.get("handbook", []):
            line("info", row["ref"] + " · " + row["review"])
        tests = data.get("tests")
        if tests:
            if "command" in tests:
                if tests.get("reason"):
                    line("info", tests["reason"])
                line("info", "拟执行 " + " ".join(tests["command"]))
            else:
                line("warn", tests["missing"])
    issues = sorted(data["issues"], key=lambda item: item["level"])
    for i in issues[:6]:
        line(
            "error" if i["level"] == "error" else "warn",
            f"{i['id']} · {i['file']}:{i['line']}  {i['message']}"
            + (" · " + i["ref"] if i.get("ref") else ""),
        )
    if len(issues) > 6:
        line("info", f"另有 {len(issues) - 6} 项，请用 --json 查看完整结果")
    if "evidence" in data:
        e = data["evidence"]
        counts = "   ".join(
            f"{k} {e.get(field, 0)}"
            for k, field in [
                ("通过", "passed"),
                ("跳过", "skipped"),
                ("失败", "failed"),
                ("不稳定", "flaky"),
            ]
        )
        line(
            "info",
            ("复用结果" if data.get("cached") else "本次测试")
            + " · "
            + counts
            + "  "
            + e.get("location", ""),
        )
    if state in ("incomplete", "repair", "stale") and data.get("next"):
        line("warn", data["next"])
    if data.get("evidence", {}).get("isolated"):
        line("info", "已使用隔离副本验证当前工程调用方")
    for s in data["gaps"][:5]:
        line("warn", s)
    for s in data["review"][: max(0, 5 - len(data["gaps"]))]:
        line("info", s)
    print()


def rules(rows, extra, expand, query):
    header("规范查询")
    line("info", f"黄山版复核项 {len(rows)} 条 · 其他匹配规则 {len(extra)} 条")
    if not rows and not extra:
        line("warn", "没有匹配结果，请换用章节名、规则编号或短关键字。")
        return
    if not query and not expand:
        line(
            "info", "章节  " + "、".join(dict.fromkeys(row["chapter"] for row in rows))
        )
        line("info", "试试 warden rules 并发 --strength 强制")
    else:
        for item in rows if expand else rows[:8]:
            print(
                "  "
                + color(item["ref"], "36")
                + "  "
                + item["chapter"]
                + " · "
                + item["strength"]
            )
            print("    " + item["review"])
            print(
                "    "
                + color(
                    ("局部检测  " + "、".join(item["signals"]))
                    if item["signals"]
                    else "结合行为和项目约定复核",
                    "2",
                )
            )
        for rule in extra if expand else extra[:8]:
            line("info", rule)
    if not expand and (len(rows) > 8 or len(extra) > 8):
        line("info", "附加 --all 展开，--json 获取完整数据。")
    line("skip", "条款强度与项目阻断策略分开。局部检测无法证明整条符合。")
    print()
