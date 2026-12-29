#!/usr/bin/env bash
# Four public routes, actual checker serialization/import controls, and source units.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $# == 1 ]] || { printf 'usage: %s COMPILER\n' "$0" >&2; exit 2; }
compiler=$(realpath "$1")
out=${VALVALIA_TRANSPORT_OUT:-target/transport-qualification}
mkdir -p "$out"
out=$(realpath "$out")
limit=${VALVALIA_TRANSPORT_TIMEOUT:-180}
printf 'case\tphase\tstatus\tverdict\n' > "$out/results.tsv"
fail() { printf 'transport: %s; logs: %s\n' "$*" "$out" >&2; exit 1; }
# Establish every static refusal before requesting any execution route.
for source in tests/conformance/transport/*.vva tests/conformance/transport/*.vvair; do
    read -r kind expected _ < <(sed -n -E 's@^(//|#) expect: @@p' "$source")
    [[ $kind == reject ]] || continue
    name=${source##*/}
    status=0
    timeout --kill-after=5s "$limit" "$compiler" check "$source" --no-store > "$out/$name.preflight" 2>&1 || status=$?
    [[ $status == 1 ]] || fail "$name static refusal unexpectedly returned $status"
    grep -Fq "$expected" "$out/$name.preflight" || { cat "$out/$name.preflight" >&2; fail "$name refusal code"; }
done
phase() {
    local source=$1 kind=$2 expected=$3 action=$4; shift 4
    local name=${source##*/} status=0
    local log="$out/$name.$action"
    printf '%q ' "$@" > "$log.cmd"; printf '\n' >> "$log.cmd"
    timeout --kill-after=5s "$limit" "$@" > "$log.stdout" 2> "$log.stderr" || status=$?
    if [[ $kind == reject ]]; then
        [[ $status == 1 ]] && grep -Fq "$expected" "$log.stderr" || { cat "$log.stderr" >&2; fail "$name/$action refusal"; }
    elif [[ $action == check || $action == build ]]; then
        [[ $status == 0 && ! -s $log.stdout && ! -s $log.stderr ]] || { cat "$log.stderr" >&2; fail "$name/$action"; }
    elif [[ $kind == trap ]]; then
        [[ $status == 1 ]] && grep -Fq "$expected" "$log.stderr" || fail "$name/$action trap"
    else
        [[ $status == 0 && ! -s $log.stderr ]] || { cat "$log.stderr" >&2; fail "$name/$action execution"; }
        if [[ $kind == value ]]; then
            printf '%s\n' "$expected" > "$log.expected"
        else
            : > "$log.expected"
            for ((at=0; at<${#expected}; at+=2)); do printf '%b' "\\x${expected:at:2}" >> "$log.expected"; done
        fi
        cmp "$log.expected" "$log.stdout" || fail "$name/$action output"
    fi
    printf '%s\t%s\t%s\t%s\n' "$name" "$action" "$status" "$expected" >> "$out/results.tsv"
}
for source in tests/conformance/transport/*.vva tests/conformance/transport/*.vvair tests/conformance/disjoint_loans/opaque_pair_return.vva; do
    read -r kind expected _ < <(sed -n -E 's@^(//|#) expect: @@p' "$source")
    phase "$source" "$kind" "$expected" check "$compiler" check "$source" --no-store
    phase "$source" "$kind" "$expected" build "$compiler" build "$source" --no-store -o "$out/image"
    phase "$source" "$kind" "$expected" native "$compiler" run "$source" --no-store --engine native
    phase "$source" "$kind" "$expected" interpreter "$compiler" run "$source" --no-store --engine interpreter
done
# The unchecked interpreter observes the actual route, even for a false
# owner promise. Identical payloads can conceal a different move.
for source in tests/conformance/transport/raw_owner_*.vvair; do
    read -r expected < <(sed -n 's/^# unchecked: //p' "$source")
    phase "$source" value "$expected" unchecked "$compiler" run "$source" --no-store --engine interpreter --unchecked-ir
done
# Check the emitted numeric paths before independent interpretation.
for name in columns take ticket conditional join; do
    source=tests/conformance/transport/owner_$name.vva
    read -r kind expected _ < <(sed -n 's@^// expect: @@p' "$source")
    ir="$out/owner_$name.vvair"
    "$compiler" ir "$source" --no-store -o "$ir" || fail "$name IR export"
    case $name in
        columns) row='owner-leaf 0 field 0 field 0 from 0 field 0 field 1'; count=12 ;;
        take)
            row='owner-leaf 0 from 0 field 1 variant 1 0'; count=4
            grep -Fxq 'owner-leaf 0 field 0 field 0 from 0' "$ir" || fail 'key supply'
            grep -Fxq 'owner-leaf 0 field 1 variant 1 0 field 0 from 1' "$ir" || fail 'data supply'
            grep -Fxq 'owner-leaf 0 field 2 variant 1 0 field 0 from 2' "$ir" || fail 'tail supply'
            ;;
        ticket) row='owner-leaf 0 field 1 from 0'; count=1 ;;
        conditional) row='owner-leaf 0 variant 1 0 from 0 field 1'; count=2 ;;
        join) row='owner-leaf 0 variant 1 0 from 0 field 1'; count=1 ;;
    esac
    grep -Fxq "$row" "$ir" && [[ $(grep -c '^owner-leaf ' "$ir") == "$count" ]] || fail "$name owner map"
    if [[ $name == conditional ]]; then
        [[ $(grep -Fxc "$row" "$ir") == 2 ]] || fail 'forwarded conditional map'
    fi
    phase "$source" "$kind" "$expected" unchecked "$compiler" run "$ir" --no-store --engine interpreter --unchecked-ir
done
grep -Fq 'result.0.0 requires input 0.0.1, found input 0.2.1' "$out/owner_coordinated.vva.preflight" || fail 'wrong columns path'
grep -Fq 'requires input 0.1.variant(1).0, found input 0.2.variant(1).0' "$out/owner_tail.vva.preflight" || fail 'wrong cleanup path'
grep -Fq 'result.1.variant(1).0.0 requires input 1, found input 2' "$out/owner_supply_swap.vva.preflight" || fail 'wrong constructor input'
grep -Fq 'result.1.variant(1).0 requires input 1, found no proven move' "$out/raw_owner_supply_tag.vvair.preflight" || fail 'wrong constructor tag'
for lie in owner_err_swap.vva owner_err_call.vva raw_owner_err_swap.vvair; do
    grep -Fq 'result.variant(1).0 requires input 0, found input 1' "$out/$lie.preflight" || fail "$lie wrong Err input"
done
grep -Fq 'result.variant(1).0 requires input 0.1, found no proven move' "$out/owner_err_remint.vva.preflight" || fail 'reminted ticket'
# Recheck transformed IR as well as the default public CLI routes.
for mode in off on; do
    "$compiler" test tests/conformance/transport --library-dir "$PWD/library" \
        --inline-limit 64 --debug-assertions "$mode" --jobs 1 --no-store \
        > "$out/optimized-$mode.log" 2>&1 || { cat "$out/optimized-$mode.log" >&2; fail "optimized transport debug=$mode"; }
done
mkdir -p "$out/core"
sh tools/harness-closure.sh tests/fixtures/transport_core.vva "$out/core"
cp tests/conformance/transport/raw_owner_{supply,conditional,err_swap}.vvair "$out/core/"
"$compiler" build main.vva --source-dir "$out/core" --library-dir "$PWD/library" --grant out --no-store -o "$out/core-test" > "$out/core-build.log" 2>&1 || { cat "$out/core-build.log" >&2; fail 'real checker fixture build'; }
"$out/core-test" > "$out/core.log" 2>&1 || { cat "$out/core.log" >&2; fail 'real checker fixture'; }
grep -Fxq 'conditional owner controls passed' "$out/core.log" || fail 'conditional checker fixture oracle'
grep -Fxq 'constructor controls passed' "$out/core.log" || fail 'constructor checker fixture oracle'
grep -Fxq 'owner origin controls passed' "$out/core.log" || fail 'owner checker fixture oracle'
grep -Fxq 'transport checker and unit controls passed' "$out/core.log" || fail 'real checker fixture oracle'
bash tools/transport-units-test.sh "$compiler" "$out/units"
sh tools/check-independence.sh
printf 'ok transport: %s public phase checks; optimized debug modes; checker/import controls; source units; logs: %s\n' "$(($(wc -l < "$out/results.tsv")-1))" "$out"
