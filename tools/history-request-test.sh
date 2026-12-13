#!/bin/sh
# Author changes with edit, then submit through both history engines. Only
# the history program runs the dry run and candidate tests, under confinement.
set -eu
cd "$(dirname "$0")/.."
compiler=target/velvalia
case "$#:${1-}" in
    0:) ;;
    2:--compiler) compiler=$2 ;;
    *) echo "usage: sh tools/history-request-test.sh [--compiler PATH]" >&2; exit 2 ;;
esac
compiler=$(realpath "$compiler")
mkdir -p target
work=$(realpath "$(mktemp -d target/history-request-test.XXXXXX)")
trap 'rm -rf "$work"' EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM
fixture=$PWD/tools/fixtures/history-request
requests=$fixture/requests
source=examples/history/revision.vva
cc -Wall -Wextra -Werror tools/fixtures/history-revision/landlock.c -o "$work/landlock"
launch_errno=$("$work/landlock")

# Publish into copies, with a fresh private key outside both trees. Only the
# source files and the request bytes belong to a revision.
head -c 32 /dev/urandom >"$work/key"
publish() {
    cp -R "$1" "$2"
    "$compiler" edit main.vva --source-dir "$2" --no-store --recover --store-key "$work/key" >"$work/recovery"
    "$compiler" edit main.vva --source-dir "$2" --no-store --request "$3" --store-key "$work/key" >"$work/publication"
    rm "$2/.velvalia-edit.lock" "$2/.velvalia-edit.generation"
}
publish "$fixture/base" "$work/r1" "$requests/rename/1.json"
publish "$work/r1" "$work/r2" "$requests/body/1.json"
cp -R "$work/r1" "$work/extra"
printf '// hand edit\n' >>"$work/extra/program.vva"
cp -R "$fixture/base" "$work/bump"
sed -i 's/norm/bump/g' "$work/bump/a.vva" "$work/bump/main.vva"
cp -R "$work/r1" "$work/hand"
printf '// hand edit\n' >>"$work/hand/main.vva"
mkdir "$work/none"

"$compiler" test "$source" --jobs 1
printf 'pub fn main(mut status: ExitStatus) { status.set_status(1u8); }\n' >"$work/fail.vva"
"$compiler" build "$work/fail.vva" --library-dir library --grant status -o "$work/fail"

# Build and run with precisely the same grants. The retry uses a different
# compiler, so an accidental second replay would fail.
entry() {
    executable=$1
    unit=$source
    name=$1
    set -- --grant output --grant errors --grant status --grant root=env:VELVALIA_HISTORY_STATE
    if [ "$name" != verify ]; then set -- "$@" --grant input; fi
    case "$name" in
        main) unit=examples/history/main.vva ;;
        put) set -- "$@" --grant tree=env:VELVALIA_HISTORY_TREE --grant requests=env:VELVALIA_HISTORY_REQUESTS ;;
        submit|retry)
            tool=$compiler
            if [ "$name" = retry ]; then name=submit; tool=$work/fail; fi
            set -- "$@" --grant scratch=env:VELVALIA_HISTORY_SCRATCH --grant view=env:VELVALIA_HISTORY_SCRATCH \
                --grant sink --grant entropy --grant "compiler=$tool" ;;
    esac
    set -- "$unit" --library-dir library --entry "$name" "$@"
    case "$engine" in
        build) "$compiler" build "$@" -o "$work/$executable" ;;
        native) "$work/$executable" ;;
        interpreter) "$compiler" run "$@" --engine interpreter ;;
    esac
}
engine=build
for command in main put submit retry verify; do entry "$command"; done

fail() { printf 'history-request: %s: %s\n' "$engine" "$*" >&2; cat "$work/err" >&2; exit 1; }
call() {
    printf '%s\n' "$2" | entry "$1" >"$work/out" 2>"$work/err" || fail "$1 $2 exited $?"
    reply=$(cat "$work/out")
    printf '%s\n' "$reply" | cmp -s - "$work/out" || fail "$1: malformed reply"
    printf '%s %s -> %s\n' "$1" "$2" "$reply" >>"$base/transcript"
    [ -z "$(ls -A "$base/scratch")" ] || fail "$1 left a checkout"
}
put() {
    export VELVALIA_HISTORY_TREE=$1 VELVALIA_HISTORY_REQUESTS=$2
    call put "$3"
    id=${reply#revision }
    [ "$reply" = "revision $id" ] && [ "${#id}" -eq 64 ] || fail "put $1: '$reply'"
}
written() {
    tip=${reply#"written $1 "}
    [ "$reply" = "written $1 $tip" ] && [ "${#tip}" -eq 64 ] || fail "expected written $1, got '$reply'"
}
# A refusal or a read must leave the original files in place, byte for byte.
unchanged() {
    for file in log head; do
        stat -c '%i %s' "$base/state/$file" >"$work/stat.$file"
        cp "$base/state/$file" "$work/$file"
    done
    call "$1" "$2"
    [ "$reply" = "$3" ] || fail "$1 $2: expected '$3', got '$reply'"
    for file in log head; do
        stat -c '%i %s' "$base/state/$file" | cmp -s - "$work/stat.$file" || fail "$3 changed the $file inode or size"
        cmp -s "$base/state/$file" "$work/$file" || fail "$3 changed the $file bytes"
    done
}
scenario() {
    base=$work/$engine
    mkdir "$base" "$base/state" "$base/scratch"
    export VELVALIA_HISTORY_STATE=$base/state VELVALIA_HISTORY_SCRATCH=$base/scratch
    put "$fixture/base" "$work/none" none
    r0=$id
    call main "init demo $r0"
    written 0
    t0=$tip

    put "$work/extra" "$requests/rename" "$r0"
    if [ "$launch_errno" != 0 ]; then
        unchanged submit "extra $t0 $id comment" gate-unavailable
        printf 'gate unavailable: compiler launch failed: errno %s\n' "$launch_errno" |
            cmp - "$work/err" || fail 'wrong launch refusal'
        printf 'ok history-request %s: confined launch refused, no revision admitted\n' "$engine"
        return
    fi
    unchanged submit "extra $t0 $id comment" not-a-replay
    put "$work/bump" "$requests/rename" "$r0"
    unchanged submit "bump $t0 $id other-name" not-a-replay
    put "$work/r1" "$requests/absent" "$r0"
    unchanged submit "absent $t0 $id missing" request-refused
    grep -q 'E_EDIT_IDENTITY' "$work/err" || fail 'missing edit refusal'
    put "$work/r1" "$requests/two" "$r0"
    unchanged submit "two $t0 $id multiple" unsupported-requests
    [ ! -s "$work/err" ] || fail 'unexpected compiler output for two requests'

    put "$work/r1" "$requests/rename" "$r0"
    r1=$id
    call submit "A $t0 $r1 rename"
    written 1
    t1=$tip
    grep -q '^transaction source-before=.* mode=dry-run$' "$work/err" || fail 'missing dry run'
    put "$work/r2" "$requests/body" "$r1"
    unchanged submit "B $t1 $id body" gate-failed
    grep -q '^transaction source-before=.* mode=dry-run$' "$work/err" || fail 'body did not replay'
    grep -q '^FAIL ' "$work/err" || fail 'missing test failure'
    put "$work/hand" "$work/none" "$r1"
    call submit "C $t1 $id hand"
    written 2
    unchanged retry "A $t0 $r1 rename" "recorded 1 $t1"
    [ ! -s "$work/err" ] || fail 'unexpected output on retry'
    unchanged verify '' 'verified 2'
    printf 'ok history-request %s: two mismatches, absent and multiple refused, rename written 1, body gate-failed, hand written 2, recorded 1, verified 2\n' "$engine"
}
for engine in native interpreter; do
    scenario
    ls -A "$base/state/objects" >"$base/names"
done
engine=both
for file in transcript state/log names; do
    cmp "$work/native/$file" "$work/interpreter/$file" || fail "$file differs between engines"
done
printf 'ok history-request: identical replies, log and %s object names on native and interpreter\n' "$(wc -l <"$work/native/names")"
