#!/usr/bin/env bash
# Builds everything that goes to /opt/easyradius/releases/<version>, for the system it runs on:
# Python with the exact packages of uv.lock, the web files, the database changes and the service files.
#   packaging/bundle/build.sh [folder]      default: out/bundle
set -euo pipefail
cd "$(dirname "$0")/../.."
out=$(realpath -m "${1:-out/bundle}")
python_version=$(cat packaging/bundle/python-version)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

rm -rf "$out"
mkdir -p "$out"

echo "== Python $python_version and packages"
uv python install --quiet --install-dir "$work/python" --no-bin "$python_version"
cp -a "$(find "$work/python" -maxdepth 1 -name "cpython-$python_version-*" -type d)" "$out/python"
find "$out/python" -name EXTERNALLY-MANAGED -delete
python=$out/python/bin/python3
uv export --quiet --project backend --frozen --no-dev --no-emit-project -o "$work/requirements.txt" >/dev/null
uv pip install --quiet --python "$python" --require-hashes -r "$work/requirements.txt"
uv build --quiet --wheel --out-dir "$work" backend
uv pip install --quiet --python "$python" --no-deps "$work"/easyradius-*.whl
# Not needed on a server: installers, the Tk windows, and programs with the path of this machine inside.
uv pip uninstall --quiet --python "$python" pip 2>/dev/null || true
rm -rf "$out"/python/lib/python3.*/{ensurepip,idlelib,tkinter,turtledemo,test} "$out"/python/lib/{tcl,tk,itcl,thread}* \
  "$out"/python/{include,share}
find "$out/python/bin" -type f ! -name 'python3.[0-9]*' -delete
"$python" -m compileall -q -j 0 --invalidation-mode unchecked-hash "$out/python/lib" >/dev/null || true

echo "== Web files"
(cd frontend && npm ci --silent --no-audit --no-fund && npm run --silent build >/dev/null)
cp -a frontend/dist "$out/web"

echo "== Service files"
cp -a backend/migrations "$out/migrations"
cp -a brands "$out/brands"
mkdir -p "$out/packaging"
cp -a packaging/database packaging/systemd "$out/packaging/"
cp -a packaging/easyradius.sh "$out/packaging/"
cp install.sh LICENSE "$out/"
"$python" -m easyradius.cli version >"$out/VERSION"
find "$out" -name __pycache__ -path '*migrations*' -prune -exec rm -rf {} +
echo "Built $(cat "$out/VERSION") in $out ($(du -sh "$out" | cut -f1))"
