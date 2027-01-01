#!/usr/bin/env bash
# Real login requests to a running server, sent with FreeRADIUS's own test program.
#   tests/radius-e2e/run.sh docker     against docker compose
#   tests/radius-e2e/run.sh server     on a server made by install.sh (as root)
set -euo pipefail
cd "$(dirname "$0")/../.."
python=/opt/easyradius/current/python/bin/python3
case "${1:-docker}" in
docker)
	inside() { docker compose exec -T api "$@"; }
	radclient() { docker compose exec -T radius radclient "$@"; }
	host=radius
	;;
server)
	inside() { "$@"; }
	radclient() { command radclient "$@"; }
	host=127.0.0.1
	;;
esac
run() { inside sh -c 'set -a; . /etc/easyradius/app.env; export ER_RADIUS_HOST="${ER_RADIUS_HOST:-127.0.0.1}"; exec "$0" -I -c "$1"' "$python" "$1"; }

number=0 failed=0
check() { # check "what" "expected pattern" "output"
	number=$((number + 1))
	if grep -qE -- "$2" <<<"$3"; then
		echo "ok   $number  $1"
	else
		echo "FAIL $number  $1"
		echo "     expected: $2"
		sed 's/^/     | /' <<<"$3"
		failed=$((failed + 1))
	fi
}
send() { # send kind secret attributes...   prints what radclient saw
	local kind=$1 secret=$2
	shift 2
	printf '%s\n' "$@" | radclient -x -r 1 -t 2 "$host" "$kind" "$secret" 2>&1 || true
}

read -r name password secret < <(run '
from easyradius.core import system
from easyradius.core.db import system_session
with system_session() as db:
    found = system.radius_login(db)
    print(found.username, found.password, found.secret)')
user="User-Name = \"$name\"" good="User-Password = \"$password\"" seal="Message-Authenticator = 0x00"

echo "FreeRADIUS answers"
check "Status-Server: the server says that it is alive" "Access-Accept" "$(send status "$secret" "$seal")"
check "PAP: the right password is accepted" "Access-Accept" "$(send auth "$secret" "$user" "$good" "$seal")"
check "the answer carries a Message-Authenticator" "Message-Authenticator = 0x[0-9a-f]{32}" \
	"$(send auth "$secret" "$user" "$good" "$seal" | sed -n '/Received/,$p')"

echo "FreeRADIUS refuses"
check "a wrong password" "Access-Reject" "$(send auth "$secret" "$user" 'User-Password = "wrong"' "$seal")"
check "an empty password" "Access-Reject" "$(send auth "$secret" "$user" 'User-Password = ""' "$seal")"
check "no password at all" "Access-Reject" "$(send auth "$secret" "$user" "$seal")"
check "an unknown name" "Access-Reject" "$(send auth "$secret" 'User-Name = "nobody"' "$good" "$seal")"
check "a name that tries to change the database question" "Access-Reject" \
	"$(send auth "$secret" "User-Name = \"x' OR '1'='1\"" "$good" "$seal")"
# radclient always adds the Message-Authenticator, so this request is made by hand (RFC 2865).
by_hand() { # by_hand True|False: with the seal, or without
	run "
import hashlib, hmac, os, socket
secret, name, password = b'$secret', b'$name', b'$password'
token = os.urandom(16)
plain = password + bytes(-len(password) % 16)
hidden, last = b'', token
for at in range(0, len(plain), 16):
    last = bytes(a ^ b for a, b in zip(plain[at:at + 16], hashlib.md5(secret + last).digest()))
    hidden += last
body = bytes([1, len(name) + 2]) + name + bytes([2, len(hidden) + 2]) + hidden
def packet(seal):
    return bytes([1, 7]) + (20 + len(body) + len(seal)).to_bytes(2) + token + body + seal
data = packet(b'')
if $1:
    data = packet(bytes([80, 18]) + hmac.digest(secret, packet(bytes([80, 18]) + bytes(16)), 'md5'))
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as one:
    one.settimeout(3)
    one.sendto(data, (os.environ['ER_RADIUS_HOST'], 1812))
    try:
        print('answer', one.recv(4096)[0])
    except TimeoutError:
        print('silence')"
}
check "the same request made by hand, with Message-Authenticator, is accepted" "^answer 2" "$(by_hand True)"
check "without Message-Authenticator it gets no answer (Blast-RADIUS)" "^silence" "$(by_hand False)"
check "a wrong device password gets no answer" "No reply" "$(send auth wrong-secret "$user" "$good" "$seal")"

echo "Changes of the configuration"
apply() { # apply "python that changes files"
	run "
import json
from easyradius.core import configure, crypto, helper, system
from easyradius.core.db import system_session
from easyradius.core.models import ConfigVersion
from easyradius.radius.fr3.server import FreeRadius3
from sqlalchemy import select
with system_session() as db:
    now = db.scalars(select(ConfigVersion).where(ConfigVersion.status == 'active')).one()
    files = json.loads(crypto.decrypt(now.archive_enc, f'config_versions.{now.checksum.hex()}'))
    login = system.radius_login(db)
$1
answer = helper.ask('config_apply', version=999999, files=files, check=FreeRadius3._check(login))
print(answer['result'], answer.get('output', '')[-300:])"
}
check "a broken configuration is refused before it is used" "^rejected" \
	"$(apply 'files["sites-enabled/main"] += "\nthis is { not a configuration\n"')"
check "logins still work afterwards" "Access-Accept" "$(send auth "$secret" "$user" "$good" "$seal")"
check "a configuration that refuses everybody is rolled back" "^rolled_back" \
	"$(apply 'files["sites-enabled/main"] = files["sites-enabled/main"].replace("authorize {", "authorize {\n reject\n", 1)')"
check "logins work again afterwards" "Access-Accept" "$(send auth "$secret" "$user" "$good" "$seal")"

inside easyradius config apply --force >/dev/null &
sleep 1
during=$(printf '%s\n' "$user" "$good" "$seal" | radclient -x -r 4 -t 2 "$host" auth "$secret" 2>&1 || true)
wait
check "a login during a restart succeeds with the usual repeats of a router" "Access-Accept" "$during"

echo
if [ "$failed" -gt 0 ]; then
	echo "$failed of $number checks failed"
	exit 1
fi
echo "All $number checks passed"
