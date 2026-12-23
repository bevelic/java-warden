"""Opt-in smoke test with a real Maven project, no live agent, no user config writes."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POM = """<project xmlns="http://maven.apache.org/POM/4.0.0">
  <modelVersion>4.0.0</modelVersion>
  <groupId>sample</groupId><artifactId>orders</artifactId><version>1</version>
  <properties>
    <maven.compiler.release>17</maven.compiler.release>
    <project.build.sourceEncoding>UTF-8</project.build.sourceEncoding>
  </properties>
  <dependencies><dependency>
    <groupId>org.junit.jupiter</groupId><artifactId>junit-jupiter</artifactId>
    <version>5.13.4</version><scope>test</scope>
  </dependency></dependencies>
  <build><plugins>
    <plugin><artifactId>maven-surefire-plugin</artifactId><version>3.5.4</version></plugin>
    <plugin><artifactId>maven-compiler-plugin</artifactId><version>3.14.1</version></plugin>
  </plugins></build>
</project>
"""
BEFORE = """package example;
public class Price {
    public boolean within(int price, int max) {
        return price < max;
    }
}
"""
TEST = """package example;
import org.junit.jupiter.api.Test;
import static org.junit.jupiter.api.Assertions.assertTrue;
class PriceTest {
    @Test void inclusive() { assertTrue(new Price().within(3,3)); }
}
"""


def require(value, detail):
    if not value:
        raise RuntimeError(str(detail))


def smoke(directory):
    bundle = directory / "test.pyz"
    project = directory / "example project"
    project.mkdir()
    env = dict(os.environ, XDG_STATE_HOME=str(directory / "state"))
    env.pop("PYTHONPATH", None)
    subprocess.run(
        [sys.executable, str(ROOT / "tools/package.py"), str(bundle)],
        check=True,
        env=env,
    )
    subprocess.run(["git", "init", "-q"], cwd=project, check=True, env=env)
    guide = project / "AGENTS.md"
    guide.write_bytes(b"Existing project rules\n")
    (project / "pom.xml").write_text(POM)
    runtime = project / ".java-warden/runtime/warden.py"

    def run(*args, status=0, hook=False, active=False):
        cmd = list(args) if hook else [sys.executable, *args, "--json"]
        payload = (
            json.dumps(
                {
                    "session_id": "test",
                    "prompt": "fix the price comparison",
                    "cwd": str(project),
                    "hook_event_name": "SessionStart"
                    if args[-1] == "start"
                    else "Stop",
                    "stop_hook_active": active,
                }
            )
            if hook
            else ""
        )
        result = subprocess.run(
            cmd,
            input=payload,
            capture_output=True,
            check=False,
            text=True,
            cwd=project,
            env=env,
            timeout=360,
        )
        require(
            result.returncode == status,
            (result.returncode, result.stdout[:700], result.stderr[:200]),
        )
        return json.loads(result.stdout)

    args = [
        bundle,
        "install",
        "--agents",
        "codex,claude,kimi,opencode,zcode",
        "--hooks",
        "--no-cli",
        "--profile",
        "layered",
    ]
    require(run(*args)["status"] == "installed", "install")
    require(not run(*args)["changed"], "not idempotent")
    require(run(runtime, "doctor")["status"] == "installed", "files")
    commands = []
    for client in (".codex/hooks.json", ".claude/settings.local.json"):
        groups = json.loads((project / client).read_text())["hooks"]
        start, stop = (
            shlex.split(groups[event][0]["hooks"][0]["command"])
            for event in ("SessionStart", "Stop")
        )
        require("hookSpecificOutput" in run(*start, hook=True), "start")
        commands.append(stop)
    main = project / "src/main/java/example/Price.java"
    test = project / "src/test/java/example/PriceTest.java"
    for file, source in [(main, BEFORE), (test, TEST)]:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source)
    for command in commands:
        require(
            run(*command, hook=True).get("decision") == "block", "missing verification"
        )
        require(not run(*command, hook=True), "loop")
    failed = run(runtime, "verify", "--run", status=1)
    require(failed["evidence"].get("location") == "PriceTest.java:5", failed)
    # The harness supplies a known fix. This is deliberately not an agent benchmark.
    main.write_text(BEFORE.replace("price < max", "price <= max"))
    passed = run(runtime, "verify", "--run")
    require(passed["evidence"]["passed"] == 1, passed)
    require(run(runtime, "verify", "--run").get("cached"), "duplicate execution")
    for command in commands:
        require(not run(*command, hook=True, active=True), "unexpected continuation")
    evidence = run(runtime, "doctor")
    require(
        evidence["levels"]["codex"] == evidence["levels"]["claude"] == 4,
        evidence["hook_events"],
    )
    main.write_text(BEFORE)
    require(
        run(runtime, "verify", status=2)["decision"] == "incomplete",
        "stale result reused",
    )
    require(
        run(runtime, "doctor")["verification"] == "expired", "doctor kept stale proof"
    )
    require(run(bundle, "uninstall")["status"] == "uninstalled", "uninstall")
    require(
        guide.read_bytes() == b"Existing project rules\n" and not runtime.exists(),
        "restore original",
    )
    print(
        "OK: five project entries, two simulated hook pairs, Maven failure at PriceTest.java:5, fix, cache hit, invalidation, restore"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="warden-smoke-") as directory:
        smoke(Path(directory).resolve())
