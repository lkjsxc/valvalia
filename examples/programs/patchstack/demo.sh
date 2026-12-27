#!/bin/sh
# Run from the worktree root. All writes go to one disposable directory.
set -eu
: "${VALVALIA_COMPILER:?set VALVALIA_COMPILER to the valvalia executable}"
base=examples/programs/patchstack
mkdir -p target
work=$(mktemp -d "$PWD/target/patchstack-demo.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' INT TERM HUP
mkdir "$work/store" "$work/imported"
nice -n 19 ionice -c 3 timeout 60 "$VALVALIA_COMPILER" ir "$base/main.vva" -o "$work/main.vvair"

run_stack() {
    nice -n 19 ionice -c 3 timeout 30 "$VALVALIA_COMPILER" run "$work/main.vvair" \
        --engine "${ENGINE:-native}" --grant "source=$PWD/$base/fixture" \
        --grant "store=$work/$1" --grant input --grant out --grant threads=2
}

printf 'init\n' | run_stack store
printf 'fork main 0 start topic\n' | run_stack store
printf 'commit main 0 fix\nsplice a 1 2 1\nbcQ' | run_stack store
printf 'commit topic 0 extra\ncreate note 4\nkeep' | run_stack store
printf 'pick topic 2 copy 1\n' | run_stack store
printf 'export 3\n' | run_stack store > "$work/picked"
printf 'revert topic 3 undo 3\n' | run_stack store
printf 'log topic a\n' | run_stack store
printf 'export 2\n' | run_stack store > "$work/before"
printf 'bundle\n' | run_stack store > "$work/bundle"
{ printf 'import\n'; cat "$work/bundle"; } | run_stack imported
printf 'export 4\n' | run_stack imported > "$work/restored"
printf 'export 3\n' | run_stack imported > "$work/reopened"
printf 'tree 4\na 4\naQdeempty 0\nnested/copy 5\nabcdenote 4\nkeep' > "$work/expected"
cmp "$work/expected" "$work/picked"
cmp "$work/picked" "$work/reopened"
cmp "$work/before" "$work/restored"
printf 'verify\n' | run_stack imported
