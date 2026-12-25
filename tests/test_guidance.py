"""Search, recommendation boundaries and false positives from real contract choices."""

import unittest

import checks
import engine
import registry
import standards


class Guidance(unittest.TestCase):
    def test_catalog_and_search(self):
        rows = standards.guides()
        self.assertEqual(len(rows), 64)
        self.assertEqual({row["topic"] for row in rows}, set(engine.FOCUS))
        for row in rows:
            self.assertEqual(standards.guides(row["ref"].lower()), [row])
            for key in ("review", "validate", "source", "signals"):
                self.assertTrue(row[key])
        for key in (
            "退避",
            "幂等",
            "CORS",
            "HttpOnly",
            "时区",
            "限流",
            "MDC",
            "批量赋值",
            "HATEOAS",
        ):
            self.assertTrue(standards.guides(key), key)
        self.assertFalse(standards.guides("HttpOnly", "build"))
        self.assertFalse({r["ref"] for r in rows} & checks.RULES)
        self.assertIn("JW-SEC-02", registry.rule("JAVA.API.ENTITY_BINDING")["guides"])

    def test_scoped_choices(self):
        for focus, path, ref in (
            ("architecture", "pricing/Price.java", "JW-ARCH-01"),
            ("frontend", "src/pages/orders.tsx", "JW-WEB-01"),
            ("frontend", "src/pages/orders.scss", "JW-WEB-02"),
        ):
            self.assertEqual(standards.selected([focus], [path])[0]["ref"], ref)
        before = "MDC.clear();"
        self.assertEqual(standards.cues(before, before + "\nreturn;"), [])
        body = before + "\nvoid update(@RequestBody User user) {}"
        matches = standards.cues(before, body)
        self.assertEqual(matches, ["JW-SEC-02"])
        self.assertEqual(standards.selected([], matches=matches)[0]["ref"], "JW-SEC-02")
        self.assertNotIn("MDC", str(matches))
        self.assertTrue(
            standards.cues("", "ALTER   TABLE customer ADD COLUMN phone TEXT;")
        )

    def test_binding_signals(self):
        def ids(line):
            return {r["id"] for r in checks.check("Order.java", line)}

        for stmt in (
            'prefix + " WHERE id=" + request.getId()',
            '"select " + column',
            "sql + clause",
        ):
            self.assertIn("JAVA.SECURITY.SQL_CONCAT", ids(f"s.executeQuery({stmt});"))
        for stmt in (
            '"SELECT " + "id FROM orders"',
            '"SELECT id FROM orders WHERE id=?"',
            "sql",
        ):
            self.assertNotIn(
                "JAVA.SECURITY.SQL_CONCAT", ids(f"s.prepareStatement({stmt});")
            )
        self.assertIn(
            "JAVA.API.ENTITY_BINDING", ids("@RequestBody @Valid AccountDO user")
        )
        for name in ("AccountDTO", "User", "AccountRequest"):
            self.assertNotIn(
                "JAVA.API.ENTITY_BINDING", ids("@RequestBody " + name + " user")
            )

    def test_query_obligations_only_on_declaration_changes(self):
        settings = {"single_lookup": "get_required_find_optional"}

        def obligations(old, new):
            return registry.obligations(settings, "PriceService.java", old, new)

        old = "Price getPrice(){return null;}"
        self.assertEqual(
            obligations(old, old + "\nlog.info(order.getStatus());"), ([], [])
        )
        self.assertEqual(
            obligations(old, old + "\nPrice findPrice(){return null;}")[1], []
        )
        self.assertTrue(obligations(old, old + "\nPrice getStock(){return null;}")[1])
        self.assertFalse(obligations(old, old + "\nPrice getStock(){return price;}")[1])

    def test_only_column_identifiers_contradict_contract(self):
        for style, names in standards.AUDIT_FIELDS.items():
            cols = ",".join(c + " timestamp" for c in sorted(names))
            ddl = f"CREATE TABLE create_time (id bigint, {cols}, amount decimal(15,2), key ix(created_at));"
            self.assertEqual(
                registry.obligations({"audit_time_fields": style}, "v.sql", "", ddl)[1],
                [],
            )
            for other in set(standards.AUDIT_FIELDS) - {style}:
                self.assertTrue(
                    registry.obligations(
                        {"audit_time_fields": other}, "v.sql", "", ddl
                    )[1]
                )
