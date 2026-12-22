"""Assemble the internal installer from the exact public release and a sealed extension."""

import ast
import base64
import hashlib
import re
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parents[1]
directory = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "local"
launcher = (root / "bootstrap.py").read_text()
config = ast.parse(launcher)
files = next(
    ast.literal_eval(n.value)
    for n in config.body
    if isinstance(n, ast.Assign) and n.targets[0].id == "FILES"
)
tickets = re.findall(r'^TICKET = "([A-Za-z0-9+/=]+)"$', launcher, re.MULTILINE)
if len(tickets) != 1 or len(base64.b64decode(tickets[0], validate=True)) != 76:
    raise ValueError("Missing sealed download metadata")
sealed = (root / "distribution/fincone.sealed").read_bytes()
if len(sealed) < 1024 or b"def inspect(" in sealed or b"FOCUS =" in sealed:
    raise ValueError("Unexpected edition data")
main = launcher.replace(tickets[0], "").encode()
artifact = directory / "java-warden-fincone.pyz"
with (
    zipfile.ZipFile(directory / "java-warden.pyz") as base,
    zipfile.ZipFile(artifact, "w") as package,
):
    if set(base.namelist()) != set(files) | {
        "__main__.py",
        "edition.py",
        "LICENSE",
        "bootstrap.py",
    }:
        raise ValueError("Update the shared runtime file list")

    def put(name, content):
        package.writestr(
            zipfile.ZipInfo(name), content, compress_type=zipfile.ZIP_DEFLATED
        )

    put("__main__.py", main)
    put("payload.sealed", sealed)
    put("launcher.pyz", (directory / "java-warden.pyz").read_bytes())
    put("LICENSE", base.read("LICENSE"))
    put("NOTICE.md", (root / "distribution/NOTICE.md").read_bytes())
    for name in files:
        text = (
            base.read(name)
            .decode()
            .replace("java-warden", "java-warden-fincone")
            .replace("Java 守望者", "Java 守望者 · Fincone")
        )
        put("core/" + name, text.encode())
print(artifact.name, hashlib.sha256(artifact.read_bytes()).hexdigest())
