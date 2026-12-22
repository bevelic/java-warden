import unittest
from collections import Counter

import checks
import engine
import standards


class Review(unittest.TestCase):
    def test_plan_is_bounded(self):
        self.assertEqual(standards.selected([]), [])
        self.assertEqual(
            len(standards.selected(["api", "api", "database", "build"])), 2
        )
        for name in engine.FOCUS:
            self.assertEqual(len(standards.selected([name])), 1)

    def test_crosswalk(self):
        rows = standards.reviews()
        refs = {r["ref"] for r in rows}
        self.assertEqual(len(refs), 324)
        self.assertEqual(
            Counter(r["strength"] for r in rows), {"强制": 192, "推荐": 96, "参考": 36}
        )
        self.assertEqual(len({r["review"] for r in rows}), 324)
        self.assertTrue(set(standards.REFERENCES.values()) <= refs)
        self.assertTrue(set(standards.REFERENCES) <= checks.RULES)
        self.assertEqual(len(standards.reviews("BigDecimal", "强制")), 2)
        self.assertEqual(
            standards.reviews("JAVA.MONEY.EQUALS")[0]["ref"], "ALI-HS-一-四-10"
        )

    def test_heuristics_do_not_cross_helpers(self):
        code = "class PriceDTO { private Integer count; } class Helper { private int size; }"
        self.assertNotIn(
            "JAVA.MODEL.PRIMITIVE",
            {i["id"] for i in checks.check("PriceDTO.java", code)},
        )
        code = "boolean a(Integer left, Integer right){return left == right;}\nboolean b(String left, String right){return left == right;}"
        self.assertEqual(
            [
                i["line"]
                for i in checks.check("Api.java", code)
                if i["id"] == "JAVA.NUMBER.IDENTITY"
            ],
            [1],
        )
        code = "class A { ThreadLocal<String> data; void a(){ data.set(x); } void b(){ data.remove(); }}"
        self.assertIn(
            "JAVA.CONCURRENCY.THREAD_LOCAL",
            {i["id"] for i in checks.check("A.java", code)},
        )

    def test_omit_nonqueries(self):
        self.assertFalse(
            checks.check("V1.sql", "# DELETE FROM users;\nSELECT id FROM users;")
        )
        self.assertFalse(
            checks.check(
                "AppMapper.xml",
                "<mapper><select>select id from t where id = #{value}</select></mapper>",
            )
        )
        self.assertFalse(
            checks.check("V2.sql", "UPDATE orders SET note=NULL WHERE id=1;")
        )

    def test_added_mandatory_decimal_column(self):
        code = "ALTER TABLE price ADD COLUMN amount DECIMAL(10,2)\n NOT NULL"
        self.assertIn(
            "DB.REQUIRED_COLUMN_DEFAULT",
            {i["id"] for i in checks.check("V2.sql", code + ";")},
        )
        self.assertFalse(checks.check("V3.sql", code + " DEFAULT 0;"))

    def test_hooks_and_linters(self):
        for path in [".husky/pre-commit", "web/.eslintrc", "eslint.config.js"]:
            self.assertEqual(
                next(engine.findings(path, "lint", "", "general"))["id"],
                "FRONTEND.GUARD_REMOVED",
            )
            self.assertFalse(list(engine.findings(path, "lint", "updated", "general")))

    def test_multiline_log_changed_credential(self):
        old = 'logger.info("id {}",\n password);'
        new = old.replace("password", "accessToken")
        self.assertIn(
            "JAVA.LOG.DIRECT_SECRET",
            {x["id"] for x in engine.findings("App.java", old, new, "general")},
        )
