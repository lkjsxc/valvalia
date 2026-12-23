#!/usr/bin/env bash
# Replay the two real checked roots and run a finite rule over writer and
# verifier observations. Everything mutable lives under this invocation.
set -Eeuo pipefail
cd "$(dirname "$0")/../.."
if (( $# > 2 )); then echo "usage: $0 [COMPILER [NEW-NOTE-DIR]]" >&2; exit 2; fi
compiler=$(realpath "${1:-target/valvalia}")
notes=${2:-}
suite=tests/change-rules/history
mkdir -p target
work=$(mktemp -d "$PWD/target/history-rules.XXXXXX")
completed=0
expected=61
# Stop a background check and what it started; the hosted image has no procps.
kill_tree() {
    local child
    for child in $(cat /proc/"$1"/task/*/children 2>/dev/null); do kill_tree "$child"; done
    [[ $1 == "$$" ]] || kill "$1" 2>/dev/null || true
}
cleanup() {
    local code=$?
    kill_tree "$$"
    wait 2>/dev/null || true
    if ((code == 0 && completed == expected)); then
        rm -rf "$work"
        echo "ok history change rules expected=$expected completed=$completed results=$completed complete"
    else
        echo "history change rules expected=$expected completed=$completed results=$completed failed exit=$code work=$work" >&2
        exit 1
    fi
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
trap 'echo "history change rules failed at line $LINENO" >&2' ERR

# Pin both history subtrees so the shallow gate needs no fetch or mutable
# examples. See history/README.md for the two commit-to-tree bindings.
repo=$work/trees.git
git init --bare --object-format=sha1 -q "$repo"
git --git-dir="$repo" unpack-objects --strict < "$suite/trees.pack"
extract() {
    mkdir "$work/$1"
    git --git-dir="$repo" archive "$2" | tar -xf - -C "$work/$1"
}
extract before a1fdd0e22edb58bef8bb3b6e31b58c1631ca73c5
extract repair 1df9d6366c08254db257f0dd0478056c5ce35605
controls=(refactor clock unused silent stale blind main_grant)
for v in "${controls[@]}"; do cp -R "$work/repair" "$work/$v"; done
sed -i '/^fn verify_records(/,/^}/ s/\blast\b/endpoint/g' "$work/refactor/revision.vva"
sed -i '/^pub fn verify_birth_v1(/ { s/root: ReadDirectory)/root: ReadDirectory, mut clock: Clock)/; a\    let _now = clock.nanoseconds();
}' "$work/clock/revision.vva"
sed -i '/^pub fn verify_birth_v1(/ s/root: ReadDirectory)/root: ReadDirectory, clock: Clock)/' "$work/unused/revision.vva"
sed -i '/verified {last} {}/ s/records\[last\]/records[1usize]/' "$work/silent/revision.vva"
sed -i '/if !births { return reply/ s/&format!("verified {last}")/"verified 1"/' "$work/stale/revision.vva"
sed -i 's/if parents.len() != 1usize || parents\[0\] != records\[index - 1usize\].reference {/if false {/' "$work/blind/revision.vva"
sed -i '/^pub fn main(/ s/root: Directory)/root: Directory, clock: Clock)/' "$work/main_grant/main.vva"
cp -R "$work/repair" "$work/double"
sed -i '/verified {last} {}/a\    reply(output, "extra");' "$work/double/revision.vva"
# Identical relative source names keep even the exact IR digests independent
# of the checkout and temporary directory names.
for v in before repair double "${controls[@]}"; do
    (
        cd "$work/$v"
        "$compiler" ir revision.vva --no-store -o "$work/$v-revision.vvair"
        if [[ $v == before || $v == repair || $v == main_grant ]]; then
            "$compiler" ir main.vva --no-store -o "$work/$v-main.vvair"
        fi
    )
done
"$compiler" test tests/change-rules/rules.vva --no-store --jobs 1
"$compiler" ir tests/change-rules/history.vva --no-store -o "$work/rule.vvair"

project() {
    jq -ce --arg root "$1" --argjson historical "$2" --arg candidate "$6" \
        --argjson old "$(grep -c '^fn ' "$3")" --argjson new "$(grep -c '^fn ' "$4")" \
        -f "$suite/note.jq" "$5"
}
note() {
    local from=$1 to=$2 root=$3 old=$work/$1-$3.vvair new=$work/$2-$3.vvair
    local dest=$work/$1-$2-$3 historical=false rc=0
    local flags=()
    if [[ $from == repair ]]; then flags+=(--policy); elif [[ $to == repair ]]; then historical=true; fi
    "$compiler" certificate "$new" --against "$old" --no-store --format note-json --limit 10000 \
        "${flags[@]}" > "$dest.json" 2> "$dest.err" || rc=$?
    if [[ $from == repair && $to == clock ]]; then
        [[ $rc == 1 ]]
        grep -Fx 'E_CERTIFICATE_POLICY "ir:verify_birth_v1" changed=authority new reachable host effects="clock_read"' "$dest.err"
    else
        [[ $rc == 0 && ! -s $dest.err ]]
    fi
    project "$root" "$historical" "$old" "$new" "$dest.json" "$to" > "$dest.entry"
    if $historical; then
        "$compiler" certificate "$new" --against "$old" --format note --limit 10000 --no-store > "$dest.note"
        local operations=4 sites=24 signatures=10
        if [[ $root == revision ]]; then operations=12; sites=78; signatures=16; fi
        grep -Fx "Operations  authority=$operations ceilings=0 call-sites=$sites" "$dest.note"
        grep -Fx "Promises  requires=0 ensures=0 signatures=$signatures" "$dest.note"
        grep -E '^(Definitions |Checked reachability )' "$dest.note"
    fi
}
note before repair main
note before repair revision
"$compiler" certificate "$work/repair-main.vvair" --against "$work/before-main.vvair" \
    --no-store --format note-json --limit 1 > "$work/short.json"
if project main true "$work/before-main.vvair" "$work/repair-main.vvair" "$work/short.json" repair \
        > "$work/short.entry" 2> "$work/short.err"; then
    echo "accepted a truncated note" >&2
    exit 1
fi
grep -q 'incomplete checked note' "$work/short.err"
[[ ! -s $work/short.entry ]]
note repair repair main
note before main_grant main
note repair main_grant main
jq -e 'any(.changes[]; .kind=="authority" and .identity=="ir:main" and .after==(.before+"5:Clock,"))' \
    "$work/repair-main_grant-main.json" >/dev/null
for v in "${controls[@]}"; do
    note repair "$v" revision
    note before "$v" revision
done
"$compiler" certificate "$work/refactor-revision.vvair" --against "$work/repair-revision.vvair" \
    --format json --refactor --no-store | jq -e '.exact_parent!=.exact_candidate and
    .counts.identical==.counts.candidate_instances and .counts.omitted==0 and .changes==[]' >/dev/null
jq -e 'any(.changes[]; .identity=="ir:verify_birth_v1" and .kind=="authority" and
    (.before|contains("clock_read")|not) and (.after|contains("clock_read") and contains("4:Clock,")))' \
    "$work/repair-clock-revision.json" >/dev/null
# Granting the clock without using it changes no reachable operation.
jq -e '.impact.affected.instances==["ir:verify_birth_v1"] and
    any(.changes[]; .identity=="ir:verify_birth_v1" and .kind=="authority" and .after==(.before+"4:Clock,"))' \
    "$work/repair-unused-revision.json" >/dev/null
jq -e '([.changes[] | [.kind,.identity]] == [["instance","ir:verify_records"]]) and
    (.impact.affected.instances|sort)==["ir:verify","ir:verify_birth_v1","ir:verify_records"]' \
    "$work/repair-silent-revision.json" >/dev/null
# The faulty verifier hides within the same edit and caller set as the real
# repair. Only its body digest and the two top-level candidate digests differ.
jq -es 'def shape: del(.candidate,.exact_candidate) |
    .changes |= map(if .identity=="ir:verify_records" and .kind=="instance" then del(.after) else . end);
    (.[0]|shape)==(.[1]|shape)' "$work/before-"{repair,silent}"-revision.json" >/dev/null

fixture=tools/fixtures/history-birth
mkdir -p "$work/empty" "$work/child/notes"
cp -a "$fixture/r0/." "$work/child/"
cp "$fixture/request/001-refund.json" "$work/child/notes/refund-request.json"
parent=c64c8a88cf0269763c57f3c484f50d427db4cf7cd24968d45969000f7f32c9cb
child=b2113c861b62e1afbeadce9c1c3b2440693c327f014f9f9f7ae6512a9d3a8a77
second=6cd57e27849457212f0f325e3e8c8c15a76117e2aa04e1bfcfa1bab272867b51
tip=5b7f1e9fb7e82003193d59be10b5d20ea2be62b056e29d61c6bf663128128d88
digest=$(sha256sum "$fixture/candidate.archive" | cut -c1-64)
call() {
    local out=$1 program=$2 entry=$3
    shift 3
    if [[ $engine == interpreter ]]; then
        case ${out##*/} in
            before-invalid|before-suffix|repair-suffix|repair-invalid|repair-legacy|init)
                set -- --record "$out.trace" "$@" ;;
        esac
    fi
    "$compiler" run "$work/$program.vvair" --no-store --engine "$engine" --entry "$entry" \
        --grant root="$state" --grant output --grant errors --grant status "$@" > "$out" 2> "$out.err"
    [[ ! -s $out.err ]]
}
put_tree() {
    call "$data/put" "$writer-revision" put --grant input --grant tree="$2" --grant requests="$work/empty" <<< "$1"
    printf 'revision %s\n' "$3" | cmp - "$data/put"
}
# Run one command per version, two at a time: the gate charges this suite two
# workers. Both finish before a failure ends the suite.
paired() {
    local v pids=()
    for v in "${versions[@]}"; do
        "$@" "$v" &
        pids+=("$!")
        if ((${#pids[@]} == 2)); then join "${pids[@]}"; pids=(); fi
    done
    join "${pids[@]}"
}
join() {
    local pid failed=0
    for pid in "$@"; do wait "$pid" || failed=1; done
    ((failed == 0))
}
# The verifiers hold only a read-only root and write their own reply files.
verify_birth() {
    local flags=()
    if [[ $2 == clock || $2 == unused ]]; then flags+=(--grant clock); fi
    call "$data/$2-$1" "$2-revision" verify_birth_v1 "${flags[@]}" </dev/null
}
verify_legacy() { call "$data/$1-legacy" "$1-revision" verify </dev/null; }
probe() { paired verify_birth "$1"; }
observe() {
    local writer=$1 data=$work/$engine-$1 state=$work/$engine-$1/root v
    local versions=(before)
    if [[ $writer == repair ]]; then versions=(repair "${controls[@]}"); fi
    mkdir -p "$state"
    put_tree none "$fixture/r0" "$parent"
    put_tree "$parent" "$work/child" "$child"
    call "$data/init" "$writer-main" main --grant input <<< "init demo $parent"
    printf 'written 0 %s\n' "$tip" | cmp - "$data/init"
    call "$data/write1" "$writer-revision" publish_birth_v1 --grant input --grant evidence="$fixture" \
        <<< "A $tip $child $digest"
    cp "$state/head" "$data/first"
    probe birth
    # Append a record pointing back at the original revision on a fork.
    # The log and objects are valid, but this revision is no child of the birth.
    (
        cp -R "$state" "$data/fork"
        state=$data/fork
        local first
        first=$(cat "$data/write1")
        call "$data/bad-write" "$writer-main" main --grant input <<< "advance M ${first#written 1 } $parent suffix"
        grep -Eq '^written 2 [0-9a-f]{64}$' "$data/bad-write"
        probe invalid
        if [[ $writer == repair ]]; then
            grep -Eq '^verified 2 [0-9a-f]{64}$' "$data/blind-invalid"
        fi
    )
    put_tree "$child" "$work/child" "$second"
    local birth advance
    birth=$(cat "$data/write1")
    advance="advance N ${birth#written 1 } $second suffix"
    call "$data/write2" "$writer-main" main --grant input <<< "$advance"
    probe suffix
    if [[ $writer == repair ]]; then
        # Both clock controls fool both byte probes. The stale tip first
        # diverges on the suffix, at the correct height with status zero.
        for v in clock unused; do
            cmp "$data/repair-birth" "$data/$v-birth"
            cmp "$data/repair-suffix" "$data/$v-suffix"
        done
        cmp "$data/repair-birth" "$data/silent-birth"
        printf 'verified 2 %s\n' "${birth#written 1 }" | cmp - "$data/silent-suffix"
    fi
    paired verify_legacy
    # Roll back the head by one record and retry. Keep the old inode live
    # without creating a second name for the log.
    cp "$state/head" "$data/final"
    cp "$state/log" "$data/log"
    cp "$data/first" "$state/head"
    local original inode="new inode"
    exec {original}< "$state/log"
    [[ /dev/fd/$original -ef $state/log ]]
    call "$data/retry" "$writer-main" main --grant input <<< "$advance" {original}<&-
    cmp "$data/log" - <&"$original"
    if [[ /dev/fd/$original -ef $state/log ]]; then inode="same inode"; fi
    exec {original}<&-
    cmp "$data/log" "$state/log"
    cmp "$data/final" "$state/head"
    [[ ! -e $state/.head-next && ! -e $state/.log-next ]]
    for file in log head "objects/$digest"; do
        cmp "$work/native-before/root/$file" "$state/$file"
    done
    for v in "${versions[@]}"; do
        jq -nc --rawfile write1 "$data/write1" --rawfile write2 "$data/write2" --rawfile birth "$data/$v-birth" \
            --rawfile suffix "$data/$v-suffix" --rawfile legacy "$data/$v-legacy" --rawfile invalid "$data/$v-invalid" --rawfile retry "$data/retry" \
            --arg inode "$inode" '["write birth",$write1],["write suffix",$write2],["birth",$birth],
            ["suffix",$suffix],["legacy",$legacy],["invalid",$invalid],["retry",$retry],["recovery",$inode]' > "$work/$engine-$v.rows"
    done
}

verdict() {
    "$compiler" run "$work/rule.vvair" --engine "$engine" --no-store --grant input --grant output > "$work/result"
    printf '%s\n' "$2" | cmp - "$work/result"
    echo "$engine $1: $2"
    completed=$((completed+1))
}
check() {
    local input=$work/$engine-$1-$2.json repair=false main=repair
    if [[ $2 == main_grant ]]; then main=main_grant; fi
    if [[ $1 == before ]]; then repair=true; fi
    jq -ns --argjson repair "$repair" --slurpfile left "$work/$engine-$1.rows" --slurpfile right "$work/$engine-$2.rows" \
        --slurpfile main "$work/$1-$main-main.entry" --slurpfile revision "$work/$1-$2-revision.entry" \
        '{repair:$repair, rows:[$main[], $revision[], ([$left,$right]|transpose[] |
            if .[0][0]!=.[1][0] then error("unpaired observations") else [.[0][0],.[0][1],.[1][1]] end)]}' > "$input"
    verdict "$1 to $2" "$3" < "$input"
}
for engine in native interpreter; do
    observe before
    observe repair
    check before repair accept
    for from in before repair; do
        check "$from" refactor accept
        check "$from" clock "refuse revision authority"
        check "$from" unused "refuse revision authority"
        check "$from" silent "refuse suffix"
        check "$from" stale "refuse legacy"
        check "$from" blind "refuse invalid"
        check "$from" main_grant "refuse main authority"
    done
    valid=$work/$engine-before-repair.json
    jq 'del(.rows[-1])' "$valid" > "$work/control"
    verdict missing hold < "$work/control"
    jq '.rows[0]+= ["extra"]' "$valid" > "$work/control"
    verdict arity hold < "$work/control"
    jq '.rows[-1]=.rows[-2]' "$valid" > "$work/control"
    verdict duplicate hold < "$work/control"
    jq '.rows[-1][1]="new inode"' "$valid" > "$work/control"
    verdict preimage "refuse recovery" < "$work/control"
done
if [[ -n $notes ]]; then
    mkdir -- "$notes"
    cp -- "$work"/before-repair-{main,revision}.{note,json} "$notes/"
fi

# Invoke the candidate on the parent's recorded responses. An unused extra
# grant must already diverge at call zero. None of these runs has a grant.
replay() {
    local old=$work/interpreter-$1/$2 program=$3 entry=$4 expected=$5 rc=0
    "$compiler" run "$work/$program.vvair" --engine interpreter --no-store --entry "$entry" \
        --replay "$old.trace" </dev/null > "$lane/out" 2> "$lane/err" || rc=$?
    if [[ $expected == accept ]]; then
        [[ $rc == 0 ]] || { cat "$lane/err" >&2; return 1; }
        cmp "$old" "$lane/out"
        cmp "$old.err" "$lane/err"
    else
        [[ $rc == 1 && ! -s $lane/out ]]
        grep -E "^E_TRACE call $expected arguments differ at byte [0-9]+$" "$lane/err" ||
            { cat "$lane/err" >&2; return 1; }
    fi
    # Derive the prediction independently from the complete note. Compare
    # every verdict with the direct grant-free replay above, including skips.
    local parent=$work/$1-${program##*-}.vvair verdict=refused cert=$work/$program-$2.cert
    if [[ $expected == accept ]]; then
        verdict=matched
        if [[ $program == refactor-revision ]]; then verdict=preserved; fi
    fi
    rc=0
    "$compiler" certificate "$work/$program.vvair" --against "$parent" --no-store \
        --format note-json --limit 10000 --replay "$old.trace" > "$cert" 2> "$lane/problem" || rc=$?
    if [[ $verdict == refused ]]; then
        [[ $rc == 1 ]]
        cmp "$lane/err" "$lane/problem"
    else
        [[ $rc == 0 && ! -s $lane/problem ]]
    fi
    jq -e --arg entry "$entry" --arg verdict "$verdict" --rawfile reason "$lane/problem" '
        [.changes[] | select(.kind=="instance" and .before!="absent") | .identity] as $d |
        .counts.omitted==0 and (.replay |
          .entry==$entry and .verdict==$verdict and .problem==($reason|rtrimstr("\n")) and
          all(.executed,.changed,.intersection; .omitted==0 and .count==(.instances|length)) and
          (.executed.instances|index("ir:"+$entry)!=null) and
          .changed.instances==($d|sort) and
          (.intersection.instances|sort)==([.executed.instances[] as $id | $d[] | select(.==$id)]|sort) and
          ((.intersection.count==0)==($verdict=="preserved")))' "$cert" >/dev/null
    echo "trace $2 -> $program $entry $expected certificate=$verdict"
    completed=$((completed+1))
}
# These replays run beside the remaining checks, with their own output files.
replays() {
    local lane=$work/replays
    mkdir "$lane"
    completed=0
    replay before before-invalid repair-revision verify_birth_v1 accept
    replay before before-suffix repair-revision verify_birth_v1 '88 write_stdout'
    replay repair repair-suffix refactor-revision verify_birth_v1 accept
    replay repair repair-invalid refactor-revision verify_birth_v1 accept
    replay repair repair-legacy refactor-revision verify accept
    replay repair repair-suffix clock-revision verify_birth_v1 '0 entry'
    replay repair repair-suffix unused-revision verify_birth_v1 '0 entry'
    replay repair init main_grant-main main '0 entry'
    replay repair repair-invalid blind-revision verify_birth_v1 '84 write_stdout'
    replay repair repair-legacy stale-revision verify '82 write_stdout'
    echo "$completed" > "$lane/completed"
}
replays > "$work/replays.log" 2>&1 &
replays_pid=$!
lane=$work
replay repair repair-suffix silent-revision verify_birth_v1 '88 write_stdout'

# Removing precisely the executed verify_records edit predicts preservation
# for the stale tip. The direct call-88 refusal must falsify that prediction.
jq -e '.replay | .changed.instances==["ir:verify_records"] and
    .intersection.instances==["ir:verify_records"] and (.problem|startswith("E_TRACE call 88 "))' \
    "$work/silent-revision-repair-suffix.cert" >/dev/null
agrees() {
    jq -e '.replay | .executed.instances as $x |
        (any(.changed.instances[]; . as $id | $x|index($id)!=null) or .problem=="")' "$1" >/dev/null
}
agrees "$work/silent-revision-repair-suffix.cert"
jq 'del(.replay.changed.instances[0])' "$work/silent-revision-repair-suffix.cert" > "$work/dropped"
if agrees "$work/dropped"; then echo 'missing verify_records was not detected' >&2; exit 1; fi
completed=$((completed+1))

# The refactor passes strict replay but cannot stand in for the exact parent.
rc=0
"$compiler" certificate "$work/repair-revision.vvair" --against "$work/refactor-revision.vvair" \
    --no-store --replay "$work/interpreter-repair/repair-suffix.trace" > "$work/out" 2> "$work/err" || rc=$?
[[ $rc == 1 && ! -s $work/out ]]
grep -Fx 'E_TRACE trace belongs to another checked parent' "$work/err"
completed=$((completed+1))

# Take the suffix from the independent writer oracle, never the verifier.
suffix=$(sed -n 's/^const SUFFIX: \&str = "\([0-9a-f]*\)";$/\1/p' tests/change-rules/history.vva)
[[ $suffix =~ ^[0-9a-f]{64}$ ]]
jq -n --arg suffix "$suffix" '{version:1,entry:"verify_birth_v1",call:88,method:"write_stdout",
    before:"verified 2\n",after:("verified 2 "+$suffix+"\n")}' > "$work/reply"
intent() {
    local rc=0
    "$compiler" certificate "$work/$1-revision.vvair" --against "$work/before-revision.vvair" \
        --replay "$work/interpreter-before/before-suffix.trace" --request "$work/$2" \
        --format json --limit 0 --no-store > "$work/intent.json" 2> "$work/problem" || rc=$?
    if [[ $3 == requested ]]; then
        [[ $rc == 0 && ! -s $work/problem ]]
        jq -e '.replay.verdict=="requested" and .replay.problem==""' "$work/intent.json" >/dev/null
    else
        [[ $rc == 1 ]]
        grep -E "^E_TRACE call $3" "$work/problem"
        jq -e --rawfile reason "$work/problem" '.replay.verdict=="refused" and
            .replay.problem==($reason|rtrimstr("\n"))' "$work/intent.json" >/dev/null
    fi
    completed=$((completed+1))
}
intent repair reply requested
intent silent reply '88 write_stdout differs from requested reply$'
intent double reply '89 expected .*, got write_stdout$'
jq '.before="different"' "$work/reply" > "$work/wrong"
intent repair wrong '88 write_stdout arguments differ at byte '
jq '.call=87' "$work/reply" > "$work/wrong"
intent repair wrong '88 write_stdout arguments differ at byte '

# The clock, argument bytes, NUL-bearing input and exclusive file creation
# cannot come from a second live execution.
mkdir "$work/root"
printf 'a\0bc' > "$work/input"
streams=("$compiler" run "$suite/streams.vva" --engine interpreter --no-store)
rc=0
"${streams[@]}" --record "$work/stream.trace" --grant root="$work/root" --grant input --grant output \
    --grant errors --grant status --grant clock --grant args -- message \
    < "$work/input" > "$work/out" 2> "$work/err" || rc=$?
[[ $rc == 23 ]] || { cat "$work/err" >&2; exit 1; }
cmp "$work/input" "$work/root/once"
printf message | cmp - "$work/err"
head -c4 "$work/out" | cmp "$work/input" -
tail -n1 "$work/out" | grep -Fx 17
mv "$work/root" "$work/gone"
rc=0
"${streams[@]}" --replay "$work/stream.trace" </dev/null > "$work/again" 2> "$work/errors" || rc=$?
[[ $rc == 23 && ! -e $work/root ]] || { cat "$work/errors" >&2; exit 1; }
cmp "$work/out" "$work/again"
cmp "$work/err" "$work/errors"
completed=$((completed+1))
# A candidate can return early, overrun the trace, or keep every host
# operation and change only its result. No prefix can authorize success.
mismatch() {
    local edit=$1 reason=$2 rc=0
    sed "$edit" "$suite/streams.vva" > "$work/changed.vva"
    "$compiler" run "$work/changed.vva" --engine interpreter --no-store --replay "$work/stream.trace" \
        </dev/null > "$work/again" 2> "$work/errors" || rc=$?
    [[ $rc == 1 && ! -s $work/again ]]
    grep -Fx "E_TRACE call $reason" "$work/errors" || { cat "$work/errors" >&2; return 1; }
    completed=$((completed+1))
}
mismatch '/status.set_status/d' '14 expected set_exit_status, got finish'
mismatch '/status.set_status/p' '15 expected finish, got set_exit_status'
mismatch 's/17u8/18u8/' '15 finish arguments differ at byte 17'
# Change the entry name's first byte inside a record, retaining the footer.
printf X | dd of="$work/stream.trace" bs=1 seek=110 conv=notrunc status=none
rc=0
"${streams[@]}" --replay "$work/stream.trace" </dev/null > "$work/again" 2> "$work/errors" || rc=$?
[[ $rc == 1 && ! -s $work/again ]]
grep -Fx 'E_TRACE integrity check failed' "$work/errors"
completed=$((completed+1))
status=0
wait "$replays_pid" || status=$?
cat "$work/replays.log"
((status == 0))
completed=$((completed + $(< "$work/replays/completed")))
