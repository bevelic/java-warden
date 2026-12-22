"""Make a self-contained installer from a fixed list, with no local settings or data."""

import hashlib
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent.parent
files = [
    "adapters.py",
    "edition.py",
    "builds.py",
    "checks.py",
    "engine.py",
    "warden.py",
    "workspace.py",
    "SKILL.md",
]
main = f"""from pathlib import Path
import runpy, sys, tempfile, zipfile
with tempfile.TemporaryDirectory(prefix='java-warden-') as folder:
    with zipfile.ZipFile(sys.argv[0]) as archive:
        for name in {files!r}:
            (Path(folder)/name).write_bytes(archive.read(name))
    sys.path.insert(0,folder)
    runpy.run_path(str(Path(folder)/'warden.py'),run_name='__main__')
"""
output = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "local" / "java-warden.pyz"
output.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(output, "w") as archive:
    archive.writestr(zipfile.ZipInfo("LICENSE"), (root / "LICENSE").read_bytes())
    for name in files + ["__main__.py"]:
        payload = (
            main.encode()
            if name == "__main__.py"
            else (root / "warden" / name).read_bytes()
        )
        archive.writestr(
            zipfile.ZipInfo(name), payload, compress_type=zipfile.ZIP_DEFLATED
        )
print(output.name, hashlib.sha256(output.read_bytes()).hexdigest())
