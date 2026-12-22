#!/bin/sh
set -eu
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
url=https://github.com/bevelic/java-warden/releases/latest/download
curl --proto '=https' --proto-redir '=https' -fsSL "$url/java-warden.pyz" -o "$dir/java-warden.pyz"
curl --proto '=https' --proto-redir '=https' -fsSL "$url/SHA256SUMS" -o "$dir/SHA256SUMS"
python3 -I - "$dir" <<'PYTHON'
import hashlib, sys
from pathlib import Path
directory = Path(sys.argv[1])
asset = directory / "java-warden.pyz"
entry = hashlib.sha256(asset.read_bytes()).hexdigest() + "  " + asset.name
if entry not in (directory / "SHA256SUMS").read_text().splitlines():
    sys.exit("Release checksum mismatch")
PYTHON
python3 -I "$dir/java-warden.pyz" install "$@"
