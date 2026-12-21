#!/usr/bin/env bash
# Compare complete native and interpreted result streams, then check each
# word against host Rust (canonical NaNs, exact remainder, <=1 ulp otherwise).
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# == 2 || $# == 3 ]] || { printf 'usage: %s COMPILER RUSTC [SEED]\n' "$0" >&2; exit 2; }
compiler=$(realpath "$1")
rustc=$(command -v -- "$2")
seed=${3:-11}
[[ $seed =~ ^[1-9][0-9]*$ ]] || { printf 'SEED must be a positive integer\n' >&2; exit 2; }
mkdir -p target
work=$(mktemp -d "$PWD/target/float-math-witness.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
"$rustc" -O --edition 2021 tests/fixtures/float_text/math_truth.rs -o "$work/truth"
"$work/truth" "$seed" > "$work/inputs.bin"
cp tests/fixtures/float_text/math.vva "$work/math.vva"
for engine in native interpreter; do
    "$compiler" run "$work/math.vva" --engine "$engine" --no-store > "$work/$engine.out" || {
        printf 'float-math-witness: failed, %s route did not run\n' "$engine" >&2
        exit 1
    }
done
cmp "$work/native.out" "$work/interpreter.out" || {
    printf 'float-math-witness: failed, engines disagree\n' >&2
    exit 1
}
"$work/truth" "$seed" "$work/native.out" || {
    printf 'float-math-witness: failed, Rust comparison rejected seed %s\n' "$seed" >&2
    exit 1
}
printf 'float-math-witness: complete, seed %s, %d/%d results bit-identical across native and interpreter\n' \
    "$seed" "$(( $(wc -c < "$work/native.out") / 8 ))" "$(( $(wc -c < "$work/inputs.bin") / 17 ))"
