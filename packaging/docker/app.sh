#!/bin/sh
# Starts one part of EasyRADIUS inside a container. All passwords are made here, on the first start.
set -eu
state=/etc/easyradius
python=/opt/easyradius/current/python/bin/python3

random() { od -An -N24 -tx1 /dev/urandom | tr -d ' \n'; }

case "$1" in
secrets)
	umask 077
	if [ ! -s /run/database-password/password ]; then
		random >/run/database-password/password
	fi
	chown 999:999 /run/database-password /run/database-password/password # the account "postgres"
	if [ ! -s "$state/owner.env" ]; then
		owner=$(random) app=$(random) radius=$(random) backup=$(random)
		cat >"$state/app.env" <<-END
			ER_DATABASE_URL=postgresql://er_app:$app@db/easyradius
			ER_RADIUS_DATABASE_URL=postgresql://er_radius:$radius@db/easyradius
		END
		cat >"$state/owner.env" <<-END
			ER_OWNER_DATABASE_URL=postgresql://er_owner:$owner@db/easyradius
			ER_BACKUP_DATABASE_URL=postgresql://er_backup:$backup@db/easyradius
		END
	fi
	chmod 0711 "$state"
	;;
database)
	set -a
	. "$state/app.env"
	. "$state/owner.env"
	set +a
	password() { echo "$1" | sed 's/^[^:]*:[^:]*:\([0-9a-f]*\)@.*/\1/'; }
	ER_APP_PASSWORD=$(password "$ER_DATABASE_URL") ER_RADIUS_PASSWORD=$(password "$ER_RADIUS_DATABASE_URL") \
		ER_OWNER_PASSWORD=$(password "$ER_OWNER_DATABASE_URL") \
		ER_BACKUP_PASSWORD=$(password "$ER_BACKUP_DATABASE_URL") \
		PGPASSWORD=$(cat /run/database-password/password) \
		psql --quiet -h db -U postgres -f /opt/easyradius/current/packaging/database/roles.sql
	easyradius init-keys
	chgrp easyradius "$state/master.key"
	easyradius migrate
	;;
configure)
	easyradius config apply
	easyradius web-certificate
	;;
api | worker)
	set -a
	. "$state/app.env"
	set +a
	if [ "$1" = api ]; then
		# Only the proxy can reach this port, so its word about the visitor's address counts.
		set -- uvicorn easyradius.api.app:app --host 0.0.0.0 --port 8000 --no-access-log --no-server-header \
			--proxy-headers --forwarded-allow-ips "*"
	else
		set -- procrastinate --app=easyradius.jobs.app.app worker
	fi
	exec setpriv --reuid easyradius --regid easyradius --clear-groups --no-new-privs --inh-caps=-all \
		"$python" -I -m "$@"
	;;
*)
	echo "unknown part: $1" >&2
	exit 1
	;;
esac
