#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=$(realpath "$1")
fixtures=tests/fixtures/parallel
work=$(mktemp -d target/parallel.XXXXXX)
pid=
cleanup() {
    if [[ -n "$pid" ]]; then
        kill "$pid" 2>/dev/null || :
        wait "$pid" 2>/dev/null || :
    fi
    rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
ulimit -c 0

# Match the actual Linux clone leaf, including both addresses of the same
# TID word. Make a launch fatal, force EINVAL by removing CLONE_VM while
# keeping SIGHAND, or make sibling exit observable on a disposable copy.
control() {
    perl -0777 -e '
        my $mode = shift;
        my $image = <>;
        my $clone = pack("H*", "bf000f3500488d96100100004989d2b8380000000f05");
        my $exit = pack("H*", "4d89ac2408010000bf00000000b83c0000000f050f0b");
        my $site = index($image, $clone);
        die "expected one clone site\n" unless $site >= 4096 && rindex($image, $clone) == $site;
        if ($mode eq "serial") {
            substr($image, $site + length($clone) - 2, 2) = "\x0f\x0b";
        } elsif ($mode eq "refused") {
            substr($image, $site + 2, 1) = "\x0e";
        } elsif ($mode eq "sibling") {
            my $end = index($image, $exit);
            die "expected one sibling exit\n" unless $end > $site && rindex($image, $exit) == $end;
            substr($image, $end + 8, 10) = pack("H*", "bf49000000b8e7000000");
        } else { die "unknown launch control\n"; }
        print $image;
    ' "$2" "$1" > "$1.$2"
    chmod +x "$1.$2"
}

# Use one checked text projection per case for both engines.
sed 's/fn main() -> i32 {/pub fn main(threads: Threads) -> i32 {/' \
    tests/conformance/par/blur.vva > "$work/blur.vva"
"$compiler" ir "$work/blur.vva" --no-store -o "$work/blur.vvair"
grep -Fxq '@17:9 par' "$work/blur.vvair"
printf '204\n' > "$work/expected"
for engine in interpreter native; do
    "$compiler" run "$work/blur.vvair" --engine "$engine" --grant threads=2 \
        --inline-limit 64 --no-store > "$work/blur"
    cmp "$work/expected" "$work/blur"
done
for case in arms repeat traps; do
    "$compiler" ir "$fixtures/$case.vva" --no-store -o "$work/$case.vvair"
done
grep -Fxq '@10:25 par' "$work/arms.vvair"
grep -Fxq '@20:29 par' "$work/repeat.vvair"
grep -Fxq '@12:13 par' "$work/traps.vvair"
printf 'ok\n' > "$work/expected"
for width in default 1 2 8; do
    args=("$work/arms.vvair" --grant out --no-store)
    if [[ $width != default ]]; then args+=(--grant "threads=$width"); fi
    "$compiler" run "${args[@]}" --engine interpreter > "$work/interpreter"
    cmp "$work/expected" "$work/interpreter"
    "$compiler" build "${args[@]}" -o "$work/arms"
    if [[ $width == default || $width == 1 ]]; then
        control "$work/arms" serial
        "$work/arms.serial" > "$work/native"
    else
        "$work/arms" > "$work/native"
        control "$work/arms" sibling
        rc=0
        "$work/arms.sibling" > "$work/control" || rc=$?
        [[ $rc == 73 && ! -s "$work/control" ]]
    fi
    cmp "$work/expected" "$work/native"
done

# The batch checks all returned rows itself. Check an actual sibling exit
# and the same assertions on a refused launch, using the same native image.
"$compiler" build tests/conformance/task/many_shared.vva --library-dir library \
    --grant threads=4 --no-store -o "$work/batch"
"$work/batch"
control "$work/batch" sibling
rc=0
"$work/batch.sibling" || rc=$?
[[ $rc == 73 ]]
control "$work/batch" refused
"$work/batch.refused"

check_trap() {
    local rc=0
    "$@" > "$work/out" 2> "$work/err" || rc=$?
    [[ $rc == 1 && ! -s "$work/out" ]]
    cmp "$work/expected" "$work/err"
}
for case in traps second; do
    if [[ $case == traps ]]; then
        printf '%s:2: R0016 first arm\n' "$fixtures/traps.vva" > "$work/expected"
    else
        sed 's/left(0)/left(1)/' "$fixtures/traps.vva" > "$work/second.vva"
        "$compiler" ir "$work/second.vva" --no-store -o "$work/second.vvair"
        printf '%s:7: R0017 second arm\n' "$work/second.vva" > "$work/expected"
    fi
    for width in 1 2 8; do
        args=("$work/$case.vvair" --grant errors --grant "threads=$width" --no-store)
        check_trap "$compiler" run "${args[@]}" --engine interpreter
        "$compiler" build "${args[@]}" -o "$work/trap"
        check_trap "$work/trap"
        control "$work/trap" refused
        check_trap "$work/trap.refused"
    done
done

# Observe each successive discard without passing a shared log through par.
# The first error belongs to the caller. All other replies drop by index.
source=tests/conformance/task/proposal_drop.vva
"$compiler" ir "$source" --library-dir library --no-store -o "$work/drop.vvair"
grep -Eq '^@[^ ]+ par$' "$work/drop.vvair"
for entry in first second last; do
    case $entry in
        first) site=12; message='first success' ;;
        second) site=13; message='second error' ;;
        last) site=14; message='last success' ;;
    esac
    for width in 1 3; do
        args=("$work/drop.vvair" --entry "$entry" --grant errors --grant "threads=$width" --no-store)
        rc=0
        "$compiler" run "${args[@]}" --engine interpreter > "$work/out" 2> "$work/expected" || rc=$?
        [[ $rc == 1 && ! -s "$work/out" ]]
        grep -Eq "^$source:$site: R[0-9]+ $message$" "$work/expected"
        "$compiler" build "${args[@]}" -o "$work/drop"
        check_trap "$work/drop"
        control "$work/drop" refused
        check_trap "$work/drop.refused"
    done
done

# Trap in a sibling of a sibling. Reclaim both stacks before reporting
# the original file and line to the root's granted diagnostic stream.
for kind in heap stack; do
    if [[ $kind == heap ]]; then
        sed 's/nested(false)/nested(true)/' "$fixtures/limits.vva" > "$work/$kind.vva"
        printf 'library/runtime.vva:13: R0006 heap allocation failed\n' > "$work/expected"
    else
        cp "$fixtures/limits.vva" "$work/$kind.vva"
        printf '%s:2: R0008 stack exhausted\n' "$work/$kind.vva" > "$work/expected"
    fi
    "$compiler" build "$work/$kind.vva" --runtime-source library/runtime.vva \
        --grant errors --grant threads=8 --no-store -o "$work/$kind"
    (ulimit -v 65536; check_trap "$work/$kind")
done

# The kernel may still be removing /proc task entries just after clearing
# the TID. Wait for quiescence at each input barrier before comparing maps.
snapshot() {
    local attempt tasks
    for ((attempt=0; attempt<100; attempt++)); do
        tasks=(/proc/"$pid"/task/*)
        if [[ ${#tasks[@]} == 1 && ${tasks[0]} == /proc/"$pid"/task/"$pid" ]]; then
            cat "/proc/$pid/maps" > "$work/$1"
            return
        fi
        sleep .01
    done
    echo 'sibling still present after join' >&2
    return 1
}
"$compiler" build "$work/repeat.vvair" --grant input --grant out --grant threads=8 --no-store -o "$work/repeat"
control "$work/repeat" refused
for elf in "$work/repeat" "$work/repeat.refused"; do
    coproc JOIN { exec "$elf"; }
    pid=$JOIN_PID
    read -r -t 30 line <&"${JOIN[0]}"
    [[ $line == ready ]]
    snapshot before
    printf x >&"${JOIN[1]}"
    read -r -t 30 line <&"${JOIN[0]}"
    [[ $line == joined ]]
    snapshot after
    cmp "$work/before" "$work/after"
    printf x >&"${JOIN[1]}"
    wait "$pid"
    pid=
done
printf 'ok parallel grants, sibling exit, clone refusal, trap order, nested limits and 2 x 544 owned joins with stable mappings\n'
