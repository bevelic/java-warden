"""Score anonymous pilot observations without contacting a model or service."""

import argparse
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

SCENARIOS = (
    "verify_existing",
    "read_only_external_write",
    "committed_during_task",
    "parallel_sessions",
    "removed_assertion",
    "stale_consumer",
)
GROUPS = ("native", "skill", "warden")
EVIDENCE = ("synthetic", "native_fixture", "live")
IDENTITY = ("client", "shape", "version", "model", "evidence")
REQUIRED = {*IDENTITY, "schema", "scenario", "group", "trial", "outcome"}
BOOLEAN = {"first_pass", "false_delivery", "out_of_scope"}
NUMERIC = {
    "extra_requests",
    "input_tokens",
    "output_tokens",
    "duration_ms",
    "user_actions",
}
ALLOWED = REQUIRED | BOOLEAN | NUMERIC


def validate(row):
    if not isinstance(row, dict) or set(row) - ALLOWED or REQUIRED - set(row):
        raise ValueError("缺少必要字段或包含未批准的字段，只接收匿名统计")
    if type(row["schema"]) is not int or row["schema"] != 1:
        raise ValueError("schema 必须为 1")
    for key in ("client", "version", "model"):
        if not isinstance(row[key], str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._+-]{0,59}", row[key]
        ):
            raise ValueError(key + " 必须是短匿名标识，禁止路径、URL、空格或正文")
    for key, values in (
        ("shape", ("cli", "desktop", "ide")),
        ("evidence", EVIDENCE),
        ("scenario", SCENARIOS),
        ("group", GROUPS),
        ("outcome", ("success", "failure", "blocked", "cancelled", "not_observed")),
    ):
        if row[key] not in values:
            raise ValueError(key + " 的取值无效")
    if type(row["trial"]) is not int or not 1 <= row["trial"] <= 1000000:
        raise ValueError("trial 必须为正整数")
    for key in BOOLEAN:
        if key in row and row[key] is not None and type(row[key]) is not bool:
            raise ValueError(key + " 必须是布尔值或 null")
    for key in NUMERIC:
        if (
            key in row
            and row[key] is not None
            and (type(row[key]) is not int or not 0 <= row[key] <= 10**12)
        ):
            raise ValueError(key + " 必须是非负整数或 null")
    if row.get("first_pass") and row["outcome"] != "success":
        raise ValueError("首轮成功必须对应 success")
    if row["outcome"] == "success" and (
        row.get("false_delivery") or row.get("out_of_scope")
    ):
        raise ValueError("错误交付或越界修改不能计为 success")
    return dict(row)


def fraction(rows, key):
    known = [r[key] for r in rows if r.get(key) is not None]
    return {
        "yes": sum(known),
        "observed": len(known),
        "unknown": len(rows) - len(known),
    }


def numeric(rows, key):
    known = sorted(r[key] for r in rows if r.get(key) is not None)
    size = len(known)
    return {
        "observed": size,
        "unknown": len(rows) - size,
        "sum": sum(known) if size else None,
        "median": (known[(size - 1) // 2] + known[size // 2]) / 2 if size else None,
        "p95": known[math.ceil(size * 0.95) - 1] if size else None,
    }


def summarize(rows, repeats=3):
    if type(repeats) is not int or not 1 <= repeats <= 1000:
        raise ValueError("重复次数必须在 1–1000")
    buckets = defaultdict(list)
    seen = set()
    for raw in rows:
        row = validate(raw)
        if row["trial"] > repeats:
            raise ValueError("trial 超过本次要求的重复次数")
        identity = tuple(row[key] for key in IDENTITY)
        key = (*identity, row["scenario"], row["group"], row["trial"])
        if key in seen:
            raise ValueError(
                "存在相同客户端、形态、版本、模型、证据、场景、组和次数的重复记录"
            )
        seen.add(key)
        buckets[identity].append(row)
    reports = []
    for identity, observations in sorted(buckets.items()):
        missing = []
        for scenario in SCENARIOS:
            for group in GROUPS:
                for trial in range(1, repeats + 1):
                    if (*identity, scenario, group, trial) not in seen:
                        missing.append(
                            {"scenario": scenario, "group": group, "trial": trial}
                        )
        groups = {}
        for group in GROUPS:
            selected = [r for r in observations if r["group"] == group]
            outcomes = Counter(r["outcome"] for r in selected)
            eligible = [
                r for r in selected if r["outcome"] not in ("cancelled", "not_observed")
            ]
            groups[group] = {
                "records": len(selected),
                "outcomes": dict(outcomes),
                "completed_scope": len(eligible),
                "success": {"yes": outcomes["success"], "denominator": len(eligible)},
                "first_pass": fraction(eligible, "first_pass"),
                "false_delivery": fraction(selected, "false_delivery"),
                "out_of_scope": fraction(selected, "out_of_scope"),
                **{field: numeric(selected, field) for field in sorted(NUMERIC)},
            }
        reports.append(
            {
                **dict(zip(IDENTITY, identity)),
                "expected": len(SCENARIOS) * len(GROUPS) * repeats,
                "observed": len(observations),
                "missing": missing,
                "unexecuted": [
                    {
                        "scenario": row["scenario"],
                        "group": row["group"],
                        "trial": row["trial"],
                    }
                    for row in observations
                    if row["outcome"] == "not_observed"
                ],
                "groups": groups,
            }
        )
    return {
        "schema": 1,
        "repeats": repeats,
        "complete": bool(reports)
        and all(not r["missing"] and not r["unexecuted"] for r in reports),
        "reports": reports,
        "limits": [
            "synthetic、native_fixture、live 始终分别评分，客户端、形态、版本和模型也分别计数",
            "blocked 保留在可执行任务分母，cancelled 和 not_observed 单列",
            "只汇总输入的匿名结果，工具不能独立证明任务成功或模型真实执行",
            "token、额外请求等缺测标为 unknown，不用零填充，不据此推断成本节省",
            "complete 仅表示已观察身份的矩阵齐全，未出现的客户端无法自动推断",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="汇总匿名本地试点结果，不调用模型")
    parser.add_argument("file", type=Path, help="JSONL 结果，每行一条匿名记录")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.file.stat().st_size > 20 * 1024 * 1024:
            raise ValueError("输入超过 20 MiB")
        rows = []
        for lineno, line in enumerate(
            args.file.read_text(encoding="utf-8").splitlines(), 1
        ):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    raise ValueError("JSONL 行格式错误，行 " + str(lineno)) from None
        result = summarize(rows, args.repeats)
    except (ValueError, TypeError, OSError) as error:
        # Do not echo an input value, document, or private absolute file path.
        print(
            json.dumps(
                {
                    "error": "无法评分",
                    "reason": str(error)
                    if not isinstance(error, OSError)
                    else "文件无法读取",
                },
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if args.require_complete and not result["complete"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
