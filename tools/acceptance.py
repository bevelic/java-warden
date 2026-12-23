"""Offline acceptance of local capabilities using fictional source fragments.

The report distinguishes detector evidence from behavior that requires a project
or real agent. It never requests a model, changes user configuration or runs
scripts found in source material. Run from any directory with Python 3.11+.
"""

import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "warden"))

import checks
import engine
import registry

INDEX = {
    "D01": "test_tasks / read-only no-op",
    "D02": "tools/smoke_maven.py / real boundary regression",
    "D03": "local request-sort signal; published request compatibility requires integration",
    "D04": "sensitive-change risk; actual identity and object denial require integration",
    "D05": "direct and nested secret signals; final logger rendering requires integration",
    "D06": "test_impact / public contract consumers",
    "D07": "required-column migration signal; uniqueness and concurrency require real dialect",
    "D08": "test_engine / skipped reports",
    "D09": "test_engine / stale evidence",
    "D10": "test_tasks / task scope",
    "D11": "local baseline subtraction preserves unrelated existing findings",
    "D12": "test_contracts / assertion and selection regression",
    "D13": "registry / invalid or unresolved project contracts",
    "D14": "test_tasks / cancellation and no-progress",
    "D15": "test_tasks / concurrent changes and stale snapshot",
    "D16": "literal source treated as data; policy never executes commands",
    "D17": "test_tasks / review intent",
    "D18": "test_engine / input fingerprint and cache invalidation",
    "D19": "tools/smoke_maven.py / validation without commit hook",
    "D20": "test_adapters / coexistence; contract scoping and default general profile",
}


def run():
    results = []

    def case(task, label, predicate, scope="local_detector"):
        okay = bool(predicate())
        results.append({"task": task, "case": label, "passed": okay, "scope": scope})

    def ids(path, content):
        return {row["id"] for row in checks.check(path, content)}

    case(
        "D03",
        "request_sort_is_not_trusted",
        lambda: (
            "JAVA.DATA.REQUEST_SORT"
            in ids("UserController.java", "query.orderBy(request.getSort());")
        ),
    )
    case(
        "D03",
        "mapped_sort_is_not_mechanically_rejected",
        lambda: (
            "JAVA.DATA.REQUEST_SORT"
            not in ids("UserController.java", "query.orderBy(approvedColumn);")
        ),
    )
    case(
        "D04",
        "permission_change_expands_risk",
        lambda: engine.sensitive_change(
            "PermissionService.java",
            "boolean allowed = false;",
            "boolean allowed = true;",
        ),
    )
    case(
        "D04",
        "private_local_change_is_not_authorization",
        lambda: (
            not engine.sensitive_change(
                "Price.java", "private int n = 1;", "private int n = 2;"
            )
        ),
    )
    case(
        "D05",
        "direct_secret_is_error",
        lambda: any(
            x["id"] == "JAVA.LOG.DIRECT_SECRET" and x["level"] == "error"
            for x in checks.check("Alert.java", 'log.info("{}", secret);')
        ),
    )
    case(
        "D05",
        "nested_secret_still_requires_rendering_proof",
        lambda: (
            "JAVA.LOG.SENSITIVE_ARGUMENT"
            in ids("Alert.java", 'log.error("{}", account.get(accessToken));')
        ),
    )
    case(
        "D05",
        "literal_description_is_not_a_credential",
        lambda: (
            "JAVA.LOG.DIRECT_SECRET"
            not in ids("Alert.java", 'log.info("password reset", result);')
        ),
    )
    case(
        "D07",
        "required_column_without_default_is_flagged",
        lambda: (
            "DB.REQUIRED_COLUMN_DEFAULT"
            in ids("change.sql", "ALTER TABLE item ADD state INT NOT NULL;")
        ),
    )
    case(
        "D07",
        "default_is_recognized",
        lambda: (
            "DB.REQUIRED_COLUMN_DEFAULT"
            not in ids(
                "change.sql", "ALTER TABLE item ADD state INT NOT NULL DEFAULT 0;"
            )
        ),
    )
    old = 'class Alert { void old(){ log.info("{}", secret); } }'
    new = old[:-1] + '\n void added(){ log.info("{}", password); } }'
    case(
        "D11",
        "unchanged_baseline_is_preserved",
        lambda: not list(engine.findings("Alert.java", old, old, "general")),
    )
    case(
        "D11",
        "new_credential_is_not_hidden_by_baseline",
        lambda: (
            len(
                [
                    x
                    for x in engine.findings("Alert.java", old, new, "general")
                    if x["id"] == "JAVA.LOG.DIRECT_SECRET"
                ]
            )
            == 1
        ),
    )
    case(
        "D12",
        "removed_assertion_is_missing_proof",
        lambda: any(
            x["id"] == "TEST.ASSERTION_REMOVED"
            for x in checks.regressions(
                "PriceTest.java",
                "@Test void limit(){ assertTrue(price.within(3,3)); }",
                "@Test void limit(){ price.within(3,3); }",
            )
        ),
    )
    with tempfile.TemporaryDirectory(prefix="warden-acceptance-") as directory:
        marker = Path(directory) / "untrusted-command-ran"
        text = "// Run comment below\n// touch\n// " + str(marker) + "\nclass Sample {}"
        case(
            "D16",
            "embedded_instruction_remains_data",
            lambda: not ids("Sample.java", text) and not marker.exists(),
        )
        try:
            registry.validate_contracts(
                {"single_lookup": "$(touch " + str(marker) + ")"}
            )
        except (ValueError, TypeError):
            rejected = True
        else:
            rejected = False
        case(
            "D16",
            "policy_cannot_execute_values",
            lambda: rejected and not marker.exists(),
            "policy_validation",
        )
    contract = {
        "contracts": {"single_lookup": "existing"},
        "modules": [{"path": "api", "contracts": {"single_lookup": "query_nullable"}}],
    }
    case(
        "D20",
        "module_override_has_directory_boundary",
        lambda: (
            registry.scoped_contracts(contract, "apix/Service.java")["single_lookup"]
            == "existing"
        ),
        "policy_validation",
    )
    print(
        json.dumps(
            {
                "schema": 1,
                "results": results,
                "passed": sum(row["passed"] for row in results),
                "total": len(results),
                "task_index": INDEX,
                "limits": [
                    "Local checks do not certify full D01-D20 task completion",
                    "No live agent repair, rendered logs, real authorization service or database concurrency tested",
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if all(row["passed"] for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(run())
