#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

compiler=${1:-target/valvalia}
output=${2:-release}
mkdir -p "$output"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
cp "$compiler" "$stage/valvalia"
chmod 0755 "$stage/valvalia"
# The Unicode tables in the library may only be copied with this text.
grep -qx "UNICODE LICENSE V3" NOTICE
cp LICENSE NOTICE "$stage/"
name=valvalia-x86_64-linux.tar.gz
tar -C "$stage" -czf "$output/$name" valvalia LICENSE NOTICE
for file in LICENSE NOTICE; do
    tar -xOzf "$output/$name" "$file" | cmp - "$file"
done
(cd "$output" && sha256sum "$name" > SHA256SUMS)
