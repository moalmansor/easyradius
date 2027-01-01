#!/usr/bin/env bash
# Tries the installer for real. Only for a throw-away machine: it installs and deletes things.
#   sudo tests/installer/run.sh <folder with the release files> <scenario...>
# The folder holds easyradius-<version>-linux-<arch>.tar.gz and, for ARM64, the FreeRADIUS packages.
# Scenarios: unsupported busy remote fresh again login tamper upgrade broken keep delete old-radius firewall
set -euo pipefail
here=$(cd "$(dirname "$0")/../.." && pwd)
files=$(realpath "$1")
shift
[ "$(id -u)" = 0 ] || { echo "Run as root." >&2; exit 1; }
work=/var/tmp/easyradius-test
arch=$(dpkg --print-architecture)
mkdir -p "$work"

title() { printf '\n######## %s\n' "$*"; }
fail() {
	echo "FAIL  $*" >&2
	tail -n 60 /var/log/easyradius/install.log >&2 || true
	journalctl --no-pager -n 60 -u freeradius -u caddy -u 'easyradius-*' >&2 || true
	exit 1
}
ok() { # ok "what" command...
	local what=$1
	shift
	"$@" >"$work/output" 2>&1 || { cat "$work/output"; fail "$what"; }
	echo "ok    $what"
}
not() { ! "$@"; }
fact() { runuser -u postgres -- psql -p "$(pg_lsclusters -h | awk '$1 == 18 {print $3}')" -d easyradius -Atc "$1"; }

# release <folder> [version]   A signed release, as the release workflow makes it.
release() {
	local folder=$work/$1 version=${2:-} bundle name
	rm -rf "${folder:?}"
	mkdir -p "$folder"
	cp "$files"/freeradius-*-"$arch".tar "$folder/" 2>/dev/null || true
	bundle=$(ls "$files"/easyradius-*-linux-"$arch".tar.gz)
	if [ -z "$version" ]; then
		cp "$bundle" "$folder/"
	else
		rm -rf "$work/unpacked"
		mkdir "$work/unpacked"
		tar -C "$work/unpacked" -xzf "$bundle"
		echo "$version" >"$work/unpacked/VERSION"
		if [ "$1" = broken ]; then break_it; fi
		name=easyradius-$version-linux-$arch.tar.gz
		tar -C "$work/unpacked" -czf "$folder/$name" .
	fi
	"$here/packaging/release/sign.sh" "$folder" "$work/release.key" >/dev/null
}
# A version that changes the database and then does not start: the way back must undo both.
break_it() {
	local head
	head=$(sed -n 's/^revision.*= "\(.*\)"/\1/p' "$work/unpacked"/migrations/versions/*.py | tail -n 1)
	cat >"$work/unpacked/migrations/versions/9999_broken.py" <<-END
		from alembic import op
		revision = "9999"
		down_revision = "$head"
		def upgrade():
		    op.execute("CREATE TABLE app.left_over (x int)")
		    op.execute("UPDATE app.tenants SET name = 'broken'")
	END
	cd "$work"/unpacked/python/lib/python3.*/site-packages/easyradius/api
	echo 'raise SystemExit("broken on purpose")' >>app.py
	rm __pycache__/app.*.pyc # Python would use this copy and never read the change
	cd "$here"
}
install_from() { # install_from <release folder> [options]
	local folder=$work/$1
	shift
	EASYRADIUS_RELEASE_URL=file://$folder bash "$folder/install.sh" --yes "$@"
}
# The way people do it: the script comes through a pipe, and the answers from a keyboard.
by_hand() { # by_hand <release folder> <options>   answers on standard input
	local folder=$work/$1
	shift
	EASYRADIUS_RELEASE_URL=file://$folder script -qec "cat '$folder/install.sh' | bash -s -- $*" /dev/null | tr -d '\r'
}
works() {
	ok "easyradius status is good" easyradius status
	ok "the web page answers" curl -fsSk --noproxy '*' https://127.0.0.1/
	ok "the web page on port 80 leads to HTTPS" sh -c "curl -sS --noproxy '*' -o /dev/null -w '%{redirect_url}' http://127.0.0.1/ | grep -q ^https://"
}

[ -s "$work/release.key" ] || openssl genpkey -algorithm ed25519 -out "$work/release.key"

unsupported() {
	title "A system that is not supported"
	release good
	if install_from good >"$work/screen"; then fail "it was installed"; fi
	cat "$work/screen"
	ok "it names the supported systems" grep -q "Ubuntu 24.04, Ubuntu 26.04, Debian 12 or Debian 13" "$work/screen"
	ok "nothing was changed" not test -e /opt/easyradius
}
busy() {
	title "Another program uses port 80"
	release good
	systemd-run -q --unit=other-web openssl s_server -accept 80 -nocert
	sleep 1
	if install_from good >"$work/screen"; then fail "it was installed"; fi
	ok "it names the port and the program" grep -q "Port 80 is already used by: openssl" "$work/screen"
	ok "nothing was changed" not test -e /opt/easyradius
	systemctl stop other-web
}
remote() {
	title "Somebody uses this server over SSH on an unusual port, and another program runs here"
	apt-get update -q >/dev/null
	DEBIAN_FRONTEND=noninteractive apt-get install -y -q openssh-server >/dev/null
	printf 'Port 2222\n' >/etc/ssh/sshd_config.d/port.conf
	systemctl disable -q --now ssh.socket 2>/dev/null || true
	mkdir -p /run/sshd
	systemctl enable -q ssh
	systemctl restart ssh
	systemd-run -q --unit=other-program openssl s_server -accept 7777 -nocert
	for _ in $(seq 20); do [ -n "$(ss -Hltn 'sport = :7777')" ] && break || sleep 0.5; done
	ok "SSH answers on port 2222" sh -c 'ss -Hltn "sport = :2222" | grep -q .'
}
fresh() {
	title "A new installation"
	release good
	local start=$SECONDS
	# Enter takes the recommended answer, and shows that the connection still works.
	while sleep 1; do echo || break; done | by_hand good | tee "$work/screen" || true
	grep -q "is ready" "$work/screen" || fail "the installer ended with an error"
	ok "it asks before it turns on the firewall" grep -q "Turn on the firewall?" "$work/screen"
	ok "it asks to confirm the connection" grep -q "Press Enter to show that you are still connected" "$work/screen"
	echo "      took $((SECONDS - start)) seconds"
	ok "the last lines say what to open" grep -qE 'Open https://[^ ]+ in your browser to start setup' "$work/screen"
	ok "a setup code is shown" grep -qE 'Setup code:  [A-Za-z0-9-]{8,}' "$work/screen"
	code=$(sed -n 's/.*Setup code:  //p' "$work/screen")
	ok "the setup code is not in the log" not grep -qF "$code" /var/log/easyradius/install.log
	works
	ok "no password is in the log" not grep -qF "$(sed -n 's/.*er_app:\([^@]*\)@.*/\1/p' /etc/easyradius/app.env)" /var/log/easyradius/install.log
	ok "secrets are readable only for root" sh -c '[ "$(stat -c "%a %U" /etc/easyradius/app.env /etc/easyradius/owner.env | sort -u)" = "600 root" ]'
	ok "the web application can't read the owner's password" not runuser -u easyradius -- cat /etc/easyradius/owner.env
	ok "other users of the server can't go around the web server" not runuser -u nobody -- curl -s --unix-socket /run/easyradius/api.sock http://localhost/healthz
	ok "FreeRADIUS is 3.2.11 or newer" sh -c 'freeradius -v | grep -qE "Version 3\.2\.(1[1-9]|[2-9][0-9])"'
	ok "the database accepts only this machine" sh -c '! ss -Hltn | grep ":543[0-9] " | grep -qvE "127\.0\.0\.1|\[::1\]"'
	ok "port 3799 is closed" sh -c '[ -z "$(ss -Hlnu "sport = :3799")" ]'
	ok "all services start with the server" systemctl is-enabled easyradius-api easyradius-worker easyradius-agent freeradius caddy postgresql
}
again() {
	title "Running it again"
	local before after
	before=$(sha256sum /etc/easyradius/{app.env,owner.env,master.key,web/Caddyfile}; fact "SELECT id FROM app.tenants")
	install_from good >"$work/screen" || { cat "$work/screen"; fail "the second run"; }
	after=$(sha256sum /etc/easyradius/{app.env,owner.env,master.key,web/Caddyfile}; fact "SELECT id FROM app.tenants")
	ok "keys, passwords and data are the same" test "$before" = "$after"
	works
	title "Many restarts"
	restarts() {
		for _ in $(seq 20); do
			systemctl reset-failed easyradius-api # systemd limits quick restarts
			systemctl restart easyradius-api
			[ "$(stat -c %G /run/easyradius)" = caddy ] || return 1
		done
	}
	ok "the web server can always reach the application" restarts
	title "Repairing a damaged installation"
	systemctl stop freeradius easyradius-api
	rm -rf /opt/easyradius/current/web /etc/easyradius/radius/active /etc/systemd/system/easyradius-api.service
	install_from good --bundle "$(ls "$work"/good/easyradius-*.tar.gz)" >"$work/screen" || { cat "$work/screen"; fail "the repair"; }
	works
}
login() {
	title "Real logins"
	"$here/tests/radius-e2e/run.sh" server || fail "the login tests"
}
tamper() {
	title "Changed downloads are refused"
	local folder=$work/good copy=$work/tampered
	rm -rf "${copy:?}"
	cp -a "$folder" "$copy"
	refuse() { # refuse "what" "sentence"
		if EASYRADIUS_RELEASE_URL=file://$copy bash "$copy/install.sh" --yes --upgrade >"$work/screen" 2>&1; then fail "$1 was accepted"; fi
		grep -q "$2" "$work/screen" || { cat "$work/screen"; fail "$1: another error than expected"; }
		echo "ok    refused: $1"
	}
	echo "0000  extra" >>"$copy/SHA256SUMS"
	refuse "a changed list" "not signed by the EasyRADIUS project"
	release changed 9.0.0
	openssl genpkey -algorithm ed25519 -out "$work/other.key"
	rm -rf "${copy:?}"
	cp -a "$work/changed" "$copy"
	"$here/packaging/release/sign.sh" "$copy" "$work/other.key" >/dev/null
	cp "$folder/install.sh" "$copy/install.sh"
	refuse "a release signed with another key" "not signed by the EasyRADIUS project"
	rm -rf "${copy:?}"
	cp -a "$work/changed" "$copy"
	echo x >>"$(ls "$copy"/easyradius-*.tar.gz)"
	refuse "a changed program file" "damaged or changed"
	works
}
upgrade() {
	title "An upgrade keeps everything"
	fact "UPDATE app.tenants SET name = 'Blue Cafe'" >/dev/null
	release newer 9.1.0
	install_from newer --upgrade || fail "the upgrade"
	ok "the new version runs" grep -qx 9.1.0 /opt/easyradius/current/VERSION
	ok "the data is still there" test "$(fact 'SELECT name FROM app.tenants')" = "Blue Cafe"
	ok "a backup was saved" sh -c 'ls /var/backups/easyradius/*.erb'
	works
	install_from newer --upgrade | grep "already have the newest version" >/dev/null || fail "the second upgrade"
	echo "ok    upgrading again changes nothing"
	if install_from good --upgrade >"$work/screen"; then fail "an older version was accepted"; fi
	ok "an older version is refused" grep -q "older than yours" "$work/screen"
}
broken() {
	title "An upgrade that fails goes back by itself"
	release broken 9.2.0
	if install_from broken --upgrade >"$work/screen" 2>&1; then fail "the broken version was accepted"; fi
	cat "$work/screen"
	ok "it says that the old version runs again" grep -q "EasyRADIUS 9.1.0 is running again" "$work/screen"
	ok "the old version runs" grep -qx 9.1.0 /opt/easyradius/current/VERSION
	ok "the data is as before" test "$(fact 'SELECT name FROM app.tenants')" = "Blue Cafe"
	ok "nothing of the broken version is left in the database" test "$(fact "SELECT to_regclass('app.left_over') IS NULL")" = t
	works
}
keep() {
	title "Uninstalling without deleting the data, and coming back"
	install_from newer --uninstall || fail "the uninstaller"
	ok "the program is gone" not test -e /opt/easyradius
	ok "the services are gone" not systemctl cat easyradius-api
	ok "the web page is gone" not curl -sk --noproxy '*' --max-time 3 https://127.0.0.1/
	ok "the data is still there" test "$(fact 'SELECT name FROM app.tenants')" = "Blue Cafe"
	install_from newer >"$work/screen" || { cat "$work/screen"; fail "installing again"; }
	ok "the data is used again" test "$(fact 'SELECT name FROM app.tenants')" = "Blue Cafe"
	works
}
delete() {
	title "Uninstalling and deleting everything"
	printf 'n\n' | by_hand newer --uninstall >"$work/screen" || true
	ok "answering no changes nothing" grep -q "Nothing was changed" "$work/screen"
	works
	printf 'y\nn\ny\n' | by_hand newer --uninstall | tee "$work/screen"
	ok "it asks separately about the data" grep -q "Also delete your data for good" "$work/screen"
	ok "nothing is left" sh -c '! ls -d /opt/easyradius /etc/easyradius /var/lib/easyradius /etc/systemd/system/easyradius-* /etc/apt/sources.list.d/easyradius-* 2>/dev/null | grep .'
	ok "the packages are gone" not dpkg -s caddy
	ok "the account is gone" not getent passwd easyradius
}
old-radius() {
	title "A server that already runs FreeRADIUS"
	apt-get update -q >/dev/null
	DEBIAN_FRONTEND=noninteractive apt-get install -y -q freeradius freeradius-utils >/dev/null
	echo 'old-user Cleartext-Password := "old-password"' >>/etc/freeradius/3.0/mods-config/files/authorize
	systemctl restart freeradius
	release good
	local before version
	version=$(freeradius -v | sed -n 1p)
	before=$(find /etc/freeradius/ -type f -exec sha256sum {} + | sort)
	if install_from good >"$work/screen"; then fail "it was replaced without a question"; fi
	ok "with --yes alone it stops" grep -q "never replaced silently" "$work/screen"
	ok "and the old one still runs" systemctl is-active freeradius
	install_from good --replace-freeradius || fail "the installer"
	works
	ok "the old settings are saved" sh -c 'tar -tzf /var/backups/easyradius/old-freeradius-*.tar.gz | grep -q authorize'
	unchanged() { # every old file is still there with the same content; the newer package may add others
		[ -z "$(comm -23 <(echo "$before") <(find /etc/freeradius/ -type f -exec sha256sum {} + | sort))" ]
	}
	ok "the old files are unchanged" unchanged
	install_from good --uninstall --delete-data || fail "the uninstaller"
	ok "the old files are still unchanged" unchanged
	ok "the version is the one from before" test "$(freeradius -v | sed -n 1p)" = "$version"
	ok "the old FreeRADIUS answers again" sh -c 'radtest old-user old-password 127.0.0.1 0 testing123 | grep -q Access-Accept'
}
firewall() {
	title "Firewall"
	ok "it is on" sh -c 'ufw status | grep -q "^Status: active"'
	for port in 2222/tcp 7777/tcp 80/tcp 443/tcp 1812/udp 1813/udp; do
		ok "$port is open" sh -c "ufw status | grep -qE '^$port +ALLOW'"
	done
	ok "3799 and the database are not open" sh -c '! ufw status | grep -qE "^(3799|543[0-9])"'
	ok "the safety timer is gone" not systemctl is-active easyradius-firewall-safety.timer
}

for scenario in "$@"; do "$scenario"; done
echo
echo "All installer checks passed: $*"
