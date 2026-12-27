#!/bin/sh
# Pass the c directory of Nayuki's pinned checkout. Write only records to stdout.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
cd "$1"
sha256sum -c "$here/upstream.sha256" >&2
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
cc -std=c99 -DQRCODEGEN_TEST qrcodegen.c qrcodegen-test.c -o "$tmp/test"
"$tmp/test" >&2
sed '/^static void printQr(.*) {$/,$d' qrcodegen-demo.c > "$tmp/demo.inc"
cc -std=c99 -I. -I"$tmp" qrcodegen.c "$here/reference.c" -o "$tmp/reference"
"$tmp/reference"
