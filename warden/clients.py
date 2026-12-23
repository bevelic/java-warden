"""Discover installed hosts without launching them. Map each engine to native entry points."""

import json
import os
import plistlib
import shlex
import shutil
import sys
from pathlib import Path

PRODUCT = "java-warden"


def edition_name():
    import edition

    return "bundle" if edition.PROTECTED else "public"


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
    "kimi": ("Kimi Code CLI", "kimi kimi-code", (), ".kimi-code", ".kimi-code"),
    "zcode": ("ZCode", "zcode", ("ZCode",), ".zcode", ".zcode"),
    "opencode": (
        "OpenCode",
        "opencode",
        ("OpenCode",),
        ".opencode",
        ".config/opencode",
    ),
    "gemini": ("Gemini CLI", "gemini", (), ".gemini", ".gemini"),
    "cursor": (
        "Cursor / Grok Build",
        "cursor cursor-agent",
        ("Cursor", "Grok Build"),
        ".cursor",
        ".cursor",
    ),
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
        "antigravity agy",
        ("Antigravity", "Antigravity IDE"),
        ".agents",
        ".gemini/config",
    ),
    "grok": ("Grok Build Terminal", "grok", (), ".grok", ".grok"),
    "droid": ("Factory Droid", "droid", (), ".factory", ".factory"),
    "trae": ("TRAE IDE", "trae", ("Trae", "TRAE"), ".trae", ".trae"),
    "trae-cn": ("TRAE CN", "trae-cn", ("Trae CN", "TRAE CN"), ".trae", ".trae-cn"),
    "trae-cli": ("TraeCode CLI 2", "trae-cli traecli", (), ".trae", ".trae"),
    "qoder": ("Qoder CLI", "qodercli", (), ".qoder", ".qoder"),
    "qoder-cn": ("Qoder CN CLI", "qodercn", (), ".qoder", ".qoder-cn"),
    "qwen": ("Qwen Code", "qwen", (), ".qwen", ".qwen"),
    "codebuddy": (
        "WorkBuddy / CodeBuddy Code",
        "codebuddy cbc",
        (),
        ".codebuddy",
        ".codebuddy",
    ),
    "kilo": ("Kilo Code", "kilo", (), ".kilo", ".config/kilo"),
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
    "grok-build": "cursor",
    "cursor-agent": "cursor",
    "grok-cli": "grok",
    "factory": "droid",
    "factory-droid": "droid",
    "agy": "antigravity",
    "kiro-cli": "kiro",
    "devin-local": "devin",
    "trae-ide": "trae",
    "traecli": "trae-cli",
    "traecode": "trae-cli",
    "traecode-cli": "trae-cli",
    "qodercli": "qoder",
    "qodercn": "qoder-cn",
    "qoder-cli": "qoder",
    "qwen-code": "qwen",
    "workbuddy": "codebuddy",
    "workbuddy-code": "codebuddy",
    "codebuddy-code": "codebuddy",
    "cbc": "codebuddy",
    "kilo-code": "kilo",
    "kimi-cli": "kimi",
    "kimi-code": "kimi",
}
EXTENSIONS = {
    "kilocode.kilo-code": "kilo",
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
    "kimi": ("", ".kimi-code/config.toml"),
    "cursor": (".cursor/hooks.json", ".cursor/hooks.json"),
    "copilot": (".github/hooks/", ".copilot/hooks/"),
    "codex": (".codex/hooks.json", ".codex/hooks.json"),
    "claude": (".claude/settings.local.json", ".claude/settings.json"),
    "zcode": (".zcode/config.json", ".zcode/cli/config.json"),
    "gemini": (".gemini/settings.json", ".gemini/settings.json"),
    "opencode": (".opencode/plugins/", ".config/opencode/plugins/"),
    "kilo": (".kilo/plugin/", ".config/kilo/plugin/"),
    "droid": (".factory/hooks.json", ".factory/hooks.json"),
    "devin": (".devin/hooks.v1.json", ".config/devin/config.json"),
    "antigravity": (".agents/hooks.json", ".gemini/config/hooks.json"),
    "kiro": (".kiro/hooks/", ".kiro/hooks/"),
    "grok": (".grok/hooks/", ".grok/hooks/"),
    "trae": (".trae/hooks.json", ".trae/hooks.json"),
    "trae-cn": (".trae/hooks.json", ".trae-cn/hooks.json"),
    "trae-cli": (".trae/cli/hooks.json", ".trae/cli/hooks.json"),
    "qoder": (".qoder/settings.json", ".qoder/settings.json"),
    "qoder-cn": (".qoder/settings.json", ".qoder-cn/settings.json"),
    "qwen": (".qwen/settings.json", ".qwen/settings.json"),
    "codebuddy": (".codebuddy/settings.json", ".codebuddy/settings.json"),
}
INSTRUCTIONS = {
    "claude": "CLAUDE.md",
    "gemini": "GEMINI.md",
    "copilot": ".github/copilot-instructions.md",
}


PLUGINS = {"opencode", "kilo"}
# Two regional clients may use the same project configuration.
REGIONAL = {"qoder-cn": "qoder", "trae-cn": "trae"}
LIMITS = {"kimi": 1, "kiro": 1, "kilo": 1, "grok": 0}
NOTES = {
    "cursor": "Agents Window 支持继续检查，终端支持情况需单独确认",
    "grok": "终端仅记录检查状态，Stop 不支持强制续跑",
    "kiro": "CLI V3、IDE 1.x · 实验反馈，IDE 仅项目钩子",
    "kilo": "实验插件 · 支持常驻服务，单次 run 可能在检查前退出",
    "codebuddy": "v1.16+ · 实验钩子，需在 /hooks 审核",
    "opencode": "2.x · 依赖 experimental.idle",
    "kimi": "全局钩子 · 最多提示继续检查一次，非交互模式可能不触发 Stop",
    "trae-cli": "需要 2.x，并审核新安装的钩子",
    "gemini": "兼容维护 · 新项目优先 Antigravity",
}


def mode(name):
    if name not in HOOKS:
        return "guidance"
    return {
        "grok": "observe",
        "kilo": "post_idle",
        "kiro": "feedback",
        "cursor": "followup",
        "opencode": "pre_idle",
    }.get(name, "stop")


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
    agents = agents.strip().lower().replace("，", ",")
    explicit = agents != "auto"
    wanted = (
        {ALIASES.get(x, x) for x in (s.strip() for s in agents.split(",")) if x}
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
    if name in ("copilot", "grok", "kiro"):
        return rel + product + ".json"
    return rel + product + ".js" if name in PLUGINS else rel


def supported(user, name):
    return bool(skill_dir(name, user) or not user)


def capabilities(name, user):
    if not supported(user, name):
        return "仅项目规则"
    flags = ["Skill"] if skill_dir(name, user) else []
    if not user and (name in RULES or name in INSTRUCTIONS):
        flags.append("指令")
    if name in HOOKS and hook_file(name, user) and os.name != "nt":
        flags.append("插件" if name in PLUGINS else "Hooks")
    return " + ".join(flags)


def allowed(user, product):
    paths = {
        d + "/skills/" + product + "/SKILL.md"
        for n in SPECS
        if (d := skill_dir(n, user))
    }
    paths.add(".kimi/skills/" + product + "/SKILL.md")
    if user:
        paths.add(".kimi/config.toml")
    paths.add(".agents/skills/" + product + "/agents/openai.yaml")
    if not user:
        paths.update(
            ("AGENTS.md", "." + product + "/.gitignore", *INSTRUCTIONS.values())
        )
        paths.update(folder + product + ".md" for folder in RULES.values())
    paths.update(hook_file(n, user, product) for n in HOOKS if hook_file(n, user))
    return paths


def events(name):
    return {
        "copilot": ("sessionStart", "userPromptSubmitted", "agentStop"),
        "cursor": ("sessionStart", "beforeSubmitPrompt", "stop"),
        "gemini": ("SessionStart", "BeforeAgent", "AfterAgent"),
        "antigravity": ("SessionStart", "PreInvocation", "Stop"),
    }.get(name, ("SessionStart", "UserPromptSubmit", "Stop"))


def groups(name, command, user):
    result = {}
    for phase, event in zip(("start", "prompt", "stop"), events(name)):
        if not event:
            continue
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
            result[event] = {
                "command": shlex.join(args),
                "timeout": 30,
            }
            continue
        if name == "copilot":
            result[event] = {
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
        if name == "antigravity":
            result[event] = action
        elif name == "kiro":
            result[event] = {
                "name": PRODUCT + "-" + phase,
                "trigger": event,
                "action": {"type": "command", "command": shlex.join(args)},
                "timeout": 30,
            }
        else:
            result[event] = {"hooks": [action]}
    return result


def plugin(source, command, user, name="opencode"):
    return (
        (source / (name + ".js"))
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
    """Keep only host metadata. Never pass prompt text, transcripts or tool output to the agent."""
    if not isinstance(payload, dict):
        return {}
    p = payload
    if name == "kimi" and p.get("agent_id", "main") != "main":
        return {}
    if (
        p.get("agent_type") == "subagent"
        or p.get("parent_session_id")
        or p.get("is_subagent")
    ):
        return {}
    sid = (
        p.get("session_id")
        or p.get("sessionId")
        or p.get("conversationId")
        or p.get("conversation_id")
    )
    if (
        not isinstance(sid, str)
        or not sid
        or p.get("rootConversationId") not in (None, "", sid)
    ):
        return {}
    if phase == "stop":
        if (
            p.get("cancelled")
            or p.get("canceled")
            or p.get("interrupted")
            or p.get("error")
            or p.get("finish_reason")
            in ("cancelled", "error", "aborted", "length", "max_tokens")
            or p.get("status")
            in ("cancelled", "canceled", "error", "aborted", "failed", "interrupted")
            or p.get("terminationReason")
            not in (None, "NO_TOOL_CALL", "TERMINAL_STEP_TYPE")
            or p.get("fullyIdle") is False
            or p.get("background_tasks")
        ):
            return {}
        if name == "cursor" and (
            p.get("status") != "completed" or p.get("loop_count", 0) >= 3
        ):
            return {}
    if name == "antigravity" and phase == "prompt" and p.get("invocationNum") != 0:
        return {}
    cwd = p.get("cwd") or p.get("workspaceRoot") or p.get("working_directory")
    roots = p.get("workspace_roots") or p.get("workspacePaths")
    if not cwd and isinstance(roots, list) and len(roots) == 1:
        cwd = roots[0]
    if not cwd and name in ("devin", "kiro", "droid"):
        cwd = str(Path.cwd())
    actual = p.get("hook_event_name") or p.get("hookEventName")
    expected = {"start": "SessionStart", "prompt": "UserPromptSubmit", "stop": "Stop"}[
        phase
    ]
    native = events(name)[("start", "prompt", "stop").index(phase)]
    if actual and actual not in (expected, native, expected[:1].lower() + expected[1:]):
        return {}
    payload = {
        "session_id": sid,
        "cwd": cwd,
        "hook_event_name": expected
        if actual or name in ("cursor", "copilot", "antigravity", "kiro", "devin")
        else None,
        "task_id": p.get("task_id")
        or p.get("turn_id")
        or p.get("prompt_id")
        or p.get("generation_id"),
        "stop_hook_active": bool(
            p.get("stop_hook_active")
            or p.get("continuationActive")
            or p.get("loop_count")
        ),
    }
    if name == "kimi":
        # UserPromptSubmit.prompt_id and Stop.turn_id are different namespaces.
        payload["task_id"] = None
    if phase in ("start", "prompt"):
        payload["prompt"] = (
            p.get("prompt") or p.get("lastUserInput") or p.get("userPrompt") or ""
        )
    return payload


def respond(name, output):
    reason = output.get("reason") if output.get("decision") == "block" else None
    context = output.get("hookSpecificOutput", {}).get("additionalContext")
    if name in ("kimi", "qoder", "qoder-cn") and reason:
        print(reason, file=sys.stderr)
        return 2
    if name in ("kimi", "kiro") and not reason:
        if context:
            print(context)
        return 0
    if name == "copilot" and context:
        output = {"additionalContext": context}
    elif name == "cursor" and output:
        output = (
            {"followup_message": reason} if reason else {"additional_context": context}
        )
    elif name == "gemini" and reason:
        output = {"decision": "deny", "reason": reason}
    elif name == "codebuddy" and reason:
        output = {"continue": False, "reason": reason}
    elif name == "antigravity":
        if context:
            output = {"injectSteps": [{"systemMessage": {"systemMessage": context}}]}
        elif reason:
            output = {"decision": "continue", "reason": reason}
    elif name == "grok":
        return 0
    print(json.dumps(output, ensure_ascii=False))
    return 0
