#!/bin/sh
# The `easyradius` command. It needs administrator rights, because it reads the keys of this server.
if [ "$(id -u)" != 0 ]; then
	exec sudo -- "$0" "$@"
fi
for file in /etc/easyradius/app.env /etc/easyradius/owner.env; do
	if [ -r "$file" ]; then
		set -a
		# shellcheck source=/dev/null
		. "$file"
		set +a
	fi
done
export ER_MIGRATIONS="${ER_MIGRATIONS:-/opt/easyradius/current/migrations}"
exec /opt/easyradius/current/python/bin/python3 -I -m easyradius.cli "$@"
