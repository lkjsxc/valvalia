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

# Review an exported change, then merge an independent file and transfer
# just the two additional actions on top of the imported five.
printf 'unified 0 1 a\n' | run_stack store > "$work/text.diff"
{ printf 'preview\napply topic 4 review\n'; cat "$work/text.diff"; } | run_stack store > "$work/review"
grep -qx 'written 5' "$work/review"
printf 'merge topic 4 join main 1\n' | run_stack store
printf 'commit topic 5 note\nsplice note 0 4 4\nkeepsave' | run_stack store
printf 'delta 5\n' | run_stack store > "$work/more"
{ printf 'receive\n'; cat "$work/more"; } | run_stack imported
printf 'bundle\n' | run_stack store > "$work/final"
printf 'bundle\n' | run_stack imported > "$work/copied"
cmp "$work/final" "$work/copied"
mkdir "$work/offline"
printf 'materialize 6\n' | nice -n 19 ionice -c 3 timeout 90 "$VALVALIA_COMPILER" run \
    "$work/main.vvair" --engine "${ENGINE:-native}" --entry materialize \
    --grant "store=$work/imported" --grant "dest=$work/offline" \
    --grant input --grant out --grant threads=2
printf 'aQde' | cmp - "$work/offline/tree/a"
printf 'save' | cmp - "$work/offline/tree/note"
cmp "$base/fixture/nested/copy" "$work/offline/tree/nested/copy"
cmp "$base/fixture/empty" "$work/offline/tree/empty"

printf 'audit 6\n' | nice -n 19 ionice -c 3 timeout 90 "$VALVALIA_COMPILER" run \
    "$work/main.vvair" --engine "${ENGINE:-native}" \
    --grant "source=$work/offline/tree" --grant "store=$work/imported" \
    --grant input --grant out --grant threads=2 > "$work/audit"
printf 'audit 6 4 0 0 0\npatch 0\ninverse 0\n' | cmp - "$work/audit"
cat "$work/audit"

printf 'index\n' | run_stack imported | grep -qx 'indexed 7'
printf 'indexed 3\n' | run_stack imported | cmp - "$work/picked"

printf 'audit topic 6 note\n' | run_stack imported > "$work/one"
grep -qx 'missing note 4' "$work/one"
printf 'bases 5 1\n' | run_stack imported > "$work/bases"
printf 'bases 1\n1\n' | cmp - "$work/bases"
printf 'patchset 0 3\n' | run_stack imported > "$work/selected"
grep -qx 'new file mode 100644' "$work/selected"
printf 'fork main 1 sandbox review\n' | run_stack imported | grep -qx 'forked review 1'
printf 'series review 1 selected 2 6\n' | run_stack imported > "$work/step"
run_stack imported < "$work/step" | grep -qx 'written 7'
printf 'series review 1 selected 2 6\n' | run_stack imported > "$work/step"
run_stack imported < "$work/step" | grep -qx 'written 8'
printf 'series review 1 selected 2 6\n' | run_stack imported | grep -qx 'complete 2 8'
printf 'export 8\n' | run_stack imported > "$work/reviewed"
printf 'export 6\n' | run_stack imported | cmp - "$work/reviewed"
printf 'stage-git 6 1 directory\na\n' | run_stack imported > "$work/one.diff"
printf 'unified 6 0 a\n' | run_stack imported | cmp - "$work/one.diff"
grep -qx 'diff --git a/a b/a' "$work/one.diff"
