"""Paired boundary fixtures. A match is a signal, not proof of handbook compliance."""

import unittest

import standards
from checks import check

# rule, filename, should signal, should not signal
CASES = [
    ("JAVA.NAME.EDGE", "A.java", "int _value;", "int value;"),
    ("JAVA.NAME.TYPE", "A.java", "class badType {}", "class GoodType {}"),
    (
        "JAVA.NAME.CONSTANT",
        "A.java",
        "static final int maxCount = 4;",
        "static final int MAX_COUNT = 4;",
    ),
    (
        "JAVA.NAME.ABSTRACT",
        "A.java",
        "abstract class Worker {}",
        "abstract class AbstractWorker {}",
    ),
    ("JAVA.NAME.ARRAY", "A.java", "int values[];", "int[] values;"),
    (
        "JAVA.NAME.PACKAGE",
        "A.java",
        "package com.Example.api;",
        "package com.example.api;",
    ),
    ("JAVA.LITERAL.LONG", "A.java", "long count=42l;", "long count=42L;"),
    ("JAVA.LITERAL.FLOAT", "A.java", "float count=4.2f;", "float count=4.2F;"),
    (
        "JAVA.FORMAT.CONTROL",
        "A.java",
        "if(value) { call(); }",
        "if (value) { call(); }",
    ),
    (
        "JAVA.DECIMAL.CONSTRUCTOR",
        "A.java",
        "new BigDecimal(0.1);",
        'new BigDecimal("0.1");',
    ),
    ("JAVA.TIME.MILLIS", "A.java", "new Date().getTime();", "clock.millis();"),
    (
        "JAVA.TIME.SQL",
        "A.java",
        "java.sql.Timestamp created;",
        "java.time.Instant created;",
    ),
    (
        "JAVA.COLLECTION.SUBLIST",
        "A.java",
        "(ArrayList<String>) values.subList(1,2);",
        "new ArrayList<>(values.subList(1,2));",
    ),
    (
        "JAVA.COLLECTION.VIEW",
        "A.java",
        'values.keySet().add("key");',
        'values.put("key",value);',
    ),
    (
        "JAVA.COLLECTION.EMPTY_MUTATION",
        "A.java",
        "Collections.emptyList().add(value);",
        "new ArrayList<>().add(value);",
    ),
    (
        "JAVA.COLLECTION.ARRAY_CAST",
        "A.java",
        "(String[]) values.toArray();",
        "values.toArray(new String[0]);",
    ),
    (
        "JAVA.COLLECTION.FIXED_SIZE",
        "A.java",
        "Arrays.asList(a,b).add(c);",
        "new ArrayList<>(Arrays.asList(a,b)).add(c);",
    ),
    (
        "JAVA.CONCURRENCY.DATE_FORMAT",
        "A.java",
        "static final SimpleDateFormat FORMAT = new SimpleDateFormat();",
        "static final DateTimeFormatter FORMAT = DateTimeFormatter.ISO_DATE;",
    ),
    (
        "JAVA.CONCURRENCY.TIMER",
        "A.java",
        "new Timer();",
        "scheduler.schedule(task,1,SECONDS);",
    ),
    (
        "JAVA.API.NULL_LIST",
        "A.java",
        "List<Value> query() { return null; }",
        "List<Value> query() { return Collections.emptyList(); }",
    ),
    (
        "JAVA.MAPPING.BEAN_UTILS",
        "A.java",
        "import org.apache.commons.beanutils.BeanUtils;",
        "import org.springframework.beans.BeanUtils;",
    ),
    (
        "JAVA.LOG.BACKEND",
        "A.java",
        "import ch.qos.logback.classic.Logger;",
        "import org.slf4j.Logger;",
    ),
    (
        "JAVA.LOG.JSON",
        "A.java",
        'log.info("value {}", JSON.toJSONString(value));',
        'log.info("id {}",value.getId());',
    ),
    (
        "JAVA.SECURITY.SQL_CONCAT",
        "A.java",
        'statement.executeQuery("select * from t where name=" + name);',
        'statement.prepareStatement("select * from t where name=?");',
    ),
    (
        "JAVA.SECURITY.REDIRECT",
        "A.java",
        'response.sendRedirect(request.getParameter("target"));',
        "response.sendRedirect(approvedTarget);",
    ),
    (
        "TEST.MAIN_SOURCE",
        "src/main/java/ATest.java",
        "@Test void checks() { assertTrue(true); }",
        "void checks() { assertTrue(true); }",
    ),
    (
        "JAVA.MODEL.BOOLEAN_IS",
        "A.java",
        "class UserDTO { private Boolean isEnabled; }",
        "class UserDTO { private Boolean enabled; }",
    ),
    (
        "JAVA.MODEL.PRIMITIVE",
        "A.java",
        "class UserDTO { private int count; }",
        "class UserDTO { private Integer count; }",
    ),
    (
        "JAVA.MODEL.DEFAULT",
        "A.java",
        "class UserDTO { private Integer count = 0; }",
        "class UserDTO { private Integer count; }",
    ),
    ("DB.SELECT_STAR", "migration.sql", "SELECT * FROM a;", "SELECT a.id FROM a;"),
    (
        "DB.NULL_COMPARE",
        "migration.sql",
        "SELECT id FROM a WHERE label = NULL;",
        "SELECT id FROM a WHERE label IS NULL;",
    ),
    (
        "DB.PHYSICAL_DELETE",
        "migration.sql",
        "DELETE FROM a WHERE id=1;",
        "UPDATE a SET deleted=1 WHERE id=1;",
    ),
    (
        "DB.FOREIGN_KEY",
        "migration.sql",
        "CREATE TABLE a(id INT, FOREIGN KEY(id) REFERENCES b(id));",
        "CREATE TABLE a(id INT);",
    ),
    (
        "DB.PROCEDURE",
        "migration.sql",
        "CREATE PROCEDURE save_value() BEGIN SELECT 1; END;",
        "CREATE TABLE a(id INT);",
    ),
    (
        "DB.FLOAT_COLUMN",
        "migration.sql",
        "CREATE TABLE a(price DOUBLE);",
        "CREATE TABLE a(price DECIMAL(10,2));",
    ),
    (
        "JAVA.TIME.WEEK_YEAR",
        "A.java",
        'DateTimeFormatter.ofPattern("YYYY-MM-dd");',
        'DateTimeFormatter.ofPattern("yyyy-MM-dd");',
    ),
    (
        "JAVA.COLLECTION.SIZE",
        "A.java",
        "List<Value> values; if (values.size() == 0) { return; }",
        "List<Value> values; if (values.isEmpty()) { return; }",
    ),
    (
        "JAVA.MONEY.EQUALS",
        "A.java",
        "BigDecimal amount; amount.equals(other);",
        "BigDecimal amount; amount.compareTo(other);",
    ),
    (
        "JAVA.CONCURRENCY.THREAD_LOCAL",
        "A.java",
        "ThreadLocal<Value> local; local.set(value);",
        "ThreadLocal<Value> local; try { local.set(value); } finally { local.remove(); }",
    ),
    (
        "JAVA.CONTROL.SWITCH",
        "A.java",
        "switch (value) {case A: break;}",
        "switch (value) {case A: break; default: break;}",
    ),
    (
        "JAVA.CONTROL.BRACES",
        "A.java",
        "if (value) return result;",
        "if (value) { return result; }",
    ),
    ("JAVA.FORMAT.TAB", "A.java", "\tint value;", "    int value;"),
    (
        "JAVA.FORMAT.LINE_LENGTH",
        "A.java",
        "String " + ("v" * 121) + ";",
        "String value;",
    ),
    (
        "JAVA.NAME.METHOD",
        "A.java",
        "public void SaveValue() {}",
        "public void saveValue() {}",
    ),
    (
        "JAVA.NUMBER.IDENTITY",
        "A.java",
        "Integer left; Integer right; if (left == right) {}",
        "Integer left; Integer right; if (Objects.equals(left,right)) {}",
    ),
    (
        "JAVA.NUMBER.FLOAT_EQUALITY",
        "A.java",
        "double left; double right; if (left == right) {}",
        "double left; double right; if (Math.abs(left-right)<EPSILON) {}",
    ),
    (
        "JAVA.COLLECTION.FOREACH",
        "A.java",
        "for (Value value : values) { values.remove(value); }",
        "values.removeIf(value -> value.expired());",
    ),
    (
        "JAVA.MODEL.ENUM_MUTABLE",
        "A.java",
        "enum Status { READY; private int code; }",
        "enum Status { READY; private final int code; }",
    ),
    (
        "JAVA.EXCEPTION.NPE",
        "A.java",
        "try { call(); } catch (NullPointerException e) { fail(e); }",
        "if (value != null) { call(value); }",
    ),
    (
        "TEST.INTERACTIVE",
        "src/test/java/ATest.java",
        "@Test void testValue() { reader.read(System.in); }",
        "@Test void testValue() { reader.read(fixture); }",
    ),
    (
        "TEST.EMPTY_BODY",
        "src/test/java/ATest.java",
        "@Test void testValue() {}",
        "@Test void testValue() { assertEquals(1,value); }",
    ),
    (
        "MYBATIS.TEXT_BINDING",
        "UserMapper.xml",
        '<mapper namespace="a"><select id="get">SELECT id FROM a WHERE name=\u0024{name}</select></mapper>',
        '<mapper namespace="a"><select id="get">SELECT id FROM a WHERE name=#{name}</select></mapper>',
    ),
    (
        "MYBATIS.RESULT_CLASS",
        "UserMapper.xml",
        '<mapper namespace="a"><select id="get" resultClass="User">SELECT id FROM a</select></mapper>',
        '<mapper namespace="a"><select id="get" resultMap="UserMap">SELECT id FROM a</select></mapper>',
    ),
    (
        "BUILD.DUPLICATE_DEPENDENCY",
        "pom.xml",
        "<project><dependencies><dependency><groupId>a</groupId><artifactId>b</artifactId></dependency><dependency><groupId>a</groupId><artifactId>b</artifactId></dependency></dependencies></project>",
        "<project><dependencies><dependency><groupId>a</groupId><artifactId>b</artifactId></dependency></dependencies><dependencyManagement><dependencies><dependency><groupId>a</groupId><artifactId>b</artifactId></dependency></dependencies></dependencyManagement></project>",
    ),
    (
        "BUILD.SNAPSHOT_DEPENDENCY",
        "pom.xml",
        "<project><dependencies><dependency><groupId>a</groupId><artifactId>b</artifactId><version>1-SNAPSHOT</version></dependency></dependencies></project>",
        "<project><dependencies><dependency><groupId>a</groupId><artifactId>b</artifactId><version>1.0</version></dependency></dependencies></project>",
    ),
    (
        "CONFIG.PLAIN_PASSWORD",
        "application.properties",
        "spring.datasource.password=fixture-password",
        "spring.datasource.password=\u0024{DB_PASSWORD}",
    ),
]


class StandardsPairs(unittest.TestCase):
    def test_every_standards_rule_has_a_pair(self):
        self.assertEqual(len(CASES), len({row[0] for row in CASES}))
        self.assertEqual({row[0] for row in CASES}, standards.RULES)

    def test_paired_signals(self):
        for rule, path, bad, good in CASES:
            with self.subTest(rule=rule, case="signal"):
                self.assertIn(rule, {v["id"] for v in check(path, bad)})
            with self.subTest(rule=rule, case="pass"):
                self.assertNotIn(rule, {v["id"] for v in check(path, good)})

    def test_java_comments_and_strings_do_not_trigger(self):
        for rule, path, bad, _ in CASES:
            if not path.endswith(".java") or rule in (
                "JAVA.FORMAT.LINE_LENGTH",
                "JAVA.FORMAT.TAB",
            ):
                continue
            with self.subTest(rule=rule):
                self.assertNotIn(
                    rule,
                    {v["id"] for v in check(path, "// " + bad.replace("\n", "\n// "))},
                )

    def test_yaml_password_substitution_and_comment(self):
        for text, expected in [
            ("password: fixture-secret", True),
            ("password: ${DB_PASSWORD}", False),
            ("# password: fixture-secret", False),
            ('password: "${DB_PASSWORD}"', False),
        ]:
            with self.subTest(text=text):
                self.assertEqual(
                    "CONFIG.PLAIN_PASSWORD"
                    in {v["id"] for v in check("application.yaml", text)},
                    expected,
                )


if __name__ == "__main__":
    unittest.main()
