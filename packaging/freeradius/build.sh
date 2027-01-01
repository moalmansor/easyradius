#!/usr/bin/env bash
# Builds the official FreeRADIUS release, unchanged, with its own Debian packaging.
# Runs inside a clean Ubuntu or Debian container: build.sh <output folder>
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
out=${1:?usage: build.sh <output folder>}
# shellcheck source=packaging/freeradius/version.env
. "$here/version.env"
# shellcheck source=/dev/null
. /etc/os-release
arch=$(dpkg --print-architecture)
export DEBIAN_FRONTEND=noninteractive

apt-get update -q
apt-get install -y -q --no-install-recommends \
  build-essential ca-certificates debhelper devscripts equivs fakeroot git quilt

work=$(mktemp -d)
git -C "$work" init -q src
cd "$work/src"
git fetch -q --depth 1 https://github.com/FreeRADIUS/freeradius-server.git "$FREERADIUS_COMMIT"
git checkout -q FETCH_HEAD
test "$(git rev-parse HEAD)" = "$FREERADIUS_COMMIT"
test "$(cat VERSION)" = "$FREERADIUS_VERSION"

# One version per system, so that a package for another system is never mixed in.
debian_version="${FREERADIUS_VERSION}-1easyradius1~${VERSION_CODENAME}"
dch -b -v "$debian_version" --force-distribution -D "$VERSION_CODENAME" \
  "Unchanged official release, built for $arch by the EasyRADIUS project." 2>/dev/null

fakeroot debian/rules debian/control
mk-build-deps --install --remove --tool 'apt-get -y -q --no-install-recommends' debian/control
DEB_BUILD_OPTIONS="parallel=$(nproc) nocheck" dpkg-buildpackage -b -uc

mkdir -p "$out"
cd "$work"
rm -f ./*-dbg_*.deb ./*-dbgsym_*.deb ./*-dbgsym_*.ddeb
target="freeradius-${FREERADIUS_VERSION}-${VERSION_CODENAME}-${arch}.tar"
tar --sort=name --owner=0 --group=0 --mtime='2026-11-26 12:00:00Z' -cf "$out/$target" ./*.deb
(cd "$out" && sha256sum "$target" > "$target.sha256")
ls -l "$out"
