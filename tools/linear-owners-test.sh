#!/usr/bin/env bash
# Forged must-consume IR against the checker and, with the checker off, the
# interpreter. The checker and interpreter
# share no code, so a hole in the checker still faults when the program runs.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# == 1 ]] || { printf 'usage: %s COMPILER\n' "$0" >&2; exit 2; }
compiler=$(realpath "$1")
cases=tests/conformance/linear_loans
forged=0
while IFS='|' read -r name refusal; do
    input=$cases/forged_$name.vvair
    status=0
    error=$("$compiler" check "$input" --no-store 2>&1) || status=$?
    [[ $status == 1 && $error == *E_OBLIGATION* ]] || {
        printf 'FAIL %s: checker gave %s: %s\n' "$name" "$status" "$error" >&2; exit 1; }
    status=0
    error=$("$compiler" run "$input" --unchecked-ir --engine interpreter --no-store 2>&1) || status=$?
    [[ $status == 1 && $error == *"M_OBLIGATION $refusal"* ]] || {
        printf 'FAIL %s: unchecked interpreter gave %s: %s\n' "$name" "$status" "$error" >&2; exit 1; }
    forged=$((forged + 1))
done <<'CASES'
owner_leak|drop of a must-consume owner that still holds its payload
payload_drop|drop of a payload that a must-consume owner still holds
payload_revive|assignment replaces or restores the payload of a must-consume owner
loan_exchange|a loan moved a must-consume owner or its payload
loan_exchange_owner|a loan moved a must-consume owner or its payload
loan_move|a loan moved a must-consume owner or its payload
branch_third|drop of a must-consume owner that still holds its payload
branch_stale|drop of a must-consume owner that still holds its payload
join_refill|drop of a must-consume owner that still holds its payload
CASES
[[ $forged == $(find "$cases" -name 'forged_*.vvair' | wc -l) ]]
[[ $("$compiler" run "$cases/owner_loan.vvair" --unchecked-ir --engine interpreter --no-store) == 42 ]]
# An ordinary owner that lost a part may not be handed on; its twin refills the part first.
moves=tests/conformance/ir
for name in part_dropped_owner_returned part_dropped_element_popped; do
    status=0
    error=$("$compiler" run "$moves/$name.vvair" --unchecked-ir --engine interpreter --no-store 2>&1) || status=$?
    [[ $status == 1 && $error == *"M_USE_AFTER_MOVE moved a value after one of its parts was moved or dropped"* ]] || {
        printf 'FAIL %s: unchecked interpreter gave %s: %s\n' "$name" "$status" "$error" >&2; exit 1; }
done
[[ $("$compiler" run "$moves/part_refilled_owner_returned.vvair" --unchecked-ir --engine interpreter --no-store) == 7 ]]
printf 'ok linear owners: %s forgeries refused by the checker and by the interpreter alone\n' "$forged"
