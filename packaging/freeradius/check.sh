#!/usr/bin/env bash
# Proves that the packages from build.sh work on a clean system:
# they install, the modules load, and FreeRADIUS answers real logins.
# check.sh <folder with the .tar>
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
in=${1:?usage: check.sh <folder with the packages>}
# shellcheck source=packaging/freeradius/version.env
. "$here/version.env"
# shellcheck source=/dev/null
. /etc/os-release
arch=$(dpkg --print-architecture)
export DEBIAN_FRONTEND=noninteractive

(cd "$in" && sha256sum -c "freeradius-${FREERADIUS_VERSION}-${VERSION_CODENAME}-${arch}.tar.sha256")
work=$(mktemp -d)
tar -C "$work" -xf "$in/freeradius-${FREERADIUS_VERSION}-${VERSION_CODENAME}-${arch}.tar"
apt-get update -q
# shellcheck disable=SC2046
apt-get install -y -q --no-install-recommends $(find "$work" -regextype posix-extended -regex \
  '.*/(freeradius|freeradius-common|freeradius-config|freeradius-utils|libfreeradius3|freeradius-postgresql|freeradius-ldap)_[^/]*\.deb')

version=$(freeradius -v)
grep -q "Version ${FREERADIUS_VERSION}" <<<"$version"
libs=$(find /usr/lib/freeradius -name 'rlm_*.so')
for module in rlm_sql rlm_sql_postgresql rlm_ldap rlm_eap rlm_eap_peap rlm_eap_ttls rlm_eap_tls \
  rlm_eap_mschapv2 rlm_sqlcounter rlm_sqlippool rlm_pap rlm_chap rlm_mschap rlm_detail; do
  grep -q "/${module}\.so" <<<"$libs" || { echo "missing: $module"; exit 1; }
done

freeradius -XC >/tmp/check.log 2>&1 || { tail -40 /tmp/check.log; exit 1; }
password=$(head -c 18 /dev/urandom | base64 | tr -d '/+=')
sed -i "1i arm-check Cleartext-Password := \"$password\"" /etc/freeradius/mods-config/files/authorize
freeradius -f -l /tmp/radius.log &
for _ in $(seq 20); do
  if echo 'Message-Authenticator = 0x00' | radclient -q -r 1 -t 1 127.0.0.1 status testing123; then break; fi
done
radtest arm-check "$password" 127.0.0.1 0 testing123 | grep 'Access-Accept'
{ radtest arm-check wrong 127.0.0.1 0 testing123 || true; } | grep 'Access-Reject'
echo "OK: FreeRADIUS ${FREERADIUS_VERSION} works on ${PRETTY_NAME} (${arch})"
