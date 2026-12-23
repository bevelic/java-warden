"""Independent counterexamples for changed proof strength and scoped contracts."""

import unittest

import checks
import registry
import standards


class Contracts(unittest.TestCase):
    def ids(self, old, new, path="src/test/java/PriceTest.java"):
        return {x["id"] for x in checks.regressions(path, old, new)}

    def test_lost_assertion_and_changed_expectation(self):
        old = "@Test void inclusive(){ assertTrue(price.within(3,3)); }"
        self.assertIn(
            "TEST.ASSERTION_REMOVED",
            self.ids(old, "@Test void inclusive(){ price.within(3,3); }"),
        )
        self.assertIn(
            "TEST.EXPECTATION_CHANGED",
            self.ids(old, old.replace("assertTrue", "assertFalse")),
        )
        self.assertFalse(
            self.ids(old, old.replace("assertTrue(", "assertEquals(true,"))
        )
        self.assertFalse(self.ids(old, old.replace("inclusive", "atBoundary")))
        self.assertFalse(
            self.ids(old, old.replace(" }", " assertFalse(price.within(4,3)); }"))
        )

    def test_fluent_terminal_and_literal_values(self):
        old = '@Test void ok(){ assertThat(name).isEqualTo("hello world"); }'
        self.assertIn(
            "TEST.EXPECTATION_CHANGED",
            self.ids(old, old.replace('.isEqualTo("hello world")', "")),
        )
        self.assertIn(
            "TEST.EXPECTATION_CHANGED",
            self.ids(old, old.replace("hello world", "helloworld")),
        )

    def test_disabled_and_excluded(self):
        old = "@Test void ok(){ assertTrue(true); }"
        self.assertIn("TEST.SELECTION_WEAKENED", self.ids(old, "@Disabled " + old))
        self.assertIn(
            "TEST.SELECTION_WEAKENED",
            self.ids(
                "test { useJUnitPlatform() }",
                "test { exclude '**/PriceTest*' }",
                "build.gradle",
            ),
        )
        self.assertFalse(self.ids("// assertTrue(value);", "", "PriceTest.java"))
        self.assertFalse(
            self.ids(
                "test { exclude '**/OldTest*' }",
                "test { useJUnitPlatform() }",
                "build.gradle",
            )
        )
        self.assertIn(
            "TEST.SELECTION_WEAKENED",
            self.ids(
                "<project/>",
                "<project><excludes><exclude>**/PriceTest*</exclude></excludes></project>",
                "pom.xml",
            ),
        )

    def test_language_and_conversion_boundary(self):
        def ids(path, text):
            return {x["id"] for x in checks.check(path, text, "layered")}

        body = "class UserApplicationService { UserMapper mapper; }"
        self.assertNotIn(
            "JAVA.ARCH.PERSISTENCE_BOUNDARY",
            ids(
                "UserApplicationService.java",
                "import demo.transform.UserMapper;\n" + body,
            ),
        )
        self.assertIn(
            "JAVA.ARCH.PERSISTENCE_BOUNDARY",
            ids(
                "UserApplicationService.java",
                "import demo.persistence.UserMapper;\n" + body,
            ),
        )
        self.assertIn(
            "JAVA.EXCEPTION.EMPTY_CATCH",
            ids("Price.kt", "fun work() { try { work() } catch(e: Exception) {} }"),
        )
        self.assertIn(
            "FRONTEND.DEBUGGER", ids("Price.vue", "<script setup>debugger;</script>")
        )
        self.assertNotIn(
            "FRONTEND.DEBUGGER",
            ids(
                "Price.vue",
                "<template>debugger;</template><script setup>const v = 'debugger;'</script>",
            ),
        )
        # Unknown masking helpers never silently suppress a sensitive argument.
        self.assertIn(
            "JAVA.LOG.SENSITIVE_ARGUMENT",
            ids("Price.java", 'log.info("{}", mask(secret));'),
        )

    def test_audit_contract_only_checks_new_tables(self):
        old = "CREATE TABLE old (gmt_create TIMESTAMP);"
        new = old + "CREATE TABLE item (created_at TIMESTAMP COMMENT 'gmt_create');"
        args = ({"audit_time_fields": "at"}, "v1.sql", old)
        self.assertEqual(registry.obligations(*args, new), (["audit_time_fields"], []))
        self.assertTrue(
            registry.obligations(*args, new.replace("created_at", "create_time"))[1]
        )

    def test_explicit_contract_scope(self):
        self.assertEqual(len(registry.CONTRACTS), 13)
        policy = {
            "contracts": {"single_lookup": "existing"},
            "modules": [
                {"path": "api", "contracts": {"single_lookup": "query_nullable"}}
            ],
        }
        self.assertEqual(
            registry.scoped_contracts(policy, "api/User.java")["single_lookup"],
            "query_nullable",
        )
        self.assertEqual(
            registry.scoped_contracts(policy, "apix/User.java")["single_lookup"],
            "existing",
        )
        for mapping in ({"x": "existing"}, {"single_lookup": "invented"}, []):
            with self.assertRaises((ValueError, TypeError)):
                registry.validate_contracts(mapping)
        with self.assertRaises(ValueError):
            registry.scoped_contracts(
                {"modules": [{"path": "../api", "contracts": {}}]}
            )

    def test_rule_details_and_relevant_prompts(self):
        for identifier in checks.RULES:
            detail = registry.rule(identifier)
            for field in (
                "id",
                "reason",
                "applies",
                "evidence",
                "fix",
                "validate",
                "expires",
            ):
                self.assertTrue(detail[field], (identifier, field))
        with self.assertRaises(ValueError):
            registry.rule("UNRECOGNIZED")
        self.assertEqual(standards.selected(["java"], paths=["src/Price.java"]), [])
        selected = standards.selected(
            ["java"],
            paths=["src/Price.java"],
            issues=[{"id": "JAVA.DECIMAL.CONSTRUCTOR"}],
        )
        self.assertEqual(
            selected[0]["ref"], standards.REFERENCES["JAVA.DECIMAL.CONSTRUCTOR"]
        )
