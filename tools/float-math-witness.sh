#!/usr/bin/env bash
# Optional accuracy comparison of f64 ln, exp and atan2 with the libm that
# Rust uses on this host. Each result must lie within one unit in the last
# place on both engines; the record reports how many are bit-identical.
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
"$work/truth" "$seed" > "$work/math.vva"
for engine in native interpreter; do
    "$compiler" run "$work/math.vva" --engine "$engine" --no-store > "$work/$engine.out" 2>&1 || {
        printf 'float-math-witness: failed, %s route did not run\n' "$engine" >&2
        head -n 20 "$work/$engine.out" >&2
        exit 1
    }
done
cmp -s "$work/native.out" "$work/interpreter.out" || {
    printf 'float-math-witness: failed, engines disagree\n' >&2
    diff "$work/native.out" "$work/interpreter.out" >&2 || :
    exit 1
}
summary=
while read -r name count same maximum; do
    [[ $maximum =~ ^[01]$ ]] || { printf 'float-math-witness: failed, %s reaches %s ulp\n' "$name" "$maximum" >&2; exit 1; }
    summary+="${summary:+, }$name $same/$count identical, max $maximum ulp"
done < "$work/native.out"
[[ $(wc -l < "$work/native.out") == 3 ]] || { printf 'float-math-witness: failed, incomplete record\n' >&2; exit 1; }
printf 'float-math-witness: complete, seed %s, %s on native and interpreter\n' "$seed" "$summary"
