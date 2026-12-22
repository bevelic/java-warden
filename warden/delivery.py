"""Bounded delivery checks. Hooks never start builds or echo untrusted inputs."""

import time
from pathlib import Path

import adapters
import clients
import engine
import workspace as ws

GUIDANCE = "Java 开发按项目 java-warden 指引执行。交付前自检、修复并复验最终改动。只读问题不改代码。"
REASONS = {
    "missing": "当前工作区有开发改动尚未验证。",
    "repair": "当前工作区有开发改动未通过检查，请先修复本次引入的问题。",
    "incomplete": "当前工作区有开发改动缺少有效证据。核对实际测试、跳过项和构建入口，不重复失败命令。",
}
ADVICE = (
    "仅在原任务范围内按 java-warden 执行最小验证，修改后复验最终代码。"
    "只读、已取消、未授权或缺少环境时停止，说明无法验证的范围，不能声称通过。"
)
EVENTS = {"start": "SessionStart", "prompt": "UserPromptSubmit", "stop": "Stop"}


def _observe(root, user, client, phase, session, diagnostic, output):
    path = "observed-" + client + ".json"
    record = engine.load(root, path)
    fingerprint = adapters.evidence_id(root, user)
    if record.get("fingerprint") != fingerprint:
        record = {"fingerprint": fingerprint}
    event = EVENTS[phase]
    record[event] = int(time.time())
    if phase == "start":
        record["start_sid"] = session
    elif phase == "stop":
        if diagnostic.get("started"):
            record["paired"] = True
        if output.get("decision") == "block":
            record["blocked"] = True
    # Only the latest matching task, never retain a prior task's successful verdict.
    for key in ("delivery", "requests", "snapshot", "progress", "continued"):
        record.pop(key, None)
    record.update({k: v for k, v in diagnostic.items() if k != "started"})
    engine.save(root, path, record)
    if user and phase == "stop" and diagnostic.get("started"):
        engine.save(Path.home().resolve(), path, record)


def _reason(last, key):
    if not engine.recent(last, key):
        return "missing"
    decision = last.get("decision")
    if decision == "checked":
        return "checked"
    if decision == "incomplete":
        return "unavailable" if last.get("external") else "incomplete"
    return "repair" if decision == "repair" else "missing"


def hook(root, event, client, payload, user=False):
    if (
        root in (Path.home().resolve(), Path(root.anchor))
        or not isinstance(payload, dict)
        or not payload.get("session_id")
        or payload.get("background_tasks")
    ):
        return {}
    cwd = payload.get("cwd")
    if cwd and (
        not isinstance(cwd, str)
        or not Path(cwd).is_absolute()
        or not Path(cwd).resolve().is_relative_to(root)
    ):
        return {}
    trusted_shape = bool(cwd and payload.get("hook_event_name") == EVENTS[event])
    sid = ws.identity([client, payload["session_id"]])
    filename = "session-" + sid + ".json"
    state = engine.load(root, filename)
    # Synthetic continuation prompts must not reset either the baseline or budget.
    active = payload.get("stop_hook_active")
    if event == "prompt" and (
        active or any(payload.get("prompt") == r + ADVICE for r in REASONS.values())
    ):
        return {}
    task = ws.identity(payload["task_id"]) if payload.get("task_id") else None
    if event == "stop" and (
        not state
        or (task and state.get("task") and task != state["task"] and not active)
    ):
        return {}
    key, base, files, errors, _ = engine.snapshot(root)
    relevant = {f: v for f, v in files.items() if ws.kind(f) not in ("docs", "other")}
    delta = ws.identity([base, relevant, errors])
    output = {}
    if event in ("start", "prompt"):
        if event == "prompt" and task and task == state.get("task"):
            return {}
        # A session may span many independent user requests.
        state = {
            "initial": delta,
            "task": task,
            "requests": 0,
            "seen": [],
            "started": trusted_shape
            if event == "start"
            else state.get("started", False),
        }
        diagnostic = {"delivery": "pending"}
        if (
            event == "start"
            and client != "kimi"
            or event == "prompt"
            and client == "kimi"
        ):
            output = {
                "hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": GUIDANCE,
                }
            }
    else:
        reason = _reason(engine.load(root, "last.json"), key)
        requests = state.get("requests", 0)
        seen = state.setdefault("seen", [])
        token = ws.identity([delta, reason])
        if not relevant and not errors or state["initial"] == delta:
            status = "unchanged"
        elif reason == "checked":
            status = "checked"
            state["initial"] = delta
        elif reason == "unavailable":
            status = "unavailable"
        elif client == "grok":
            status = "observe"
        elif token in seen or (active and not requests):
            status = "stalled"
        elif requests >= clients.LIMITS.get(client, 3):
            status = "limit"
        else:
            status = "requested"
            state["requests"] = requests + 1
            seen.append(token)
            output = {"decision": "block", "reason": REASONS[reason] + ADVICE}
        diagnostic = {
            "delivery": status,
            "snapshot": key[:12],
            "requests": state.get("requests", 0),
            "progress": reason,
            "continued": bool(active and requests),
            "started": state.get("started", False),
        }
    engine.save(root, filename, state)
    if trusted_shape:
        _observe(root, user, client, event, sid, diagnostic, output)
    return output


def assess_delivery(result, project):
    """Describe the evidence for this checkout, not a product-wide certification."""
    current = engine.load(project, "last.json") if project else {}
    key = engine.snapshot(project)[0] if current else None
    fresh = bool(key and engine.recent(current, key))
    result["verification"] = (
        current.get("decision") if fresh else ("expired" if current else "none")
    )
    levels = {}
    for name in result.get("agents", []):
        observed = result.get("hook_events", {}).get(name, {})
        level = 1 if result.get("status") == "installed" else 0
        if level and fresh:
            level = 2
        if level and observed.get("paired") and observed.get("continued"):
            level = 3
            if (
                fresh
                and observed.get("delivery") == "checked"
                and observed.get("snapshot") == key[:12]
                and current.get("decision") == "checked"
            ):
                level = 4
        levels[name] = level
    result["levels"] = levels
