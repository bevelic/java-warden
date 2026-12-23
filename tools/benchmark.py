"""Opt-in local performance and concurrency acceptance in disposable Git projects.

Run from a source checkout. No user configuration, remote repository, model or JVM
is used. Defaults run 1,000 mixed hook events with eight processes and thirty
packaged CLI runs for each 0/1/20/100/250-file change set. JSONL goes to stdout.
"""

import argparse
import concurrent.futures
import json
import math
import multiprocessing
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def emit(**record):
    print(json.dumps(record, ensure_ascii=False), flush=True)


def command(args, root, env, *, timeout=120):
    process = subprocess.run(
        args,
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    if process.returncode:
        raise RuntimeError(
            f"{Path(args[0]).name} exited {process.returncode}: "
            + process.stderr[-500:]
        )
    return process


def seed(root, env, files):
    root.mkdir()
    (root / "pom.xml").write_text("<project/>")
    source = root / "src/main/java/example"
    source.mkdir(parents=True)
    for number in range(files):
        (source / f"Price{number}.java").write_text(
            f"package example; class Price{number} {{ int amount = 0; }}\n"
        )
    git = [
        "git",
        "-c",
        "user.name=Sample",
        "-c",
        "user.email=sample@example.org",
        "-c",
        "commit.gpgSign=false",
    ]
    for arguments in (
        ["init", "-q"],
        ["add", "."],
        ["commit", "-qm", "benchmark baseline"],
    ):
        command([*git, *arguments], root, env)


def initialize(runtime, root, state):
    sys.path.insert(0, runtime)
    os.environ["XDG_STATE_HOME"] = state
    os.environ["GIT_CONFIG_GLOBAL"] = os.devnull
    os.environ["GIT_CONFIG_NOSYSTEM"] = "1"
    global PROJECT
    PROJECT = Path(root).resolve()


def events(job):
    """Each worker serializes its own session while competing for shared state."""
    import delivery
    import engine
    import workspace

    number, count = job
    session = f"benchmark-{number:08d}"
    sid = workspace.identity(["codex", session])
    filename = f"session-{sid}.json"
    confirmations = []
    task_files = []
    current = f"{session}-start"
    local = None
    for index in range(count):
        phase = "start" if index == 0 else ("prompt" if index % 2 else "stop")
        if phase == "prompt":
            current = f"{session}-task-{index}"
        payload = {
            "cwd": str(PROJECT),
            "session_id": session,
            "task_id": current,
            "hook_event_name": delivery.EVENTS[phase],
        }
        if phase == "prompt":
            payload["prompt"] = "只读解释现有代码，不要修改文件。"
        answer = delivery.hook(PROJECT, phase, "codex", payload)
        state = engine.load(PROJECT, filename)
        if not state:
            raise AssertionError(f"session {number}, event {index}: missing state")
        if state.get("task") != workspace.identity(current):
            raise AssertionError(f"session {number}, event {index}: task mismatch")
        if not state.get("started"):
            raise AssertionError(
                f"session {number}, event {index}: start acknowledgement lost"
            )
        if answer.get("decision") == "block":
            raise AssertionError(
                f"session {number}, event {index}: unexpected continuation"
            )
        if state.get("task_id"):
            if phase == "stop" and state["task_id"] != local:
                raise AssertionError(
                    f"session {number}, event {index}: stop replaced task"
                )
            local = state["task_id"]
            task = engine.load(PROJECT, f"task-{local}.json")
            if task.get("id") != local:
                raise AssertionError(
                    f"session {number}, event {index}: missing task receipt"
                )
            if local not in task_files:
                task_files.append(local)
        confirmations.append(index)
    return {
        "session": sid,
        "events": len(confirmations),
        "confirmed": len(set(confirmations)),
        "task": workspace.identity(current),
        "task_files": task_files,
    }


def concurrency(root, env, total, workers):
    seed(root, env, 1)
    # Five interleaved event types per session, including two distinct user tasks.
    lengths = [5] * (total // 5) + ([total % 5] if total % 5 else [])
    started = time.monotonic()
    rows, errors = [], []
    context = multiprocessing.get_context("spawn")
    with concurrent.futures.ProcessPoolExecutor(
        max_workers=workers,
        mp_context=context,
        initializer=initialize,
        initargs=(str(ROOT / "warden"), str(root), env["XDG_STATE_HOME"]),
    ) as pool:
        jobs = {pool.submit(events, (n, length)): n for n, length in enumerate(lengths)}
        for future in concurrent.futures.as_completed(jobs):
            try:
                rows.append(future.result())
            except (
                AssertionError,
                OSError,
                ValueError,
                RuntimeError,
                TimeoutError,
            ) as error:
                errors.append(
                    {
                        "session": jobs[future],
                        "type": type(error).__name__,
                        "error": str(error)[:300],
                    }
                )
    initialize(str(ROOT / "warden"), str(root), env["XDG_STATE_HOME"])
    import engine

    verified, missing, owners = 0, [], {}
    for row in rows:
        state = engine.load(root, "session-" + row["session"] + ".json")
        if state.get("task") != row["task"]:
            missing.append(row["session"])
        else:
            verified += 1
        for tid in row["task_files"]:
            if tid in owners and owners[tid] != row["session"]:
                missing.append("shared-task-" + tid)
            owners[tid] = row["session"]
            if engine.load(root, "task-" + tid + ".json").get("id") != tid:
                missing.append("missing-task-" + tid)
    result = {
        "case": "parallel",
        "events": total,
        "workers": workers,
        "sessions": len(lengths),
        "confirmed_events": sum(r["confirmed"] for r in rows),
        "verified_sessions": verified,
        "persisted_tasks": len(owners),
        "errors": errors,
        "missing_or_crossed": missing,
        "elapsed_ms": round(1000 * (time.monotonic() - started)),
    }
    emit(**result)
    return (
        not errors
        and not missing
        and verified == len(lengths)
        and result["confirmed_events"] == total
    )


def percentile(values, fraction):
    return sorted(values)[max(0, math.ceil(len(values) * fraction) - 1)]


def performance(root, env, output, repeats, counts, limit, baseline):
    seed(root, env, max(counts))
    package = output / "benchmark.pyz"
    command([sys.executable, str(ROOT / "tools/package.py"), str(package)], ROOT, env)
    passed = True
    prior = {}
    if baseline:
        for line in baseline.read_text().splitlines():
            row = json.loads(line)
            if row.get("case") == "plan" or (
                row.get("case") == "timing" and row.get("op") == "plan"
            ):
                prior[row["files"]] = row["median_ms"]
    for count in sorted(set(counts)):
        for number in range(max(counts)):
            amount = int(number < count)
            (root / f"src/main/java/example/Price{number}.java").write_text(
                f"package example; class Price{number} {{ int amount = {amount}; }}\n"
            )
        times, size = [], 0
        for _ in range(repeats):
            started = time.monotonic()
            process = command(
                [
                    sys.executable,
                    "-I",
                    str(package),
                    "plan",
                    "--focus",
                    "java",
                    "--json",
                ],
                root,
                env,
            )
            times.append(round(1000 * (time.monotonic() - started), 3))
            value = json.loads(process.stdout)
            if value.get("decision") != "plan":
                raise AssertionError("packaged CLI did not produce a plan")
            size = len(process.stdout.encode())
        median = round(statistics.median(times), 3)
        budget = (
            limit
            if count == 250
            else prior.get(1, math.inf) * 1.1
            if count == 1
            else None
        )
        accepted = median <= budget if budget is not None else None
        passed = passed and accepted is not False
        emit(
            case="plan",
            files=count,
            repeats=repeats,
            median_ms=median,
            p95_ms=percentile(times, 0.95),
            min_ms=min(times),
            max_ms=max(times),
            times_ms=times,
            output_bytes=size,
            budget_ms=budget if budget is not None and math.isfinite(budget) else None,
            accepted=accepted if budget is not None and math.isfinite(budget) else None,
        )
    return passed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--events", type=int, default=1000)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--repeats", type=int, default=30)
    parser.add_argument("--counts", type=int, nargs="+", default=[0, 1, 20, 100, 250])
    parser.add_argument(
        "--max-250-ms",
        type=float,
        default=1000,
        help="250-file median acceptance budget",
    )
    parser.add_argument(
        "--baseline",
        type=Path,
        help="Prior JSONL; 1-file median may regress at most 10 percent",
    )
    parser.add_argument("--skip-concurrency", action="store_true")
    parser.add_argument("--skip-performance", action="store_true")
    options = parser.parse_args()
    if (
        min(options.events, options.workers, options.repeats, options.max_250_ms) < 1
        or min(options.counts) < 0
    ):
        parser.error(
            "events, workers and repeats must be positive and counts non-negative"
        )
    if max(options.counts) > 10000 or options.workers > 64:
        parser.error("counts must not exceed 10000 and workers must not exceed 64")
    with tempfile.TemporaryDirectory(prefix="warden-benchmark-") as folder:
        base = Path(folder).resolve()
        env = dict(
            os.environ,
            XDG_STATE_HOME=str(base / "state"),
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
        )
        okay = True
        if not options.skip_concurrency:
            okay = concurrency(base / "parallel", env, options.events, options.workers)
        if not options.skip_performance:
            okay = (
                performance(
                    base / "performance",
                    env,
                    base,
                    options.repeats,
                    options.counts,
                    options.max_250_ms,
                    options.baseline,
                )
                and okay
            )
        return 0 if okay else 1


if __name__ == "__main__":
    raise SystemExit(main())
