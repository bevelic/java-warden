"""Regression cases for consumer compilation and task-local Gradle refresh."""

import tempfile
import unittest
from pathlib import Path

import builds


class Impact(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()

    def put(self, path, body):
        p = self.root / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body)
        return p

    def test_signature_change_but_not_body_or_comment(self):
        old = "public class Price { public boolean within(int v) { return v < 3; } }"
        self.assertTrue(
            builds.public_change(
                "Price.java", old, old.replace("within(", "inclusive(")
            )
        )
        self.assertFalse(
            builds.public_change("Price.java", old, old.replace("< 3", "<= 3"))
        )
        self.assertFalse(
            builds.public_change("Price.java", old, old + "// public int other();")
        )
        self.assertFalse(
            builds.public_change(
                "PriceTest.java", "class PriceTest {}", "class PriceTest {}"
            )
        )
        self.assertFalse(builds.public_change("src/test/java/Price.java", old, ""))
        self.assertTrue(
            builds.public_change(
                "Store.java",
                "public interface Store { int save(String s); }",
                "public interface Store { int save(long s); }",
            )
        )

    def test_inlined_constant_change_requires_recompile(self):
        for first, second in [("1", "2"), ('"before"', '"after"')]:
            old = (
                "public class Policy { public static final Object VALUE = "
                + first
                + "; }"
            )
            self.assertTrue(
                builds.public_change("Policy.java", old, old.replace(first, second))
            )

    def test_default_interface_signature_ignores_method_body(self):
        old = "interface Policy { default int value() { return 3; } }"
        self.assertFalse(
            builds.public_change(
                "Policy.java", old, old.replace("return 3", "return 4")
            )
        )
        self.assertTrue(
            builds.public_change("Policy.java", old, old.replace("value()", "limit()"))
        )

    def test_public_plan_compiles_all_consumers_without_global_test_filter(self):
        self.put("pom.xml", "<project/>")
        self.put("core/pom.xml", "<project/>")
        self.put("core/src/test/java/a/PriceTest.java", "package a; class PriceTest{}")
        path = "core/src/main/java/a/Price.java"
        plan = builds.build_plan(self.root, [path], False, public=(path,))
        self.assertTrue(plan["isolate"])
        self.assertEqual(plan["required"], ["PriceTest"])
        self.assertNotIn("-pl", plan["command"])
        self.assertFalse(any(a.startswith("-Dtest=") for a in plan["command"]))
        self.assertEqual(plan["command"][-1], "test")

    def test_isolation_ignores_stale_outputs_and_preserves_user_artifact(self):
        self.put("pom.xml", "<project/>")
        output = self.put("billing/target/classes/old.class", "unchanged")
        self.put(
            "mvnw",
            """#!/usr/bin/env python3
from pathlib import Path
assert not Path('billing/target').exists()
p=Path('core/target/surefire-reports/TEST-a.PriceTest.xml')
p.parent.mkdir(parents=True)
p.write_text('<testsuite><testcase classname="a.PriceTest" name="edge"/></testsuite>')
""",
        ).chmod(0o700)
        plan = {
            "command": ["./mvnw"],
            "required": ["PriceTest"],
            "origins": {"PriceTest": [["core", "a.PriceTest"]]},
            "engine": "maven",
            "isolate": True,
        }
        result = builds.execute(self.root, plan, 10)
        self.assertTrue(result["isolated"])
        self.assertEqual(result["passed"], 1)
        self.assertFalse(result["problems"])
        self.assertEqual(output.read_text(), "unchanged")
        self.assertFalse((self.root / "core/target").exists())

    def test_symlink_is_not_copied_into_isolated_execution(self):
        self.put("linked/pom.xml", "<project/>")
        (self.root / "link").symlink_to(self.root / "linked", target_is_directory=True)
        result = builds.execute(self.root, {"command": ["false"], "isolate": True}, 3)
        self.assertFalse(result["isolated"])
        self.assertTrue(result["problems"])

    def test_gradle_selects_module_and_qualified_class(self):
        self.put("settings.gradle", 'include("core", "billing")')
        self.put("core/src/test/java/a/PriceTest.java", "package a; class PriceTest{}")
        self.put(
            "billing/src/test/java/b/PriceTest.java", "package b; class PriceTest{}"
        )
        plan = builds.build_plan(self.root, ["core/src/main/java/a/Price.java"], False)
        self.assertIn(":core:test", plan["command"])
        self.assertIn("a.PriceTest", plan["command"])
        self.assertNotIn("b.PriceTest", plan["command"])

    def test_gradle_refresh_reruns_tests_not_compilation(self):
        self.put("build/test-results/test/TEST-a.PriceTest.xml", "<testsuite/>")
        plan = {"command": ["gradle", "--console=plain", "check"], "origins": {}}
        args = builds._gradle_refresh(self.root, plan, plan["command"])
        self.assertEqual(args[-2:], [":test", "--rerun"])
        self.assertNotIn("--rerun-tasks", args)

    def test_gradle_up_to_date_is_retried_once_and_no_source_is_not(self):
        wrapper = self.put(
            "gradlew",
            """#!/usr/bin/env python3
import sys
from pathlib import Path
counter=Path('counter')
counter.write_text(counter.read_text()+'x' if counter.exists() else 'x')
if '--rerun' in sys.argv:
 p=Path('build/test-results/test/TEST-a.PriceTest.xml');p.parent.mkdir(parents=True,exist_ok=True)
 p.write_text('<testsuite><testcase classname="a.PriceTest" name="edge"/></testsuite>')
else:
 print('> Task :processTestResources NO-SOURCE')
 print('> Task :test UP-TO-DATE')
""",
        )
        wrapper.chmod(0o700)
        plan = {
            "command": ["./gradlew", "test"],
            "required": ["PriceTest"],
            "engine": "gradle",
            "origins": {"PriceTest": [[".", "a.PriceTest"]]},
        }
        result = builds.execute(self.root, plan, 10)
        self.assertTrue(result["retried"])
        self.assertFalse(result["problems"])
        self.assertEqual((self.root / "counter").read_text(), "xx")
        wrapper.write_text('#!/bin/sh\necho "> Task :test NO-SOURCE"\n')
        result = builds.execute(self.root, plan, 10)
        self.assertNotIn("retried", result)
        self.assertIn("目标任务没有可执行测试源", result["problems"])
