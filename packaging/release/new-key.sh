#!/usr/bin/env bash
# Makes the key that signs all releases. Run it once on your own computer and keep the file safe:
#   1. Put its content into the GitHub secret RELEASE_SIGNING_KEY of this repository.
#   2. Keep a copy offline. Without this key, installed servers refuse new versions.
set -euo pipefail
file=${1:-easyradius-release.key}
[ ! -e "$file" ] || { echo "$file exists already." >&2; exit 1; }
(umask 077 && openssl genpkey -algorithm ed25519 -out "$file")
echo "Saved: $file"
