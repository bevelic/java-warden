"""User-visible outcomes, with synthetic worktrees and real Git."""

import concurrent.futures
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import adapters
import delivery
import engine
import workspace as ws


class TaskTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "work"
        self.root.mkdir()
        env = patch.dict(
            os.environ,
            {
                "XDG_STATE_HOME": tmp.name + "/state",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.java = self.root / "Price.java"
        self.java.write_text("class Price {}")
        (self.root / "pom.xml").write_text("<project/>")
        self.git("init", "-q")
        self.commit()

    def git(self, *args):
        return subprocess.check_output(
            [
                "git",
                "-c",
                "user.email=test@example.org",
                "-c",
                "user.name=Fixture",
                *args,
            ],
            cwd=self.root,
        )

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "synthetic")

    def event(self, kind, sid="work", **extra):
        return delivery.hook(
            self.root,
            kind,
            "codex",
            dict(
                session_id=sid,
                hook_event_name=delivery.EVENTS[kind],
                cwd=str(self.root),
                **extra,
            ),
        )

    def test_read_only_external_write_then_verify_existing(self):
        self.event("start")
        self.event("prompt", prompt="只读解释 Price 的实现，不改代码")
        self.java.write_text("class Price { int n; }")
        self.assertFalse(self.event("stop"))
        self.event("prompt", prompt="请验证我已有的修改")
        self.assertEqual(self.event("stop")["decision"], "block")
        self.assertFalse(self.event("stop", stop_hook_active=True))
        self.event("start", "next")
        state = engine.load(self.root, "observed-codex.json")
        self.assertFalse(state.get("paired") or state.get("blocked"))
        self.assertTrue(state["history"]["paired"])
        self.assertNotIn("只读解释", json.dumps(state, ensure_ascii=False))

    def test_committed_during_task(self):
        self.event("start")
        self.event("prompt", prompt="修改价格接口")
        self.java.write_text("class Price { int n; }")
        self.commit()
        follow = self.event("stop")
        self.assertEqual(follow["decision"], "block")
        task = engine.load(self.root, "observed-codex.json")["task_id"]
        data, code = engine.verify(self.root, task_id=task)
        self.assertEqual(data["files"], 1)
        self.assertEqual(code, 2)
        self.assertEqual(self.git("status", "--porcelain"), b"")

    def test_parallel_sessions(self):
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda n: self.event("start", str(n)), range(32)))
        state = adapters.state_dir(self.root)
        self.assertEqual(len(list(state.glob("session-*.json"))), 32)
        self.assertTrue(all(json.loads(p.read_bytes()) for p in state.glob("*.json")))

    def test_unrelated_document_cache_and_resource_invalidation(self):
        self.java.write_text("class Price { int n; }")
        with patch("builds.execute", return_value={"passed": 1, "problems": []}) as run:
            engine.verify(self.root, True)
            (self.root / "README.md").write_text("doc")
            self.assertTrue(engine.verify(self.root, True)[0].get("cached"))
            resource = self.root / "src/main/resources/text.md"
            resource.parent.mkdir(parents=True)
            resource.write_text("input")
            engine.verify(self.root, True)
            self.assertEqual(run.call_count, 2)

    def test_uncovered(self):
        (self.root / "other.py").write_text("print(2)")
        data, _ = engine.verify(self.root)
        self.assertEqual(data["task"]["verdict"], "not_applicable")
        self.assertTrue(data["coverage"])

    def test_batch_git_names(self):
        p = self.root / "源\n文件.java"
        p.write_text("initial")
        self.commit()
        p.write_text("current")
        base, files, _ = ws.scope(self.root)
        self.assertEqual(ws.previous_many(self.root, base, files)[p.name], "initial")

    def test_unknown_review_and_local_restrictions(self):
        import tasks

        for prompt, expected in [
            ("只读解释 Price 类，不要改代码。", "read"),
            ("修复 Price，不要改其他文件", "develop"),
            ("请实现新增查询接口，不要修改数据库", "develop"),
            ("只评审当前补丁", "read"),
            ("", "unknown"),
        ]:
            self.assertEqual(tasks.classify(prompt), expected)
        self.event("start")
        self.java.write_text("class Price { int dirty; }")
        self.assertFalse(self.event("stop"))
        self.event("prompt", prompt="只读解释")
        state = engine.load(self.root, "observed-codex.json")
        with patch("builds.execute") as run:
            result, _ = engine.verify(self.root, run=True, task_id=state["task_id"])
            self.assertEqual(result["task"]["verdict"], "not_applicable")
            run.assert_not_called()

    def test_observe_mode_and_changed_receipt(self):
        engine.save(self.root, "policy.json", {"delivery": "observe"})
        self.event("start", prompt="fix Price")
        self.java.write_text("class Price { int changed; }")
        self.assertFalse(self.event("stop"))
        self.assertTrue(engine.load(self.root, "observed-codex.json")["would_request"])
        with patch("builds.execute", return_value={"passed": 1, "problems": []}):
            engine.verify(self.root, True)
        before = engine.snapshot(self.root)
        self.java.write_text("class Price { int finalValue; }")
        after = engine.snapshot(self.root)
        with patch.object(engine, "snapshot", side_effect=[before, after]):
            self.event("stop")
        self.assertNotEqual(
            engine.load(self.root, "observed-codex.json")["verdict"], "ready"
        )

    def test_source_rename_preserves_exact_assertion(self):
        test = self.root / "PriceTest.java"
        self.java.write_text(
            "public class Price { public boolean within(int x){return x>0;} }"
        )
        test.write_text("@Test void x(){assertTrue(new Price().within(3));}")
        self.commit()
        self.java.write_text(self.java.read_text().replace("within", "inclusive"))
        test.write_text(test.read_text().replace("within", "inclusive"))
        result = engine.verify(self.root, planning=True)[0]
        self.assertTrue(result["tests"]["isolate"])
        self.assertFalse(result["issues"])
        test.write_text(test.read_text().replace("inclusive(3)", "inclusive(0)"))
        self.assertIn(
            "TEST.EXPECTATION_CHANGED",
            [i["id"] for i in engine.verify(self.root)[0]["issues"]],
        )

    def test_named_proof_and_contract(self):
        engine.save(
            self.root,
            "policy.json",
            {
                "contracts": {"single_lookup": "get_required_find_optional"},
                "proofs": {"single_lookup": ["PriceTest.missing"]},
            },
        )
        self.java.write_text("class Price { int getValue(){return 1;} }")
        with patch(
            "builds.execute",
            return_value={
                "passed": 1,
                "problems": [],
                "case_ids": [ws.digest(b"PriceTest.other")],
            },
        ):
            partial, code = engine.verify(self.root, True)
            self.assertEqual(code, 2)
            self.assertIn("PriceTest.missing", str(partial["gaps"]))
        with patch(
            "builds.execute",
            return_value={
                "passed": 1,
                "problems": [],
                "case_ids": [ws.digest(b"PriceTest.missing")],
            },
        ):
            data, code = engine.verify(self.root, True, refresh=True)
            self.assertEqual(code, 0)
            self.assertEqual(data["task"]["verdict"], "ready")
        bad = self.root / "AccountService.java"
        bad.write_text("class AccountService { Account getAccount(){return null;} }")
        self.assertIn("已约定 get", str(engine.verify(self.root)[0]["gaps"]))

    def test_scoped_cache_and_index_guidance(self):
        path = self.root / "api" / "PriceService.java"
        path.parent.mkdir()
        path.write_text("interface PriceService { Optional<Price> getPrice(); }")
        self.git("add", "api")
        policy = {
            "profile": "layered",
            "contracts": {"single_lookup": "get_required_find_optional"},
        }
        engine.save(self.root, "policy.json", policy)

        def ids(**options):
            return {
                issue["id"]
                for issue in engine.verify(self.root, **options)[0]["issues"]
            }

        for staged in (True, False):
            self.assertIn("JAVA.QUERY.GET_OPTIONAL", ids(staged=staged))
        policy["modules"] = [
            {"path": "api", "contracts": {"single_lookup": "existing"}}
        ]
        engine.save(self.root, "policy.json", policy)
        for staged in (True, False):
            self.assertNotIn("JAVA.QUERY.GET_OPTIONAL", ids(staged=staged))
        path.write_text("class PriceService { void save(@RequestBody User user){} }")
        self.git("add", "api")
        path.write_text("class PriceService { void clear(){MDC.clear();} }")
        for planning in (False, True):
            for staged, expected in ((False, "JW-LOG-03"), (True, "JW-SEC-02")):
                data, _ = engine.verify(self.root, staged=staged, planning=planning)
                self.assertEqual(data["handbook"][0]["ref"], expected)
                self.assertLessEqual(len(data["handbook"]), 2 if planning else 1)
                self.assertNotIn("@RequestBody", str(data["handbook"]))
        path.write_text("class PriceService {Price getPrice(){return null;}}")
        self.git("add", "api")
        path.write_text("class PriceService {}")
        policy["modules"] = []
        engine.save(self.root, "policy.json", policy)
        self.assertIn(
            "已约定 get", str(engine.verify(self.root, staged=True)[0]["gaps"])
        )
        self.assertNotIn("已约定 get", str(engine.verify(self.root)[0]["gaps"]))

    def test_staged_version_independent(self):
        self.java.write_text('class Price { void f(){log.info("{}",password);} }')
        self.git("add", "Price.java")
        self.java.write_text("class Price { int repaired; }")
        before = self.git("diff", "--cached")
        self.assertEqual(engine.verify(self.root, staged=True)[0]["decision"], "repair")
        self.assertFalse(engine.verify(self.root)[0]["issues"])
        self.assertEqual(self.git("diff", "--cached"), before)

    def test_explicit_overlapping_claim(self):
        first = engine.verify(
            self.root, planning=True, intent="develop", paths=["Price.java"]
        )[0]["task"]
        engine.verify(self.root, planning=True, intent="develop", paths=["Price.java"])
        self.java.write_text("class Price { int changed; }")
        with patch("builds.execute") as build:
            result, _ = engine.verify(self.root, True, task_id=first["id"])
            self.assertEqual(result["task"]["verdict"], "blocked")
            build.assert_not_called()

    def test_module_docs_dependency(self):
        child = self.root / "sub"
        child.mkdir()
        (child / "pom.xml").write_text(
            "<project><file>../docs/spec.md</file></project>"
        )
        with patch("builds.execute", return_value={"passed": 1, "problems": []}) as run:
            engine.verify(self.root, True)
            (self.root / "docs").mkdir()
            (self.root / "docs/spec.md").write_text("changed")
            engine.verify(self.root, True)
            self.assertEqual(run.call_count, 2)

    def test_dirty_baseline_proof_not_discarded(self):
        path = self.root / "PriceTest.java"
        path.write_text("@Test void price(){assertTrue(run());}")
        initial = engine.verify(self.root, planning=True, intent="develop")[0]
        path.write_text("@Test void price(){run();}")
        with patch("builds.execute") as build:
            data, code = engine.verify(self.root, True, task_id=initial["task"]["id"])
            self.assertEqual(code, 2)
            self.assertIn("断言", str(data["gaps"]))
            build.assert_not_called()

    def test_clean_project_can_verify_explicit_behavior(self):
        proof = "PriceTest.inclusive"
        with patch(
            "builds.execute",
            return_value={
                "passed": 1,
                "case_ids": [ws.digest(proof.encode())],
                "problems": [],
            },
        ) as run:
            data, code = engine.verify(self.root, True, expect=[proof])
            self.assertEqual((code, data["task"]["verdict"]), (0, "ready"))
            self.assertEqual(run.call_count, 1)

    def test_reused_evidence_keeps_original_timestamp(self):
        self.java.write_text("class Price { int count; }")
        with patch("builds.execute", return_value={"passed": 1, "problems": []}):
            engine.verify(self.root, True)
            before = engine.load(self.root, "last.json")
            engine.verify(self.root, True)
            self.assertEqual(
                before["time"], engine.load(self.root, "last.json")["time"]
            )
