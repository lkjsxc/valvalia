#!/usr/bin/env bash
# Compare compiler hosts on the same serialized IR. Called by --self-build.
set -euo pipefail
unset VALVALIA_STORE_KEY VALVALIA_STORE
compiler=$1
emulator=$2
arm_compiler=$3
work=$4
action=$5
[[ $action == ir || $action == build ]]
mkdir -p "$work"
echo "$(date -u +%FT%T) prepare hello IR for $action"
"$compiler" ir examples/hello.vva --target aarch64-linux --no-store -o "$work/hello.vvair"
sha256sum "$work/hello.vvair"
args=("$action" "$work/hello.vvair" --target aarch64-linux --no-store)
for host in x86_64 aarch64 interpreter; do
    case $host in
        x86_64) driver=("$compiler");;
        aarch64) driver=("$emulator" "$arm_compiler");;
        interpreter) driver=("$compiler" run src/main.vva --engine interpreter --library-dir library --no-store --stats --stack-bytes 4294967296 --);;
    esac
    echo "$(date -u +%FT%T) $host compiler $action"
    timeout --kill-after=10s "${VALVALIA_AARCH64_COMPILER_TIMEOUT:-3600}" "${driver[@]}" "${args[@]}" -o "$work/$host"
    cmp "$work/x86_64" "$work/$host"
    sha256sum "$work/$host"
done
if [[ $action == build ]]; then
    "$emulator" "$work/interpreter" > "$work/out"
    printf 'Hello from valvalia.\n\000\377A\n' |cmp - "$work/out"
else
    cmp "$work/interpreter" "$work/hello.vvair"
fi
echo "$(date -u +%FT%T) ok $action on three compiler hosts"
