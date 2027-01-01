#!/usr/bin/env bash
# Makes a folder with release files ready to publish: the list of checksums, its signature,
# and the install.sh that carries the public key.
#   packaging/release/sign.sh <folder> <private key file (Ed25519, PEM)>
set -euo pipefail
cd "$(dirname "$0")/../.."
folder=$(realpath "$1") key=$(realpath "$2")
public=$(openssl pkey -in "$key" -pubout | sed '/^-----/d' | tr -d '\n')
[[ $public =~ ^[A-Za-z0-9+/=]{60}$ ]] || { echo "This is not an Ed25519 key." >&2; exit 1; }
sed "s|^RELEASE_KEY=.*|RELEASE_KEY=\"$public\"|" install.sh >"$folder/install.sh"
grep -qF "\"$public\"" "$folder/install.sh"
cd "$folder"
rm -f SHA256SUMS SHA256SUMS.sig
find . -maxdepth 1 -type f -printf '%f\n' | sort | xargs sha256sum >SHA256SUMS
openssl pkeyutl -sign -inkey "$key" -rawin -in SHA256SUMS -out SHA256SUMS.sig
openssl pkey -in "$key" -pubout -out /dev/stdout |
	openssl pkeyutl -verify -pubin -inkey /dev/stdin -rawin -in SHA256SUMS -sigfile SHA256SUMS.sig
