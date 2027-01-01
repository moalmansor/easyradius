#!/usr/bin/env bash
# Builds the three images from out/bundle:  packaging/docker/build.sh [tag]
set -euo pipefail
cd "$(dirname "$0")/../.."
tag=${1:-latest}
name=${ER_IMAGE:-ghcr.io/moalmansor/easyradius}
arguments=()
if [ -n "${RADIUS_BASE:-}" ]; then arguments=(--build-arg "BASE=$RADIUS_BASE"); fi
docker build -q -t "$name:$tag" -f packaging/docker/app.Dockerfile .
docker build -q -t "$name-radius:$tag" "${arguments[@]}" -f packaging/docker/radius.Dockerfile .
docker build -q -t "$name-proxy:$tag" -f packaging/docker/proxy.Dockerfile .
