"""Discover installed hosts without launching them. Map each engine to native entry points."""

import json
import os
import plistlib
import shlex
import shutil
import sys
from pathlib import Path

PRODUCT = "java-warden"
PUBLIC = PRODUCT.removesuffix("-fincone")
EDITION = "fincone" if PRODUCT != PUBLIC else "public"

# Display label, executable names, desktop application names, project and user skill directories.
SPECS = {
    "codex": ("Codex", "codex", ("Codex", "ChatGPT"), ".agents", ".agents"),
    "claude": (
        "Claude Code",
        "claude",
        ("Claude", "Claude Desktop"),
        ".claude",
        ".claude",
    ),
    "kimi": ("Kimi CLI", "kimi", (), ".kimi", ".kimi"),
    "zcode": ("ZCode", "zcode", ("ZCode",), ".zcode", ".zcode"),
    "opencode": (
        "OpenCode",
        "opencode",
        ("OpenCode",),
        ".opencode",
        ".config/opencode",
    ),
    "gemini": ("Gemini CLI", "gemini", (), ".gemini", ".gemini"),
    "cursor": ("Cursor", "cursor cursor-agent", ("Cursor",), ".cursor", ".cursor"),
    "windsurf": (
        "Windsurf",
        "windsurf",
        ("Windsurf",),
        ".windsurf",
        ".codeium/windsurf",
    ),
    "devin": ("Devin", "devin", ("Devin",), ".devin", ".config/devin"),
    "copilot": ("Copilot", "copilot", (), ".github", ".copilot"),
    "vscode": (
        "VS Code",
        "code code-insiders",
        ("Visual Studio Code", "Visual Studio Code - Insiders"),
        ".agents",
        ".agents",
    ),
    "jetbrains": (
        "JetBrains IDE",
        "idea idea64 studio studio64",
        (
            "IntelliJ IDEA",
            "IntelliJ IDEA CE",
            "IntelliJ IDEA Ultimate",
            "Android Studio",
            "WebStorm",
            "PyCharm",
            "GoLand",
        ),
        "",
        "",
    ),
    "junie": ("Junie", "junie", (), ".junie", ".junie"),
    "kiro": ("Kiro", "kiro kiro-cli", ("Kiro",), ".kiro", ".kiro"),
    "antigravity": (
        "Antigravity",
        "antigravity",
        ("Antigravity",),
        ".agents",
        ".gemini/config",
    ),
    "cline": ("Cline", "cline", (), ".cline", ""),
    "roo": ("Roo Code", "", (), "", ""),
    "zed": ("Zed", "zed", ("Zed",), ".agents", ".agents"),
}
NAMES = {key: spec[0] for key, spec in SPECS.items()}
ALIASES = {
    "chatgpt": "codex",
    "chatgpt.app": "codex",
    "codex.app": "codex",
    "codex-desktop": "codex",
    "claude-desktop": "claude",
    "claude desktop.app": "claude",
    "claude desktop": "claude",
    "claude.app": "claude",
    "claude-code": "claude",
    "opencode-desktop": "opencode",
    "opencode.app": "opencode",
    "zcode.app": "zcode",
    "idea": "jetbrains",
    "intellij": "jetbrains",
    "android-studio": "jetbrains",
    "code": "vscode",
    "github-copilot": "copilot",
    "gemini-cli": "gemini",
}
EXTENSIONS = {
    "openai.chatgpt": "codex",
    "anthropic.claude-code": "claude",
    "github.copilot-chat": "copilot",
    "github.copilot": "copilot",
    "saoudrizwan.claude-dev": "cline",
    "rooveterinaryinc.roo-cline": "roo",
}
CONFIG = {
    "codex": ".codex/config.toml",
    "claude": ".claude/settings.json",
    "opencode": "opencode.json",
    "zcode": ".zcode/config.json",
    "gemini": ".gemini/settings.json",
    "copilot": ".github/copilot-instructions.md",
}
RULES = {
    "jetbrains": ".aiassistant/rules/",
    "roo": ".roo/rules/",
    "windsurf": ".windsurf/rules/",
}
HOOKS = {
    "kimi": ("", ".kimi/config.toml"),
    "cursor": (".cursor/hooks.json", ".cursor/hooks.json"),
    "copilot": (".github/hooks/", ".copilot/hooks/"),
    "codex": (".codex/hooks.json", ".codex/hooks.json"),
    "claude": (".claude/settings.local.json", ".claude/settings.json"),
    "zcode": (".zcode/config.json", ".zcode/cli/config.json"),
    "gemini": (".gemini/settings.json", ".gemini/settings.json"),
    "opencode": (".opencode/plugins/", ".config/opencode/plugins/"),
}
INSTRUCTIONS = {
    "claude": "CLAUDE.md",
    "gemini": "GEMINI.md",
    "copilot": ".github/copilot-instructions.md",
}


def desktop(name):
    matches = []
    for app in SPECS[name][2]:
        if sys.platform == "darwin":
            for base in (Path("/Applications"), Path.home() / "Applications"):
                path = base / (app + ".app")
                if not path.is_dir():
                    continue
                if app == "ChatGPT":
                    try:
                        meta = plistlib.loads(
                            (path / "Contents/Info.plist").read_bytes()
                        )
                    except (OSError, ValueError, plistlib.InvalidFileException):
                        meta = {}
                    matches.append(
                        "ChatGPT.app"
                        + (
                            "（Codex）"
                            if meta.get("CFBundleIdentifier") == "com.openai.codex"
                            else "（需本地 Codex）"
                        )
                    )
                else:
                    matches.append(app + ".app")
                break
        elif os.name == "nt":
            for var, suffix in (
                ("LOCALAPPDATA", "Programs"),
                ("PROGRAMFILES", ""),
                ("PROGRAMFILES(X86)", ""),
            ):
                if not os.getenv(var):
                    continue
                base = Path(os.environ[var]) / suffix
                if any(
                    (base / vendor / app).is_dir()
                    for vendor in ("", "JetBrains", "Android", "Microsoft")
                ):
                    matches.append(app)
                    break
        else:
            keys = {app.lower().replace(" ", "-"), *SPECS[name][1].split()}
            if any(
                (base / (key + ".desktop")).is_file()
                for base in (
                    Path("/usr/share/applications"),
                    Path.home() / ".local/share/applications",
                )
                for key in keys
            ):
                matches.append(app)
    return list(dict.fromkeys(matches))


def discover(root, agents, previous, detect=desktop, which=shutil.which):
    explicit = agents != "auto"
    wanted = (
        {ALIASES.get(x, x) for x in (s.strip().lower() for s in agents.split(",")) if x}
        if explicit
        else set()
    )
    if explicit and (not wanted or wanted.difference(SPECS)):
        raise ValueError("客户端请使用 auto 或用逗号分隔 " + ", ".join(SPECS))
    existing = set(previous["agents"] if previous else ())
    sources = {n: [] for n in SPECS}
    if not explicit:
        for name, spec in SPECS.items():
            found = detect(name)
            if found:
                sources[name].extend(found if isinstance(found, list) else ["桌面应用"])
            for exe in spec[1].split():
                if which(exe):
                    sources[name].append("命令行 " + exe)
            if (
                name in CONFIG
                and root != Path.home()
                and (root / CONFIG[name]).is_file()
            ):
                sources[name].append("项目配置")
        for host, folder in (
            ("vscode", ".vscode"),
            ("vscode", ".vscode-insiders"),
            ("cursor", ".cursor"),
            ("windsurf", ".windsurf"),
        ):
            if not sources[host]:
                continue
            for prefix, key in EXTENSIONS.items():
                if next(
                    (Path.home() / folder / "extensions").glob(prefix + "-*"), None
                ):
                    sources[key].append(NAMES[host] + " 扩展 " + prefix)
    for name, why in sources.items():
        if name in wanted:
            why.append("指定")
        elif name in existing and not why:
            why.append("已接入")
    return {
        n: " · ".join(why) if why else ("未选择" if explicit else "未检测到")
        for n, why in sources.items()
    }


def skill_dir(name, user):
    return SPECS[name][4 if user else 3]


def hook_file(name, user, product=PRODUCT):
    rel = HOOKS[name][int(user)]
    if name == "copilot":
        return rel + product + ".json"
    return rel + product + ".js" if name == "opencode" else rel


def supported(user, name):
    return bool(skill_dir(name, user) or not user)


def capabilities(name, user):
    if not supported(user, name):
        return "仅项目规则"
    flags = ["Skill"] if skill_dir(name, user) else []
    if not user and (name in RULES or name in INSTRUCTIONS):
        flags.append("指令")
    if name in HOOKS and hook_file(name, user) and os.name != "nt":
        flags.append("插件" if name == "opencode" else "Hooks")
    return " + ".join(flags)


def allowed(user, product):
    paths = {
        d + "/skills/" + product + "/SKILL.md"
        for n in SPECS
        if (d := skill_dir(n, user))
    }
    paths.add(".agents/skills/" + product + "/agents/openai.yaml")
    if not user:
        paths.update(
            ("AGENTS.md", "." + product + "/.gitignore", *INSTRUCTIONS.values())
        )
        paths.update(folder + product + ".md" for folder in RULES.values())
    paths.update(hook_file(n, user, product) for n in HOOKS if hook_file(n, user))
    return paths


def groups(name, command, user):
    result = {}
    for event, phase in (
        ("SessionStart", "start"),
        ("AfterAgent" if name == "gemini" else "Stop", "stop"),
    ):
        args = [
            *command,
            "hook",
            *(["--global"] if user else []),
            "--client",
            name,
            "--event",
            phase,
        ]
        if name == "cursor":
            result[event[0].lower() + event[1:]] = {
                "command": shlex.join(args),
                "timeout": 30,
            }
            continue
        if name == "copilot":
            result["sessionStart" if phase == "start" else "agentStop"] = {
                "type": "command",
                "bash": shlex.join(args),
                "timeoutSec": 30,
            }
            continue
        if name == "zcode":
            action = {
                "type": "process",
                "command": args[0],
                "args": args[1:],
                "enabled": True,
                "timeoutMs": 30000,
            }
        else:
            action = {
                "type": "command",
                "command": shlex.join(args),
                "timeout": 30000 if name == "gemini" else 30,
            }
        result[event] = {"hooks": [action]}
    return result


def plugin(source, command, user):
    return (
        (source / "opencode.js")
        .read_text(encoding="utf-8")
        .replace("__WARDEN_SCOPE__", json.dumps(user))
        .replace("__WARDEN_ARGS__", json.dumps(command))
    ).encode()


def kimi_block(command):
    lines = ["", "# " + PRODUCT + " begin"]
    for event, group in groups("kimi", command, True).items():
        lines.extend(
            (
                "[[hooks]]",
                "event = " + json.dumps(event),
                "command = "
                + json.dumps(group["hooks"][0]["command"], ensure_ascii=False),
                "timeout = 30",
            )
        )
    return "\n".join([*lines, "# " + PRODUCT + " end", ""])


def normalize(name, phase, payload):
    if not isinstance(payload, dict):
        return {}
    event = "SessionStart" if phase == "start" else "Stop"
    if name == "cursor":
        if phase == "stop" and (
            payload.get("status") != "completed" or payload.get("loop_count", 0) >= 3
        ):
            return {}
        roots = payload.get("workspace_roots", [])
        if not payload.get("cwd") and isinstance(roots, list) and len(roots) == 1:
            payload["cwd"] = roots[0]
        payload["session_id"] = payload.get("conversation_id") or payload.get(
            "session_id"
        )
        payload["hook_event_name"] = event
    elif name == "copilot" and payload.get("sessionId"):
        payload.update(session_id=payload["sessionId"], hook_event_name=event)
    elif name == "gemini" and payload.get("hook_event_name") == "AfterAgent":
        payload["hook_event_name"] = "Stop"
    return payload


def respond(name, output):
    reason = output.get("reason") if output.get("decision") == "block" else None
    context = output.get("hookSpecificOutput", {}).get("additionalContext")
    if name == "kimi":
        if reason:
            print(reason, file=sys.stderr)
            return 2
        if context:
            print(context)
        return 0
    if name == "copilot" and context:
        output = {"additionalContext": context}
    if name == "cursor" and output:
        output = (
            {"followup_message": reason} if reason else {"additional_context": context}
        )
    if name == "gemini" and reason:
        output["decision"] = "deny"
    print(json.dumps(output, ensure_ascii=False))
    return 0
