#!/usr/bin/env bash
# The Linux model and the Apple toolchain run the same object checks.
observe() {
    local expected=$1 status=0
    shift
    run_guest "$@" >"$work/out" 2>"$work/error" || status=$?
    if [[ $status != "$expected" ]]; then
        cat "$work/error" >&2
        echo "unexpected exit $status, wanted $expected" >&2
        exit 1
    fi
}

smoke() {
    link_guest hello.o
    observe 0
    printf 'Hello from valvalia.\n\000\377A\n' |cmp - "$work/out"
    [[ ! -s $work/error ]]
    link_guest choice.vva.o
    observe 0
    printf 'ok macos\n' |cmp - "$work/out"
    [[ ! -s $work/error ]]
    link_guest effects.o
    observe 0 host
    printf 'ok effects\n' |cmp - "$work/out"
    [[ ! -s $work/error ]]
    echo 'ok hello, selected source, nested string slice, clocks and entropy'

    link_guest command.o
    export VALVALIA_SAMPLE_MORE=wrong
    for present in no yes; do
        printf 'arg:\narg:日本語\n' > "$work/expected"
        if [[ $present == no ]]; then
            unset VALVALIA_SAMPLE
            printf 'absent\n' >> "$work/expected"
        else
            VALVALIA_SAMPLE=$(printf 'value\377')
            export VALVALIA_SAMPLE
            printf 'value:value\377\n' >> "$work/expected"
        fi
        printf 'input:\000\377\ncleanup\n' >> "$work/expected"
        printf 'input:\000\377\n' > "$work/input"
        observe 7 '' '日本語' < "$work/input"
        cmp "$work/expected" "$work/out"
        [[ ! -s $work/error ]]
    done
    echo 'ok arguments, named environment, stdin, output, cleanup and status'

    link_guest heap.o
    observe 0
    printf 'ok pressure\n' |cmp - "$work/out"
    [[ ! -s $work/error ]]
    link_guest stack.o
    observe 1
    [[ ! -s $work/out ]]
    local line
    line=$(sed -n 's/^tests\/fixtures\/runtime_pressure\.vva:\([1-9][0-9]*\): R0008 stack exhausted$/\1/p' "$work/error")
    [[ $line =~ ^[1-9][0-9]*$ ]]
    printf 'tests/fixtures/runtime_pressure.vva:%s: R0008 stack exhausted\n' "$line" |cmp - "$work/error"
    echo 'ok heap resizing, recursion and located stack exhaustion'
}

if [[ ${BASH_SOURCE[0]} == "$0" ]]; then
    set -euo pipefail
    [[ $(uname -s) == Darwin && $(uname -m) == arm64 ]] || {
        echo 'run the object bundle on macOS arm64' >&2
        exit 2
    }
    cd "$(dirname "$0")"
    shasum -a 256 -c SHA256SUMS
    work=$(mktemp -d "${TMPDIR:-/tmp}/valvalia.XXXXXX")
    trap 'rm -rf -- "$work"' EXIT
    trap 'exit 130' INT
    trap 'exit 143' HUP TERM
    link_guest() {
        clang -arch arm64 -mmacosx-version-min=11.0 "$1" -o "$work/guest"
    }
    run_guest() { "$work/guest" "$@"; }
    smoke
fi
