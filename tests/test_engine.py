import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import adapters
import builds
import checks
import engine

import warden


class Workflow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve() / "shop"
        self.root.mkdir()
        env = patch.dict(
            os.environ, {"XDG_STATE_HOME": str(self.root.parent / "state")}
        )
        env.start()
        self.addCleanup(env.stop)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.root, check=True)

    def add(self, name, data):
        p = self.root / name
        p.parent.mkdir(exist_ok=True, parents=True)
        p.write_text(data)
        return p

    def test_no_build_for_docs(self):
        self.add("docs/change.md", "doc")
        with patch.object(builds, "execute") as runner:
            self.assertEqual(engine.verify(self.root, True)[1], 0)
            runner.assert_not_called()

    def test_short_circuit_secret_no_echo(self):
        self.add("Main.java", 'logger.info("sensitive-fixture {}", password);')
        result, code = engine.verify(self.root, True)
        self.assertEqual(code, 1)
        self.assertNotIn("sensitive-fixture", json.dumps(result))
        self.assertEqual(result["decision"], "repair")

    def test_cache_and_input_change(self):
        self.add("pom.xml", "<project/>")
        java = self.add("Price.java", "class Price {}")
        with patch.object(
            builds, "execute", return_value={"passed": 1, "problems": []}
        ) as runner:
            self.assertEqual(engine.verify(self.root, True)[1], 0)
            self.assertTrue(engine.verify(self.root, True)[0]["cached"])
            java.write_text("class Price { int limit; }")
            self.assertEqual(engine.verify(self.root)[1], 2)
            engine.verify(self.root, True)
            self.assertEqual(runner.call_count, 2)

    def test_changed_during_execution(self):
        self.add("pom.xml", "<project/>")

        def interfere(*args):
            self.add("Changed.java", "class Changed {}")
            return {"passed": 1, "problems": []}

        with patch.object(builds, "execute", side_effect=interfere):
            self.assertEqual(engine.verify(self.root, True)[0]["decision"], "stale")

    def test_no_tests_and_flaky(self):
        for text in ["<skipped/>", "<flakyFailure/>", "<error/>", "<failure/>"]:
            xml = self.add(
                "test.xml",
                f'<testsuite><testcase classname="example.EdgeTest" name="edge">{text}</testcase></testsuite>',
            )
            self.assertTrue(builds.evaluate([xml], ["EdgeTest"], 0)["problems"])
        self.assertTrue(builds.evaluate([], [], 0)["problems"])

    def test_unrelated_passing_test(self):
        report = self.add(
            "test.xml",
            '<testsuite><testcase classname="OtherTest" name="other"/></testsuite>',
        )
        self.assertTrue(builds.evaluate([report], ["PriceTest"], 0)["problems"])

    def test_scope(self):
        self.add("pom.xml", "<project/>")
        self.add("src/test/java/app/PriceTest.java", "class PriceTest {}")
        plan = builds.build_plan(self.root, ["src/main/java/app/Price.java"], False)
        self.assertEqual(plan["required"], ["PriceTest"])
        self.assertEqual(plan["scope"], "focused")
        self.assertEqual(
            builds.build_plan(self.root, ["pom.xml"], False)["scope"], "project"
        )

    def test_prior_issue_not_new(self):
        old = "log.warn(secret);\nworker.printStackTrace();"
        self.assertFalse(list(engine.findings("A.java", old, "\n" + old, "general")))
        self.assertEqual(
            len(
                list(
                    engine.findings(
                        "A.java", old, old + "\nworker.printStackTrace();", "general"
                    )
                )
            ),
            1,
        )

    def test_hook_reentry(self):
        event = {"session_id": "abc", "prompt": "fix the price"}
        warden.hook(self.root, "start", "codex", event)
        self.assertEqual(warden.hook(self.root, "stop", "codex", event), {})
        self.add("Sample.java", "class Sample {}")
        self.assertEqual(
            warden.hook(self.root, "stop", "codex", event)["decision"], "block"
        )
        self.assertEqual(warden.hook(self.root, "stop", "codex", event), {})
        self.add("Other.java", "class Other {}")
        self.assertEqual(
            warden.hook(self.root, "stop", "codex", dict(event, stop_hook_active=True))[
                "decision"
            ],
            "block",
        )

    def test_installed_run_from_child(self):
        adapters.install(self.root, "codex,claude,kimi,zcode,opencode", True)
        child = self.root / "sub"
        child.mkdir()
        command = [
            "python3",
            str(self.root / ".java-warden/runtime/warden.py"),
            "plan",
            "--json",
        ]
        result = json.loads(subprocess.check_output(command, cwd=child))
        self.assertEqual(result["files"], 0)
        self.assertFalse((self.root / ".java-warden/install.json").exists())

    def test_fluent_and_orm(self):
        source = 'log.atInfo().addArgument(secret).log("event"); UpdateEntity.of(Item.class); m.insertBatch(items);'
        self.assertEqual(
            {i["id"] for i in checks.check("Item.java", source)},
            {"JAVA.LOG.FLUENT_SECRET", "JAVA.ORM.EXPLICIT_NULL", "JAVA.ORM.BATCH"},
        )

    def test_policy(self):
        self.add("Sample.java", "class UserDomainService { UserMapper mapper; }")
        engine.save(
            self.root,
            "policy.json",
            {"profile": "layered", "block": ["JAVA.ARCH.PERSISTENCE_BOUNDARY"]},
        )
        self.assertEqual(engine.verify(self.root)[1], 1)

    def test_partial_update_does_not_drop_project_requirements(self):
        cli = Path(warden.__file__).resolve()

        def config(*args):
            return json.loads(
                subprocess.check_output(
                    ["python3", str(cli), "configure", *args, "--json"], cwd=self.root
                )
            )["policy"]

        config("--block", "TEST.DISABLED", "--require", "PriceTest")
        updated = config("--profile", "modular")
        self.assertEqual(updated["block"], ["TEST.DISABLED"])
        self.assertEqual(updated["require"], ["PriceTest"])
        self.assertEqual(config("--clear-blocks")["block"], [])
        self.assertEqual(config("--clear-requirements")["require"], [])

    def test_skip_and_duplicate_names_cannot_discharge_obligations(self):
        self.add("pom.xml", "<project/>")
        for directory in ("shop", "admin"):
            self.add(directory + "/pom.xml", "<project/>")
            self.add(
                directory + "/src/test/java/app/UserTest.java",
                "package app; class UserTest{}",
            )
        file = "shop/src/main/java/app/User.java"
        plan = builds.build_plan(self.root, [file], False)
        self.assertIn("-pl", plan["command"])
        self.assertEqual(plan["origins"], {"UserTest": [["shop", "app.UserTest"]]})

        def passed(module, package):
            report = self.add(
                module + "/target/surefire-reports/TEST-UserTest.xml",
                f'<testsuite><testcase classname="{package}.UserTest" name="works"/></testsuite>',
            )
            return not builds.evaluate(
                [report], plan["required"], 0, self.root, plan["origins"]
            )["problems"]

        self.assertFalse(passed("admin", "app"))
        self.assertFalse(passed("shop", "other"))
        self.assertTrue(passed("shop", "app"))
        self.assertIn(
            "UserTest", builds.build_plan(self.root, [file], True)["required"]
        )

    def test_module_only_unmapped(self):
        for pom in ("pom.xml", "shop/pom.xml"):
            self.add(pom, "<project/>")
        plan = builds.build_plan(self.root, ["shop/src/main/java/Main.java"], False)
        self.assertEqual(plan["scope"], "modules")
        self.assertNotIn("verify", plan["command"])

    def test_scope_uses_changed_lines(self):
        original = "@Controller\nclass WebController {\n int count = 1;\n checkPermission();\n}"
        self.assertFalse(
            engine.sensitive_change(
                "WebController.java", original, original.replace("1", "2")
            )
        )
        self.assertTrue(
            engine.sensitive_change(
                "WebController.java",
                original,
                original.replace("checkPermission();", ""),
            )
        )

    def test_dormant_stop_without_start(self):
        self.add("A.java", "class A{}")
        self.assertEqual(
            warden.hook(self.root, "stop", "claude", {"session_id": "x"}), {}
        )

    def test_gradle_selector_and_report(self):
        self.add("build.gradle.kts", "")
        self.add(
            "src/test/java/prices/PriceTest.java", "package prices; class PriceTest {}"
        )
        plan = builds.build_plan(self.root, ["src/main/java/prices/Price.java"], False)
        self.assertIn("--tests", plan["command"])
        report = self.add(
            "build/test-results/test/TEST-prices.PriceTest.xml",
            '<testsuite><testcase classname="prices.PriceTest" name="boundary"/></testsuite>',
        )
        self.assertFalse(
            builds.evaluate([report], plan["required"], 0, self.root, plan["origins"])[
                "problems"
            ]
        )

    def test_untrusted_frontend_never_runs_scripts(self):
        self.add("src/Api.ts", "const value: any = 0;")
        with patch.object(builds, "execute") as runner:
            result, _ = engine.verify(self.root, True)
            runner.assert_not_called()
            for term in ("前端", "仅", "静态检查", "lint"):
                self.assertIn(term, result["review"][0])

    def test_upgrade_preserves_user_text(self):
        adapters.install(self.root, "codex")
        doc = self.root / "AGENTS.md"
        doc.write_text(doc.read_text() + "\nNEW GUIDANCE")
        with self.assertRaises(ValueError):
            adapters.install(self.root, "codex")
        adapters.uninstall(self.root)
        self.assertIn("NEW GUIDANCE", doc.read_text())

    def test_generic_boundary_warnings(self):
        code = """
          public void save(@RequestBody @Valid UserEntity user) {}
          q.orderBy(request.getSort());
          @Transactional private void save() {}
          try { run(); } finally { return false; }
        """
        self.assertEqual(
            {v["id"] for v in checks.check("User.java", code)},
            {
                "JAVA.DATA.REQUEST_SORT",
                "JAVA.API.ENTITY_BINDING",
                "JAVA.TRANSACTION.PRIVATE",
                "JAVA.EXCEPTION.RETURN_FINALLY",
            },
        )
        self.assertFalse(
            checks.check(
                "User.java", "q.orderBy(User.ID); // q.orderBy(request.getSort());"
            )
        )

    def test_service_with_shared_test_module(self):
        for pom in ("pom.xml", "biz/pom.xml", "tests/pom.xml"):
            self.add(pom, "<project/>")
        self.add(
            "tests/src/test/java/app/SearchTests.java",
            "package app; class SearchTests {}",
        )
        plan = builds.build_plan(
            self.root, ["biz/src/main/java/app/Search.java"], False
        )
        self.assertEqual(
            plan["origins"], {"SearchTests": [["tests", "app.SearchTests"]]}
        )
        self.assertIn("biz,tests", plan["command"])
        self.assertIn("-Dtest=SearchTests", plan["command"])
