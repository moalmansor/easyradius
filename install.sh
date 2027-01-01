#!/usr/bin/env bash
# EasyRADIUS installer
#
#   curl -fsSL https://github.com/moalmansor/easyradius/releases/latest/download/install.sh | sudo bash
#
# Options:  curl -fsSL … | sudo bash -s -- --upgrade
#   --upgrade              install the newest version and keep everything you made
#   --uninstall            remove EasyRADIUS; asks separately before deleting your data
#   --address ADDRESS      the address people use for this server, if it is not the one of this machine
#   --yes                  do not ask; take the safe answer everywhere
#   --replace-freeradius   with --yes: go on even if this server already runs FreeRADIUS (a backup is made)
#   --delete-data          with --yes --uninstall: also delete the database, keys and settings
#   --bundle FILE          install from a file you built or checked yourself, without a download
#   --freeradius FILE      ARM64 with --bundle: the .tar with the FreeRADIUS packages
#
# The installer can be run again at any time. It continues or repairs, and never starts from zero.
# Copyright (C) 2026-2027 the EasyRADIUS authors. License: GPL-2.0-or-later.

set -Eeuo pipefail
# With pipefail a reader that stops early (head, grep -q) makes the command before it fail. So none is used here.
umask 022

REPOSITORY=moalmansor/easyradius
# The release workflow writes the public key of the project here. Every download is checked with it.
RELEASE_KEY="@RELEASE_PUBLIC_KEY@"
MINIMUM_MEMORY=1000 # MB
MINIMUM_DISK=8      # GB

STATE=/etc/easyradius
LIBRARY=/var/lib/easyradius
RELEASES=/opt/easyradius/releases
CURRENT=/opt/easyradius/current
BACKUPS=/var/backups/easyradius
LOG=/var/log/easyradius/install.log
UNITS=(easyradius-agent easyradius-api easyradius-worker)
FREERADIUS_PACKAGES=(freeradius freeradius-common freeradius-config freeradius-utils libfreeradius3
	freeradius-postgresql freeradius-ldap)

MODE=install YES=no ADDRESS='' BUNDLE='' FREERADIUS_FILE='' REPLACE=no DELETE=no
STEP='' HINT='' WORK='' STAGED='' RELEASE_BASE=''
# Filled during an upgrade: where to go back to when anything fails.
OLD_PROGRAM='' OLD_VERSION='' OLD_BACKUP='' BACKUP_PASSWORD=$STATE/upgrade-backup.password

# ---------------------------------------------------------------- talking
say() {
	printf '%s\n' "$*" >&3
	printf '%s\n' "$*"
}
good() { say "  OK    $*"; }
warn() { say "  NOTE  $*"; }
# Ends with a reason and a way out. Nothing technical.
stop() {
	trap - ERR
	say ""
	say "  STOP  $1"
	shift
	local line
	for line in "$@"; do say "        $line"; done
	if [ -n "$OLD_PROGRAM" ]; then go_back; fi
	exit 1
}
step() {
	STEP=$2 HINT=''
	say ""
	say "Step $1 of 8: $2…"
}
crashed() {
	local code=$? line=$1
	trap - ERR
	say ""
	say "  STOP  This did not work: ${STEP:-starting} (line $line, code $code)."
	if [ -n "$HINT" ]; then say "        $HINT"; fi
	say "        The last lines of $LOG:"
	tail -n 12 "$LOG" | sed 's/^/          | /' >&3 || true
	if [ -n "$OLD_PROGRAM" ]; then go_back; fi
	say "        Nothing is lost. Fix the cause and run the same command again: it continues from here."
	exit 1
}
has_terminal() { { : </dev/tty; } 2>/dev/null; }
# ask "question" yes|no    The second word is the safe answer, taken with --yes or with the Enter key.
ask() {
	local answer choice='[y/N]'
	if [ "$2" = yes ]; then choice='[Y/n]'; fi
	if [ "$YES" = yes ]; then
		say "  $1 → $2"
		[ "$2" = yes ]
		return
	fi
	has_terminal || stop "This question needs an answer, but there is no keyboard: $1" "Add --yes to take the safe answers."
	while true; do
		printf '  %s %s ' "$1" "$choice" >&3
		read -r answer </dev/tty
		case "${answer:-$2}" in
		y | Y | yes | Yes) return 0 ;;
		n | N | no | No) return 1 ;;
		esac
	done
}
quiet() { "$@" >/dev/null 2>&1; }

# ---------------------------------------------------------------- remembering
# One line per fact: key=value. Nothing secret.
remember() {
	mkdir -p "$LIBRARY"
	touch "$LIBRARY/install-state"
	sed -i "/^$1=/d" "$LIBRARY/install-state"
	printf '%s=%s\n' "$1" "$2" >>"$LIBRARY/install-state"
}
recall() { sed -n "s/^$1=//p" "$LIBRARY/install-state" 2>/dev/null || true; }

random() { od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; }
installed_version() { cat "$CURRENT/VERSION" 2>/dev/null || true; }
freeradius_version() { freeradius -v | sed -n '1s/.*Version \([0-9.]*\).*/\1/p'; }
complete() { [ "$(recall complete)" = yes ] && [ -e "$CURRENT/VERSION" ]; }
# Writes a file in one go, so that nobody ever reads half of it.
put() { # put <path> <mode>   (content on standard input)
	local new
	new=$(mktemp "$1.XXXXXX")
	cat >"$new"
	chmod "$2" "$new"
	mv -f "$new" "$1"
}
packages() {
	HINT="The package system could not finish. Try: sudo apt-get -f install"
	DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a apt-get -y -q \
		-o DPkg::Lock::Timeout=300 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold "$@"
	HINT=''
}
have_package() { [ "$(dpkg-query -W -f '${db:Status-Status}' "$1" 2>/dev/null)" = installed ]; }

# ---------------------------------------------------------------- step 1: checks
check_system() {
	local name='' supported=no
	if [ -r /etc/os-release ]; then
		# shellcheck source=/dev/null
		. /etc/os-release
		name=${PRETTY_NAME:-}
		case "${ID:-}:${VERSION_ID:-}" in
		ubuntu:24.04 | ubuntu:26.04 | debian:12 | debian:13) supported=yes ;;
		esac
	fi
	CODENAME=${VERSION_CODENAME:-}
	DISTRIBUTION=${ID:-}
	if [ $supported = no ]; then
		stop "This system is not supported: ${name:-unknown}." \
			"Please use Ubuntu 24.04, Ubuntu 26.04, Debian 12 or Debian 13. Nothing was changed."
	fi
	ARCH=$(dpkg --print-architecture)
	case "$ARCH" in
	amd64 | arm64) ;;
	*) stop "This processor is not supported: $ARCH." "Please use a server with x86-64 or ARM64. Nothing was changed." ;;
	esac
	[ -d /run/systemd/system ] || stop "This system does not use systemd, which EasyRADIUS needs." \
		"Inside a container, use docker-compose.yml instead."
	good "$name on $ARCH"
}
check_hardware() {
	local cpus memory disk
	cpus=$(nproc)
	memory=$(awk '/^MemTotal:/ {print int($2 * 1024 / 1000000)}' /proc/meminfo)
	disk=$(df --output=avail -B 1000000000 /var | tail -n 1 | tr -d ' ')
	if [ "$memory" -lt $MINIMUM_MEMORY ]; then
		stop "This server has only $memory MB of memory. At least 1 GB is needed, 2 GB is better." "Nothing was changed."
	fi
	if [ "$disk" -lt $MINIMUM_DISK ] && ! complete; then
		stop "Only $disk GB of disk space is free. At least $MINIMUM_DISK GB is needed, 20 GB is better." "Nothing was changed."
	fi
	if [ "$cpus" -lt 2 ] || [ "$memory" -lt 1900 ] || [ "$disk" -lt 20 ]; then
		warn "$cpus processors, $memory MB memory, $disk GB free. We recommend 2 processors, 2 GB and 20 GB."
		warn "It works for a small place, but can be slow with many users."
	else
		good "$cpus processors, $memory MB memory, $disk GB free"
	fi
}
check_internet() {
	local host
	quiet command -v curl || { packages update && packages install curl ca-certificates; }
	for host in packages.inkbridgenetworks.com apt.postgresql.org dl.cloudsmith.io; do
		curl -sS -o /dev/null --retry 2 --connect-timeout 10 --max-time 30 "https://$host/" ||
			stop "This server can't reach https://$host." \
				"Check its internet connection and DNS, and that a firewall allows outgoing HTTPS. Then run this again."
	done
	good "Internet connection"
}
# The programs that listen on a port, for example "nginx apache2"
listeners() {
	ss -H -ln"$1"p "sport = :$2" | { grep -o '(("[^"]*"' || true; } | cut -d '"' -f 2 | sort -u | tr '\n' ' ' | sed 's/ $//'
}
check_ports() {
	local entry kind port programs ours
	quiet command -v ss || { packages update && packages install iproute2; }
	for entry in t:80 t:443 u:1812 u:1813; do
		kind=${entry%:*} port=${entry#*:}
		programs=$(listeners "$kind" "$port")
		if [ -z "$programs" ] && [ -z "$(ss -H -ln"$kind" "sport = :$port")" ]; then continue; fi
		ours=no
		case "$programs" in
		caddy) if [ -n "$(recall packages)" ]; then ours=yes; fi ;;
		freeradius) ours=yes ;; # a FreeRADIUS from before is handled below
		esac
		if [ $ours = no ]; then
			stop "Port $port is already used by: ${programs:-another program}." \
				"EasyRADIUS needs ports 80 and 443 for its web page, and 1812 and 1813 for logins." \
				"Stop that program for good, for example: sudo systemctl disable --now ${programs%% *}" \
				"Or use another server for EasyRADIUS. Nothing was changed."
		fi
	done
	good "Ports 80, 443, 1812 and 1813 are free"
}
check_clock() {
	local there difference try
	if ! quiet timedatectl set-ntp true; then
		quiet packages install systemd-timesyncd || true
		quiet timedatectl set-ntp true || true
	fi
	for try in 1 2 3 4 5 6; do
		there=$(curl -sSI --max-time 20 https://apt.postgresql.org/ | tr -d '\r' | sed -n 's/^[Dd]ate: //p' | tail -n 1)
		difference=$(($(date +%s) - $(date -d "$there" +%s)))
		if [ "${difference#-}" -le 60 ]; then
			good "Date and time are correct"
			return
		fi
		if [ "$try" = 1 ]; then warn "The clock is wrong. Setting it from the internet…"; fi
		sleep 5
	done
	stop "The clock of this server is wrong by ${difference#-} seconds." \
		"Logins and certificates need the right time. Set it, for example: sudo date -s '$there'" "Then run this again."
}
check_address() {
	local route device private=no vendor='' public=''
	route=$(ip -4 -o route get 192.0.2.1 2>/dev/null || ip -6 -o route get 2001:db8::1 2>/dev/null || true)
	LOCAL_ADDRESS=$(sed -n 's/.* src \([^ ]*\).*/\1/p' <<<"$route")
	device=$(sed -n 's/.* dev \([^ ]*\).*/\1/p' <<<"$route")
	[ -n "$LOCAL_ADDRESS" ] || stop "This server has no network address." "Connect it to your network, then run this again."
	case "$LOCAL_ADDRESS" in
	10.* | 192.168.* | 172.1[6-9].* | 172.2[0-9].* | 172.3[01].*) private=yes ;;
	100.6[4-9].* | 100.[7-9][0-9].* | 100.1[01][0-9].* | 100.12[0-7].*) private=yes ;;
	esac
	vendor=$(cat /sys/class/dmi/id/{sys_vendor,product_name,chassis_asset_tag} 2>/dev/null | tr '\n' ' ' || true)
	if [ -z "$ADDRESS" ]; then ADDRESS=$(recall address); fi
	if [ -z "$ADDRESS" ] && [ $private = yes ]; then public=$(cloud_address "$vendor"); fi
	if [ -n "$public" ]; then
		good "This is a cloud server: $public from outside, $LOCAL_ADDRESS inside"
		warn "Also open TCP 80 and 443 in the firewall of your cloud provider. See docs/guides/cloud-server.md"
		ADDRESS=$public
	elif ip -o addr show dev "$device" 2>/dev/null | grep -F " $LOCAL_ADDRESS/" | grep dynamic >/dev/null; then
		warn "The address $LOCAL_ADDRESS can change, because your router gives it out (DHCP)."
		warn "Your Wi-Fi devices need an address that stays. In your router, reserve this address for this server."
	else
		good "Address ${ADDRESS:-$LOCAL_ADDRESS}"
	fi
	if [ -n "$ADDRESS" ]; then remember address "$ADDRESS"; fi
}
# Cloud providers tell a server its public address on a local service address. Nobody outside is asked.
cloud_address() {
	local found='' base=http://169.254.169.254 token
	local get=(curl -fsS --noproxy '*' --connect-timeout 1 --max-time 2)
	case "$1" in
	*Amazon*)
		token=$("${get[@]}" -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' "$base/latest/api/token" || true)
		found=$("${get[@]}" -H "X-aws-ec2-metadata-token: $token" "$base/latest/meta-data/public-ipv4" || true)
		;;
	*Google*)
		found=$("${get[@]}" -H 'Metadata-Flavor: Google' \
			"$base/computeMetadata/v1/instance/network-interfaces/0/access-configs/0/external-ip" || true)
		;;
	*7783-7084-3265-9085-8269-3286-77*) # Microsoft Azure
		found=$("${get[@]}" -H Metadata:true \
			"$base/metadata/instance/network/interface/0/ipv4/ipAddress/0/publicIpAddress?api-version=2021-02-01&format=text" || true)
		;;
	*DigitalOcean*) found=$("${get[@]}" "$base/metadata/v1/interfaces/public/0/ipv4/address" || true) ;;
	*Hetzner*) found=$("${get[@]}" "$base/hetzner/v1/metadata/public-ipv4" || true) ;;
	esac
	if [[ $found =~ ^[0-9]+(\.[0-9]+){3}$ ]]; then printf '%s' "$found"; fi
}
check_freeradius() {
	if ! have_package freeradius || [ -n "$(recall freeradius)" ]; then return 0; fi
	say ""
	warn "This server already has FreeRADIUS $(freeradius_version)."
	warn "EasyRADIUS will run it with its own settings, so your old users and devices stop working."
	warn "Your files in /etc/freeradius stay as they are, and --uninstall brings them back into use."
	if [ "$YES" = no ]; then
		ask "Save a copy of the old FreeRADIUS and continue?" no || stop "Nothing was changed."
	elif [ $REPLACE = no ]; then
		stop "With --yes, an existing FreeRADIUS is never replaced silently." \
			"Add --replace-freeradius if that is what you want. Nothing was changed."
	fi
	save_old_freeradius
	remember freeradius before
	remember freeradius_packages "$(dpkg-query -W -f '${db:Status-Status} ${Package}=${Version}\n' 'freeradius*' 'libfreeradius*' 2>/dev/null |
		sed -n 's/^installed //p' | tr '\n' ' ')"
	remember freeradius_folder "$(dirname "$(find /etc/freeradius/ -maxdepth 2 -name radiusd.conf | sort | sed -n 1p)")"
}
save_old_freeradius() {
	local file
	install -d -m 0700 "$BACKUPS"
	file="$BACKUPS/old-freeradius-$(date +%Y%m%d-%H%M%S)"
	(umask 077 && tar -C /etc -czf "$file.tar.gz" freeradius)
	good "Old settings saved: $file.tar.gz"
	if quiet command -v psql &&
		[ "$(runuser -u postgres -- psql -Atc "SELECT 1 FROM pg_database WHERE datname = 'radius'" 2>/dev/null)" = 1 ]; then
		(umask 077 && runuser -u postgres -- pg_dump -Fc radius >"$file.postgresql.dump")
		good "Old database saved: $file.postgresql.dump"
	fi
	if quiet command -v mysqldump && quiet mysql -N -e 'USE radius'; then
		(umask 077 && mysqldump --single-transaction radius >"$file.mysql.sql")
		good "Old database saved: $file.mysql.sql"
	fi
}

# ---------------------------------------------------------------- step 2: packages and the program itself
# trust <name> <address> <fingerprint>   A key is used only when it is exactly the one we expect.
trust() {
	local found
	install -d -m 0755 /etc/apt/keyrings
	HINT="The download did not work. Check the internet connection and try again."
	curl -fsSL --retry 3 --max-time 60 -o "$WORK/$1.asc" "$2"
	HINT=''
	found=$(gpg --homedir "$WORK" --batch --with-colons --show-keys "$WORK/$1.asc" 2>/dev/null |
		awk -F: '/^pub/ {n++} /^fpr/ && !f {f = $10} END {print n, f}')
	[ "$found" = "1 $3" ] || stop "The key of the package source $1 is not the one we know." \
		"Somebody could be changing your downloads, or the key was renewed. Please report this." \
		"Nothing from there was installed."
	install -m 0644 "$WORK/$1.asc" "/etc/apt/keyrings/easyradius-$1.asc"
}
# package_source <name> <options> <rest of the line>
package_source() {
	put "/etc/apt/sources.list.d/easyradius-$1.list" 0644 <<-END
		# managed by EasyRADIUS
		deb [$2signed-by=/etc/apt/keyrings/easyradius-$1.asc] $3
	END
}
install_packages() {
	local wanted=(freeradius freeradius-postgresql freeradius-ldap freeradius-utils postgresql-18 caddy) new=() one
	packages update
	packages install ca-certificates curl gnupg openssl tar
	trust postgresql https://apt.postgresql.org/pub/repos/apt/ACCC4CF8.asc B97B0AFCAA1A47F044F244A07FCC7D46ACCC4CF8
	package_source postgresql '' "https://apt.postgresql.org/pub/repos/apt $CODENAME-pgdg main"
	trust caddy https://dl.cloudsmith.io/public/caddy/stable/gpg.key 65760C51EDEA2017CEA2CA15155B6D79CA56EA34
	package_source caddy '' "https://dl.cloudsmith.io/public/caddy/stable/deb/debian any-version main"
	if [ "$ARCH" = amd64 ]; then
		trust freeradius https://packages.inkbridgenetworks.com/pgp/packages%40networkradius.com \
			86E3C3083F308400A8985D2ABE18FC5A41382202
		package_source freeradius 'arch=amd64 ' \
			"https://packages.inkbridgenetworks.com/freeradius-3.2/$DISTRIBUTION/$CODENAME $CODENAME main"
		put /etc/apt/preferences.d/easyradius 0644 <<-'END'
			# managed by EasyRADIUS: FreeRADIUS comes from its makers, not from the older package of the system
			Package: freeradius* libfreeradius*
			Pin: origin packages.inkbridgenetworks.com
			Pin-Priority: 900
		END
	fi
	packages update
	for one in "${wanted[@]}"; do have_package "$one" || new+=("$one"); done
	# Written down before the installation, so that an interrupted run still knows what it brought.
	if [ -z "$(recall packages)" ]; then remember packages "${new[*]:-none}"; fi
	if [ -z "$(recall freeradius)" ]; then remember freeradius new; fi
	if [ "$ARCH" = arm64 ]; then install_freeradius_arm64; fi
	packages install "${wanted[@]}"
	good "FreeRADIUS $(freeradius_version), PostgreSQL 18, Caddy $(caddy version | sed 's/^v//; s/ .*//')"
}
# The makers of FreeRADIUS have no packages for ARM64, so the project builds them from the official source.
install_freeradius_arm64() {
	local folder=$WORK/freeradius file=$FREERADIUS_FILE name='' files offered
	if [ -z "$file" ] && [ -n "$BUNDLE" ]; then
		if have_package freeradius-postgresql; then return; fi
		stop "On ARM64, --bundle also needs --freeradius FILE."
	fi
	if [ -z "$file" ]; then
		if complete && [ "$MODE" = install ]; then return; fi
		release_list
		name=$(awk '{print $2}' "$WORK/SHA256SUMS" | grep -E "^freeradius-[0-9.]+-$CODENAME-arm64\.tar$") ||
			stop "This release has no FreeRADIUS for $CODENAME on ARM64. Please report this."
	fi
	offered=$(basename "${file:-$name}" | sed -nE 's/^freeradius-([0-9.]+)-.*/\1/p')
	if have_package freeradius-postgresql && [ "$offered" = "$(freeradius_version)" ]; then return; fi
	if [ -z "$file" ]; then
		fetch "$name"
		file=$WORK/$name
	fi
	mkdir -p "$folder"
	tar -C "$folder" --no-same-owner -xf "$file"
	for name in "${FREERADIUS_PACKAGES[@]}"; do files+=("$(find "$folder" -name "${name}_*.deb")"); done
	quiet apt-mark unhold "${FREERADIUS_PACKAGES[@]}" || true
	packages install --allow-downgrades "${files[@]}"
	# The system has other packages with the same names; ours stay until --upgrade brings new ones.
	apt-mark hold "${FREERADIUS_PACKAGES[@]}"
}
# Gets the signed list of files of the newest release.
release_list() {
	local key=$WORK/release.pub
	if [ -n "$RELEASE_BASE" ]; then return; fi
	if [ -s "$STATE/release.pub" ]; then
		cp "$STATE/release.pub" "$key" # the key of the first installation stays the judge of all later ones
	else
		case "$RELEASE_KEY" in
		@*) stop "This copy of the installer comes from the source code, not from a release." \
			"Use the command from the README, or build a bundle and add --bundle FILE." ;;
		esac
		printf '%s\n' '-----BEGIN PUBLIC KEY-----' "$RELEASE_KEY" '-----END PUBLIC KEY-----' >"$key"
	fi
	RELEASE_BASE=${EASYRADIUS_RELEASE_URL:-https://github.com/$REPOSITORY/releases/latest/download}
	HINT="The download did not work. Check the internet connection and try again."
	curl -fsSL --retry 3 --max-time 60 -o "$WORK/SHA256SUMS" "$RELEASE_BASE/SHA256SUMS"
	curl -fsSL --retry 3 --max-time 60 -o "$WORK/SHA256SUMS.sig" "$RELEASE_BASE/SHA256SUMS.sig"
	HINT=''
	quiet openssl pkeyutl -verify -pubin -inkey "$key" -rawin -in "$WORK/SHA256SUMS" -sigfile "$WORK/SHA256SUMS.sig" ||
		stop "The download is not signed by the EasyRADIUS project, so it was not used." \
			"Somebody could be changing your downloads. Try again later or from another network."
}
newest_version() { sed -nE "s/.* easyradius-([0-9][0-9A-Za-z.]*)-linux-$ARCH\.tar\.gz$/\1/p" "$WORK/SHA256SUMS"; }
fetch() {
	HINT="The download did not work. Check the internet connection and try again."
	curl -fsSL --retry 3 --max-time 1800 -o "$WORK/$1" "$RELEASE_BASE/$1"
	HINT=''
	(cd "$WORK" && grep -E " $1\$" SHA256SUMS | quiet sha256sum -c -) ||
		stop "The file $1 was damaged or changed during the download, so it was not used." "Please run this again."
}
# Puts the program into its own new folder. What runs now is not touched.
stage_program() {
	local file=$BUNDLE version
	if [ -z "$file" ]; then
		release_list
		version=$(newest_version)
		[ -n "$version" ] || stop "This release has no files for $ARCH. Please report this."
		fetch "easyradius-$version-linux-$ARCH.tar.gz"
		file="$WORK/easyradius-$version-linux-$ARCH.tar.gz"
	fi
	[ -f "$file" ] || stop "The file $file does not exist."
	install -d -m 0755 "$RELEASES"
	STAGED=$(mktemp -d "$RELEASES/.new.XXXXXX")
	tar -C "$STAGED" --no-same-owner -xzf "$file"
	chmod 0755 "$STAGED"
	quiet "$STAGED/python/bin/python3" -I -c 'import easyradius.cli, agent.server' ||
		stop "The downloaded program does not start on this server. Please report this."
	good "EasyRADIUS $(cat "$STAGED/VERSION")"
}
# Gives the new folder its final name and makes it the one that runs.
use_program() {
	local target old=''
	[ -n "$STAGED" ] || return 0
	target=$RELEASES/$(cat "$STAGED/VERSION")
	if [ -e "$target" ]; then
		old=$(mktemp -d "$RELEASES/.old.XXXXXX")
		mv "$target" "$old/"
	fi
	mv "$STAGED" "$target"
	STAGED=''
	point_to "$target"
	if [ -n "$old" ]; then rm -rf "${old:?}"; fi
}
point_to() {
	ln -sfn "$1" "$CURRENT.new"
	mv -Tf "$CURRENT.new" "$CURRENT"
}

# ---------------------------------------------------------------- step 3: database
postgres() { runuser -u postgres -- "$@"; }
database_port() { pg_lsclusters -h 2>/dev/null | awk '$1 == 18 && $2 == "main" {print $3}'; }
database_setup() { # database_setup <folder of the program>
	local port password_owner password_app password_radius password_backup
	if [ -z "$(database_port)" ]; then pg_createcluster 18 main; fi
	port=$(database_port)
	systemctl enable --now postgresql postgresql@18-main
	wait_for "PostgreSQL did not start. Look at: sudo journalctl -u postgresql@18-main" postgres pg_isready -p "$port"
	install -d -m 0711 "$STATE"
	# Existing passwords stay. If a file is missing, both get new ones, and the database learns them below.
	if [ ! -s "$STATE/app.env" ] || [ ! -s "$STATE/owner.env" ]; then
		password_owner=$(random) password_app=$(random) password_radius=$(random) password_backup=$(random)
	else
		password_app=$(password_in app ER_DATABASE_URL) password_radius=$(password_in app ER_RADIUS_DATABASE_URL)
		password_owner=$(password_in owner ER_OWNER_DATABASE_URL)
		password_backup=$(password_in owner ER_BACKUP_DATABASE_URL)
	fi
	put "$STATE/app.env" 0600 <<-END
		# managed by EasyRADIUS - secret
		ER_DATABASE_URL=postgresql://er_app:$password_app@127.0.0.1:$port/easyradius
		ER_RADIUS_DATABASE_URL=postgresql://er_radius:$password_radius@127.0.0.1:$port/easyradius
		ER_SERVER_ADDRESS=$ADDRESS
	END
	put "$STATE/owner.env" 0600 <<-END
		# managed by EasyRADIUS - secret, read only by the command "easyradius"
		ER_OWNER_DATABASE_URL=postgresql://er_owner:$password_owner@127.0.0.1:$port/easyradius
		ER_BACKUP_DATABASE_URL=postgresql://er_backup:$password_backup@127.0.0.1:$port/easyradius
	END
	# In the environment, not on the command line: other users of this server could read that.
	ER_OWNER_PASSWORD=$password_owner ER_APP_PASSWORD=$password_app ER_RADIUS_PASSWORD=$password_radius \
		ER_BACKUP_PASSWORD=$password_backup postgres psql -q -p "$port" -d postgres -f - \
		<"$1/packaging/database/roles.sql"
	good "Database ready"
}
password_in() { sed -nE "s#^$2=postgresql://[^:]*:([^@]*)@.*#\1#p" "$STATE/$1.env"; }
wait_for() { # wait_for <hint> <command...>
	HINT=$1
	shift
	local try
	for try in $(seq 60); do
		if quiet "$@"; then
			HINT=''
			return 0
		fi
		sleep 0.5
	done
	echo "no success after $try tries: $*"
	"$@"
}

# ---------------------------------------------------------------- steps 4 to 6
install_program() {
	use_program
	quiet getent passwd easyradius ||
		useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin easyradius
	install -d -m 0700 "$BACKUPS"
	if [ ! -s "$STATE/release.pub" ] && [ -s "$WORK/release.pub" ]; then
		install -m 0644 "$WORK/release.pub" "$STATE/release.pub"
	fi
	install_units
	good "Program installed in /opt/easyradius"
}
install_units() {
	local folder=$CURRENT/packaging/systemd one
	install -m 0755 "$CURRENT/packaging/easyradius.sh" /usr/local/bin/easyradius
	put "$STATE/agent.env" 0600 <<<"ER_STATE_DIR=$STATE"
	for one in "${UNITS[@]}"; do install -m 0644 "$folder/$one.service" /etc/systemd/system/; done
	for one in freeradius caddy; do
		install -d -m 0755 "/etc/systemd/system/$one.service.d"
		install -m 0644 "$folder/$one.service.d/easyradius.conf" "/etc/systemd/system/$one.service.d/"
	done
	systemctl daemon-reload
}
create_keys() {
	easyradius init-keys
	chown root:easyradius "$STATE/master.key"
	chmod 0640 "$STATE/master.key"
	easyradius migrate
	systemctl enable "${UNITS[@]}" freeradius caddy
	systemctl restart easyradius-agent
	wait_for "The helper service did not start. Look at: sudo journalctl -u easyradius-agent" \
		test -S /run/easyradius-agent/agent.sock
	systemctl restart easyradius-api
	easyradius web-certificate
	systemctl restart caddy
	good "Keys, passwords and a web certificate, made on this server"
}
configure_freeradius() {
	HINT="FreeRADIUS did not accept its settings. Look at: sudo easyradius config test"
	easyradius config apply --force
	HINT=''
	good "FreeRADIUS works: a test login was accepted"
}

# ---------------------------------------------------------------- step 7: firewall and updates
# Every port that accepts connections from other machines, one per line: 22/tcp "sshd"
open_ports() {
	ss -H -lntup | awk '
		$5 !~ /^(127\.|\[::1\]|\[::ffff:127\.|\[fe80)/ && $5 !~ /%/ {
			port = $5; sub(/.*:/, "", port)
			name = $0; if (!sub(/.*users:\(\("/, "", name)) name = "?"; sub(/".*/, "", name)
			print port "/" $1, name
		}' | sort -un
}
# Ports that people use to reach this server from far away. They must stay open, whatever happens.
remote_access_ports() {
	{
		# The SSH service, and the SSH connection that is open right now
		sshd -T 2>/dev/null | awk '$1 == "port" {print $2 "/tcp"}' || true
		ss -Htnp state established 2>/dev/null | awk '/"sshd/ {port = $3; sub(/.*:/, "", port); print port "/tcp"}' || true
		# Programs for remote access, known by their usual port or by their name on any port
		open_ports | awk '
			$1 ~ /^(22|3389|59[0-9][0-9]|9090|10000|9993|3022)\/tcp$/ || $1 ~ /^(500|4500|1194|51820|41641|9993)\/udp$/ ||
			$2 ~ /^(sshd|dropbear|xrdp|Xvnc|Xtigervnc|x11vnc|vncserver|cockpit|miniserv|openvpn|charon|pluto|tailscaled|zerotier|teleport|anydesk|teamviewer)/ {print $1}'
	} | sort -un
}
# Everything else that listens for others: closing it could break something on this server.
other_ports() {
	local port _ remote
	remote=" $(remote_access_ports | tr '\n' ' ')"
	while read -r port _; do
		case "$port" in
		80/tcp | 443/tcp | 1812/udp | 1813/udp) ;;                      # ours
		68/udp | 546/udp | 123/udp | 323/udp | 5353/udp | 5355/*) ;;    # parts of the system that need no rule
		*) case "$remote" in *" $port "*) ;; *) echo "$port" ;; esac ;;
		esac
	done < <(open_ports)
}
our_ports() { printf '%s\n' 80/tcp 443/tcp 1812/udp 1813/udp; }
foreign_rules() {
	if quiet command -v nft && nft list ruleset 2>/dev/null | grep 'hook input' >/dev/null &&
		! nft list ruleset | grep 'chain ufw-' >/dev/null; then return 0; fi
	quiet command -v iptables && iptables -S INPUT 2>/dev/null | grep -E '^-A INPUT|^-P INPUT DROP' >/dev/null &&
		! iptables -S INPUT | grep ufw- >/dev/null
}
set_up_firewall() {
	local port others active=no keep
	if quiet systemctl is-active firewalld; then
		for port in $(our_ports); do
			firewall-cmd --permanent --add-port="$port"
			firewall-cmd --add-port="$port"
		done
		remember firewall firewalld
		good "Firewall (firewalld): our ports are open, your own rules are unchanged"
		return
	fi
	if quiet command -v ufw && ufw status | grep '^Status: active' >/dev/null; then active=yes; fi
	if [ $active = no ] && foreign_rules; then
		warn "This server has its own firewall rules (nftables or iptables). They were not changed."
		warn "Please open these ports yourself: TCP 80 and 443, UDP 1812 and 1813."
		remember firewall own-rules
		return
	fi
	if [ $active = no ] && ! ask "Turn on the firewall? Remote access that you use now stays open." yes; then
		warn "The firewall is off. Run this installer again to turn it on."
		remember firewall off
		return
	fi
	quiet command -v ufw || packages install ufw
	for port in $(our_ports); do ufw allow "$port" comment EasyRADIUS; done
	if [ $active = yes ]; then
		if [ -z "$(recall firewall)" ]; then remember firewall ufw-before; fi
		good "Firewall (ufw): our ports are open, your own rules are unchanged"
		return
	fi
	keep=$(remote_access_ports)
	others=$(other_ports)
	if [ -n "$others" ] &&
		ask "Other programs here also accept connections (${others//$'\n'/, }). Keep them reachable?" yes; then
		keep=$(printf '%s\n' "$keep" "$others")
	fi
	for port in $keep; do
		ufw allow "$port" comment 'was open before EasyRADIUS'
		ufw show added | grep -E "^ufw allow $port( |\$)" >/dev/null ||
			stop "The rule for port $port could not be added, so the firewall stays off." "Run this installer again."
	done
	start_firewall_safely
	remember firewall ufw-new
	good "Firewall on. Open: our ports${keep:+, and as before: ${keep//$'\n'/, }}"
}
# If the connection breaks, nobody can confirm, and the firewall turns itself off after one minute.
start_firewall_safely() {
	local unit=easyradius-firewall-safety
	quiet systemctl stop $unit.timer || true
	quiet systemctl reset-failed $unit.service || true
	systemd-run --quiet --unit=$unit --on-active=60 --timer-property=AccuracySec=1s "$(command -v ufw)" --force disable
	ufw --force enable
	if [ "$YES" = no ] && has_terminal; then
		printf '  The firewall is on. Press Enter to show that you are still connected (60 seconds)… ' >&3
		if ! read -r -t 55 _ </dev/tty; then
			ufw --force disable
			stop "Nobody answered, so the firewall is off again to be safe." \
				"Run this installer again and press Enter at this point."
		fi
	fi
	quiet systemctl stop $unit.timer
	ufw status | grep '^Status: active' >/dev/null || stop "The firewall turned itself off again." "Run this installer again."
}
offer_updates() {
	if [ -n "$(recall updates)" ]; then return; fi
	if ask "Install security updates of the operating system automatically? We recommend it." yes; then
		packages install unattended-upgrades
		put /etc/apt/apt.conf.d/52easyradius-updates 0644 <<-'END'
			// managed by EasyRADIUS
			APT::Periodic::Update-Package-Lists "1";
			APT::Periodic::Unattended-Upgrade "1";
		END
		remember updates on
		good "Automatic security updates are on"
	else
		remember updates off
	fi
}

# ---------------------------------------------------------------- step 8
start_and_check() {
	systemctl restart easyradius-api easyradius-worker
	wait_for "The web page does not answer. Look at: sudo easyradius logs" \
		curl -fsSk --noproxy '*' --max-time 5 -o /dev/null https://127.0.0.1/healthz
	HINT="Something does not work yet. Look at: sudo easyradius status"
	easyradius status
	HINT=''
	good "Logins, database, web page and services work"
}
goodbye() {
	local address=${ADDRESS:-$LOCAL_ADDRESS} code
	case "$address" in *:*) address="[$address]" ;; esac
	say ""
	say "────────────────────────────────────────────────────────────"
	say "  EasyRADIUS $(installed_version) is ready."
	say ""
	say "  Open https://$address in your browser to start setup"
	if code=$(easyradius setup-code 2>/dev/null); then
		# Only on the screen: this code must not end up in the log file.
		printf '\n  Setup code:  %s\n' "$code" >&3
		say "  (works once; for a new one: sudo easyradius setup-code)"
		say ""
		say "  Your browser will warn you, because this server made its own certificate."
		say "  Compare this fingerprint with the one in the browser, then continue:"
		say "  $(openssl s_client -connect 127.0.0.1:443 </dev/null 2>/dev/null |
			openssl x509 -noout -fingerprint -sha256 | cut -d = -f 2)"
	fi
	say "────────────────────────────────────────────────────────────"
}

# ---------------------------------------------------------------- the three ways
run_install() {
	say "EasyRADIUS installer"
	step 1 "Checking this server"
	check_system
	check_hardware
	check_internet
	check_ports
	check_clock
	check_address
	check_freeradius
	step 2 "Installing packages"
	install_packages
	if complete && [ -z "$BUNDLE" ]; then
		good "EasyRADIUS $(installed_version) is already here. This run checks and repairs it. (Newer version: --upgrade)"
	else
		stage_program
	fi
	step 3 "Setting up the database"
	database_setup "${STAGED:-$CURRENT}"
	step 4 "Installing EasyRADIUS"
	install_program
	step 5 "Creating keys, passwords and the web certificate"
	create_keys
	step 6 "Setting up FreeRADIUS and testing it"
	configure_freeradius
	step 7 "Setting up the firewall and updates"
	set_up_firewall
	offer_updates
	step 8 "Checking that everything works"
	start_and_check
	remember complete yes
	goodbye
}

run_upgrade() {
	local after folder
	complete || stop "EasyRADIUS is not completely installed here, so there is nothing to upgrade." \
		"Run the installer without --upgrade."
	OLD_VERSION=$(installed_version)
	say "EasyRADIUS upgrade (now: $OLD_VERSION)"
	step 1 "Checking this server"
	check_system
	check_hardware
	check_internet
	check_address
	step 2 "Getting the new version"
	if [ -z "$BUNDLE" ]; then
		release_list
		after=$(newest_version)
		[ -n "$after" ] || stop "This release has no files for $ARCH. Please report this."
		if [ "$after" = "$OLD_VERSION" ]; then
			good "You already have the newest version: $OLD_VERSION"
			exit 0
		fi
		if [ "$(printf '%s\n' "$OLD_VERSION" "$after" | sort -V | tail -n 1)" = "$OLD_VERSION" ]; then
			stop "The version offered ($after) is older than yours ($OLD_VERSION), so it was not used."
		fi
	fi
	stage_program
	after=$(cat "$STAGED/VERSION")
	[ "$after" != "$OLD_VERSION" ] || stop "Version $after is installed already." "To repair it, run the installer without --upgrade."
	step 3 "Saving a backup"
	if [ ! -s "$BACKUP_PASSWORD" ]; then random | put "$BACKUP_PASSWORD" 0600; fi
	OLD_BACKUP=$(easyradius backup --folder "$BACKUPS" --password-file "$BACKUP_PASSWORD" |
		sed -n 's/^Backup saved: \(.*\) (.*/\1/p')
	[ -s "$OLD_BACKUP" ] || stop "The backup did not work, so nothing was changed."
	good "$OLD_BACKUP (its password is in $BACKUP_PASSWORD)"
	step 4 "Installing EasyRADIUS $after"
	OLD_PROGRAM=$(readlink -f "$CURRENT") # from here on, every problem leads back to the old version
	install_packages
	systemctl stop easyradius-worker easyradius-api
	install_program
	step 5 "Updating the database"
	database_setup "$CURRENT"
	create_keys
	step 6 "Setting up FreeRADIUS and testing it"
	configure_freeradius
	step 7 "Checking the firewall"
	good "The firewall stays as it is"
	step 8 "Checking that everything works"
	start_and_check
	for folder in "${RELEASES:?}"/*; do # the last old version stays, older ones go
		case "$folder" in
		"$OLD_PROGRAM" | "$(readlink -f "$CURRENT")") ;;
		*) rm -rf "${folder:?}" ;;
		esac
	done
	OLD_PROGRAM=''
	say ""
	say "EasyRADIUS $after is running. Your settings, admins and keys are unchanged."
}
go_back() {
	local program=$OLD_PROGRAM
	OLD_PROGRAM=''
	trap - ERR
	set +e
	say ""
	say "  Going back to EasyRADIUS $OLD_VERSION…"
	systemctl stop easyradius-worker easyradius-api
	point_to "$program"
	install_units
	systemctl restart easyradius-agent
	sleep 2
	if easyradius restore "$OLD_BACKUP" --password-file "$BACKUP_PASSWORD" --yes &&
		systemctl restart easyradius-api easyradius-worker caddy && sleep 3 && easyradius status; then
		say "  EasyRADIUS $OLD_VERSION is running again with your data from before the upgrade. Nothing is lost."
	else
		say "  The old version does not run properly either. Please look at: sudo easyradius status"
		say "  Your backup is safe: $OLD_BACKUP"
	fi
	say "  The full record is in $LOG"
	exit 1
}

run_uninstall() {
	local delete=no one before added port
	before=$(recall freeradius) added=" $(recall packages) "
	[ -e "$CURRENT" ] || [ -d "$STATE" ] || stop "EasyRADIUS is not installed on this server."
	STEP="removing EasyRADIUS"
	say "Uninstalling EasyRADIUS"
	say ""
	say "  This removes the web page, the background services and the command \"easyradius\"."
	say "  People can't log in to your Wi-Fi with this server afterwards."
	if [ "$before" = before ]; then say "  Your FreeRADIUS settings from before EasyRADIUS are used again."; fi
	if [ "$YES" = yes ]; then
		delete=$DELETE
	else
		ask "Remove EasyRADIUS?" no || stop "Nothing was changed."
		if [ -e "$CURRENT" ] && ask "Save a final backup first?" yes; then
			easyradius backup --folder "$BACKUPS" </dev/tty >&3 2>&3 || stop "The backup did not work, so nothing was removed."
		fi
		if ask "Also delete your data for good: users, settings, keys and the database?" no; then delete=yes; fi
	fi
	quiet systemctl disable --now "${UNITS[@]}" || true
	for one in "${UNITS[@]}"; do rm -f "/etc/systemd/system/$one.service"; done
	for one in freeradius caddy; do
		rm -f "/etc/systemd/system/$one.service.d/easyradius.conf"
		quiet rmdir "/etc/systemd/system/$one.service.d" || true
	done
	systemctl daemon-reload
	remove_firewall_rules
	if [ "$before" = before ]; then
		bring_back_freeradius
	else
		quiet systemctl disable --now freeradius || true
	fi
	case "$added" in
	*" caddy "*) quiet systemctl disable --now caddy || true ;;
	*) quiet systemctl restart caddy || true ;;
	esac
	rm -rf /opt/easyradius
	rm -f /usr/local/bin/easyradius
	say ""
	if [ $delete = no ]; then
		sed -i '/^complete=/d' "$LIBRARY/install-state"
		# The old FreeRADIUS runs again, so the next installation has to ask and save it again.
		if [ "$before" = before ]; then sed -i '/^freeradius/d' "$LIBRARY/install-state"; fi
		say "EasyRADIUS is removed. Your data is still here: the database, $STATE and $BACKUPS."
		say "Run the installer again to continue with it, or --uninstall again to delete it."
		return
	fi
	port=$(database_port)
	if [ -n "$port" ]; then
		postgres psql -q -p "$port" -d postgres -c 'DROP DATABASE IF EXISTS easyradius WITH (FORCE)' \
			-c 'DROP ROLE IF EXISTS er_app, er_radius, er_backup, er_owner'
	fi
	remove_packages "$added" "$port"
	rm -rf /etc/easyradius /var/lib/easyradius
	rm -f /etc/apt/sources.list.d/easyradius-*.list /etc/apt/keyrings/easyradius-*.asc /etc/apt/preferences.d/easyradius \
		/etc/apt/apt.conf.d/52easyradius-updates
	if quiet getent passwd easyradius; then userdel easyradius; fi
	say "EasyRADIUS and its data are removed."
	if [ -n "$(ls -A "$BACKUPS" 2>/dev/null)" ]; then
		say "Your backups are still in $BACKUPS. Delete them yourself if you don't need them."
	fi
}
remove_firewall_rules() {
	local port kind
	kind=$(recall firewall)
	for port in $(our_ports); do
		case "$kind" in
		firewalld)
			quiet firewall-cmd --permanent --remove-port="$port" || true
			quiet firewall-cmd --remove-port="$port" || true
			;;
		ufw-*) quiet ufw delete allow "$port" || true ;;
		esac
	done
	if [ "$kind" = ufw-new ]; then
		say "  The firewall stays on, with the ports for remote access open. To turn it off: sudo ufw disable"
	fi
}
# The same packages as before: a newer FreeRADIUS does not always accept an older configuration.
bring_back_freeradius() {
	local old wanted one
	read -ra old <<<"$(recall freeradius_packages)"
	wanted=("${old[@]}")
	for one in "${FREERADIUS_PACKAGES[@]}"; do
		if have_package "$one" && [[ " ${old[*]}" != *" $one="* ]]; then wanted+=("$one-"); fi
	done
	quiet systemctl stop freeradius || true
	rm -f /etc/apt/sources.list.d/easyradius-freeradius.list /etc/apt/preferences.d/easyradius
	quiet apt-mark unhold "${FREERADIUS_PACKAGES[@]}" || true
	if ! { packages update && packages install --allow-downgrades "${wanted[@]}"; }; then
		say "  The FreeRADIUS version from before is not available any more, so the newer one stays."
		# It looks in /etc/freeradius, but older packages used a folder below it.
		install -d -m 0755 /etc/systemd/system/freeradius.service.d
		put /etc/systemd/system/freeradius.service.d/old-settings.conf 0644 <<-END
			[Service]
			EnvironmentFile=
			Environment="FREERADIUS_OPTIONS=-d $(recall freeradius_folder)"
		END
	fi
	systemctl daemon-reload
	if quiet systemctl enable freeradius && quiet systemctl restart freeradius; then
		say "  Your old FreeRADIUS $(freeradius_version) runs again."
	else
		say "  Your old FreeRADIUS does not start. Look at: sudo freeradius -XC"
	fi
}
# Only what the installer brought. Databases of others on this server are never touched.
remove_packages() {
	local one remove=() found=()
	case "$1" in *" freeradius "*) remove+=("${FREERADIUS_PACKAGES[@]}") ;; esac
	case "$1" in *" caddy "*) remove+=(caddy) ;; esac
	case "$1" in
	*" postgresql-18 "*)
		if [ "$(postgres psql -p "$2" -Atc \
			"SELECT count(*) FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres'")" = 0 ]; then
			remove+=(postgresql-18)
		fi
		;;
	esac
	for one in "${remove[@]}"; do if have_package "$one"; then found+=("$one"); fi; done
	if [ ${#found[@]} -eq 0 ]; then return; fi
	quiet apt-mark unhold "${found[@]}" || true
	# PostgreSQL asks whether its files may go, too. The only database in them was ours.
	echo "postgresql-18 postgresql-18/postrm_purge_data boolean true" | debconf-set-selections
	packages purge "${found[@]}"
}

# ----------------------------------------------------------------
usage() {
	echo "EasyRADIUS installer: sudo bash install.sh [options]"
	if [ -r "$0" ]; then sed -n '/^#   --upgrade/,/^#   --freeradius/p' "$0" | sed 's/^# //'; fi
}
value() { # value <option> <count of words left>
	if [ "$2" -lt 2 ]; then
		echo "$1 needs a value." >&2
		exit 2
	fi
}
main() {
	while [ $# -gt 0 ]; do
		case "$1" in
		--upgrade) MODE=upgrade ;;
		--uninstall) MODE=uninstall ;;
		--yes | -y) YES=yes ;;
		--replace-freeradius) REPLACE=yes ;;
		--delete-data) DELETE=yes ;;
		--address) value "$1" $# && ADDRESS=$2 && shift ;;
		--bundle) value "$1" $# && BUNDLE=$(realpath "$2") && shift ;;
		--freeradius) value "$1" $# && FREERADIUS_FILE=$(realpath "$2") && shift ;;
		--help | -h)
			usage
			exit 0
			;;
		*)
			echo "Unknown option: $1. Try --help" >&2
			exit 2
			;;
		esac
		shift
	done
	if [ -n "$ADDRESS" ] && ! [[ $ADDRESS =~ ^[A-Za-z0-9.:-]+$ ]]; then
		echo "--address needs an IP address or a name, for example --address 203.0.113.7" >&2
		exit 2
	fi
	if [ "$(id -u)" != 0 ]; then
		echo "Please run this with administrator rights: put sudo in front of it." >&2
		exit 1
	fi
	export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
	exec 9>/run/easyradius-install.lock
	flock -n 9 || {
		echo "The installer is already running in another window." >&2
		exit 1
	}
	install -d -m 0755 "$(dirname "$LOG")"
	touch "$LOG"
	chmod 0600 "$LOG"
	exec 3>&1 >>"$LOG" 2>&1 # people see what say prints; everything else goes to the log
	echo "=== $(date -Is) $MODE"
	WORK=$(mktemp -d)
	trap 'clean_up' EXIT
	trap 'crashed $LINENO' ERR
	"run_$MODE"
}
clean_up() {
	rm -rf "${WORK:?}"
	if [ -n "$STAGED" ]; then rm -rf "${STAGED:?}"; fi
}

# Everything is inside functions, so a download that stops halfway runs nothing.
main "$@"
exit 0
