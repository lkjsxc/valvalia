#!/usr/bin/env bash
# Class selectors round trip through the public grammar, and the interpreter
# exercises the escape controls independently of the checker. Each refusal here
# and among the taken views is compared with its exact diagnostic.
set -euo pipefail
[[ $# == 1 ]] || { echo "usage: $0 COMPILER" >&2; exit 2; }
compiler=$(realpath "$1")
cd "$(dirname "$0")/.."
cases=tests/conformance/container_views
mkdir -p target
work=$(mktemp -d "$PWD/target/container-views.XXXXXX")
trap 'rm -rf "$work"' EXIT
fail() { echo "container-views: $*" >&2; exit 1; }
refusal() {
    local input=$1 out expected status=0
    out=$work/refusal.${input##*/}
    expected=$(sed -n -E 's@^(//|#) diagnostic: @@p' "$input")
    [[ -n $expected ]] || fail "$input missing diagnostic"
    "$compiler" check "$input" --library-dir library --no-store >"$out.out" 2>"$out.error" || status=$?
    [[ $status == 1 && ! -s $out.out ]] || fail "$input refusal status or output"
    [[ $(head -n 1 "$out.error") == "$input:$expected" ]] ||
        { head -n 1 "$out.error" >&2; fail "$input expected $expected"; }
}
export -f refusal fail
export compiler work
refusals=$(grep -l 'expect: reject ' "$cases"/r*.vva "$cases"/r*.vvair tests/conformance/taken/*.vva tests/conformance/taken/*.vvair)
refused=$(wc -l <<<"$refusals")
xargs -P 4 -I{} bash -euo pipefail -c 'refusal "$1"' _ {} <<<"$refusals" || fail 'a refusal differs'
roundtrip() {
    local name=$1 value=$2 pattern=$3 engine
    "$compiler" ir "$cases/$name.vva" --entry probe --library-dir library --no-store -o "$work/$name.vvair"
    grep -Exq "$pattern" "$work/$name.vvair" || fail "$name missing selector"
    printf '%s\n' "$value" >"$work/want"
    for engine in interpreter native; do
        "$compiler" run "$work/$name.vvair" --entry probe --no-store --engine "$engine" >"$work/out"
        cmp "$work/want" "$work/out" || fail "$name on $engine"
    done
}
roundtrip add 3 'store-leaf 0 deref each from 1'
roundtrip swap 43 'store-leaf 1 deref each from 0 deref each'
# HashMap stores its builder first. Follow each slot's entry through Some to the key.
roundtrip map_before_text 4 'store-leaf 0 deref field 1 each field 0 variant 1 0 field 0 from 1'
roundtrip recursive_expr 1 'return-leaf 0 knot [0-9]+ variant 0 0 bound 0'
unchecked() {
    local path=$cases/$1.vvair status=0
    "$compiler" run "$path" --unchecked-ir --engine interpreter --entry probe --no-store \
        >"$work/out" 2>"$work/error" || status=$?
    [[ $status == 1 && ! -s $work/out ]] || fail "$1 unchecked status or output"
    grep -Fxq "$path:$2" "$work/error" || { cat "$work/error" >&2; fail "$1 unchecked diagnostic"; }
}
unchecked r05_unchecked '21: M_CONFLICTING_ACCESS access to location 5 conflicts with loan 1 on location 5'
unchecked r13_erased '23: M_INVALID_IR owned dynamic binding cannot erase stored views'
unchecked r14_bind '33: M_INVALID_IR store-leaf contracts require direct calls'
unchecked r14_witness '1: M_INVALID_IR store-leaf contracts require direct calls'
echo "ok container-views: $refused exact refusals, four selector round trips on both engines and four unchecked interpreter refusals"
