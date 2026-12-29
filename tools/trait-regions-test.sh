#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# -ge 1 && $# -le 2 ]] || { printf 'usage: %s COMPILER [RUSTC]\n' "$0" >&2; exit 2; }
compiler=$(realpath "$1")
rustc=${2:-}
cases=tests/conformance/trait_regions
mkdir -p target
work=$(mktemp -d "$PWD/target/trait-regions.XXXXXX")
trap 'rm -rf -- "$work"' EXIT

for mode in off on; do
    for limit in 0 64; do
        "$compiler" test "$cases" --library-dir library --no-store --jobs 1 \
            --debug-assertions "$mode" --inline-limit "$limit"
    done
    while IFS='|' read -r file location diagnostic; do
        if "$compiler" check "$cases/$file.vva" --library-dir library --no-store \
            --debug-assertions "$mode" > "$work/output" 2> "$work/error"; then
            printf 'FAIL %s/%s admitted a refused source\n' "$file" "$mode" >&2
            exit 1
        fi
        if ! grep -Fqx -- "$cases/$file.vva:$location: $diagnostic" "$work/error"; then
            cat "$work/error" >&2
            printf 'FAIL %s/%s expected %s at %s\n' "$file" "$mode" "$diagnostic" "$location" >&2
            exit 1
        fi
    done <<'CASES'
reject_ambiguous_premise|9:10|E_TRAIT the same trait bound on this parameter requires different lifetime arguments
reject_own_definition|8:48|E_TRAIT associated type equality conflicts with the implementation's own definition
reject_growing_receiver|7:54|E_TRAIT implementation requires the same trait on an ever larger receiver
reject_own_argument|6:44|E_TRAIT associated type equality conflicts with the implementation's own definition
reject_growing_argument|8:24|E_TRAIT implementation requires the same trait on an ever larger receiver
reject_growing_first|8:52|E_TRAIT implementation requires the same trait on an ever larger receiver
reject_open_self_equality|7:6|E_GENERIC lifetime 'b is used in an associated type, but neither the type, the trait nor an equality bound of the implementation determines it
fixed_is_not_fresh|7:25|E_TRAIT Reader does not implement Read
constructor_escape|9:5|E_BORROW text conflicts with shared borrow held by kept.label (created at 9:46)
constructor_not_fresh|9:5|E_TRAIT Rec does not implement $std::convert::From
shared_binder|4:12|E_UNSUPPORTED higher-ranked trait lifetime must occur once on a direct positional reference
receiver_tied_to_argument|4:36|E_UNSUPPORTED regional trait arguments require an independently quantified receiver region
argument_in_result|4:34|E_UNSUPPORTED regional trait arguments cannot determine method result regions
wrong_impl_method_region|8:20|E_TRAIT implementation method input lifetime differs from trait signature
higher_ranked_outlives|3:39|E_UNSUPPORTED higher-ranked outlives predicates
named_different|7:5|E_BORROW declared view region 'actual does not outlive 'required (declaration at 6:71)
CASES
    if "$compiler" check "$cases/fixed_assumption_is_not_fresh.vva" --library-dir library --no-store \
        --debug-assertions "$mode" > "$work/output" 2> "$work/error"; then
        printf 'FAIL fixed_assumption_is_not_fresh/%s generalized a fixed witness\n' "$mode" >&2
        exit 1
    fi
    grep -Fqx -- "$cases/fixed_assumption_is_not_fresh.vva:5:52: E_TRAIT T does not implement Read" "$work/error"
    if "$compiler" check "$cases/fixed_call_with_local.vva" --library-dir library --no-store \
        --debug-assertions "$mode" > "$work/output" 2> "$work/error"; then
        printf 'FAIL fixed_call_with_local/%s admitted a nonstatic local\n' "$mode" >&2
        exit 1
    fi
    grep -Eq '^tests/conformance/trait_regions/fixed_call_with_local\.vva:8:16: E_BORROW .*static' "$work/error"
done
printf 'ok regional trait witness locations\n'

if [[ -n $rustc ]]; then
    rustc=$(command -v "$rustc")
    for debug in no yes; do
        for opt in 0 3; do
            values=0 refusals=0 boundaries=0
            for source in "$cases"/*.vva; do
                name=${source##*/}
                name=${name%.vva}
                { cat "$source"; printf '\nfn main() { println!("{}", probe()); }\n'; } > "$work/probe.rs"
                if "$rustc" --edition=2021 -A warnings --error-format=short \
                    -C "opt-level=$opt" -C "debug-assertions=$debug" -C overflow-checks=yes \
                    "$work/probe.rs" -o "$work/probe" > "$work/output" 2> "$work/error"; then
                    if grep -Fq '"rustAccept":true' "$source"; then
                        boundaries=$((boundaries + 1))
                    elif grep -Eqx '// expect: value [0-9]+' "$source"; then
                        [[ "// expect: value $("$work/probe")" == "$(grep -m 1 '^// expect: ' "$source")" ]] || { printf 'FAIL Rust value %s\n' "$name" >&2; exit 1; }
                        values=$((values + 1))
                    else
                        printf 'FAIL Rust accepted %s\n' "$name" >&2
                        exit 1
                    fi
                else
                    case "$name" in
                        reject_ambiguous_premise) reason='error[E0283]' ;;
                        reject_own_definition|reject_own_argument) reason='error[E0284]' ;;
                        reject_growing_receiver|reject_growing_argument|reject_growing_first) reason='error[E0275]' ;;
                        reject_open_*) reason='error[E0207]' ;;
                        fixed_is_not_fresh) reason='implementation of `Read` is not general enough' ;;
                        constructor_not_fresh) reason='implementation of `From` is not general enough' ;;
                        fixed_assumption_is_not_fresh) reason='error[E0277]' ;;
                        paired_static) reason='implementation of `Read` is not general enough' ;;
                        paired_fixed_receiver) reason='error[E0277]' ;;
                        paired_output) reason='error[E0271]' ;;
                        fixed_call_with_local|constructor_escape|reject_receiver_owner|reject_receiver_tie) reason='error[E0597]' ;;
                        reject_receiver_bound) reason='implementation of `Index` is not general enough' ;;
                        named_different|reject_header_lifetime|reject_header_record|reject_enum_item|reject_record_second|reject_forward_second|reject_forward_unrelated) reason='lifetime may not live long enough' ;;
                        reject_forward_view_closure|reject_forward_view_input|reject_forward_view_static) reason='lifetime may not live long enough' ;;
                        reject_forward_item_before|reject_forward_item_after|reject_forward_item_borrow|reject_forward_item_view) reason='lifetime may not live long enough' ;;
                        wrong_impl_method_region|reject_holder_method_static|reject_receiver_method) reason='error[E0308]' ;;
                        reject_holder_*|reject_qualified_open_*|reject_record_local|reject_forward_local|reject_forward_view_local|reject_recursive_*) reason='error[E0597]' ;;
                        higher_ranked_outlives) reason='expected type, found lifetime' ;;
                        *) cat "$work/error" >&2; exit 1 ;;
                    esac
                    grep -Fq -- "$reason" "$work/error" || { cat "$work/error" >&2; exit 1; }
                    refusals=$((refusals + 1))
                fi
            done
            printf 'ok Rust 2021 regional traits debug=%s opt=%s (%s values, %s refusals, %s boundaries)\n' \
                "$debug" "$opt" "$values" "$refusals" "$boundaries"
        done
    done
fi
