import unittest

from checks import check


def ids(code, path="Example.java", profile="general"):
    return {r["id"] for r in check(path, code, profile)}


class ChecksTests(unittest.TestCase):
    def test_comments_and_literals_do_not_match(self):
        code = '// new Thread(task);\nString x = "Executors.newFixedThreadPool(1)";\n/* e.printStackTrace(); */'
        self.assertEqual(ids(code), set())

    def test_multiline_literals_and_escaped_quote(self):
        code = 'String s = "\\" new Thread(x)";\nString t = """\nnew Thread(x)\n""";'
        self.assertEqual(ids(code), set())

    def test_thread_and_factory(self):
        self.assertEqual(
            ids("new Thread(task); Executors.newCachedThreadPool();"),
            {"JAVA.CONCURRENCY.RAW_THREAD", "JAVA.CONCURRENCY.EXECUTORS"},
        )
        self.assertEqual(ids("executor.submit(task);"), set())

    def test_sensitive_log_arguments_and_line(self):
        out = check("A.java", '\n\nlogger.info("password", password);')
        self.assertEqual(out[0]["line"], 3)
        self.assertEqual(out[0]["id"], "JAVA.LOG.DIRECT_SECRET")
        self.assertNotIn("password", out[0]["message"])
        self.assertEqual(ids('logger.info("password reset result", result);'), set())

    def test_sensitive_log_nested_arguments(self):
        self.assertIn(
            "JAVA.LOG.SENSITIVE_ARGUMENT",
            ids('log.error("{}", identity.get(accessToken));'),
        )

    def test_concat_log_and_empty_catch(self):
        self.assertIn("JAVA.LOG.CONCATENATION", ids('logger.info("user=" + userId);'))
        self.assertIn(
            "JAVA.EXCEPTION.EMPTY_CATCH",
            ids("try { foo(); } catch (Exception e) { /* nothing */ }"),
        )
        self.assertNotIn(
            "JAVA.EXCEPTION.EMPTY_CATCH", ids("catch (Exception e) { throw e; }")
        )

    def test_profiles_do_not_force_general_architecture(self):
        code = "class UserDomainService { private UserMapper mapper; UserDomainQueryService reader; }"
        self.assertEqual(ids(code), set())
        self.assertEqual(
            ids(code, profile="layered"),
            {"JAVA.ARCH.PERSISTENCE_BOUNDARY", "JAVA.ARCH.READ_WRITE_DEPENDENCY"},
        )

    def test_layered_query_direction(self):
        self.assertIn(
            "JAVA.ARCH.READ_WRITE_DEPENDENCY",
            ids(
                "class UserDomainQueryService { UserDomainService writer; }",
                profile="layered",
            ),
        )
        self.assertEqual(
            ids("class UserService { private UserMapper mapper; }", profile="layered"),
            set(),
        )

    def test_query_contract_heuristic(self):
        code = "Optional<User> getUser(Long id); List<User> getUsers();"
        self.assertEqual(ids(code), set())
        self.assertEqual(
            ids(code, profile="layered"),
            {"JAVA.QUERY.GET_OPTIONAL", "JAVA.QUERY.COLLECTION_GET"},
        )

    def test_optional_null(self):
        self.assertIn(
            "JAVA.API.NULL_OPTIONAL", ids("Optional<User> findUser() { return null; }")
        )
        self.assertNotIn(
            "JAVA.API.NULL_OPTIONAL",
            ids("Optional<User> findUser() { return Optional.empty(); }"),
        )

    def test_modular_orm(self):
        code = "new LambdaQueryWrapper<User>();"
        self.assertEqual(ids(code), set())
        self.assertIn("JAVA.ORM.LAMBDA_QUERY", ids(code, profile="modular"))

    def test_disabled_tests(self):
        self.assertIn("TEST.DISABLED", ids('@Disabled("offline") @Test void run() {}'))
        self.assertEqual(ids("// @Disabled"), set())

    def test_typescript(self):
        results = check("x.ts", "let x: any;\n debugger;")
        self.assertEqual(
            {r["id"] for r in results}, {"FRONTEND.EXPLICIT_ANY", "FRONTEND.DEBUGGER"}
        )
        self.assertEqual([r["level"] for r in results], ["warn", "error"])
        self.assertEqual(ids("let x: unknown;", "x.ts"), set())
        self.assertEqual(ids('const s = "debugger;";', "x.ts"), set())

    def test_typescript_suppression(self):
        self.assertIn("FRONTEND.TYPE_SUPPRESSION", ids("// @ts-ignore\nfoo()", "x.ts"))
        self.assertEqual(ids('const s = "// @ts-ignore";', "x.ts"), set())

    def test_sql(self):
        self.assertIn("DB.DESTRUCTIVE_MIGRATION", ids("DROP TABLE orders;", "V1.sql"))
        self.assertEqual(
            ids("-- DROP TABLE orders;\nselect 'DROP TABLE orders';", "V1.sql"), set()
        )
        self.assertIn(
            "DB.REQUIRED_COLUMN_DEFAULT",
            ids("ALTER TABLE a ADD state int NOT NULL;", "V1.sql"),
        )
        self.assertEqual(
            ids("ALTER TABLE a ADD state int NOT NULL DEFAULT 0;", "V1.sql"), set()
        )

    def test_xml(self):
        self.assertIn("BUILD.INVALID_POM", ids("<project>", "pom.xml"))
        self.assertIn(
            "BUILD.TEST_BYPASS",
            ids(
                "<project><properties><skipTests>true</skipTests></properties></project>",
                "pom.xml",
            ),
        )
        self.assertEqual(
            ids(
                "<project><properties><skipTests>false</skipTests></properties></project>",
                "pom.xml",
            ),
            set(),
        )
        self.assertEqual(
            ids("<project><!-- <skipTests>true</skipTests> --></project>", "pom.xml"),
            set(),
        )

    def test_shapes_and_no_input_echo(self):
        content = 'log.info("sensitive-sample", password);\nnew Thread(task);'
        for finding in check("User.java", content):
            self.assertEqual(set(finding), {"id", "line", "level", "message"})
            self.assertGreater(finding["line"], 0)
            self.assertNotIn("sensitive-sample", str(finding))
        with self.assertRaises(ValueError):
            check("a.java", "", "unknown")


if __name__ == "__main__":
    unittest.main()
