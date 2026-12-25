"""Chinese terminal views. Machine-readable JSON and hook responses bypass these views."""

import argparse
import os
import re
import shutil
import sys
import unicodedata
from pathlib import Path

import clients

VERSION = "dev"
NAMES = clients.NAMES
MODE = {"general": "通用", "layered": "分层", "modular": "模块化"}
MARKS = {
    "ok": ("✓", "1;32"),
    "info": ("›", "36"),
    "skip": ("–", "2"),
    "warn": ("!", "1;33"),
    "error": ("×", "1;31"),
}


def color(value, style, stream=None):
    if (
        not style
        or "NO_COLOR" in os.environ
        or os.environ.get("TERM") == "dumb"
        or not (stream or sys.stdout).isatty()
    ):
        return value
    return f"\033[{style}m{value}\033[0m"


def safe(value):
    return "".join(c if c.isprintable() else "?" for c in str(value))


def _path(path):
    home = str(Path.home().resolve())
    value = str(path)
    return "~" + value[len(home) :] if value.startswith(home + os.sep) else value


def width():
    return max(16, min(104, shutil.get_terminal_size().columns - 1))


def cells(text):
    """Display columns for plain text before styling, including CJK and combining marks."""
    return sum(
        2 if unicodedata.east_asian_width(c) in "WF" else 1
        for c in text
        if not unicodedata.combining(c)
    )


def wrap(value, limit):
    # Keep command flags, identifiers and paths intact when they fit on the next line.
    buf = ""
    used = 0
    for token in re.findall(r"[!-~]+|.", safe(value)):
        size = cells(token)
        if used and used + size > limit:
            yield buf.rstrip()
            buf, used = "", 0
        if not buf and token == " ":
            continue
        if size > limit:
            for char in token:
                if used + cells(char) > limit:
                    yield buf
                    buf, used = "", 0
                buf += char
                used += cells(char)
        else:
            buf += token
            used += size
    if buf:
        yield buf.rstrip()


def write(text, *, indent=2, style="", mark=None, stream=None):
    stream = stream or sys.stdout
    padding = " " * indent
    prefix = padding
    if mark:
        symbol, tint = MARKS[mark]
        prefix += color(symbol, tint, stream) + " "
        padding += "  "
    for part in wrap(text, width() - len(padding)):
        print(prefix + color(part, style, stream), file=stream)
        prefix = padding


def line(kind, text):
    write(text, mark=kind, style="2" if kind == "skip" else "")


def header(title, project=None, *, show_version=True):
    print()
    brand = "Java Warden"
    suffix = "" if VERSION == "dev" or not show_version else "  " + VERSION
    if cells(f"{brand}  {title}{suffix}") + 2 <= width():
        print(
            "  " + color(brand, "1;36") + "  " + color(title, "1") + color(suffix, "2")
        )
    else:
        write(title, style="1;36")
    if project is not None:
        write(_path(project), style="2")
    print()


def section(text):
    print()
    write(text, style="1")


def _rows(rows, labels=(), styles=()):
    """Align by visible width. Use indented values when a row cannot fit."""
    if not rows:
        return
    values = [tuple(map(safe, row)) for row in rows]
    sample = [labels, *values] if labels else values
    widths = [max(map(cells, column)) for column in zip(*sample)]
    columns = width()
    room = columns - (2 * len(widths) + sum(widths[:-1]))
    # Wrap just the description column when there is still room beside the label.
    fits = widths[-1] <= room or (not labels and len(widths) == 2 and room >= 26)
    if labels and fits:
        yield "  " + color(
            "  ".join(
                v.ljust(len(v) + size - cells(v)) for v, size in zip(labels, widths)
            ).rstrip(),
            "2",
        )
    for row in values:
        if fits:
            fields = []
            for i, v in enumerate(row[:-1]):
                pad = " " * (widths[i] - cells(v))
                fields.append(color(v, styles[i] if i < len(styles) else "") + pad)
            prefix = "  " + "  ".join(fields) + "  "
            tint = styles[-1] if len(styles) == len(widths) else ""
            for text in wrap(row[-1], room):
                yield prefix + color(text, tint)
                prefix = " " * (columns - room)
        else:
            for part in wrap(row[0], width() - 2):
                yield "  " + color(part, styles[0] if styles else "1")
            rest = " · ".join(
                f"{labels[i]} {v}" if labels else v
                for i, v in enumerate(row[1:], 1)
                if v and v != "—"
            )
            for part in wrap(rest, width() - 4):
                yield "    " + part


def table(rows, labels=(), styles=()):
    for row in _rows(rows, labels, styles):
        print(row)


def interactive():
    return sys.stdin.isatty() and sys.stdout.isatty()


def menu(project, packaged):
    """Read only explicit menu choices. No user input is evaluated as a command."""
    items = {
        "1": ("查看安装状态", "doctor"),
        "2": ("检测客户端", "clients"),
        "3": ("查询开发规范", "rules"),
    }
    if packaged:
        items["4"] = ("配置全局客户端", "install --global -i")
        items["5"] = ("检查更新", "update")
    if project:
        items["6"] = ("检查代码改动", "verify")
        items["7"] = ("配置当前项目", "install -i")
    items["?"] = ("命令帮助", "help")
    keys = {cmd: key for key, (_, cmd) in items.items()}
    show = True
    while True:
        if show:
            header("主菜单", project)
            table(
                [(key, title, "warden " + cmd) for key, (title, cmd) in items.items()],
                styles=("1;36", "", "2"),
            )
            print()
        prompt = "选择编号，回车退出" if show else "输入编号继续，m 返回菜单，回车退出"
        print("  " + color("› ", "36") + prompt + " ", end="", flush=True)
        answer = input().strip().lower()
        if answer in ("", "0", "q", "quit", "exit", "退出"):
            return
        if answer in ("m", "menu"):
            show = True
            continue
        key = keys.get(answer, answer)
        if key not in items:
            line("warn", "请选择菜单中的编号，或输入 ? 查看帮助。")
            show = False
            continue
        choice = items[key][1].split()
        if choice == ["rules"]:
            query = input("  关键词或规则编号（回车查看目录） ").strip()
            if query:
                choice.extend(["--", query])
        yield choice
        show = False


def intro():
    header("命令指南")
    table(
        [
            ("warden", "打开交互菜单"),
            ("warden clients", "查看可用客户端"),
            ("warden install --global", "为当前用户安装"),
            ("warden install -i", "选择要安装的客户端"),
            ("warden doctor", "查看安装和检查状态（别名 status）"),
        ],
        styles=("36",),
    )
    section("开发与检查")
    table(
        [
            ("warden plan --focus query", "查看查询相关的检查项"),
            ("warden verify", "静态检查，不启动构建（别名 check）"),
            ("warden verify --run", "运行项目测试并检查结果"),
            ("warden rules BigDecimal", "查询规范和检查依据"),
        ],
        styles=("36",),
    )
    section("管理")
    table(
        [
            ("warden configure --help", "查看项目设置"),
            ("warden update --check", "只检查版本"),
            ("warden update", "检查并安装更新（别名 upgrade）"),
            ("warden uninstall", "卸载项目配置"),
            ("warden uninstall --global", "卸载全局配置"),
            ("warden version", "查看版本（-v、--version）"),
        ],
        styles=("36",),
    )
    print()
    write("查看命令选项  warden help install 或 warden install --help", style="2")
    print()


def update_versions(data):
    current, latest = data["current"], data["latest"]
    if data["status"] == "unsupported":
        name = "本地构建" if current == "dev" else current
        table([("当前版本", name), ("最新正式版", latest)])
        print()
        line("info", "该正式版尚不支持直接更新，已保留当前安装。")
    elif data["status"] == "current":
        line("ok", f"已是最新版本 {latest}")
    elif data["status"] == "ahead":
        line("info", f"当前版本 {current} 高于最新正式版 {latest}，无需更新。")
    elif data["status"] == "local":
        write(f"当前为本地构建，最新正式版为 {latest}。")
        write("安装正式版会替换本地构建。", style="2")
    else:
        line("info", f"发现新版本  {current} → {latest}")


def update_scope(data):
    home = str(Path.home().resolve())
    locations = data["locations"]
    projects = [p for p in locations if p != home]
    scope = ["warden 命令"]
    if home in locations:
        scope.append("全局配置")
    if projects:
        scope.append(f"{len(projects)} 个项目")
    write("更新范围  " + "、".join(scope))
    for path in projects:
        write(_path(path), indent=4, style="2")
    for path in data["skipped"]:
        line("warn", "目录不存在，已跳过  " + _path(path))


def help_page(parser):
    """Use the parser's own actions, including its hidden-option policy."""
    groups = {}
    for item in parser._actions:
        if item.help == argparse.SUPPRESS or not (item.option_strings or item.help):
            continue
        key = item.dest
        group = "常用选项"
        if key in {
            "project",
            "user",
            "cli_only",
            "agents",
            "no_cli",
            "replace_agents",
            "hooks",
            "inherit_hooks",
        }:
            group = (
                "安装范围"
                if key != "project" or parser.prog.endswith(("install", "doctor"))
                else group
            )
        if key in {
            "contract",
            "proof",
            "profile",
            "delivery",
            "module",
            "block",
            "require",
            "clear_contracts",
            "clear_blocks",
            "clear_requirements",
        }:
            group = "项目策略"
        if key in {"json", "help", "details", "all"}:
            group = "显示"
        name = ", ".join(item.option_strings) or key
        if item.option_strings and item.nargs != 0:
            name += " " + (item.metavar or key.upper())
        desc = "显示帮助" if key == "help" else item.help or ""
        if item.choices:
            desc += " · " + " / ".join(item.choices)
        groups.setdefault(group, []).append((name, desc))
    lines = list(_rows([(parser.prog, parser.description)], styles=("1;36",)))
    for group in ("常用选项", "安装范围", "项目策略", "显示"):
        if group in groups:
            lines.extend(["", "  " + color(group, "1")])
            lines.extend(_rows(groups[group], styles=("36",)))
    return "\n".join(lines) + "\n"


def inventory(result, details=False):
    header("客户端检测")
    found = {k: v for k, v in result.items() if v["detected"]}
    absent = [NAMES[k] for k, v in result.items() if not v["detected"]]
    write(f"已发现 {len(found)} 个客户端 · 未检测到 {len(absent)} 个")
    if found:
        print()
        table(
            [
                (
                    NAMES[k],
                    "—" if v["global"] == "仅项目规则" else v["global"],
                    v["project"],
                )
                for k, v in found.items()
            ],
            ("客户端", "全局安装", "项目安装"),
            ("1",),
        )
    if details:
        if found:
            section("检测来源与版本要求")
        for k, v in found.items():
            write(NAMES[k] + " · " + v["source"])
            if v.get("note"):
                write(v["note"], indent=4, style="2")
        if absent:
            section("未检测到")
            write("、".join(absent), style="2")
    else:
        print()
        write("查看检测详情", style="2")
        write("warden clients --details", indent=4, style="36")
    print()


def _client_summary(data):
    groups = {}
    user = data.get("scope") == "global"
    active = data.get("hook_clients", [])
    for key in data["agents"]:
        feature = clients.capabilities(key, user)
        if key not in active:
            feature = feature.replace(" + Hooks", "").replace(" + 插件", "")
        groups.setdefault(feature or "项目规则", []).append(NAMES[key])
    print()
    table(
        [(label, "、".join(names)) for label, names in groups.items()], styles=("36",)
    )
    skipped = []
    absent = 0
    for key, why in data["detected"].items():
        if why == "未检测到":
            absent += 1
        elif why != "未选择" and key not in data["agents"]:
            skipped.append(NAMES[key])
    if skipped:
        write("仅支持项目安装  " + "、".join(skipped), style="2")
    if absent:
        write(f"已跳过 {absent} 个未检测到的客户端", style="2")
    for key in active:
        if key in clients.NOTES and key not in {"opencode", "gemini", "cursor"}:
            line("info", NAMES[key] + " · " + clients.NOTES[key])
    print(flush=True)


DELIVERY = {
    "pending": "进行中",
    "read_only": "无需检查",
    "checked": "检查通过",
    "unchanged": "没有新改动",
    "requested": "等待重新检查",
    "unavailable": "无法构建",
    "stalled": "没有新结果，已停止重试",
    "limit": "已达到重试上限",
    "observe": "仅记录",
}
VERDICTS = {
    "ready": ("ok", "本次检查通过"),
    "blocked": ("warn", "部分检查未完成"),
    "needs_work": ("warn", "有问题待处理"),
    "not_applicable": ("info", "本次无需检查"),
    "expired": ("warn", "检查结果已过期，请重新检查"),
}


def _event(data, key):
    source = data.get("effective", {}).get(key, {}).get("source", "guidance")
    entry = data.get("hook_events", {}).get(key)
    if source == "off":
        return "项目已停用", "—", "—"
    if source == "guidance":
        return (
            (
                "仅 Skill"
                if clients.skill_dir(key, data.get("scope") == "global")
                else "仅项目指令"
            ),
            "—",
            "—",
        )
    access = ("全局" if source == "global" else "项目") + (
        "插件" if key in clients.PLUGINS else "钩子"
    )
    if data["status"] == "attention":
        return access, "配置异常", "—"
    if data.get("scope") == "global" and not data.get("active_project"):
        return access, "—", "—"
    if entry is None or (data.get("scope") == "global" and source == "project"):
        return access, "由项目管理", "—"
    if entry.get("paired"):
        event = "已运行"
    elif entry.get("SessionStart") or entry.get("Stop"):
        event = "已启动" if entry.get("SessionStart") else "仅收到结束事件"
    else:
        event = "暂无记录"
    return access, event, DELIVERY.get(entry.get("delivery"), "—")


def _doctor(data):
    clean = data["status"] == "installed"
    agents = data["agents"]
    details = data.get("details")
    user = data.get("scope") == "global"
    heading = "安装正常" if clean else "安装文件异常"
    line("ok" if clean else "warn", f"{heading} · 已配置 {len(agents)} 个客户端")
    if user and data.get("active_project"):
        write("项目  " + _path(data["active_project"]), indent=4)
    if data.get("policy"):
        _policy(data["policy"], details)
    for file in data["files"]:
        if file["status"] != "unchanged":
            line(
                "warn",
                ("文件缺失" if file["status"] == "missing" else "文件已修改")
                + "  "
                + file["path"],
            )
    task = data.get("task", {})
    verdict = task.get("verdict")
    if verdict in VERDICTS:
        line(*VERDICTS[verdict])
    elif (
        data.get("verification") in ("expired", "incomplete", "repair")
        and task.get("delivery") != "pending"
    ):
        line(
            "warn",
            {
                "expired": "检查结果已过期",
                "incomplete": "检查未完成",
                "repair": "有问题待处理",
            }[data["verification"]],
        )
    rows = []
    for key in agents:
        label = NAMES[key]
        if details and key in data.get("levels", {}):
            label += f"  L{data['levels'][key]}"
        rows.append((label, *_event(data, key)))
    if rows:
        labels = ("客户端", "配置方式", "自动检查", "上次任务")
        states = {r[2] for r in rows} - {"—"}
        common = (
            not details and states == {"暂无记录"} and all(r[-1] == "—" for r in rows)
        )
        columns = (
            2 if common or not states else 3 if all(r[-1] == "—" for r in rows) else 4
        )
        print()
        table([r[:columns] for r in rows], labels[:columns], ("1",))
        if common:
            print()
            write("当前项目暂无自动检查记录。", style="2")
        elif user and not data.get("active_project"):
            print()
            write("当前目录未检测到 Java 项目。", style="2")
        elif "由项目管理" in states:
            write("查看项目配置  warden doctor", style="2")
    if details:
        section("运行详情")
        for key, info in data.get("hook_events", {}).items():
            notes = []
            if info.get("history", {}).get("paired"):
                notes.append("此前已运行")
            if info.get("blocked"):
                notes.append("曾要求重新检查")
            if info.get("snapshot"):
                notes.append("检查编号 " + info["snapshot"])
            if key in clients.NOTES:
                notes.append(clients.NOTES[key])
            if key == "codex" and clean and _event(data, key)[1] == "暂无记录":
                notes.append("如未运行，可在 /hooks 查看授权状态")
            if notes:
                write(NAMES[key] + " · " + " · ".join(notes))
        if task.get("task_id"):
            write("任务  " + task["task_id"])
        write("L1 已配置 · L2 已检查 · L3 已重试 · L4 重试通过", style="2")


def _policy(policy, details):
    import edition

    parts = [MODE[policy.get("profile", edition.PROFILE)]]
    if edition.RULES:
        parts.append(f"扩展规则 {len(edition.RULES)} 条")
    for key, label in (
        ("block", "强制规则"),
        ("require", "指定测试"),
        ("contracts", "项目约定"),
        ("modules", "模块设置"),
        ("proofs", "必测项"),
    ):
        if policy.get(key):
            parts.append(f"{label} {len(policy[key])}")
    if policy.get("delivery") == "observe":
        parts.append("仅记录")
    write("规则  " + " · ".join(parts), indent=4)
    if details:
        for key, label in (("block", "强制规则"), ("require", "必测")):
            if policy.get(key):
                write(label + "  " + "、".join(policy[key]), indent=4)
        for entry in [policy, *policy.get("modules", [])]:
            for name, value in entry.get("contracts", {}).items():
                write(f"{entry.get('path', '项目')}  {name}={value}", indent=4)
        for key, tests in policy.get("proofs", {}).items():
            write(key + "  " + "、".join(tests), indent=4)


def _cli(cli):
    if cli.get("problem"):
        line("warn", cli["problem"])
        return
    write(f"命令路径  {_path(cli['path'])}", indent=4, style="2")
    if cli.get("not_in_path"):
        line("warn", "当前 PATH 找不到新版 warden，请使用上方路径。")


def _version(value):
    return "本地构建" if value == "dev" else value


def _install_label(data, preview=False):
    cli = data.get("cli") or {}
    only = data.get("status") == "cli-only"
    existing = cli.get("existing") if only else data.get("upgrade")
    previous = cli.get("previous_version") if only else data.get("previous_version")
    current = _version(VERSION)
    if not existing:
        return ("将安装" if preview else "安装完成") + " · " + current
    if previous and previous != VERSION:
        action = "将覆盖安装" if preview else "覆盖安装完成"
        return f"{action} · {_version(previous)} → {current}"
    if data.get("replaced") or cli.get("action") in ("将安装", "已安装"):
        return ("将覆盖安装" if preview else "覆盖安装完成") + " · " + current
    if data.get("drift"):
        return (
            ("将覆盖已修改的文件" if preview else "已备份并覆盖修改") + " · " + current
        )
    if data.get("repaired"):
        return ("将修复安装" if preview else "安装已修复") + " · " + current
    if (
        data.get("changed")
        or data.get("added_agents")
        or data.get("removed_agents")
        or (
            data.get("previous_hook_mode")
            and data["previous_hook_mode"] != data["hook_mode"]
        )
    ):
        return ("将更新配置" if preview else "配置已更新") + " · " + current
    if data.get("local_manifest"):
        return ("将更新安装记录" if preview else "安装记录已更新") + " · " + current
    return f"已安装 {current} · 无需更改"


def _changes(data, preview):
    for key, label in (("added_agents", "新增"), ("removed_agents", "移除")):
        if data.get(key):
            label = ("将" if preview else "已") + label
            write(label + "  " + "、".join(NAMES[n] for n in data[key]), indent=4)
    if data.get("shared_clients") and (preview or data.get("local_manifest")):
        write(
            "沿用共享 Skill  " + "、".join(NAMES[n] for n in data["shared_clients"]),
            indent=4,
        )
    if data.get("repaired"):
        write(
            ("将补齐" if preview else "已补齐")
            + f" {len(data['repaired'])} 个缺失文件",
            indent=4,
        )
    if data.get("migrated") and len(data["migrated"]) > 1:
        for place in data["migrated"]:
            write(
                ("将同步更新  " if preview else "已同步更新  ") + _path(place), indent=4
            )
    if not data.get("upgrade") or data.get("previous_hook_mode") != data["hook_mode"]:
        text = {"off": "关闭", "inherit": "沿用全局设置", "on": "开启"}.get(
            data["hook_mode"]
        )
        if text and (
            data["hook_mode"] != "on" or data.get("upgrade") and data["hooks"]
        ):
            write("自动检查  " + text, indent=4)
    for key in data.get("skipped_hooks", []):
        line("warn", NAMES[key] + " 已禁用钩子，保留原设置")
    if data.get("hook_warning"):
        line("warn", data["hook_warning"])


def install_preview(data, files=True):
    line("info", _install_label(data, True) + f" · {len(data['agents'])} 个客户端")
    _changes(data, True)
    _client_summary(data)
    if data.get("cli", {}).get("action") == "将安装":
        _cli(data["cli"])
    for rel in data.get("drift", []):
        line("warn", "将备份并覆盖  " + rel)
    if data["changed"]:
        write(f"将修改 {len(data['changed'])} 个文件")
        if files:
            for file in data["changed"]:
                write(file, indent=4)


def _installed(data, user):
    cli = data.get("cli")
    line("ok", _install_label(data) + f" · {len(data['agents'])} 个客户端")
    _changes(data, False)
    if not data["upgrade"]:
        _client_summary(data)
    if cli and (cli.get("not_in_path") or not cli.get("existing")):
        _cli(cli)
    if data.get("backup"):
        write("备份  " + _path(data["backup"]), indent=4)
    if "codex" in data["hook_clients"] and "codex" not in data.get(
        "previous_hook_clients", []
    ):
        write("Codex 如提示授权，请在 /hooks 中确认。", indent=4)
    if not data["upgrade"] and cli and not cli.get("not_in_path"):
        write(
            "查看状态  warden doctor" + (" --global" if user else ""),
            style="2",
            indent=4,
        )


def result(data, root, action):
    status = data["status"]
    user = data.get("scope") == "global"
    if action != "install" and status != "cli-only":
        header(
            ("全局" if user else "项目")
            + {"doctor": "诊断", "configure": "设置", "uninstall": "卸载"}.get(
                action, "检查"
            ),
            None if user else root,
        )
    if status == "cli-only":
        cli = data["cli"]
        if not cli.get("problem"):
            label = (
                "warden " + cli["action"]
                if action == "uninstall"
                else _install_label(data, cli["preview"])
            )
            line("info" if cli["preview"] else "ok", label)
        if action != "uninstall" or cli.get("problem"):
            _cli(cli)
        write("客户端配置未更改。", indent=4)

    elif status == "not-installed":
        line("info", "尚未安装。全局安装请运行 warden install --global。")
    elif status == "unavailable":
        line("warn", data["reason"])
    elif status == "planned" and action == "install":
        install_preview(data)
    elif status == "planned":
        line("info", f"预览 · 将修改 {len(data['changed'])} 个文件")
        if data.get("cli"):
            _cli(data["cli"])
        if action == "uninstall" and data.get("removed_agents"):
            write("将移除  " + "、".join(NAMES[n] for n in data["removed_agents"]))
        for file in data["changed"]:
            write(file, indent=4)
    elif status == "installed" and action == "install":
        _installed(data, user)
    elif status in ("installed", "attention"):
        _doctor(data)
    elif status in ("uninstalled", "partial"):
        label = "卸载完成" if status == "uninstalled" else "部分文件需要确认"
        line(
            "ok" if status == "uninstalled" else "warn",
            f"{label} · 处理 {len(data['changed'])} 个文件",
        )
        if data.get("removed_agents"):
            write("移除客户端  " + "、".join(NAMES[n] for n in data["removed_agents"]))
        for file in data["preserved"]:
            line("warn", "已保留修改  " + file)
    elif status == "configured":
        line("ok", "项目设置已保存")
    if "policy" in data and action != "doctor" and status != "unavailable":
        _policy(data["policy"], action == "configure" or data.get("details"))
    print()


def failure(error):
    if isinstance(error, FileNotFoundError):
        message = "找不到目录或命令 · " + str(error.filename)
    elif isinstance(error, PermissionError):
        message = "没有读写权限 · " + str(error.filename)
    else:
        message = str(error)[:280]
    write(message, mark="error", stream=sys.stderr)


def ask(question):
    # curl | sh may own stdin. Read exclusively from the controlling terminal.
    try:
        with open(
            "CONIN$" if os.name == "nt" else "/dev/tty", "r", encoding="utf-8"
        ) as keyboard:
            parts = list(wrap(question, width() - 5))
            for part in parts[:-1]:
                write(part, indent=4)
            print("  " + color("? ", "1;36") + parts[-1] + " ", end="", flush=True)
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
    if not options:
        raise ValueError("未找到客户端，请用 --agents 指定")
    table(
        [(f"{i}. {NAMES[k]}", candidates[k]) for i, k in enumerate(options, 1)],
        styles=("36",),
    )
    missing = list(candidates.values()).count("未检测到")
    if missing:
        write(f"另有 {missing} 个客户端未检测到，已跳过。", style="2")
    print()
    while True:
        answer = ask("选择编号（逗号分隔，回车全选，q 取消）").replace("，", ",")
        if answer.lower() == "q":
            return None
        if not answer:
            return ",".join(options)
        indexes = [s.strip() for s in answer.split(",")]
        if all(s in {str(i + 1) for i in range(len(options))} for s in indexes):
            return ",".join(options[int(s) - 1] for s in indexes)
        line("warn", "请使用上方列表中的编号")


def report(data):
    state = data["decision"]
    task = data.get("task", {})
    headings = {
        "plan": ("info", "检查计划"),
        "checked": ("ok", "检查通过"),
        "repair": ("error", "需要修复"),
        "incomplete": ("warn", "检查未完成"),
        "stale": ("warn", "文件已更改，请重新检查"),
    }
    kind, label = headings[state]
    if state == "checked" and task.get("verdict") == "not_applicable":
        kind, label = "info", "无需自动检查"
    topics = {
        "build": "构建",
        "test": "测试",
        "config": "配置",
        "java": "Java",
        "database": "数据库",
        "frontend": "前端",
        "docs": "文档",
        "other": "其他",
    }
    scope = " / ".join(topics.get(k, k) for k in data["topics"])
    print()
    line(
        kind,
        f"{label} · {data['files']} 个文件 · {MODE[data['profile']]}"
        + (" · " + scope if scope else ""),
    )
    if task.get("id"):
        intent = {
            "develop": "开发",
            "verify": "验证",
            "read": "只读",
            "review": "评审",
            "docs": "文档",
            "unknown": "未确定",
        }.get(task["intent"], task["intent"])
        write(f"{intent}任务  {task['id']}")
    if data.get("outside_scope"):
        write(f"已排除范围外的 {data['outside_scope']} 个文件。")
    if (
        not data["files"]
        and not data["gaps"]
        and not data.get("tests")
        and state == "checked"
    ):
        write("没有待检查的改动。")
        print()
        return
    if "evidence" in data:
        e = data["evidence"]
        counts = [
            f"{name} {e.get(field, 0)}"
            for name, field in (
                ("通过", "passed"),
                ("失败", "failed"),
                ("跳过", "skipped"),
                ("不稳定", "flaky"),
            )
            if e.get(field) or field == "passed"
        ]
        if e.get("isolated"):
            counts.append("隔离构建")
        write(
            ("上次测试" if data.get("cached") else "本次测试")
            + "  "
            + " · ".join(counts)
        )
        if e.get("location"):
            line("error", e["location"])
    issues = sorted(data["issues"], key=lambda item: item["level"])
    if issues:
        section(f"发现 {len(issues)} 个问题")
    for item in issues[:6]:
        line(
            "error" if item["level"] == "error" else "warn",
            f"{item['file']}:{item['line']}  {item['message']}",
        )
        write(
            item["id"] + (" · " + item["ref"] if item.get("ref") else ""),
            indent=4,
            style="2",
        )
    gaps = list(dict.fromkeys(data["gaps"]))
    for text in gaps[:5]:
        line("warn", text)
    if len(issues) > 6 or len(gaps) > 5:
        write("使用 --json 查看全部问题。", style="2")
    if (
        state in ("incomplete", "repair", "stale")
        and data.get("next")
        and not any("warden verify --run" in gap for gap in gaps)
    ):
        line("info", data["next"])
    if state == "plan":
        tests = data.get("tests")
        if tests and "command" in tests:
            section("测试命令")
            if tests.get("reason"):
                write(tests["reason"])
            write(" ".join(tests["command"]), style="36")
        elif tests and tests["missing"] not in gaps:
            line("warn", tests["missing"])
    review = data["review"][: max(0, 5 - len(gaps))]
    if state == "plan" or data.get("contracts") or review or data.get("handbook"):
        section("注意事项")
        for values in data.get("contracts", [])[:3]:
            write(
                "项目约定  "
                + "、".join(k + "=" + v for k, v in values["values"].items())
            )
        if state == "plan":
            write(data["guidance"])
        for row in data.get("handbook", []):
            write(row["ref"] + " · " + row["review"])
        for text in dict.fromkeys(review):
            line("info", text)
    print()


def rules(rows, extra, expand, query, detail=None, guides=()):
    header("规范查询")
    if not rows and not extra and not detail and not guides:
        line("warn", "没有匹配结果，请换用章节名、规则编号或短关键字。")
        return
    write(
        " · ".join(
            f"{label} {len(items)} 条"
            for label, items in (
                ("实践指南", guides),
                ("手册条款", rows),
                ("其他规则", extra),
            )
            if items
        )
    )
    if not query and not expand:
        write("、".join(dict.fromkeys(row["chapter"] for row in rows)))
        print()
        write("示例  warden rules 并发 --strength 强制", style="36")
        if guides:
            write("      warden rules --topic security", style="36")
    else:
        for item in guides if expand else guides[:4]:
            section(f"{item['ref']}  {item['title']}")
            write(item["review"], indent=4)
            write("验证方法  " + item["validate"], indent=4)
            write("参考  " + item["source"], indent=4, style="2")
        for item in rows if expand else rows[:8]:
            section(f"{item['ref']}  {item['chapter']} · {item['strength']}")
            write(item["review"], indent=4)
            if item["signals"]:
                write("关联规则  " + "、".join(item["signals"]), indent=4, style="2")
        for rule in extra if expand else extra[:8]:
            write(rule, style="36")
    if detail:
        print()
        table(
            [
                (name, detail[key])
                for name, key in (
                    ("依据", "reason"),
                    ("适用", "applies"),
                    ("修复", "fix"),
                    ("验证", "validate"),
                )
            ],
            styles=("36",),
        )
    if not expand and (len(rows) > 8 or len(extra) > 8 or len(guides) > 4):
        write("用 --all 展开，--json 获取完整数据。", style="2")
    print()
    write("强制检查项以项目设置为准。", style="2")
    print()


def contracts(entries):
    header("项目约定")
    for name, spec in entries.items():
        write(spec["title"] + "  " + name, style="1")
        write(" / ".join(spec["choices"]), indent=4, style="36")
        write(spec["review"], indent=4)
        print()
