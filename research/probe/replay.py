"""Reproduce four bounded Java experiments. Never runs a target project or an agent."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import urllib.request
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent


def artifacts(work, jar_dir):
    jars = []
    for line in (ROOT / "artifacts.lock").read_text().splitlines():
        digest, coordinate = line.split()
        group, name, version = coordinate.split(":")
        filename = f"{name}-{version}.jar"
        if jar_dir:
            content = (jar_dir / filename).read_bytes()
        else:
            url = f"https://repo.maven.apache.org/maven2/{group.replace('.', '/')}/{name}/{version}/{filename}"
            with urllib.request.urlopen(url, timeout=40) as response:
                content = response.read()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError(f"Unexpected digest for {filename}")
        jar = work / filename
        jar.write_bytes(content)
        jars.append(str(jar))
    return os.pathsep.join(jars)


def run(work, args, expected=0):
    proc = subprocess.run(args, cwd=work, timeout=90, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    if proc.returncode != expected:
        raise RuntimeError(f"Exit {proc.returncode}, expected {expected}\n{proc.stdout[-2400:]}")
    return proc.stdout


def check(work, cp, stage, case, wanted, exit_code=0):
    report = work / f"{stage}-{case}"
    out = run(work, ["java", "-cp", str(work / stage) + os.pathsep + cp,
                     "org.junit.platform.console.ConsoleLauncher", "execute",
                     "--fail-if-no-tests", "--disable-ansi-colors", "--reports-dir", str(report),
                     "--select-class", "lab." + case], exit_code)
    suite = ET.parse(report / "TEST-junit-jupiter.xml")
    actual = {}
    for test in suite.findall(".//testcase"):
        key = test.attrib["name"].removesuffix("()")
        if key in actual or test.attrib["classname"] != f"lab.{case}":
            raise ValueError(f"Unexpected test: {test.attrib}")
        actual[key] = next((t for t in ("error", "failure", "skipped")
                            if test.find(t) is not None), "pass")
    if actual != wanted or (exit_code == 1 and "Architecture Violation" not in out):
        raise AssertionError(f"{stage} {case}: {actual}, expected {wanted}")
    print(stage, case, f"exit={exit_code}", actual)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    source = args.add_mutually_exclusive_group(required=True)
    source.add_argument("--jars", type=Path, help="Offline directory of pinned jars")
    source.add_argument("--fetch", action="store_true", help="Fetch the pinned jars from Maven Central")
    opts = args.parse_args()
    with tempfile.TemporaryDirectory(prefix="warden-research-") as root:
        work = Path(root)
        cp = artifacts(work, opts.jars)
        for stage in ("before", "after"):
            files = [str(p) for scope in ("common", stage)
                     for p in sorted((ROOT / scope).rglob("*.java"))]
            run(work, ["javac", "--release", "17", "-proc:none", "-cp", cp,
                       "-d", str(work / stage), *files])
            bad = stage == "before"
            check(work, cp, stage, "BoundaryTest",
                  {"dependency": "failure" if bad else "pass", "behavior": "pass"}, int(bad))
        check(work, cp, "after", "WriteTest",
              dict.fromkeys(("normal", "omitted", "clear", "inserts", "batch"), "pass"))
        check(work, cp, "after", "LogTest", {"causeReachesRenderedOutput": "pass"})
        check(work, cp, "after", "EmptyTest", {"required": "skipped"})
        print("All expected observations reproduced. EmptyTest did NOT run.")


if __name__ == "__main__":
    main()
