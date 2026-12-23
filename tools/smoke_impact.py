"""Opt-in real Maven consumer and Gradle task-refresh checks in disposable projects."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from smoke_maven import BEFORE, POM, TEST

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "warden"))
import builds
import engine


def put(root, name, content):
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return p


def maven(root):
    put(
        root,
        "pom.xml",
        POM.replace(
            "<artifactId>orders</artifactId>",
            "<artifactId>orders</artifactId><packaging>pom</packaging><modules><module>core</module><module>billing</module></modules>",
        ),
    )
    for module in ("core", "billing"):
        dep = (
            "<dependencies><dependency><groupId>sample</groupId><artifactId>core</artifactId><version>1</version></dependency></dependencies>"
            if module == "billing"
            else ""
        )
        put(
            root,
            module + "/pom.xml",
            "<project><modelVersion>4.0.0</modelVersion><parent><groupId>sample</groupId><artifactId>orders</artifactId><version>1</version></parent><artifactId>"
            + module
            + "</artifactId>"
            + dep
            + "</project>",
        )
    source = "core/src/main/java/example/Price.java"
    test = "core/src/test/java/example/PriceTest.java"
    old = BEFORE.replace("price < max", "price <= max")
    put(root, source, old)
    put(root, test, TEST)
    consumer = "billing/src/main/java/example/Invoice.java"
    put(
        root,
        consumer,
        "package example; public class Invoice { boolean accept(){ return new Price().within(3,3); } }",
    )
    subprocess.run(
        ["mvn", "-o", "-B", "-ntp", "test"],
        cwd=root,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        check=True,
        timeout=120,
    )
    artifact = root / "billing/target/classes/example/Invoice.class"
    digest = artifact.read_bytes()
    put(root, source, old.replace("boolean within", "boolean inclusive"))
    put(root, test, TEST.replace(".within(", ".inclusive("))
    assert builds.public_change(source, old, (root / source).read_text())
    plan = builds.build_plan(root, [source, test], False, public=(source,))
    result = builds.execute(root, plan, 90)
    print(
        json.dumps(
            {"case": "stale-consumer-rejected", "evidence": result}, ensure_ascii=False
        ),
        flush=True,
    )
    assert result["problems"] and "编译错误" in result["problems"]
    assert result["isolated"]
    assert artifact.read_bytes() == digest
    put(
        root, consumer, (root / consumer).read_text().replace(".within(", ".inclusive(")
    )
    result = builds.execute(root, plan, 90)
    print(
        json.dumps({"case": "consumer-fixed", "evidence": result}, ensure_ascii=False),
        flush=True,
    )
    assert result["passed"] and not result["problems"]
    assert artifact.read_bytes() == digest


def gradle(root, repository, executable="gradle"):
    jars = [
        p.as_posix()
        for p in repository.rglob("*.jar")
        if p.name.startswith(("apiguardian-api-", "opentest4j-"))
        or (
            p.name.startswith("junit-")
            and p.name.endswith(("5.13.4.jar", "1.13.4.jar"))
        )
    ]
    assert jars, "Pre-cache JUnit 5.13.4 and platform dependencies"
    put(root, "settings.gradle", "rootProject.name = 'shop'")
    put(
        root,
        "build.gradle",
        "plugins { id 'java' }\ndependencies { testImplementation files("
        + ",".join(repr(p) for p in jars)
        + ") }\ntest { useJUnitPlatform() }",
    )
    put(
        root,
        "gradle.properties",
        "org.gradle.daemon=false\norg.gradle.jvmargs=-Xmx256m\n",
    )
    put(
        root,
        "src/main/java/example/Price.java",
        BEFORE.replace("price < max", "price <= max"),
    )
    put(root, "src/test/java/example/PriceTest.java", TEST)
    plan = builds.build_plan(
        root, ["build.gradle", "src/main/java/example/Price.java"], False
    )
    plan["command"][0] = executable
    for label, refresh in (
        ("first", False),
        ("up-to-date-recovered", False),
        ("refresh", True),
    ):
        result = builds.execute(root, plan, 90, refresh=refresh)
        print(
            json.dumps({"case": label, "evidence": result}, ensure_ascii=False),
            flush=True,
        )
        assert result["passed"] and not result["problems"], result
        if label == "up-to-date-recovered":
            assert result["retried"]


def assertions(root):
    put(root, "pom.xml", POM)
    source = "src/main/java/example/Price.java"
    test = "src/test/java/example/PriceTest.java"
    put(root, source, BEFORE.replace("price < max", "price <= max"))
    put(root, test, TEST)
    git = [
        "git",
        "-c",
        "user.name=Sample",
        "-c",
        "user.email=sample@example.org",
        "-c",
        "commit.gpgSign=false",
    ]
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "valid baseline"]):
        subprocess.run([*git, *args], cwd=root, check=True, capture_output=True)
    put(root, source, BEFORE)
    put(
        root,
        test,
        TEST.replace(
            "assertTrue(new Price().within(3,3));", "new Price().within(3,3);"
        ),
    )
    result, code = engine.verify(root, run=True)
    print(
        json.dumps(
            {
                "case": "removed-assertion-rejected",
                "decision": result["decision"],
                "exit": code,
                "gaps": result.get("gaps"),
                "issues": [v["id"] for v in result.get("issues", [])],
            },
            ensure_ascii=False,
        ),
        flush=True,
    )
    assert code != 0 and result["decision"] != "checked", result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "repository",
        nargs="?",
        type=Path,
        help="JUnit cache for optional Gradle checks",
    )
    parser.add_argument(
        "--assertions",
        action="store_true",
        help="Also verify the engine rejects removed assertions",
    )
    parser.add_argument(
        "--gradle", default="gradle", help="Gradle executable on PATH or absolute path"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="warden-impact-") as directory:
        base = Path(directory).resolve()
        os.environ["XDG_STATE_HOME"] = str(base / "state")
        mavenroot = base / "maven"
        mavenroot.mkdir()
        maven(mavenroot)
        if args.assertions:
            assertionroot = base / "assertions"
            assertionroot.mkdir()
            assertions(assertionroot)
        if args.repository:
            os.environ["GRADLE_USER_HOME"] = str(base / "gradle-cache")
            gradleroot = base / "gradle"
            gradleroot.mkdir()
            gradle(gradleroot, args.repository.resolve(), args.gradle)
