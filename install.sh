#!/bin/sh
set -eu
dir=$(mktemp -d)
trap 'rm -rf "$dir"' EXIT
url=https://github.com/bevelic/java-warden/releases/latest/download
curl --proto '=https' --proto-redir '=https' -fsSL "$url/java-warden.pyz" -o "$dir/java-warden.pyz"
curl --proto '=https' --proto-redir '=https' -fsSL "$url/SHA256SUMS" -o "$dir/SHA256SUMS"
(
  cd "$dir"
  if command -v sha256sum >/dev/null; then
    sha256sum -c SHA256SUMS
  else
    shasum -a 256 -c SHA256SUMS
  fi
)
python3 "$dir/java-warden.pyz" install "$@"
