#!/usr/bin/env bash
# Runs tests/installer/run.sh inside a container that works like a small server (with systemd).
#   tests/installer/container.sh <image> <folder with the release files> <scenario...>
set -euo pipefail
cd "$(dirname "$0")/../.."
image=$1 files=$(realpath "$2")
shift 2
tag=easyradius-server-$(tr ':/' '--' <<<"$image")
docker build -q -t "$tag" --build-arg "IMAGE=$image" - <<'END'
ARG IMAGE
FROM ${IMAGE}
RUN apt-get update -q && DEBIAN_FRONTEND=noninteractive apt-get install -y -q systemd systemd-sysv dbus iproute2 openssl ca-certificates >/dev/null \
	&& rm -f /usr/sbin/policy-rc.d
STOPSIGNAL SIGRTMIN+3
CMD ["/sbin/init"]
END
docker rm -f "$tag" >/dev/null 2>&1 || true
docker run -d --name "$tag" --hostname server --privileged --cgroupns=private --tmpfs /run --tmpfs /tmp \
	-v "$PWD:/repo:ro" -v "$files:/files:ro" "$tag" >/dev/null
trap 'docker rm -f "$tag" >/dev/null' EXIT
docker exec "$tag" sh -c 'for i in $(seq 60); do systemctl is-system-running 2>/dev/null | grep -qE "running|degraded" && exit 0; sleep 1; done; exit 1'
docker exec "$tag" /repo/tests/installer/run.sh /files "$@"
