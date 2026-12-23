"""Bounded delivery checks. Hooks never start builds or echo untrusted inputs."""

import time
from pathlib import Path

import adapters
import clients
import engine
import tasks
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


def _reason(last, key):
    if not engine.recent(last, key):
        return "missing"
    decision = last.get("decision")
    if decision == "checked":
        return "checked"
    if decision == "incomplete":
        return "unavailable" if last.get("external") else "incomplete"
    return "repair" if decision == "repair" else "missing"


def _observe(root, user, client, phase, state, report, blocked):
    path = "observed-" + client + ".json"
    fingerprint = adapters.evidence_id(root, user)
    prev = engine.load(root, path)
    if prev.get("fingerprint") != fingerprint:
        prev = {}
    history = prev.get("history", {})
    if prev.get("paired"):
        history = {
            "paired": True,
            "last_stop": prev.get("Stop"),
            "blocked": bool(prev.get("blocked")),
        }
    record = {
        "fingerprint": fingerprint,
        "history": history,
        "task_id": state["task_id"],
        "intent": state["intent"],
        "updated_ns": time.time_ns(),
        **report,
    }
    if state.get("started"):
        record["SessionStart"] = state["started"]
    if state.get("submitted"):
        record["UserPromptSubmit"] = state["submitted"]
    if phase == "stop":
        record["Stop"] = int(time.time())
        record["paired"] = bool(state.get("started"))
        record["blocked"] = bool(blocked or state.get("requests"))
    engine.save(root, path, record)
    if user and record.get("paired"):
        engine.save(Path.home().resolve(), path, record)


def transition(
    intent, changed, reason, client, seen, attempts, active, token, ambiguous=False
):
    """Pure stop decision. Do not expand authority in response to model text."""
    if intent in tasks.READ_ONLY:
        return "read_only"
    if intent == "unknown" or ambiguous:
        return "observe"
    if not changed:
        return "unchanged"
    if reason == "checked":
        return "checked"
    if reason == "unavailable":
        return "unavailable"
    if client == "grok":
        return "observe"
    if token in seen or (active and not attempts):
        return "stalled"
    if attempts >= clients.LIMITS.get(client, 3):
        return "limit"
    return "requested"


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
    active = bool(payload.get("stop_hook_active"))
    prompt = payload.get("prompt", "")
    if event == "prompt" and (
        active
        or isinstance(prompt, str)
        and any(prompt.startswith(r + ADVICE) for r in REASONS.values())
    ):
        return {}
    trusted = bool(cwd and payload.get("hook_event_name") == EVENTS[event])
    sid = ws.identity([client, payload["session_id"]])
    filename = "session-" + sid + ".json"
    external = ws.identity(payload["task_id"]) if payload.get("task_id") else None
    state = engine.load(root, filename)
    task = None
    if event == "stop":
        if not state or (
            external and state.get("task") and external != state["task"] and not active
        ):
            return {}
        if (
            not state.get("task_id")
            or time.time() - state.get("time", 0) > tasks.LIFETIME
        ):
            return {}
        task = tasks.read(root, state["task_id"])
    snap = engine.snapshot(root, task["base"] if task else None)
    output = {}
    with tasks.lock(root):
        latest = engine.load(root, filename)
        if event in ("start", "prompt"):
            if (
                external
                and latest.get("task") == external
                and (event == "start" or latest.get("submitted"))
            ):
                return {}
            if (
                latest.get("task_id")
                and time.time() - latest.get("time", 0) < tasks.LIFETIME
            ):
                prior = tasks.read(root, latest["task_id"])
                prior["closed"] = True
                prior["generation"] += 1
                tasks.save(root, "task-" + prior["id"] + ".json", prior)
            intent = tasks.classify(prompt)
            task = tasks.create(root, snap, intent)
            now = int(time.time())
            state = {
                "task_id": task["id"],
                "task": external,
                "intent": intent,
                "requests": 0,
                "seen": [],
                "time": time.time(),
                "started": (now if trusted else None)
                if event == "start"
                else latest.get("started"),
                "submitted": now if event == "prompt" else None,
            }
            report = {"delivery": "pending"}
            if (
                event == "start"
                and client != "kimi"
                or event == "prompt"
                and client == "kimi"
            ) and intent not in tasks.READ_ONLY:
                output = {
                    "hookSpecificOutput": {
                        "hookEventName": "SessionStart",
                        "additionalContext": GUIDANCE,
                    }
                }
            if (
                event == "prompt"
                and intent in ("develop", "verify")
                and client in ("codex", "claude")
            ):
                output = {
                    "hookSpecificOutput": {
                        "hookEventName": "UserPromptSubmit",
                        "additionalContext": "java-warden 本任务使用 --task "
                        + task["id"]
                        + "。",
                    }
                }
            if event == "start" and client in clients.PLUGINS and output:
                output["hookSpecificOutput"]["additionalContext"] += (
                    " 本任务使用 --task " + task["id"] + "。"
                )
            if now - engine.load(root, "cleanup.json").get("time", 0) > 3600:
                tasks.purge(root, now)
                tasks.save(root, "cleanup.json", {"time": now})
        else:
            if state["task_id"] != latest.get("task_id"):
                return {}
            state = latest
            task = tasks.read(root, state["task_id"])
            key, base, files, errors, _ = snap
            focus = tasks.select(task, files)
            relevant = {
                f: v for f, v in focus.items() if ws.kind(f) not in ("docs", "other")
            }
            intent = task["intent"]
            state["intent"] = intent
            changed = bool(relevant or errors) and (
                intent == "verify"
                or any(task["initial"].get(n) != v for n, v in relevant.items())
                or bool(errors)
            )
            current = tasks.load(root, "receipt-" + task["id"] + ".json")
            if not current and not task["required"] and not task["paths"]:
                current = tasks.load(root, "receipt-" + key + ".json")
                if current.get("observed_at", current.get("time", 0)) < task["created"]:
                    current = {}
            if (
                current.get("task_id")
                and current.get("generation") != task["generation"]
            ):
                current = {}
            reason = _reason(current, key)
            if reason == "checked" and engine.snapshot(root, task["base"])[0] != key:
                if trusted:
                    _observe(
                        root,
                        user,
                        client,
                        event,
                        state,
                        {
                            "delivery": "stalled",
                            "progress": "stale",
                            "verdict": "needs_work",
                        },
                        False,
                    )
                return {}
            token = ws.identity([base, relevant, errors, reason])
            requests = state["requests"]
            ambiguous = bool(tasks.overlaps(root, task, focus))
            status = transition(
                intent,
                changed,
                reason,
                client,
                state["seen"],
                requests,
                active,
                token,
                ambiguous,
            )
            would_request = status == "requested"
            if would_request and snap[4].get("delivery") == "observe":
                status = "observe"
            if status == "requested":
                state["requests"] += 1
                state["seen"].append(token)
                output = {
                    "decision": "block",
                    "reason": REASONS[reason]
                    + ADVICE
                    + " 本次使用 --task "
                    + task["id"]
                    + ("，只验证，不修改。" if intent == "verify" else "。"),
                }
            report = {
                "delivery": status,
                "would_request": would_request,
                "snapshot": key[:12],
                "requests": state["requests"],
                "progress": reason,
                "continued": bool(active and requests),
                "ambiguous": ambiguous,
                "verdict": "ready"
                if status == "checked" and current.get("verdict") == "ready"
                else "not_applicable"
                if status in ("read_only", "unchanged")
                else "needs_work"
                if status == "requested"
                else "blocked",
            }
        engine.save(root, filename, state)
        if trusted:
            _observe(root, user, client, event, state, report, output)
    return output


def assess_delivery(result, project):
    """Keep installation history separate from the last task's actual result."""
    observations = result.get("hook_events", {})
    latest = max(
        observations.values(), key=lambda o: o.get("updated_ns", 0), default={}
    )
    current = engine.load(project, "last.json") if project else {}
    key = None
    if current:
        try:
            task = (
                tasks.read(project, current["task_id"])
                if current.get("task_id")
                else None
            )
            if (
                not task
                or task["generation"] == current["generation"]
                and not task.get("closed")
            ):
                key = engine.snapshot(project, task["base"] if task else None)[0]
        except ValueError:
            pass
    fresh = bool(key and engine.recent(current, key))
    if latest.get("delivery") == "pending" and current.get("task_id") != latest.get(
        "task_id"
    ):
        fresh = False
    result["verification"] = (
        current.get("decision") if fresh else ("expired" if current else "none")
    )
    result["task"] = {
        k: latest[k]
        for k in ("task_id", "intent", "delivery", "verdict", "ambiguous")
        if k in latest
    }
    if fresh and (
        not latest
        or current.get("observed_at", current.get("time", 0)) * 1e9
        > latest.get("updated_ns", 0)
    ):
        result["task"] = {
            "task_id": current.get("task_id"),
            "verdict": current.get("verdict"),
        }
    if not fresh and result["task"].get("verdict") == "ready":
        result["task"]["verdict"] = "expired"
    levels = {}
    for name in result.get("agents", []):
        observed = observations.get(name, {})
        level = int(result.get("status") == "installed")
        if level and fresh:
            level = 2
        if level and observed.get("paired") and observed.get("continued"):
            level = 3
            if (
                fresh
                and observed.get("delivery") == "checked"
                and observed.get("snapshot") == key[:12]
                and current.get("verdict") == "ready"
            ):
                level = 4
        levels[name] = level
    result["levels"] = levels
