#!/usr/bin/env bash
# Exercise the actual planner and CLI without building the compiler.
set -euo pipefail
cd "$(dirname "$0")/.."
unset VALVALIA_GATE_SINGLE_CONFORMANCE
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
mkdir "$scratch/tools"
cp tools/{check.sh,gate-plan.sh,gate-suites.sh,gate-shards.txt} "$scratch/tools/"
cd "$scratch"
manifest=tools/gate-shards.txt
cp "$manifest" original
bash tools/check.sh --list-suites > full
matrix=$(bash tools/check.sh --matrix)
# Names come from the checked manifest, and must occur in exactly that matrix.
expected_matrix=$(awk '
    /^[[:space:]]*#/ || NF == 0 { next }
    { printf "%s\"%s\"", separator, $1; separator="," }
' "$manifest")
[[ $matrix == '{"shard":['"$expected_matrix"']}' ]]
: > selected
while read -r shard _; do
    [[ -z $shard || $shard == \#* ]] && continue
    bash tools/check.sh --list-suites "$shard" > shard
    diff -u <(grep '^shared ' full) <(grep '^shared ' shard)
    grep '^suite ' shard >> selected
done < "$manifest"
diff -u <(grep '^suite ' full | LC_ALL=C sort) <(LC_ALL=C sort selected)
for suite in http history-change-rules llama world f32; do
    bash tools/check.sh --list-suites "focus-$suite" > shard
    diff -u <(grep '^shared ' full) <(grep '^shared ' shard)
    {
        if [[ $suite == world ]]; then echo 'suite tool-build'; fi
        echo "suite $suite"
    } > expected
    diff -u expected <(grep '^suite ' shard)
done
# Exercise the declarations with a recording command. New directories and
# loose cases must follow the same route as the existing remaining inputs.
mkdir -p tests/conformance/{pass,fail,other,.hidden}
touch tests/conformance/{README.md,case.vva,case.vvair,.skip.vva}
(
    source tools/gate-suites.sh
    check_binary=target/valvalia
    check_suite_jobs=4
    check_reuse=()
    declare -a check_timeout=([1800]=1800s)
    parallel_step() {
        [[ $1 == 4 ]] || exit 1
        shift 2
        "$@"
    }
    bash() {
        [[ "$*" == "tools/gate-worker-profile.sh timeout --kill-after=10s 1800s target/valvalia test $7 --stats --jobs 4 --also-default --inline-limit 64" ]] || exit 1
        echo "$7"
        [[ $7 != "${fail_on:-}" ]]
    }
    gate_single_conformance=false
    gate_conformance_suites > roots
    printf '%s\n' tests/conformance/{case.vva,case.vvair,fail,other,pass} > expected
    diff -u expected <(LC_ALL=C sort roots)
    if fail_on=tests/conformance/case.vva conformance_remaining > /dev/null; then exit 1; fi
    gate_single_conformance=true
    gate_conformance_suites > roots
    diff -u <(echo tests/conformance) roots
)
VALVALIA_GATE_SINGLE_CONFORMANCE=true bash tools/check.sh --list-suites > single
diff -u <(grep -v '^suite conformance-' full) single
# Matrix/listing must not create a store or run any suite.
[[ ! -e target ]]
expect_failure() {
    local message=$1
    shift
    if bash tools/check.sh "$@" > out 2> error; then
        echo "FAIL accepted invalid gate plan: $message" >&2
        exit 1
    fi
    grep -F "$message" error
    [[ ! -e target ]]
}
expect_failure 'unknown focused suite:' --shard focus-conformance
expect_failure 'unknown gate shard:' --shard missing-shard
expect_failure 'gate shard name must not be empty' --shard ''
# Mutate a real suite assignment, not a separately maintained list.
remove_suite() {
    awk -v suite="$1" '
        /^[[:space:]]*#/ || NF == 0 { print; next }
        { separator=""; for (i=1; i<=NF; i++) {
            if (i > 1 && $i == suite) continue
            printf "%s%s", separator, $i; separator=" "
        }; print "" }
    ' original > "$manifest"
}
remove_suite conformance-pass
expect_failure 'missing suite: conformance-pass' --matrix
VALVALIA_GATE_SINGLE_CONFORMANCE=true expect_failure 'missing suite: conformance-pass' --matrix
remove_suite trait-constants
expect_failure 'missing suite: trait-constants' --matrix
cp original "$manifest"
printf 'duplicate trait-constants\n' >> "$manifest"
expect_failure 'repeated suite: trait-constants' --matrix
cp original "$manifest"
printf 'unknown not-a-gate-suite\n' >> "$manifest"
expect_failure 'unknown, shared or repeated suite: not-a-gate-suite' --matrix
cp original "$manifest"
printf 'shared bootstrap\n' >> "$manifest"
expect_failure 'unknown, shared or repeated suite: bootstrap' --matrix
cp original "$manifest"
first_shard=$(awk '!/^[[:space:]]*#/ && NF { print $1; exit }' original)
printf '%s not-a-gate-suite\n' "$first_shard" >> "$manifest"
expect_failure "invalid, empty or repeated shard: $first_shard" --matrix
# A complete partition still fails if it separates a build from its consumers.
remove_suite toolchain
printf 'split toolchain\n' >> "$manifest"
expect_failure 'tool-build and toolchain must share a runner' --matrix
# Ditto for the cross-suite macro-origin scope audit.
remove_suite macro-origins-expression
printf 'split macro-origins-expression\n' >> "$manifest"
expect_failure 'macro-origins-native and macro-origins-expression must share a runner' --matrix
cp original "$manifest"
# A new actual suite with no assignment is rejected, even with a stale manifest.
sed -i '/^gate_after_parallel() {/a\    serial_step new-declaration true' tools/gate-suites.sh
expect_failure 'missing suite: new-declaration' --matrix
printf 'ok exact gate partition and fail-closed dependency validation\n'
