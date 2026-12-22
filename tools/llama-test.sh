#!/usr/bin/env bash
# The llama example: five checked units against outputs of upstream llama2.c.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
library=$PWD/library
umask 077
mkdir -p target
work=$(mktemp -d "$PWD/target/llama.XXXXXX")
cleanup() {
    local status=$?
    if ((status)) || [[ ${VALVALIA_LLAMA_KEEP:-0} == 1 ]]; then
        printf 'llama fixture: %s\n' "$work" >&2
        if ((status)); then
            for log in "$work"/*.err; do
                [[ ! -s $log ]] || { echo "$log" >&2; tail -n 40 "$log" >&2; }
            done
        fi
    else
        rm -rf -- "$work"
    fi
}
trap cleanup EXIT
fail() { printf 'llama: %s\n' "$*" >&2; exit 1; }
fixture=examples/llama/fixture
mkdir "$work/source" "$work/parent" "$work/store" "$work/models"
cp examples/llama/*.vva "$work/source/"
cp "$work/source/"*.vva "$work/parent/"
# Cover empty input, complete and partial chunks and all four-row loop tails.
mkdir "$work/rows"
cp "$work/source/math.vva" tools/fixtures/llama/rows.vva "$work/rows/"
"$compiler" test "$work/rows/rows.vva" --library-dir "$library" --no-store --jobs 1

head -c 32 /dev/urandom > "$work/key"

# make.py wrote the model files; upstream llama2.c wrote expected-N.txt. The hosted
# gate image has no Python, so the digests pin all five inputs instead.
(cd "$fixture" && sha256sum --quiet --strict -c SHA256SUMS) || fail 'fixture digests'
cp "$fixture/tiny.bin" "$fixture/tiny-tokenizer.bin" "$work/models/"

# expected-N.txt is upstream llama2.c run.c at temperature 0 with -n 0 (seq_len steps).
prompts=('Once upon a time' $'h\xc3\xa9llo \xe2\x98\x83 Once!' '')
grants=(--grant arguments --grant "models=$work/models" --grant clock --grant output --grant errors --grant threads=8)
common=(--source-dir "$work/source" --library-dir "$library")
store=(--store "$work/store" --store-key "$work/key")
generate() {
    local image=$1 case=$2
    "$image" tiny.bin tiny-tokenizer.bin 0 "${prompts[case - 1]}" > "$image.$case.output" 2> "$image.$case.timing" \
        || fail "$image case $case execution"
    grep -Eq '^load_ms [0-9]+$' "$image.$case.timing" || fail "$image case $case timing report"
    cmp "$fixture/expected-$case.txt" "$image.$case.output" || fail "$image case $case output"
}
build() {
    local phase=$1 counts=$2
    "$compiler" build-units units.vva "${common[@]}" "${store[@]}" "${grants[@]}" \
        -o "$work/$phase" --stats > "$work/$phase.stats" 2> "$work/$phase.err" \
        || fail "$phase unit build"
    grep -Fx "VALVALIA_UNITS $counts total=5" "$work/$phase.stats" || fail "$phase reuse counts"
    for case in 1 2 3; do generate "$work/$phase" "$case"; done
}

build cold 'checked=5 reused=0 emitted=5'
build warm 'checked=0 reused=5 emitted=0'
cmp "$work/cold" "$work/warm" || fail 'unchanged build bytes'
"$compiler" build whole.vva "${common[@]}" --no-store "${grants[@]}" -o "$work/whole" \
    > "$work/whole.out" 2> "$work/whole.err" || fail 'whole native build'
for case in 1 2 3; do generate "$work/whole" "$case"; done
for case in 1 2; do
    LLAMA_MODELS=$work/models "$compiler" run examples/llama --library-dir "$library" --engine interpreter -- \
        tiny.bin tiny-tokenizer.bin 0 "${prompts[case - 1]}" \
        > "$work/interpreted.$case" 2> "$work/interpreted.$case.timing" || fail "interpreter case $case"
    cmp "$fixture/expected-$case.txt" "$work/interpreted.$case" || fail "interpreter case $case output"
done

# Exercise the real readers and cursor edge cases in a separate root.
mkdir "$work/decoder"
cp "$work/source/"*.vva "$fixture/"{decoder.vva,tiny.bin,tiny-tokenizer.bin} "$work/decoder/"
for engine in native interpreter; do
    "$compiler" run decoder.vva --source-dir "$work/decoder" --library-dir "$library" \
        --no-store --engine "$engine" > "$work/$engine.result" 2> "$work/$engine.err" \
        || fail "$engine decoder cases"
    grep -Fxq '42' "$work/$engine.result" || fail "$engine decoder result"
done

# A pure-math body edit (fewer series terms) rechecks only math and keeps every output.
sed -i 's/    while n < 20.0 {/    while n < 12.0 {/' "$work/source/math.vva"
grep -Fq 'while n < 12.0 {' "$work/source/math.vva" || fail 'math edit missing'
build edited 'checked=1 reused=4 emitted=1'
"$compiler" certificate whole.vva --against whole.vva "${common[@]}" \
    --against-source-dir "$work/parent" --against-library-dir "$library" \
    --units units.vva --against-units units.vva "${store[@]}" \
    --format json --limit 100000 > "$work/certificate.json" 2> "$work/certificate.err" \
    || fail 'checked certificate'
jq -e '.all_other_instances_identical and .counts.omitted == 0
    and .counts.modified == 1 and .counts.added == 0 and .counts.removed == 0
    and (.changes | length) == 1
    and .changes[0].kind == "instance" and .changes[0].identity == "ir:math::sin_cos_kernel"' \
    "$work/certificate.json" > /dev/null || { cat "$work/certificate.json"; fail 'certificate scope'; }

# Only the producer body changes. The transformer still requires signed dimensions.
cp "$work/edited" "$work/published"
sed -i 's/signed: i32, bytes: 4/signed: u32, bytes: 4/' "$work/source/cursor.vva"
grep -Fq 'signed: u32, bytes: 4' "$work/source/cursor.vva" || fail 'wire type edit missing'
if "$compiler" build-units units.vva "${common[@]}" "${store[@]}" "${grants[@]}" \
    -o "$work/edited" > "$work/retyped.out" 2> "$work/retyped.err"; then
    fail 'stale signed dimension after wire type edit'
fi
grep -F 'E_TYPE' "$work/retyped.err" | grep -Fq 'transformer.vva' || fail 'wrong wire type refusal'
cmp "$work/published" "$work/edited" || fail 'wire type refusal overwrote published image'
cp "$work/parent/cursor.vva" "$work/source/"

# Reading the environment inside the transformer is refused by its empty ceiling.
sed -i 's/^pub fn forward(model: &mut Model, token: usize, position: usize) {$/pub fn forward(model: \&mut Model, token: usize, position: usize, probe: \&mut Environment) {\n    let leaked = probe.get();\n    drop(leaked);/' \
    "$work/source/transformer.vva"
grep -Fq 'let leaked = probe.get();' "$work/source/transformer.vva" || fail 'authority mutation missing'
if "$compiler" build-units units.vva "${common[@]}" "${store[@]}" "${grants[@]}" \
    -o "$work/edited" > "$work/widened.out" 2> "$work/widened.err"; then
    fail 'transformer admitted an environment read'
fi
grep -F 'E_AUTHORITY' "$work/widened.err" | grep -Fq 'transformer.vva' || fail 'wrong authority refusal'
cmp "$work/published" "$work/edited" || fail 'refusal overwrote published image'
printf '%s\n' 'ok llama: five checked units and whole native match llama2.c on three prompts, interpreter on two. Both engines passed decoder cases. Only math rechecked on a math edit. Changed wire type and transformer environment read refused.'
