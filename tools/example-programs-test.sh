#!/bin/bash
# Build each program in examples/programs, then require the same bytes from the
# interpreter and from native code at widths one and four.
# usage: tools/example-programs-test.sh [COMPILER]
set -eu
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
source=examples/programs
cases=$source/cases
mkdir -p target
work=$(mktemp -d "$PWD/target/example-programs.XXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
expected=9 passed=0

# program NAME "GRANT ..." INPUT [ARGUMENT ...]
program() {
    local name=$1 grants=() input=$3 grant width
    for grant in $2; do grants+=(--grant "$grant"); done
    shift 3
    "$compiler" run "$source/$name.vva" --library-dir library --engine interpreter "${grants[@]}" -- "$@" < "$input" > "$work/$name.want"
    test -s "$work/$name.want"
    for width in 1 4; do
        local all=("${grants[@]}")
        if grep -q 'threads: Threads' "$source/$name.vva"; then all+=(--grant "threads=$width"); fi
        "$compiler" build "$source/$name.vva" --library-dir library "${all[@]}" -o "$work/$name.$width"
        "$work/$name.$width" "$@" < "$input" > "$work/$name.out"
        cmp "$work/$name.want" "$work/$name.out"
    done
    passed=$((passed + 1))
    echo "ok $name"
}

program concordance "input out errors" "$cases/text.txt"
program diff "args files=$cases out" /dev/null text.txt changed.txt
program elf "input out" "$cases/small.o"
program explore "out" /dev/null
grep -q '^peterson  *58 states  safe$' "$work/explore.want"
grep -q '^crossed  *27 states  cannot finish$' "$work/explore.want"
program formula "out" /dev/null
program pack "args input out errors status" "$cases/text.txt" pack
cp "$work/pack.want" "$work/packed"
"$work/pack.4" unpack < "$work/packed" | cmp - "$cases/text.txt"
program pi "args out" /dev/null 200
grep -q '^58209749445923078164062862089986280348253421170679$' "$work/pi.want"
program tracer "args out" /dev/null 8
program trades "input out errors" "$cases/trades.csv"
# The small cases stay under the splitting thresholds. These cross them.
for i in {1..200}; do cat "$cases/text.txt"; done > "$work/text"
sed 's/e/E/' "$work/text" > "$work/changed"
{ cat "$cases/trades.csv"; for i in {1..200}; do tail -n +2 "$cases/trades.csv"; done; } > "$work/trades"
# One line longer than a threshold, ending in the only line break.
{ head -c 200000 /dev/zero | tr '\0' x; echo; } > "$work/line"
wide() {
    local name=$1 input=$2; shift 2
    "$work/$name.1" "$@" < "$input" > "$work/one" 2>&1
    "$work/$name.4" "$@" < "$input" | cmp "$work/one" -
    echo "ok $name on $(wc -c < "$input") bytes"
}
wide concordance "$work/text"
wide concordance "$work/line"
wide pack "$work/text" pack
cp "$work/one" "$work/packed"
wide pack "$work/packed" unpack
cmp "$work/one" "$work/text"
wide trades "$work/trades"
for width in 1 4; do
    "$compiler" build "$source/diff.vva" --library-dir library --grant args --grant "files=$work" --grant out \
        --grant "threads=$width" -o "$work/diff.$width"
done
wide diff /dev/null text changed
result=complete; [ "$passed" -eq "$expected" ] || result=failed
echo "example-programs: $passed/$expected ($result)"
[ "$result" = complete ]
