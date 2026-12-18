#!/bin/sh
# Compile each self-contained value/trap case in DIR with rustc and compare its
# outcome: `expect: value 0` must exit 0 and `expect: trap` must panic (101).
# Optional evidence beside the ordinary gate; it needs a local Rust toolchain.
set -eu
[ "$#" -eq 1 ] || { echo "usage: rust-value-parity.sh DIR" >&2; exit 2; }
rustc=${RUSTC:-rustc}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
expected=0 passed=0
for case in "$1"/*.vva; do
    expected=$((expected + 1))
    name=$(basename "$case" .vva)
    if grep -q '^// expect: value 0$' "$case"; then want=0
    elif grep -q '^// expect: trap' "$case"; then want=101
    else echo "SKIP $name: not a value-0 or trap case" >&2; continue; fi
    { cat "$case"; echo 'fn main() { std::process::exit(probe()) }'; } > "$work/$name.rs"
    "$rustc" --edition 2021 -A warnings -o "$work/$name" "$work/$name.rs"
    status=0; "$work/$name" > /dev/null 2>&1 || status=$?
    if [ "$status" -eq "$want" ]; then passed=$((passed + 1)); else echo "FAIL $name: rust exit $status, expected $want" >&2; fi
done
result=complete; [ "$passed" -eq "$expected" ] || result=failed
printf 'rust-value-parity %s: %d/%d cases match (%s)\n' "$1" "$passed" "$expected" "$result"
[ "$result" = complete ]
