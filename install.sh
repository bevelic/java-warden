#!/bin/sh
set -eu
if ! command -v python3 >/dev/null 2>&1 || ! python3 -I -c 'import sys;sys.exit(sys.version_info < (3,9))'; then
  echo '× 需要 Python 3.9 或更高版本，请安装后重试。' >&2
  exit 3
fi
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
url=https://github.com/bevelic/java-warden/releases/latest/download
fetch() {
  curl --connect-timeout 12 --max-time 120 --retry 2 --proto '=https' --proto-redir '=https' -fsSL "$url/$1" -o "$dir/$1" || {
    echo "× 无法从 GitHub 下载 $1，请检查网络后重试。" >&2
    exit 3
  }
}
case " $* " in
  *" --json "*) ;;
  *) echo '› 正在下载并核对 Java 守望者发行包…' >&2 ;;
esac
fetch java-warden.pyz
fetch SHA256SUMS
python3 -I - "$dir" <<'PYTHON'
import hashlib, sys
from pathlib import Path
directory = Path(sys.argv[1])
asset = directory / "java-warden.pyz"
entry = hashlib.sha256(asset.read_bytes()).hexdigest() + "  " + asset.name
if entry not in (directory / "SHA256SUMS").read_text().splitlines():
    sys.exit("发行包校验失败，请重新下载，未执行安装。")
PYTHON
python3 -I "$dir/java-warden.pyz" install "$@"
