#!/usr/bin/env bash
# Optional Rust comparison for float text: Display, Debug, {:.N} precision and
# parse::<f64/f32> on seeded random and boundary inputs, including exact
# midpoints between adjacent floats. Every check must match on each engine.
# The interpreter route takes several minutes.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# == 2 || $# == 3 ]] || { printf 'usage: %s COMPILER RUSTC [SEED]\n' "$0" >&2; exit 2; }
compiler=$(realpath "$1")
rustc=$(command -v -- "$2")
seed=${3:-7}
[[ $seed =~ ^[1-9][0-9]*$ ]] || { printf 'SEED must be a positive integer\n' >&2; exit 2; }
mkdir -p target
work=$(mktemp -d "$PWD/target/float-text-witness.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
python3 -I tests/fixtures/float_text/inputs.py "$seed" > "$work/inputs.txt"
"$rustc" -O --edition 2021 tests/fixtures/float_text/truth.rs -o "$work/truth"
"$work/truth" "$seed" "$work/inputs.txt" > "$work/check.vva"
checks=$(grep -c 'same(' "$work/check.vva")
for engine in native interpreter; do
    "$compiler" run "$work/check.vva" --engine "$engine" --no-store > "$work/$engine.out" 2>&1 || {
        printf 'float-text-witness: failed, %s route did not run\n' "$engine" >&2
        head -n 20 "$work/$engine.out" >&2
        exit 1
    }
    if [[ $(< "$work/$engine.out") != done ]]; then
        printf 'float-text-witness: failed, %s mismatches on the %s route\n' \
            "$(grep -c ' => got ' "$work/$engine.out" || true)" "$engine" >&2
        head -n 20 "$work/$engine.out" >&2
        exit 1
    fi
done
printf 'float-text-witness: complete, seed %s, %s checks matched on native and interpreter\n' "$seed" "$((checks - 1))"
