#!/bin/sh
set -eu

mkdir -p target
work=$(mktemp -d target/treeimage-demo.XXXXXXXX)
mkdir "$work/src" "$work/src/empty" "$work/v1" "$work/out"
printf abc > "$work/src/a"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" ir examples/programs/treeimage/main.vva -o "$work/demo.vvair"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" build "$work/demo.vvair" -o "$work/demo" \
    --grant source=env:TREE_SOURCE --grant dest=env:TREE_DEST --grant input --grant out --grant workers=2
treeimage() {
    TREE_SOURCE="$1" TREE_DEST="$2" nice -n 19 ionice -c 3 "$work/demo"
}
echo pack | treeimage "$work/src" "$work/v1"
echo list | treeimage "$work/v1" "$work/out"
echo get a | treeimage "$work/v1" "$work/out" > "$work/a"
cmp "$work/src/a" "$work/a"

mkdir "$work/v2"
cat <<'END' | treeimage "$work/v1" "$work/v2"
edit
mkdir d
link a d/b
write d/b 1 ff
expect a 0 61ff63
truncate a 514
create temp
rename temp d/c
unlink d/c
END
echo extents d/b | treeimage "$work/v2" "$work/out"

mkdir "$work/v3"
treeimage "$work/v2" "$work/v3" <<'END'
edit
snapshot before
refs 0 2
write a 1 00
refs 0 1
END
echo roots | treeimage "$work/v3" "$work/out"
echo owners 0 2 | treeimage "$work/v3" "$work/out"
echo at before get d/b 0 3 | treeimage "$work/v3" "$work/out" | od -tx1

mkdir "$work/bad" "$work/fixed"
cp "$work/v1/tree.img" "$work/bad/tree.img"
printf '\000' | dd of="$work/bad/tree.img" bs=1 seek=32 conv=notrunc status=none
echo scan detail | treeimage "$work/bad" "$work/out"
echo repair | treeimage "$work/bad" "$work/fixed"
cmp "$work/v1/tree.img" "$work/fixed/tree.img"
echo scan | treeimage "$work/fixed" "$work/out"

test "$(echo owners 0 2 | treeimage "$work/v3" "$work/out")" = "0 1 before:1:0
1 1 live:1:0"
test "$(echo scan | treeimage "$work/fixed" "$work/out")" = "scan 1 1 2 1 1 1"
mkdir "$work/wide" "$work/sparse"
echo upgrade | treeimage "$work/v3" "$work/wide"
printf 'edit\nwrite a 65280 5a\n' | treeimage "$work/wide" "$work/sparse"
test "$(echo get d/b 65280 1 | treeimage "$work/sparse" "$work/out")" = Z
mkdir "$work/exchange" "$work/imported"
echo tar before | treeimage "$work/sparse" "$work/out" > "$work/exchange/tree.tar"
echo untar | treeimage "$work/exchange" "$work/imported"
echo get d/b | treeimage "$work/imported" "$work/out" > "$work/member"
echo at before get a | treeimage "$work/sparse" "$work/out" > "$work/original"
cmp "$work/member" "$work/original"
test "$(printf 'update 1\nwrite a 0 51\n' | treeimage "$work/src" "$work/imported")" = "ok 2"
test "$(echo get d/b 0 1 | treeimage "$work/imported" "$work/out")" = Q
test "$(echo update 2 compact 8 | treeimage "$work/src" "$work/imported")" = "ok 3"
test "$(echo get a 0 1 | treeimage "$work/imported" "$work/out")" = Q
mkdir "$work/revisions" "$work/history" "$work/packed"
printf 'tree 1\na 3\nabc' > "$work/revisions/rev0"
printf 'tree 1\na 3\naXY' > "$work/revisions/rev1"
test "$(echo history 2 | treeimage "$work/revisions" "$work/history")" = "ok 2"
test "$(echo compact 8 rev0 | treeimage "$work/history" "$work/packed")" = "ok 3"
echo tree rev0 | treeimage "$work/packed" "$work/out" > "$work/saved"
cmp "$work/revisions/rev0" "$work/saved"
echo changes rev0 live | treeimage "$work/packed" "$work/out" > "$work/delta"
cp "$work/delta" "$work/packed/changes"
echo apply rev0 | treeimage "$work/packed" "$work/out" > "$work/result"
cmp "$work/revisions/rev1" "$work/result"
test "$(echo scrub 2 | treeimage "$work/src" "$work/packed")" = "partial 3 0 2 8"
test "$(echo scrub 6 | treeimage "$work/src" "$work/packed")" = "complete 3 2 8 8"
mkdir "$work/offline"
test "$( { printf 'offline\n'; cat "$work/packed/tree.img"; } | treeimage "$work/src" "$work/offline")" = "ok 3"
cmp "$work/packed/tree.img" "$work/offline/tree.img"
mkdir "$work/larger"
test "$(echo pack3 | treeimage "$work/src" "$work/larger")" = "ok 1"
test "$(printf 'update 1\nwrite a 98303 21\n' | treeimage "$work/src" "$work/larger")" = "ok 2"
test "$(echo get a 98303 1 | treeimage "$work/larger" "$work/out")" = "!"
mkdir "$work/rescue"
cp "$work/packed/tree.img" "$work/rescue/tree.img"
# Damage byte zero of the first occupied page in the compacted copy.
offset=$(od -An -tu4 -j12 -N4 "$work/rescue/tree.img")
printf '!' | dd of="$work/rescue/tree.img" bs=1 seek=$((32 + offset)) conv=notrunc status=none
test "$(echo mend 3 0 | treeimage "$work/packed" "$work/rescue")" = "ok 4"
test "$(echo at rev0 get a | treeimage "$work/rescue" "$work/out")" = abc
test "$(echo get a | treeimage "$work/rescue" "$work/out")" = aXY
test "$(echo shrink 1 8 rev0 | treeimage "$work/src" "$work/history")" = "partial 1 8"
test "$(echo shrink 7 8 rev0 | treeimage "$work/src" "$work/history")" = "ok 3"
cmp "$work/packed/tree.img" "$work/history/tree.img"
printf "%s\n" "$work"
