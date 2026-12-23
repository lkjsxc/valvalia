#!/usr/bin/env bash
# Run every libm-style method over one input table on the native and interpreted
# routes and in host Rust, then measure each result against a wide reference.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# == 2 || $# == 3 ]] || { printf 'usage: %s COMPILER RUSTC [SEED]\n' "$0" >&2; exit 2; }
compiler=$(realpath "$1")
rustc=$(command -v -- "$2")
seed=${3:-11}
jobs=${VALVALIA_GATE_JOBS:-4}
[[ $jobs =~ ^[1-9][0-9]?$ ]] || { printf 'VALVALIA_GATE_JOBS must be between 1 and 99\n' >&2; exit 2; }
[[ $seed =~ ^[1-9][0-9]*$ ]] || { printf 'SEED must be a positive integer\n' >&2; exit 2; }
mkdir -p target
work=$(mktemp -d "$PWD/target/float-functions-witness.XXXXXX")
trap 'rm -rf -- "$work"' EXIT
python3 tools/float-functions-witness.py inputs "$seed" > "$work/inputs.bin"
{ cat tests/fixtures/float_text/functions.vva
  printf 'fn main(mut world: World) { let mut stdout = world.stdout(); stdout.write(&evaluate(include_bytes!("inputs.bin"))); }\n'
} > "$work/functions.vva"
{ cat tests/fixtures/float_text/functions.vva
  printf 'fn main() { std::io::Write::write_all(&mut std::io::stdout(), &evaluate(include_bytes!("inputs.bin"))).unwrap(); }\n'
} > "$work/functions.rs"
library=()
[[ -z ${LIBRARY:-} ]] || library=(--library-dir "$LIBRARY")
pids=()
"$compiler" run "$work/functions.vva" --engine native --no-store "${library[@]}" > "$work/native.out" & pids+=($!)
# The interpreter takes minutes for the whole table. The 17-byte records do not
# depend on each other, so each worker evaluates one run of them.
records=$(( $(wc -c < "$work/inputs.bin") / 17 ))
share=$(( (records + jobs - 1) / jobs * 17 ))
for ((part = 0; part < jobs; part++)); do
    mkdir "$work/part-$part"
    tail -c +$((part * share + 1)) "$work/inputs.bin" | head -c "$share" > "$work/part-$part/inputs.bin" || true
    cp "$work/functions.vva" "$work/part-$part/functions.vva"
    "$compiler" run "$work/part-$part/functions.vva" --engine interpreter --no-store "${library[@]}" \
        > "$work/part-$part/out" & pids+=($!)
done
{ "$rustc" -O --edition 2021 -A warnings "$work/functions.rs" -o "$work/rust" && "$work/rust" > "$work/rust.out"; } & pids+=($!)
for pid in "${pids[@]}"; do
    wait "$pid" || { printf 'float-functions-witness: failed, one route did not run\n' >&2; exit 1; }
done
for ((part = 0; part < jobs; part++)); do cat "$work/part-$part/out"; done > "$work/interpreter.out"
cmp "$work/native.out" "$work/interpreter.out" || { printf 'float-functions-witness: failed, engines disagree\n' >&2; exit 1; }
python3 tools/float-functions-witness.py check "$work/inputs.bin" "$work/native.out" "$work/rust.out"
printf 'float-functions-witness: complete, seed %s, %d results bit-identical across native and interpreter\n' \
    "$seed" "$(( $(wc -c < "$work/native.out") / 8 ))"
