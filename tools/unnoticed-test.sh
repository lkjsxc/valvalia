#!/bin/bash
# Run the tests that #[unnoticed_by(..)] writes and compare their reports.
# Native output must match tests/unnoticed/NAME.txt. The interpreter makes fewer
# draws, so its verdicts and its first and smallest cases must match instead.
# The finite word search must match in full, including counts and replay.
# usage: tools/unnoticed-test.sh [COMPILER]
set -eu
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
source=tests/unnoticed
mkdir -p target
work=$(mktemp -d "$PWD/target/unnoticed.XXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM
jobs=${VALVALIA_UNNOTICED_JOBS:-4}

run() { # NAME ENGINE
    local status=0 report="$work/$1.$2" replay="$work/$1.$2.vva"
    timeout --kill-after=5s 300 "$compiler" test "$source/$1.vva" --library-dir library --engine "$2" > "$report" 2>&1 || status=$?
    echo "exit $status" >> "$report"
    # Recompile the actual printed client in its module without the generator.
    if grep -q '^#\[test\]$' "$report"; then
        sed '/^#\[unnoticed_by(/d' "$source/$1.vva" > "$replay"
        sed -n '/^#\[test\]$/,/^}$/p' "$report" >> "$replay"
        status=0
        timeout --kill-after=5s 300 "$compiler" test "$replay" --library-dir library --engine "$2" >> "$report" 2>&1 || status=$?
        echo "client exit $status" >> "$report"
    fi
}
export -f run
export compiler source work
names=()
for file in "$source"/*.vva; do name=${file##*/}; names+=("${name%.vva}"); done
for name in "${names[@]}"; do printf '%s native\n%s interpreter\n' "$name" "$name"; done |
    xargs -P "$jobs" -L 1 bash -c 'run "$@"' _

# Drop only counts that depend on the number of random draws.
verdicts() { sed -E -e '/^  [0-9]+ (trials|draws)/d' -e '/^  the smallest found/d' -e 's/^(native|interpreter): //' \
    -e 's/ (native|interpreter)$//' -e 's/not noticed in [0-9]+ trials \(seed/not noticed (seed/' "$1"; }
failed=0
for name in "${names[@]}"; do
    if ! diff -u "$source/$name.txt" "$work/$name.native"; then failed=$((failed + 1)); echo "FAIL $name native"; continue; fi
    if ! diff -u <(verdicts "$work/$name.native") <(verdicts "$work/$name.interpreter"); then
        failed=$((failed + 1)); echo "FAIL $name interpreter"; continue
    fi
    echo "ok $name"
done
result=complete
[ "$failed" -eq 0 ] || result=failed
echo "unnoticed: $((${#names[@]} - failed))/${#names[@]} ($result)"
[ "$failed" -eq 0 ]
