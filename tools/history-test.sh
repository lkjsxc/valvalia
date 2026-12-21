#!/bin/sh
# Guarded history reference (examples/history): the five storage outcomes on the
# native and interpreter routes, then both transcripts and every log compared.
set -eu
cd "$(dirname "$0")/.."
compiler=target/valvalia
while [ "$#" -gt 0 ]; do
    case "$1" in
        --compiler) [ "$#" -ge 2 ] || { echo "missing value for $1" >&2; exit 2; }; compiler=$2; shift 2 ;;
        *) echo "usage: sh tools/history-test.sh [--compiler PATH]" >&2; exit 2 ;;
    esac
done
mkdir -p target
work=$(mktemp -d target/history-test.XXXXXX)
writers=
cleanup() {
    for pid in $writers; do kill -KILL "$pid" 2>/dev/null || :; wait "$pid" 2>/dev/null || :; done
    rm -rf "$work"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
cc -std=c11 -O2 -Wall -Wextra -Werror tools/history-crash.c -o "$work/history-crash"
"$work/history-crash"
source=examples/history/main.vva
grants="--grant input --grant output --grant errors --grant status --grant root=env:VALVALIA_HISTORY_STATE"
# The manifest build route and the record/head encoding cases, on both routes.
"$compiler" test examples/history --jobs 1
for entry in main cut; do
    # shellcheck disable=SC2086
    "$compiler" build "$source" --library-dir library --entry "$entry" $grants -o "$work/$entry"
done
fail() { printf 'history: %s: %s\n' "$engine" "$*" >&2; exit 1; }
ref() {
    text=
    while [ "${#text}" -lt 64 ]; do text=$text$1; done
    printf '%s' "$text"
}
r0=$(ref 0); r1=$(ref 1); r2=$(ref 2); r3=$(ref 3)
# Run one process with one request line. Sets reply and code; stderr is kept.
call() {
    entry=$1 state=$2 request=$3
    code=0
    if [ "$engine" = native ]; then
        printf '%s\n' "$request" | VALVALIA_HISTORY_STATE=$state "$work/$entry" >"$work/out" 2>"$work/err" || code=$?
    else
        # shellcheck disable=SC2086
        printf '%s\n' "$request" | VALVALIA_HISTORY_STATE=$state "$compiler" run "$source" --engine interpreter \
            --library-dir library --entry "$entry" $grants >"$work/out" 2>"$work/err" || code=$?
    fi
    reply=$(cat "$work/out")
    printf '%s %s -> %s [%s]\n' "$entry" "$request" "$reply" "$code" >>"$base/transcript"
}
expect() { check_reply main "$@"; }
check_reply() {
    call "$1" "$2" "$3"
    shift
    [ "$code" -eq 0 ] && [ "$reply" = "$3" ] || fail "$2: expected '$3', got '$reply' (exit $code) $(cat "$work/err")"
}
# A crashed or failed writer: no reply line and a nonzero exit.
silent() {
    call "$1" "$2" "$3"
    [ "$code" -ne 0 ] && [ ! -s "$work/out" ] || fail "$3: expected no reply, got '$reply' (exit $code)"
}
# Outcome 5: inode, size and bytes of log and head before and after a reply.
snapshot() {
    for file in log head; do
        stat -c '%i %s' "$1/$file" >"$work/stat.$file"
        cp "$1/$file" "$work/bytes.$file"
    done
}
unchanged() {
    for file in log head; do
        [ "$(stat -c '%i %s' "$1/$file")" = "$(cat "$work/stat.$file")" ] || fail "$2 changed the $file inode or size"
        cmp -s "$1/$file" "$work/bytes.$file" || fail "$2 changed the $file bytes"
    done
    [ ! -e "$1/.head-next" ] && [ ! -e "$1/.log-next" ] || fail "$2 left a staged head or log"
}
refuse() {
    snapshot "$1"
    for request in show "advance D $t2 $r1 delta" "init demo $r0"; do
        expect "$1" "$request" damaged
        grep -Fqx "damaged: $2" "$work/err" || fail "$1: expected reason '$2', got '$(cat "$work/err")'"
    done
    unchanged "$1" damaged
}
# A visible but unsynced head, then a cache rollback or deletion, then
# another interruption while adopting the record. Compare with uncut A.
recovery_cuts() {
    a="advance A $t0 $r1 alpha"
    d=$base/recovery-cut
    silent cut "$d" "rename $a"
    grep -Fxq 'uncertain cut rename' "$work/err" || fail 'missed head rename'
    [ -s "$d/lock" ] || fail 'missing pending head mark'
    cmp "$d/head" "$s/head" || fail 'renamed head not visible'
    cmp "$d/log" "$s/log" || fail 'record missing at head rename'
    # A second cut here must suppress the retry reply even on a matching head.
    cp -a "$d" "$base/rename-again"
    silent cut "$base/rename-again" "rename $a"
    grep -Fxq 'uncertain cut rename' "$work/err" || fail 'matched head skipped publication'
    expect "$base/rename-again" "$a" "recorded 1 $t1"
    expect "$d" "$a" "recorded 1 $t1"
    [ ! -s "$d/lock" ] || fail 'pending head mark after retry'
    # Force loss of the cache even though the repaired retry now syncs it.
    cp "$base/head-0" "$d/head"
    cp -a "$s" "$base/headless"
    rm "$base/headless/head"
    for d in "$base/recovery-cut" "$base/headless"; do
        silent cut "$d" 'recover show'
        grep -Fxq 'uncertain cut recovery' "$work/err" || fail 'missed recovery cut'
        cmp "$s/log" "$d/log" || fail 'recovery shortened complete log'
        [ "$(stat -c %s "$d/.log-next")" -eq "$root" ] || fail 'not cut during copy'
        silent cut "$d" 'install show'
        grep -Fxq 'uncertain cut install' "$work/err" || fail 'missed log install'
        cmp "$s/log" "$d/log" || fail 'recovery installed a short log'
        expect "$d" show "demo 1 $t1 $r1"
        expect "$d" "advance B $t0 $r2 beta" "stale 1 $t1 $r1"
        expect "$d" "$a" "recorded 1 $t1"
        cmp "$s/head" "$d/head" || fail 'recovery published the wrong head'
    done
    # A new write in the same opening must append to the installed inode.
    cp -a "$s" "$base/after-recovery"
    rm "$base/after-recovery/head"
    call main "$base/after-recovery" "advance B $t1 $r2 beta"
    recovered=${reply#written 2 }
    [ "$code" -eq 0 ] && [ "$reply" = "written 2 $recovered" ] || fail 'append after recovery'
    expect "$base/after-recovery" show "demo 2 $recovered $r2"
    printf 'ok history %s: recovery-cut and headless, both recovery cuts, matching-head retry\n' "$engine"
}
# Run both protocols through the same append cuts. Keep the uncut tip and
# lengths for the framing and recovery checks below.
three_cuts() {
    writer=$1 cutter=$2 index=$3
    cp -a "$s" "$base/uncut"
    call "$writer" "$base/uncut" "$c"
    t2=${reply#written $index }
    [ "$code" -eq 0 ] && [ "$reply" = "written $index $t2" ] && [ "${#t2}" -eq 64 ] || fail "$c: '$reply'"
    full=$(stat -c %s "$base/uncut/log")
    before=$(stat -c %s "$s/log")
    cp -a "$s" "$base/cut-record"
    silent "$cutter" "$base/cut-record" "record $c"
    size=$(stat -c %s "$base/cut-record/log")
    [ "$size" -gt "$before" ] && [ "$size" -lt "$full" ] || fail "mid-record cut left $size bytes"
    check_reply "$writer" "$base/cut-record" "$c" "written $index $t2"
    cp -a "$s" "$base/cut-sync"
    silent "$cutter" "$base/cut-sync" "sync $c"
    grep -q '^uncertain ' "$work/err" || fail 'failed head publication did not print uncertain'
    [ "$(stat -c %s "$base/cut-sync/log")" -eq "$full" ] || fail 'record was not synced before head publication'
    cmp -s "$s/head" "$base/cut-sync/head" || fail 'head moved before publication'
    check_reply "$writer" "$base/cut-sync" "$c" "recorded $index $t2"
    cp -a "$s" "$base/cut-head"
    silent "$cutter" "$base/cut-head" "head $c"
    snapshot "$base/cut-head"
    check_reply "$writer" "$base/cut-head" "$c" "recorded $index $t2"
    unchanged "$base/cut-head" recorded
    for cut in record sync head; do
        cmp -s "$base/uncut/log" "$base/cut-$cut/log" || fail "cut $cut log differs from one uncut write"
        cmp -s "$base/uncut/head" "$base/cut-$cut/head" || fail "cut $cut head differs from one uncut write"
        [ ! -e "$base/cut-$cut/.head-next" ] || fail "cut $cut left a staged head"
    done
}
scenario() {
    base=$work/$engine
    mkdir "$base"
    : >"$base/transcript"
    s=$base/main
    mkdir "$s"
    expect "$s" 'advance A 0000000000000000000000000000000000000000000000000000000000000000 '"$r1"' alpha' no-history
    expect "$s" show no-history
    [ ! -e "$s/log" ] && [ ! -e "$s/head" ] || fail 'a read created the log or head'
    expect "$s" 'show extra' invalid
    call main "$s" "init demo $r0"
    t0=${reply#written 0 }
    [ "$code" -eq 0 ] && [ "$reply" = "written 0 $t0" ] && [ "${#t0}" -eq 64 ] || fail "init: '$reply'"
    root=$(stat -c %s "$s/log")
    snapshot "$s"
    expect "$s" "init again $r1" exists
    unchanged "$s" exists
    expect "$s" show "demo 0 $t0 $r0"
    cp -a "$s" "$base/recovery-cut"
    cp "$s/head" "$base/head-0"

    # A and B both name tip 0. A writes; B is stale and writes nothing.
    call main "$s" "advance A $t0 $r1 alpha"
    t1=${reply#written 1 }
    [ "$code" -eq 0 ] && [ "$reply" = "written 1 $t1" ] && [ "${#t1}" -eq 64 ] || fail "A: '$reply'"
    snapshot "$s"
    expect "$s" "advance B $t0 $r2 beta" "stale 1 $t1 $r1"
    unchanged "$s" stale
    expect "$s" show "demo 1 $t1 $r1"
    unchanged "$s" show
    recovery_cuts

    c="advance C $t1 $r3 gamma event with spaces"
    three_cuts main cut 2
    # A crash or failed sync can leave zeros or stale bytes past the last
    # complete frame. Opening discards just that tail.
    mkdir "$base/tail-zeros" "$base/tail-flip"
    cp "$s/log" "$s/head" "$base/tail-zeros/"
    head -c $((full - before)) /dev/zero >>"$base/tail-zeros/log"
    cp "$base/uncut/log" "$s/head" "$base/tail-flip/"
    printf 'X' | dd of="$base/tail-flip/log" bs=1 seek=$((before + 97)) conv=notrunc status=none
    for tail in zeros flip; do
        expect "$base/tail-$tail" show "demo 1 $t1 $r1"
        cmp -s "$s/log" "$base/tail-$tail/log" || fail "tail $tail was not truncated to head"
        expect "$base/tail-$tail" "$c" "written 2 $t2"
        cmp -s "$base/uncut/log" "$base/tail-$tail/log" || fail "tail $tail retry differs from one uncut write"
    done

    # After the tip moves, known actions answer from their own records.
    s=$base/uncut
    snapshot "$s"
    expect "$s" "advance A $t0 $r1 alpha" "recorded 1 $t1"
    expect "$s" "advance A $t0 $r2 alpha" action-conflict
    expect "$s" "advance A $t0 $r1 alphb" action-conflict
    expect "$s" "advance B $t0 $r2 beta" "stale 2 $t2 $r3"
    expect "$s" "$c" "recorded 2 $t2"
    expect "$s" show "demo 2 $t2 $r3"
    unchanged "$s" replies
    # The tip is the SHA-256 of the last record, which the record also carries.
    last=$((full - before))
    [ "$(tail -c "$last" "$s/log" | head -c $((last - 32)) | sha256sum | cut -c1-64)" = "$t2" ] || fail 'tip is not the last record digest'
    [ "$(tail -c 32 "$s/log" | od -An -v -tx1 | tr -d ' \n')" = "$t2" ] || fail 'record trailer is not its tip'

    # Damage refuses every request and writes nothing.
    mkdir "$base/flip"
    cp "$s/log" "$s/head" "$base/flip/"
    # One byte inside record 1 (its 98th), which stays a complete record.
    printf 'X' | dd of="$base/flip/log" bs=1 seek=$((root + 97)) conv=notrunc status=none
    for length in $((full - 1)) "$before"; do
        mkdir "$base/short-$length"
        cp "$s/log" "$s/head" "$base/short-$length/"
        truncate -s "$length" "$base/short-$length/log"
    done
    refuse "$base/flip" 'record checksum mismatch'
    refuse "$base/short-$((full - 1))" 'head points beyond the log'
    refuse "$base/short-$before" 'head points beyond the log'
}
for engine in native interpreter; do
    scenario
    printf 'ok history %s: %s requests\n' "$engine" "$(wc -l <"$work/$engine/transcript")"
done
engine=both
cmp "$work/native/transcript" "$work/interpreter/transcript" || fail 'replies differ between engines'
logs=0
for log in "$work"/native/*/log; do
    case_dir=$(basename "$(dirname "$log")")
    cmp "$log" "$work/interpreter/$case_dir/log" || fail "$case_dir log bytes differ between engines"
    logs=$((logs + 1))
done
printf 'ok history: identical replies and %s logs on native and interpreter\n' "$logs"

# Stage the frozen legacy revisions through put. The birth writer checks both
# projections and stages candidate.archive itself before taking the append lock.
engine=native
base=$work/birth
s=$base/start
fixture=tools/fixtures/history-birth
mkdir -p "$s" "$base/empty" "$base/child/notes"
cp -a "$fixture/r0/." "$base/child/"
cp "$fixture/request/001-refund.json" "$base/child/notes/refund-request.json"
export VALVALIA_HISTORY_EVIDENCE=$fixture VALVALIA_HISTORY_REQUESTS=$base/empty
revision=examples/history/revision.vva
# shellcheck disable=SC2086
"$compiler" build "$revision" --library-dir library --entry put $grants \
    --grant tree=env:VALVALIA_HISTORY_TREE --grant requests=env:VALVALIA_HISTORY_REQUESTS -o "$work/put"
for name in publish_birth_v1 cut_birth_v1; do
    # shellcheck disable=SC2086
    "$compiler" build "$revision" --library-dir library --entry "$name" $grants \
        --grant evidence=env:VALVALIA_HISTORY_EVIDENCE -o "$work/$name"
done
parent=c64c8a88cf0269763c57f3c484f50d427db4cf7cd24968d45969000f7f32c9cb
child=b2113c861b62e1afbeadce9c1c3b2440693c327f014f9f9f7ae6512a9d3a8a77
tip=5b7f1e9fb7e82003193d59be10b5d20ea2be62b056e29d61c6bf663128128d88
digest=$(sha256sum "$fixture/candidate.archive" | cut -c1-64)
other=$(sha256sum "$fixture/alternate.archive" | cut -c1-64)
export VALVALIA_HISTORY_TREE=$fixture/r0
check_reply put "$s" none "revision $parent"
VALVALIA_HISTORY_TREE=$base/child
check_reply put "$s" "$parent" "revision $child"
expect "$s" "init demo $parent" "written 0 $tip"
c="A $tip $child $digest"
[ ! -e "$s/objects/$digest" ] || fail 'archive already staged'
three_cuts publish_birth_v1 cut_birth_v1 1
printf 'birth-v1\n%s' "$digest" >"$work/event"
tail -c 105 "$base/uncut/log" | head -c 73 | cmp - "$work/event" || fail 'birth event bytes'
# The interpreter must publish the same object and exact log and head bytes.
cp -a "$s" "$base/interpreted"
export VALVALIA_HISTORY_STATE=$base/interpreted
# shellcheck disable=SC2086
printf '%s\n' "$c" | "$compiler" run "$revision" --library-dir library --engine interpreter \
    --entry publish_birth_v1 $grants --grant evidence=env:VALVALIA_HISTORY_EVIDENCE >"$work/out"
printf 'written 1 %s\n' "$t2" | cmp - "$work/out" || fail 'interpreted publication'
for file in log head "objects/$digest"; do
    cmp "$base/uncut/$file" "$base/interpreted/$file" || fail "interpreted $file"
done
# The read-only entry sees a snapshot without a head or any evidence grant.
unset VALVALIA_HISTORY_EVIDENCE
rm "$base/interpreted/head"
verify_grants="--grant output --grant errors --grant status --grant root=env:VALVALIA_HISTORY_STATE"
# shellcheck disable=SC2086
"$compiler" build "$revision" --library-dir library --entry verify_birth_v1 $verify_grants -o "$work/verify_birth_v1"
# shellcheck disable=SC2086
"$compiler" build "$revision" --library-dir library --entry verify_birth_receipt_v1 $grants -o "$work/verify_birth_receipt_v1"
receipts=0
verify_snapshot() {
    printf '%s\n' "$1" >"$work/want"
    : >"$work/reason"
    if [ -n "${2:-}" ]; then printf '%s\n' "$2" >"$work/reason"; fi
    verifier=verify_birth_v1
    flags=$verify_grants
    : >"$work/input"
    if [ "$#" -eq 3 ]; then
        verifier=verify_birth_receipt_v1
        flags=$grants
        printf '%s\n' "$3" >"$work/input"
        cp -a "$VALVALIA_HISTORY_STATE" "$work/before"
    fi
    for mode in native interpreter; do
        if [ "$mode" = native ]; then
            "$work/$verifier" <"$work/input" >"$work/out" 2>"$work/err"
        else
            # shellcheck disable=SC2086
            "$compiler" run "$revision" --library-dir library --engine interpreter \
                --entry "$verifier" $flags <"$work/input" >"$work/out" 2>"$work/err"
        fi
        cmp "$work/want" "$work/out" && cmp "$work/reason" "$work/err" ||
            fail "$mode $verifier ${3:-}: expected $1, got $(cat "$work/out") $(cat "$work/err")"
        if [ "$#" -eq 3 ]; then
            diff -r "$work/before" "$VALVALIA_HISTORY_STATE" || fail "$mode changed the snapshot"
            receipts=$((receipts + 1))
        fi
    done
    rm -rf "$work/before"
}
verify_snapshot "verified 1 $t2"
verify_snapshot "verified 1 $t2" '' "written 1 $t2"
verify_snapshot "verified 1 $t2" '' "written 0 $tip"
verify_snapshot "tip-mismatch 0" '' "written 0 $t2"
verify_snapshot "missing-index 18446744073709551615" '' "recorded 18446744073709551615 $t2"
for bad in "" "verified 1 $t2" "written 01 $t2" "recorded 18446744073709551616 $t2" \
    "written 1 A${t2#?}" "written 1 $t2
written 1 $t2"; do
    verify_snapshot invalid '' "$bad"
done
rm "$base/interpreted/objects/$digest"
verify_snapshot 'incomplete 1' "incomplete: record 1: object $digest is missing"
verify_snapshot 'incomplete 1' "incomplete: record 1: object $digest is missing" "written 1 $t2"
[ ! -e "$base/interpreted/head" ] || fail 'verification rewrote head'

# Two valid plain suffixes at the same height. Bind each verdict to the
# corresponding writer reply, including the suffix rather than the last birth.
lineage=$base/lineage
cp -a "$base/uncut" "$lineage"
VALVALIA_HISTORY_STATE=$lineage
put_child() {
    call put "$lineage" "$1"
    id=${reply#revision }
    [ "$code" -eq 0 ] && [ "$reply" = "revision $id" ] && [ "${#id}" -eq 64 ] || fail "put: $reply"
}
put_child "$child"
second=$id
put_child "$second"
third=$id
call main "$lineage" "advance N $t2 $child same"
[ "$code" -eq 0 ] && [ "$reply" = "written 2 ${reply#written 2 }" ] || fail "same REF: $reply"
verify_snapshot 'not-a-child 2'
verify_snapshot 'not-a-child 2' '' "written 1 $t2"
first_tip=
for note in one two; do
    cp "$base/uncut/log" "$base/uncut/head" "$lineage/"
    if [ -n "$first_tip" ]; then
        # Roll back a complete frame. The remaining chain is still valid.
        verify_snapshot 'missing-index 2' '' "written 2 $first_tip"
    fi
    call main "$lineage" "advance N $t2 $second $note"
    suffix=${reply#written 2 }
    [ "$code" -eq 0 ] && [ "$reply" = "written 2 $suffix" ] && [ "${#suffix}" -eq 64 ] || fail "suffix: $reply"
    verify_snapshot "verified 2 $suffix"
    [ "$suffix" != "$first_tip" ] || fail 'equal-height sibling matched the trusted tip'
    if [ -n "$first_tip" ]; then
        verify_snapshot 'tip-mismatch 2' '' "written 2 $first_tip"
        verify_snapshot "verified 2 $suffix" '' "recorded 1 $t2"
        # The longer fork shares all revision IDs through 2 with the first branch.
        cp -a "$lineage" "$base/longer"
        VALVALIA_HISTORY_STATE=$base/longer
        call main "$base/longer" "advance T $suffix $third three"
        latest=${reply#written 3 }
        [ "$code" -eq 0 ] && [ "$reply" = "written 3 $latest" ] && [ "${#latest}" -eq 64 ] || fail "extension: $reply"
        verify_snapshot "verified 3 $latest" '' "written 2 $suffix"
        verify_snapshot 'tip-mismatch 2' '' "written 2 $first_tip"
        truncate -s -1 "$base/longer/log"
        verify_snapshot damaged 'damaged: incomplete history record' "written 2 $suffix"
        VALVALIA_HISTORY_STATE=$lineage
    fi
    first_tip=$suffix
done

# Hand-frame an otherwise valid birth after the plain suffix. The writer
# refuses this log, so generate the checksummed frame independently.
emit_id() {
    for byte in $(printf '%s' "$1" | sed 's/../& /g'); do
        printf '%b' "\\$(printf '%03o' "$((0x$byte))")"
    done
}
noop=$(sha256sum "$fixture/noop.archive" | cut -c1-64)
cp "$fixture/noop.archive" "$lineage/objects/$noop"
{
    printf 'VVAHIS01\003\000\000\000\000\000\000\000'
    tail -c 32 "$lineage/log"
    emit_id "$third"
    printf '\001\000\000\000\000\000\000\000\111\000\000\000\000\000\000\000'
    printf 'Bbirth-v1\n%s' "$noop"
} >"$work/frame"
cat "$work/frame" >>"$lineage/log"
emit_id "$(sha256sum "$work/frame" | cut -c1-64)" >>"$lineage/log"
verify_snapshot 'incomplete 3' 'incomplete: record 3: BIRTH_GAP'
verify_snapshot 'incomplete 3' 'incomplete: record 3: BIRTH_GAP' "recorded 1 $t2"
[ "$receipts" -eq 38 ] || fail "expected 38 receipt checks, got $receipts"
printf 'ok history receipts: 19 cases per engine, expected=38 completed=%s results=%s complete\n' "$receipts" "$receipts"
export VALVALIA_HISTORY_EVIDENCE=$fixture
printf 'ok history birth: 6/6 snapshots on both engines, sibling tips bound, missing archive, same REF and BIRTH_GAP refused\n'

# Seed the state visible after a failed directory sync. Even reusing an
# existing archive must finish the pending publication of a child blob.
blob=$(sha256sum "$fixture/request/001-refund.json" | cut -c1-64)
for mode in native interpreter; do
    for pending in "$digest" "$child" "$blob"; do
        reuse=$base/reuse-$mode-$pending
        cp -a "$s" "$reuse"
        cp "$fixture/candidate.archive" "$reuse/objects/$digest"
        emit_id "$pending" >"$reuse/objects/.lock"
        object=$reuse/objects/$pending
        inode=$(stat -c %i "$object")
        if [ "$mode" = native ]; then
            check_reply "$writer" "$reuse" "$c" "written 1 $t2"
        else
            # shellcheck disable=SC2086
            printf '%s\n' "$c" | VALVALIA_HISTORY_STATE=$reuse "$compiler" run "$revision" \
                --library-dir library --engine interpreter --entry "$writer" $grants \
                --grant evidence=env:VALVALIA_HISTORY_EVIDENCE >"$work/out"
            printf 'written 1 %s\n' "$t2" | cmp - "$work/out" || fail 'interpreted reuse'
        fi
        [ "$(stat -c %i "$object")" != "$inode" ] || fail "$mode skipped pending object"
        [ ! -s "$reuse/objects/.lock" ] && [ ! -e "$reuse/objects/.stage" ] || fail 'unfinished repair'
        for file in "objects/$pending" log head; do
            cmp "$reuse/$file" "$base/uncut/$file" || fail "$mode reused $file"
        done
    done
    printf 'ok history birth %s: pending archive, REF and blob republished on reuse\n' "$mode"
done
for cut in record sync head; do
    state=$base/cut-$cut
    cmp "$fixture/candidate.archive" "$state/objects/$digest" || fail "$cut object"
    snapshot "$state"
    check_reply "$writer" "$state" "A $tip $child $other" action-conflict
    check_reply "$writer" "$state" "B $tip $child $digest" "stale 1 $t2 $child"
    unchanged "$state" conflict
    call main "$state" "advance later $t2 $r3 later"
    [ "$code" -eq 0 ] && [ "$reply" = "written 2 ${reply#written 2 }" ] || fail "later: $reply"
    later_tip=${reply#written 2 }
    snapshot "$state"
    check_reply "$writer" "$state" "B $later_tip $child $digest" incomplete
    grep -Fqx 'incomplete: BIRTH_GAP' "$work/err" || fail 'birth after plain action'
    check_reply "$writer" "$state" "$c" "recorded 1 $t2"
    unchanged "$state" recorded
done

# Between fork and exec the shell child can still hold our descriptors 8 and 9.
# Only scan after exec, when redirection has closed both and the writer must
# open each lock itself. Its first history check precedes the object lock.
at_lock() {
    tries=0
    while [ "$tries" -lt 1000 ]; do
        if [ /proc/"$1"/exe -ef "$work/$writer" ]; then
            for fd in /proc/"$1"/fd/*; do
                [ "$fd" -ef "$2" ] && return 0
            done
        fi
        kill -0 "$1" 2>/dev/null || fail "writer exited before $2"
        sleep 0.01
        tries=$((tries + 1))
    done
    fail "writer did not reach $2"
}
printf '%s\n' "$c" >"$work/request"
for trial in kill race; do
    state=$base/$trial
    cp -a "$s" "$state"
    snapshot "$state"
    exec 8>>"$state/objects/.lock" 9>>"$state/lock"
    flock -x 8
    for n in 1 2; do
        VALVALIA_HISTORY_STATE=$state "$work/$writer" <"$work/request" >"$work/out$n" 8>&- 9>&- &
        pid=$!
        writers="$writers $pid"
        at_lock "$pid" "$state/objects/.lock"
        if [ "$trial" = kill ]; then break; fi
    done
    flock -x -w 10 9 || fail 'history lock held across put'
    flock -u 8
    for pid in $writers; do at_lock "$pid" "$state/lock"; done
    cmp "$fixture/candidate.archive" "$state/objects/$digest" || fail "$trial staged bytes"
    unchanged "$state" staged
    if [ "$trial" = kill ]; then
        kill -KILL "$pid"
        rc=0
        wait "$pid" 2>/dev/null || rc=$?
        writers=
        [ "$rc" -eq 137 ] && [ ! -s "$work/out1" ] || fail "put cut: $rc"
        exec 8>&- 9>&-
        check_reply "$writer" "$state" "$c" "written 1 $t2"
    else
        exec 8>&- 9>&-
        for pid in $writers; do wait "$pid" || fail 'concurrent writer failed'; done
        writers=
        printf 'recorded 1 %s\nwritten 1 %s\n' "$t2" "$t2" >"$work/expected"
        LC_ALL=C sort "$work/out1" "$work/out2" | cmp - "$work/expected" || fail 'concurrent replies'
    fi
    check_reply "$writer" "$state" "$c" "recorded 1 $t2"
    check_reply "$writer" "$state" "A $tip $child $other" action-conflict
    check_reply "$writer" "$state" "B $tip $child $digest" "stale 1 $t2 $child"
    for file in log head; do cmp "$state/$file" "$base/uncut/$file" || fail "$trial $file"; done
done
printf 'ok history birth native: 4/4 cuts and 2/2 concurrent writers complete, one publication each\n'
