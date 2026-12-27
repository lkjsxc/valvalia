#!/usr/bin/env bash
# Ordinary borrowing/collection values, serialized IR, and exact misuse owners.
set -euo pipefail
usage() { printf 'usage: %s COMPILER [RUSTC]\n' "$0" >&2; exit 2; }
[[ $# == 1 || $# == 2 ]] || usage
cd "$(dirname "$0")/.."
compiler=$(realpath -- "$1")
[[ -f $compiler && -x $compiler ]] || usage
witness=
if [[ $# == 2 ]]; then
    witness=$(command -v -- "$2")
    # Keep rustup-style executable names: following their symlink changes argv[0].
    witness=$(realpath -s -- "$witness")
    [[ -f $witness && -x $witness ]] || usage
fi
library=$PWD/library
# The refusal of `rev` points at this library line, which moves with edits above it.
rev_line=$(grep -nF 'impl<I: DoubleEndedIterator> DoubleEndedIteratorExt<I> for I {' "$library/iter.vva" | cut -d: -f1 || true)
[[ $rev_line =~ ^[0-9]+$ ]] || { printf 'std-cow: DoubleEndedIteratorExt implementation not found once in library/iter.vva\n' >&2; exit 1; }
mkdir -p target
umask 077
work=$(mktemp -d "$PWD/target/std-cow.XXXXXX")
started_ns=$(date +%s%N)
cleanup() {
    local status=$?
    trap - EXIT HUP INT TERM
    if ((status)); then
        [[ ! -s $work/error ]] || tail -n 30 "$work/error" >&2
    fi
    if [[ ${VALVALIA_STD_COW_KEEP:-0} == 1 ]]; then
        printf 'retained_fixture=%s\n' "$work" >&2
    else
        rm -rf -- "$work"
    fi
    exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
fail() { printf 'std-cow: %s\n' "$*" >&2; exit 1; }
suites=(tests/conformance/std_cow tests/conformance/std_collections)
sources=()
for suite in "${suites[@]}"; do
    found=("$suite"/*.vva)
    [[ -f ${found[0]} ]] || fail "missing cases in $suite"
    sources+=("${found[@]}")
done
exports=0 ir_values=0 ir_traps=0 refusals=0 rust_suites=0

expected_output() {
    local expectation=$1 hex index
    case $expectation in
        'value '*) printf '%s\n' "${expectation#value }" > "$work/expected" ;;
        output|'output '*)
            hex=${expectation#output}
            hex=${hex# }
            [[ $hex =~ ^([[:xdigit:]]{2})*$ ]] || fail 'malformed expected output hex'
            : > "$work/expected"
            for ((index = 0; index < ${#hex}; index += 2)); do
                printf '%b' "\\x${hex:index:2}" >> "$work/expected"
            done
            ;;
        unit|'trap '*) : > "$work/expected" ;;
        *) fail "unsupported accepted-case expectation: $expectation" ;;
    esac
}
exact_refusal() {
    local source=$1 expected=$2 mode=$3 status=0 primary
    "$compiler" check "$source" --library-dir "$library" --debug-assertions "$mode" \
        --no-store > "$work/output" 2> "$work/error" || status=$?
    [[ $status == 1 && ! -s $work/output ]] || fail "$source/$mode refusal status/output"
    IFS= read -r primary < "$work/error" || fail "$source/$mode missing diagnostic"
    [[ $primary == "$expected" ]] || fail "$source/$mode changed exact primary diagnostic; expected: $expected"
    [[ $(wc -l < "$work/error") == 2 ]] || fail "$source/$mode unexpected diagnostic population"
    grep -Fq -- "$source:1:1: E_BLOCKED remaining semantic analysis:" "$work/error" \
        || fail "$source/$mode missing dependent IR refusal"
    cp "$work/error" "$work/$(basename "$source").$mode.refusal"
    refusals=$((refusals + 1))
}

# The existing witness driver owns the source adapters, output oracle, and
# Rust verdict checks. Only the optimization setting differs between these
# optional external producers; required verification never invokes Rust.
if [[ -n $witness ]]; then
    for optimization in 0 3; do
        {
            printf '#!/usr/bin/env bash\nset -euo pipefail\n'
            printf 'arguments=()\nfor argument in "$@"; do\n'
            printf '    if [[ $argument == opt-level=* ]]; then argument=opt-level=%s; fi\n' "$optimization"
            printf '    arguments+=("$argument")\ndone\n'
            printf 'exec %q "${arguments[@]}"\n' "$witness"
        } > "$work/rustc-$optimization"
        chmod 700 "$work/rustc-$optimization"
    done
fi

for mode in off on; do
    for suite in "${suites[@]}"; do
        "$compiler" test "$suite" --library-dir "$library" --debug-assertions "$mode" \
            --jobs 1 --no-store > "$work/output" 2> "$work/error" || fail "$suite/$mode source suite"
        cat "$work/output"
    done
    for source in "${sources[@]}"; do
        expectation=$(sed -n 's|^// expect: ||p' "$source")
        case $expectation in 'reject '*) continue ;; esac
        [[ -n $expectation ]] || fail "$source missing expectation"
        expected_output "$expectation"
        entry=$(sed -n 's|^// entry: ||p' "$source")
        entry_flags=()
        [[ -z $entry ]] || entry_flags=(--entry "$entry")
        name=$(basename "$(dirname "$source")").$(basename "$source" .vva).$mode
        ir=$work/$name.vvair
        "$compiler" ir "$source" --library-dir "$library" --debug-assertions "$mode" \
            --no-store "${entry_flags[@]}" -o "$ir" > "$work/output" 2> "$work/error" \
            || fail "$source/$mode IR export"
        [[ -s $ir && ! -s $work/output && ! -s $work/error ]] || fail "$source/$mode IR export streams/artifact"
        exports=$((exports + 1))
        for engine in native interpreter; do
            status=0
            "$compiler" run "$ir" --engine "$engine" --no-store "${entry_flags[@]}" \
                > "$work/output" 2> "$work/error" || status=$?
            if [[ $expectation == 'trap '* ]]; then
                [[ $status == 1 && ! -s $work/output ]] || fail "$source/$mode/$engine trap status/output"
                code=$(sed -nE 's/^.+:[1-9][0-9]*: (R[0-9]{4}) .*/\1/p' "$work/error")
                [[ $code =~ ^R[0-9]{4}$ && $(wc -l < "$work/error") == 1 ]] || fail "$source/$mode/$engine located trap"
                raw_code=$code
                if ((10#${code#R} >= 16)); then code=R0004; fi
                [[ $code == "${expectation#trap }" ]] || fail "$source/$mode/$engine trap code"
                message=$(sed -n 's|^// runtime-message: ||p' "$source")
                [[ -n $message && $(< "$work/error") == *": $raw_code $message" ]] || fail "$source/$mode/$engine trap message"
                ir_traps=$((ir_traps + 1))
                continue
            fi
            [[ $status == 0 && ! -s $work/error ]] || fail "$source/$mode/$engine IR execution/stderr"
            if ! cmp -s "$work/expected" "$work/output"; then
                printf 'expected bytes:\n' >&2
                od -An -v -tx1 "$work/expected" >&2
                printf 'actual bytes:\n' >&2
                od -An -v -tx1 "$work/output" >&2
                fail "$source/$mode/$engine IR output"
            fi
            ir_values=$((ir_values + 1))
        done
    done
    collection=tests/conformance/std_collections
    exact_refusal "$collection/deque_borrow_conflict.vva" \
        "$collection/deque_borrow_conflict.vva:8:5: E_BORROW deque conflicts with shared borrow held by value (created at 7:17)" "$mode"
    exact_refusal "$collection/rev_owner_drop.vva" \
        "$collection/rev_owner_drop.vva:8:10: E_BORROW values conflicts with shared borrow held by value (created at 6:17)" "$mode"
    exact_refusal "$collection/rev_requires_both_ends.vva" \
        "$library/iter.vva:$rev_line:6: E_TRAIT Forward does not implement \$std::iter::DoubleEndedIterator" "$mode"
    cow=tests/conformance/std_cow
    exact_refusal "$cow/reject_borrow_escape.vva" \
        "$cow/reject_borrow_escape.vva:5:1: E_BORROW value conflicts with shared borrow held by \$::Borrowed.0 (created at 7:19)" "$mode"
    exact_refusal "$cow/reject_clone_without_bound.vva" \
        "$cow/reject_clone_without_bound.vva:8:35: E_TRAIT NoClone does not implement \$std::borrow::ToOwned" "$mode"
    exact_refusal "$cow/reject_from_escape.vva" \
        "$cow/reject_from_escape.vva:4:1: E_BORROW returned view differs from its declared source" "$mode"
    exact_refusal "$cow/reject_owned_after_move.vva" \
        "$cow/reject_owned_after_move.vva:8:5: E_MOVE value is uninitialized or moved on a reachable path" "$mode"
    exact_refusal "$cow/reject_owned_mismatch.vva" \
        "$cow/reject_owned_mismatch.vva:7:31: E_TYPE type mismatch: expected string::String, found i64; help: make the expression and its declared context use the same type" "$mode"
    exact_refusal "$cow/reject_intrinsic_function_import.vva" \
        "$cow/reject_intrinsic_function_import.vva:3:1: E_UNSUPPORTED import aliases for intrinsic types or functions are not implemented" "$mode"
    exact_refusal "$cow/reject_shared_mutation.vva" \
        "$cow/reject_shared_mutation.vva:8:5: E_TRAIT borrow::Cow<i64> is dereferenced to change its target, but it does not implement std::ops::DerefMut" "$mode"
    if [[ -n $witness ]]; then
        for optimization in 0 3; do
            for suite in "${suites[@]}"; do
                "$compiler" test "$suite" --library-dir "$library" --debug-assertions "$mode" \
                    --witness "$work/rustc-$optimization" --jobs 1 --no-store \
                    > "$work/output" 2> "$work/error" || fail "$suite/$mode/Rust-opt$optimization"
                cat "$work/output"
                rust_suites=$((rust_suites + 1))
            done
        done
    fi
done
elapsed_ns=$(( $(date +%s%N) - started_ns ))
elapsed=$(awk -v ns="$elapsed_ns" 'BEGIN { printf "%.3f", ns / 1000000000 }')
printf 'ok std-cow: %d source cases in both debug modes; %d IR exports, %d native/interpreter IR values, %d located IR traps; %d exact refusals; %d optional Rust suites (%s s)\n' \
    "${#sources[@]}" "$exports" "$ir_values" "$ir_traps" "$refusals" "$rust_suites" "$elapsed"
