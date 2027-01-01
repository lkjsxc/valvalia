#!/bin/sh
# Both routes see the same checked call sites, input and grant variants.
set -eu
cd "$(dirname "$0")/.."
compiler=$(realpath "${1:-target/valvalia}")
mkdir -p target
work=$(mktemp -d "$PWD/target/par.XXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 130' INT
trap 'exit 143' HUP TERM

for source in tests/conformance/par/*.vvair; do
    # The serial controls isolate the extra obligation introduced by par.
    sed '/^@3 par$/d' "$source" > "$work/serial.vvair"
    "$compiler" check "$work/serial.vvair"
done
# The raw interpreter has its own validity checks. These controls have no
# entry parameters so a grant failure cannot mask the intended refusal.
for case in arena authority dependent incomplete owner \
    view_callable view_cell view_exclusive view_overlap \
    result_cell result_exclusive; do
    if "$compiler" run "tests/conformance/par/$case.vvair" --engine interpreter --unchecked-ir > "$work/out" 2> "$work/err"; then
        echo "interpreter accepted forged $case" >&2
        exit 1
    fi
    grep -Eq 'M_INVALID_IR|M_CONFLICTING_ACCESS' "$work/err" || { cat "$work/err" >&2; exit 1; }
done
# An arm's result carries only what its return contract and body prove. The
# honest twin passes; a view of a local, a contract that hides the input and
# a write of the owner under a live result refuse.
"$compiler" check tests/par/borrowed.vvair
"$compiler" run tests/par/borrowed.vvair --engine interpreter --unchecked-ir
for case in local source live; do
    if "$compiler" check "tests/par/forged_$case.vvair" > "$work/out" 2> "$work/err"; then
        echo "checker accepted forged $case" >&2
        exit 1
    fi
    grep -q 'E_BORROW' "$work/err" || { cat "$work/err" >&2; exit 1; }
done
"$compiler" ir tests/conformance/par/for_each.vva --library-dir library -o "$work/items.vvair"
test "$(grep -Ec '^@[^ ]+ par$' "$work/items.vvair")" -ge 2
"$compiler" ir tests/conformance/par/merge_sort.vva --library-dir library -o "$work/sort.vvair"
grep -Fxq '@9:9 par' "$work/sort.vvair"
grep -Fxq '@29:18 par' "$work/sort.vvair"
"$compiler" ir tests/conformance/par/chunks.vva --library-dir library -o "$work/chunks.vvair"
grep -Eq '^@[^ ]+ par$' "$work/chunks.vvair"
grep -Fq '"split_at_mut"' "$work/chunks.vvair"
for case in stored_views result_views capture_chunks; do
    "$compiler" ir "tests/conformance/par/$case.vva" --library-dir library -o "$work/$case.vvair"
    grep -Eq '^@[^ ]+ par$' "$work/$case.vvair"
done
# The scoped API must still lower to a real pair at every grant width.
for case in nested update proposals proposal_batches proposal_counters proposal_trap \
    priority worker_trap fanout request_reply pool_cache versioned stream inbox_pool; do
    "$compiler" ir "tests/conformance/task/$case.vva" --library-dir library -o "$work/$case.vvair"
    grep -Eq '^@[^ ]+ par$' "$work/$case.vvair"
done
# Require both the caller/worker fork and the recursive slice fork.
for case in spawn_many many_shared many_priority many_local; do
    "$compiler" ir "tests/conformance/task/$case.vva" --library-dir library -o "$work/$case.vvair"
    test "$(grep -Ec '^@[^ ]+ par$' "$work/$case.vvair")" -ge 2
done
for case in traps log log_chunks; do
    "$compiler" ir "tests/par/$case.vva" --library-dir library -o "$work/$case.vvair"
    grep -Eq '^@[^ ]+ par$' "$work/$case.vvair"
done
grep -Fq 'fn "$std::slice::visit_chunks<' "$work/log_chunks.vvair"
# Force recursive partitioning and combine repeated keys across the cut.
awk 'BEGIN {
    for (i=0; i<64; i++) {
        printf "OK api 3 %0512d\nOK db 5 %0512d\n", i, i
    }
}' > "$work/input"
test "$(wc -c < "$work/input")" -gt 65536
printf 'api 192\ndb 320\n' > "$work/expected"

# The byte at offset 65536 is the second byte of a snowman. Split after
# its line, then consume an unterminated line in the second chunk.
printf 'OK db 5 %065527d\342\230\203\nOK api 3 tail' 0 > "$work/utf8"
printf 'api 3\ndb 5\n' > "$work/totals"

for engine in interpreter native; do
    for width in default 1 2 8; do
        set --
        if [ "$width" != default ]; then set -- --grant "threads=$width"; fi
        "$compiler" run "$work/items.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 55
        "$compiler" run "$work/sort.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 57
        "$compiler" run "$work/chunks.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 42
        "$compiler" run "$work/stored_views.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 42
        "$compiler" run "$work/result_views.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 42
        "$compiler" run "$work/capture_chunks.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 771342
        "$compiler" run "$work/spawn_many.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 42
        "$compiler" run "$work/many_shared.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 73
        "$compiler" run "$work/nested.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 1234
        "$compiler" run "$work/update.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 346
        "$compiler" run "$work/proposals.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 19
        "$compiler" run "$work/proposal_batches.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 42
        "$compiler" run "$work/proposal_counters.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 128
        "$compiler" run "$work/fanout.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 171
        "$compiler" run "$work/request_reply.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 4925
        "$compiler" run "$work/pool_cache.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 7990
        "$compiler" run "$work/versioned.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 243
        "$compiler" run "$work/stream.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 13254
        "$compiler" run "$work/inbox_pool.vvair" --engine "$engine" "$@" > "$work/out"
        test "$(cat "$work/out")" = 1324
        "$compiler" run "$work/log.vvair" --engine "$engine" --grant input --grant out "$@" \
            < "$work/input" > "$work/out"
        cmp "$work/expected" "$work/out"
        "$compiler" run "$work/log_chunks.vvair" --engine "$engine" --grant input --grant out "$@" \
            < "$work/utf8" > "$work/out"
        cmp "$work/totals" "$work/out"
        for case in traps priority worker_trap proposal_trap many_priority many_local; do
            line=5
            if [ "$case" = traps ]; then line=4; fi
            if "$compiler" run "$work/$case.vvair" --engine "$engine" "$@" > "$work/out" 2> "$work/err"; then
                echo "missing $case trap on $engine width $width" >&2
                exit 1
            fi
            test ! -s "$work/out"
            grep -Fq "$case.vva:$line: R0003" "$work/err" || { cat "$work/err" >&2; exit 1; }
            if [ ! -e "$work/$case.first" ]; then cp "$work/err" "$work/$case.first"; fi
            cmp "$work/$case.first" "$work/err"
        done
    done
    for bad in threads threads= threads=0 threads=-1 threads=+2 threads=18446744073709551616; do
        if "$compiler" run "$work/traps.vvair" --engine "$engine" --grant "$bad" > "$work/out" 2> "$work/err"; then
            echo "accepted $bad" >&2
            exit 1
        fi
        grep -q 'E_ENTRY' "$work/err" || { cat "$work/err" >&2; exit 1; }
    done
done
echo 'ok paired calls, scoped tasks, ordered messages, worker pools, recursive sort and sum, chunks, stored views, owned log totals, nested traps and thread grants'
