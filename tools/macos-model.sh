#!/usr/bin/env bash
# The model consumes one generated object and a local test import list.
set -euo pipefail
tools=$(cd "$(dirname "$0")" && pwd)
cd "$1"
ld64.lld -arch arm64 -platform_version macos 11 11 -e _main -L. -lSystem -o guest.macho "$2"
imports=()
if [[ -n ${3:-} ]]; then imports+=("$3"); fi
python3 -I "$tools/macos-model.py" "$2" "${imports[@]}" > guest.s
{
    if [[ -n ${4:-} ]]; then printf '.set %s,1\n' "$4"; fi
    cat "$tools/macos-model.S" guest.s
} > combined.s
clang --target=aarch64-linux-gnu -c combined.s -o model.o
ld.lld -m aarch64elf -T "$tools/macos-model.ld" -o model model.o
python3 -I "$tools/macos-model.py" "$2" "${imports[@]}" --verify
