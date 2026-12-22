#!/usr/bin/env bash
# Endless recursion stops with R0008 at the ceiling. Honest depth still works.
set -euo pipefail
cd "$(dirname "$0")/.."
compiler=${1:-target/valvalia}
fixture=tests/fixtures/stack_ceiling.vva
work=$(mktemp -d target/stack-ceiling.XXXXXX)
trap 'rm -rf -- "$work"' EXIT
trap 'exit 1' HUP INT TERM
ulimit -c 0
build() {
    local entry=$1 out=$2
    shift 2
    "$compiler" build "$fixture" --no-store --entry "$entry" --grant _errors "$@" -o "$work/$out"
}
# The address space allows four ceilings, so a missing ceiling reaches the
# peak check below instead of the host's memory.
traps() {
    local line=$1 rc=0
    shift
    (ulimit -v 1572864; exec timeout -k 5 120 "$@") > "$work/out" 2> "$work/err" || rc=$?
    printf '%s:%s: R0008 stack exhausted\n' "$fixture" "$line" > "$work/expected"
    [[ $rc == 1 && ! -s $work/out ]] || { echo "status $rc: $*" >&2; cat "$work/err" >&2; exit 1; }
    cmp "$work/expected" "$work/err"
}
line() { grep -nF "$1" "$fixture" | cut -d: -f1; }
endless=$(line 'endless(n + 1) + 1')
even=$(line 'odd(n + 1) + 1')
odd=$(line 'even(n + 1) + 1')
wide=$(line 'let frame =')
chain=$(line 'let _next =')

# A process that never reaches the ceiling cannot pass: the peak must lie
# between 90 % and 110 % of it.
peak() {
    perl -e '
        my ($low, $high, @command) = @ARGV;
        open STDERR, ">", "/dev/null"; open STDOUT, ">", "/dev/null";
        my $pid = fork // die; if (!$pid) { exec @command or exit 127; }
        waitpid $pid, 0;
        # struct rusage: two timevals, then ru_maxrss in KiB.
        my $usage = "\0" x 144; syscall(98, -1, $usage);
        my $peak = (unpack "q<5", $usage)[4];
        exit($peak >= $low && $peak <= $high ? 0 : 1);
    ' "$@" || { echo "peak memory outside $1..$2 KiB: ${*:3}" >&2; exit 1; }
}
for entry in direct mutual large destructor; do
    build "$entry" "$entry"
    case $entry in
        direct) expected=$endless ;;
        large) expected=$wide ;;
        destructor) expected=$chain ;;
        mutual)
            rc=0; "$work/mutual" 2> "$work/err" || rc=$?
            expected=$even; ! grep -q ":$odd:" "$work/err" || expected=$odd ;;
    esac
    traps "$expected" "$work/$entry"
    peak 235929 288358 "$work/$entry"
done
build sibling sibling --grant threads=2
traps "$endless" "$work/sibling"
build both both --grant threads=2
[[ $("$work/both"; echo $?) == 0 ]]

# The same program under a smaller, the default and a larger ceiling.
build moderate small --stack-bytes 1048576
traps "$(line 'down(n - 1) + 1')" "$work/small"
build moderate moderate
"$work/moderate"
build direct larger --stack-bytes 536870912
peak 471859 576716 "$work/larger"

# A shared store keeps the ceilings apart, and unit links take the option too.
umask 077
mkdir "$work/store" "$work/units"
head -c 32 /dev/urandom > "$work/key"
stored=(--store "$work/store" --store-key "$work/key")
cp "$fixture" "$work/units/main.vva"
printf '%s\n' 'const UNITS: &[&str] = &["probe=main.vva"];' 'const DEPENDS: &[&str] = &[];' \
    'const ENTRY: &str = "probe::moderate";' > "$work/units/units.vva"
for phase in cold warm; do
    for bytes in 1048576 268435456; do
        "$compiler" build "$fixture" "${stored[@]}" --entry moderate --grant _errors --stack-bytes "$bytes" -o "$work/stored"
        "$compiler" build-units units.vva --source-dir "$work/units" "${stored[@]}" --grant _errors --stack-bytes "$bytes" -o "$work/linked"
        for image in stored linked; do
            rc=0
            "$work/$image" 2> "$work/err" || rc=$?
            if [[ $bytes == 1048576 ]]; then
                [[ $rc == 1 ]] && grep -Fq 'R0008 stack exhausted' "$work/err"
            else
                [[ $rc == 0 ]]
            fi || { echo "$phase $image at $bytes: status $rc" >&2; cat "$work/err" >&2; exit 1; }
        done
    done
done

# The interpreter gives the same code, message and line.
interpret() {
    local entry=$1
    shift
    "$compiler" run "$fixture" --no-store --engine interpreter --entry "$entry" --grant _errors "$@"
}
for entry in direct large destructor; do
    case $entry in direct) expected=$endless ;; large) expected=$wide ;; destructor) expected=$chain ;; esac
    rc=0
    interpret "$entry" --stack-bytes 8388608 > "$work/out" 2> "$work/err" || rc=$?
    [[ $rc == 1 ]] && grep -Fq "$fixture:$expected: R0008 stack exhausted" "$work/err" || { cat "$work/err" >&2; exit 1; }
done
[[ $(interpret moderate) == 300000 ]]
[[ $(interpret sparse) == 20100 ]]

# The compiler itself is built with a larger ceiling for deeply nested source.
perl -e 'print "pub fn main() -> i64 { let x = 1i64; x", " ^ x" x 5000, " }\n"' > "$work/nested.vva"
"$compiler" check "$work/nested.vva" --no-store

for bytes in 0 4096 65537 70368744181760 x; do
    ! "$compiler" run "$fixture" --no-store --entry moderate --grant _errors --stack-bytes "$bytes" 2> "$work/err" || exit 1
    grep -Fq 'E_USAGE --stack-bytes requires a multiple of 4096' "$work/err"
done
printf 'ok stack ceiling on both engines, sibling stacks and --stack-bytes\n'
