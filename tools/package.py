"""Make a self-contained installer from a fixed list, with no local settings or data."""

import hashlib
import os
import re
import sys
import zipfile
from pathlib import Path

root = Path(__file__).resolve().parent.parent
version = os.environ.get("WARDEN_VERSION") or (
    "v0.1." + os.environ["GITHUB_RUN_NUMBER"]
    if "GITHUB_RUN_NUMBER" in os.environ
    else "dev"
)
if not re.fullmatch(r"(dev|v[0-9]+\.[0-9]+\.[0-9]+)", version):
    raise ValueError("无效版本号")
sys.path.insert(0, str(root / "warden"))
import components

files = list(components.RUNTIME)
main = f"""from pathlib import Path
import runpy, sys, tempfile, zipfile
sys._warden_archive=Path(sys.argv[0]).resolve()
with tempfile.TemporaryDirectory(prefix='java-warden-') as folder:
    with zipfile.ZipFile(sys.argv[0]) as archive:
        for name in {files!r}:
            (Path(folder)/name).write_bytes(archive.read(name))
    sys.path.insert(0,folder)
    sys.dont_write_bytecode=True
    import command
    try:
        sys.argv[1:]=command.arguments(sys.argv[1:])
        command.select_rules(folder)
    except (OSError,ValueError,KeyError,TypeError) as exc:
        import json
        message = str(exc)
        if "--json" in sys.argv or sys.argv[1:2] == ["hook"]:
            message = json.dumps({{"error":message}},ensure_ascii=False)
        print(message,file=sys.stderr)
        sys.exit(3)
    runpy.run_path(str(Path(folder)/'warden.py'),run_name='__main__')
"""
output = Path(sys.argv[1]) if len(sys.argv) > 1 else root / "local" / "java-warden.pyz"
output.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(output, "w") as archive:
    archive.writestr(zipfile.ZipInfo("LICENSE"), (root / "LICENSE").read_bytes())
    archive.writestr(
        zipfile.ZipInfo("bootstrap.py"), (root / "bootstrap.py").read_bytes()
    )
    for name in files + ["__main__.py"]:
        payload = (
            main.encode()
            if name == "__main__.py"
            else (root / "warden" / name).read_bytes()
        )
        if name == "components.py":
            payload = components.frozen()
        if name == "terminal.py":
            payload = payload.replace(
                b'VERSION = "dev"', f'VERSION = "{version}"'.encode()
            )
        archive.writestr(
            zipfile.ZipInfo(name), payload, compress_type=zipfile.ZIP_DEFLATED
        )
print(output.name, hashlib.sha256(output.read_bytes()).hexdigest())
