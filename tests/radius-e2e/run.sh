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
	beside() { docker compose exec -T radius "$@"; } # where FreeRADIUS and the helper run
	database() { docker compose "$1" db; }
	service_log() { docker compose logs --since 30s radius; }
	host=radius
	;;
server)
	inside() { "$@"; }
	beside() { command "$@"; } # "command": not the function radclient below
	database() { systemctl "$1" postgresql; }
	service_log() { journalctl --no-pager --since -30s -u freeradius -u 'easyradius-*' && grep Udp: /proc/net/snmp && cat /proc/loadavg; }
	host=127.0.0.1
	;;
esac
radclient() { beside radclient "$@"; }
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
		echo "     what the services wrote until $(date +%T):"
		service_log 2>&1 | tail -n 40 | sed 's/^/     > /' || true
		failed=$((failed + 1))
	fi
}
# radclient sometimes stops without waiting: when the second changes right after it sent the only try (-r 1).
# Then it prints neither an answer nor "No reply". Only in that case it is asked again; a real silence still fails.
patient() { # patient options...   the attributes come from the input
	local request found
	request=$(cat)
	for _ in 1 2 3; do
		found=$(radclient "$@" 2>&1 <<<"$request" || true)
		if grep -E '^Received|No reply from server' <<<"$found" >/dev/null; then break; fi
	done
	printf '%s\n' "$found"
}
send() { # send kind secret attributes...   prints what radclient saw
	local kind=$1 secret=$2
	shift 2
	printf '%s\n' "$@" | patient -x -r 1 -t 2 "$host" "$kind" "$secret"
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

echo "A router, a user and a voucher, as the web pages make them"
people='
import sys
from sqlalchemy import select, text
from easyradius.core import access
from easyradius.core.db import system_session
from easyradius.core.models import Device, Plan, Site, Tenant, User, Voucher, VoucherBatch
from easyradius.core.crypto import random_id
from uuid import UUID
from ipaddress import ip_address
new = lambda: UUID(bytes=random_id())
'
read -r token <<<"$(run "$people"'
with system_session() as db:
    tenant = db.scalars(select(Tenant)).first()
    site = db.scalars(select(Site).where(Site.tenant_id == tenant.id)).first()
    plan = Plan(id=new(), tenant_id=tenant.id, name="e2e", priority=99999, down_kbps=10000, up_kbps=2000, max_devices=1)
    router = Device(id=new(), tenant_id=tenant.id, site_id=site.id, name="e2e", address=ip_address("127.0.0.9"),
                    brand_key="mikrotik", profile="mikrotik")
    secret = access.new_device_password()
    access.set_device_password(router, secret)
    db.add_all([plan, router])
    db.flush()
    person = User(id=new(), tenant_id=tenant.id, username="e2e-sara", plan_id=plan.id)
    db.add(person)
    batch = VoucherBatch(id=new(), tenant_id=tenant.id, plan_id=plan.id, name="e2e", quantity=1)
    db.add(batch)
    db.flush()
    code = User(id=new(), tenant_id=tenant.id, username="e2ecode2", kind="voucher", plan_id=plan.id)
    db.add(code)
    db.flush()
    db.add(Voucher(user_id=code.id, batch_id=batch.id, serial=1))
    access.set_password(db, person, "correct-horse-7")
    access.write_plan_answers(db, plan)
access.sync_devices()
print(secret)' | tail -1)"
clean() {
	run "$people"'
with system_session() as db:
    for table, column in (("users", "username"), ("voucher_batches", "name"), ("plans", "name"), ("devices", "name")):
        db.execute(text("DELETE FROM app." + table + " WHERE " + column + "::text LIKE :e"), {"e": "e2e%"})
access.sync_devices()' >/dev/null
}
trap clean EXIT
[ -n "$token" ] || exit 1
# ask kind port attributes...   like the router with the address 127.0.0.9
ask() {
	local kind=$1 port=$2
	shift 2
	printf '%s\n' 'Packet-Src-IP-Address = 127.0.0.9' 'NAS-IP-Address = 127.0.0.9' "$@" "$seal" |
		patient -x -r 1 -t 3 "127.0.0.1:$port" "$kind" "$token"
}
sara='User-Name = "e2e-sara"' phone='Calling-Station-Id = "02-00-00-00-00-09"'
found=$(ask auth 1812 "$sara" 'User-Password = "correct-horse-7"' "$phone")
check "a user signs in through the router" "Access-Accept" "$found"
check "the router gets the speed in its own words" 'Mikrotik-Rate-Limit = "2M/10M"|Mikrotik-Rate-Limit = "2000k/10000k"' "$found"
check "MS-CHAP, as for Wi-Fi and VPN" "Access-Accept" "$(ask auth 1812 "$sara" 'MS-CHAP-Password = "correct-horse-7"' "$phone")"
check "a wrong password is refused" "Access-Reject" "$(ask auth 1812 "$sara" 'User-Password = "wrong"' "$phone")"
check "a voucher needs only its code, in any writing" "Access-Accept" \
	"$(ask auth 1812 'User-Name = "E2EC-ODE2"' 'User-Password = ""' "$phone")"
check "the router reports who is connected" "Accounting-Response" \
	"$(seal='' ask acct 1813 "$sara" "$phone" 'Acct-Status-Type = Start' 'Acct-Session-Id = "e2e-1"')"
check "one device more than the plan allows is refused" "Access-Reject" \
	"$(ask auth 1812 "$sara" 'User-Password = "correct-horse-7"' 'Calling-Station-Id = "02-00-00-00-00-0A"')"
ask acct 1813 "$sara" "$phone" 'Acct-Status-Type = Stop' 'Acct-Session-Id = "e2e-1"' >/dev/null
check "after it has left, the other device may sign in" "Access-Accept" \
	"$(ask auth 1812 "$sara" 'User-Password = "correct-horse-7"' 'Calling-Station-Id = "02-00-00-00-00-0A"')"
check "nobody opens the admin page of the router with a Wi-Fi password" "Access-Reject" \
	"$(ask auth 1812 "$sara" 'User-Password = "correct-horse-7"' 'Service-Type = Login-User')"

echo "Allowances, and commands to the router"
# The router reports: report Kind seconds megabytes
report() {
	seal='' ask acct 1813 "$sara" "$phone" "Acct-Status-Type = $1" 'Acct-Session-Id = "e2e-2"' "Acct-Session-Time = $2" \
		"Acct-Output-Octets = $(($3 * 1000000))"
}
used() { # until the database has counted this many megabytes, at most 40 seconds
	run "$people"'
import time
found = None
for _ in range(80):
    try:
        with system_session() as db:
            found = db.scalar(text("SELECT sum(bytes_out) / 1000000 FROM radius.usage_daily d JOIN app.users u ON u.id = d.user_id"
                                   " WHERE u.username = :n"), {"n": "e2e-sara"})
    except Exception as error:
        found = type(error).__name__
    if str(found).split(".")[0] == "'"$1"'":
        break
    time.sleep(0.5)
print("counted", str(found).split(".")[0])'
}
run "$people"'
with system_session() as db:
    plan = db.scalars(select(Plan).where(Plan.name == "e2e")).one()
    plan.data_limit_bytes, plan.data_period, plan.max_devices = 100_000_000, "month", None'
report Start 0 0 >/dev/null
check "the router reports 40 MB" "Accounting-Response" "$(report Interim-Update 60 40)"
check "they are counted" "^counted 40$" "$(used 40)"
check "the router hears how much is left" "Mikrotik-Total-Limit = 60000000" "$(ask auth 1812 "$sara" 'User-Password = "correct-horse-7"' "$phone")"
database stop >/dev/null 2>&1
found=$(report Interim-Update 120 70)
database start >/dev/null 2>&1
check "a report while the database is away is taken" "Accounting-Response" "$found"
check "and counted when the database is back" "^counted 70$" "$(used 70)"
# A small router that listens for commands on 127.0.0.9:3799 and says yes to the first one.
beside "$python" -I -c "
import hashlib, socket
secret = b'$token'
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as one:
    one.settimeout(60)
    one.bind(('127.0.0.9', 3799))
    asked, sender = one.recvfrom(4096)
    right = asked[4:20] == hashlib.md5(asked[:4] + bytes(16) + asked[20:] + secret).digest()
    head = bytes([asked[0] + 1, asked[1], 0, 20])
    one.sendto(head + hashlib.md5(head + asked[4:20] + secret).digest(), sender)
print('asked', asked[0], 'signed', right, 'for sara', b'e2e-sara' in asked)" >/tmp/er-e2e-router 2>&1 &
router=$!
sleep 1
report Interim-Update 180 110 >/dev/null
wait "$router" || true
check "after 110 of 100 MB the router is told to disconnect" "^asked 40 signed True for sara True" "$(cat /tmp/er-e2e-router)"
rm -f /tmp/er-e2e-router
report Stop 181 110 >/dev/null
check "and the next sign-in is refused" "Access-Reject" "$(ask auth 1812 "$sara" 'User-Password = "correct-horse-7"' "$phone")"
run "$people"'
with system_session() as db:
    db.scalars(select(Plan).where(Plan.name == "e2e")).one().data_limit_bytes = None
    db.scalars(select(User).where(User.username == "e2e-sara")).one().status = "disabled"'
check "a disabled user is refused at once" "Access-Reject" "$(ask auth 1812 "$sara" 'User-Password = "correct-horse-7"' "$phone")"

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
