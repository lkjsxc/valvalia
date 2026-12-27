# Tree Image

An offline tree archive with a fixed pool of 128 × 256 bytes. Its format is
specific to this example. Use disjoint directories, a stable source and an
empty private destination. Start in the repository root with
`VALVALIA_COMPILER` set to a valvalia binary.

```sh
mkdir -p target
work=$(mktemp -d target/treeimage-demo.XXXXXXXX)
mkdir "$work/src" "$work/src/empty" "$work/v1" "$work/out"
printf abc > "$work/src/a"
treeimage() {
    nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/treeimage/main.vva \
        --engine native --grant source="$1" --grant dest="$2" --grant input --grant out
}
echo pack | treeimage "$work/src" "$work/v1"
echo list | treeimage "$work/v1" "$work/out"
echo get a | treeimage "$work/v1" "$work/out"
```

The source grant is a ReadDirectory. Pack reads names in ASCII order,
depth first, allocating one inode per regular file. Empty directories survive.
The maximum is four components, 32 files, 96 entries including directories,
and 32,768 bytes per file. Each component is 1–63 printable ASCII bytes
excluding spaces, slash and the names `.` and `..`. File contents are arbitrary.
The directory listing primitive materializes each directory before the
entry cap can be checked. Use small source directories. Import discards host
metadata and hard-link identity. Descendant links and special files refuse.

Other requests read `tree.img` from source. Stdin holds one UTF-8 request
of up to 131,072 bytes. Stdout is the entire response. `check` validates,
`list` returns directories and files with inode, length and link count.
`get PATH [START COUNT]` writes raw bytes and `extents PATH [START COUNT]`
reports logical byte offset, physical slot (255 for holes), and byte count.
Requests past EOF fail. Errors are `error CODE POSITION LINE` on the same
stream. A successful binary extract can look like an error. Check the image
and path first. There is no exit-status grant.

Publication reopens the encoded bytes in memory before creating a private
exclusive file named `pending` under dest. It writes, syncs and renames
without replacement to `tree.img`. Keep dest private and unused throughout.
There is no crash recovery or directory durability guarantee.

## Edits

The first line is exactly `edit`. Follow it with 1–128 operations, one per
line. Paths are relative. Existing destinations are refused. Create an
empty file before writing a new path. Writes accept hex bytes and decimal
offsets. Holes are zero, and shrinking clears a retained partial page.
A link names the same file in this root. Unlink removes a single name or
an empty directory. Directory moves check the whole subtree's depth.

```sh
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
```

`expect` compares the staged bytes with the specified hex string. Any error
discards the entire batch. A successful edit advances the selected generation
by one. New inode numbers grow monotonically. Both counters stop before
overflow. The allocator takes the lowest free slot. It reuses a private slot
when overwriting it, with a new buffer kept separate from the original file.

## Saved roots

Within an edit, `snapshot NAME` saves the live tree at that operation.
`restore NAME` replaces live with a copy and retains the snapshot.
`drop NAME` removes a saved tree. Up to three distinct snapshot names
follow the same rules as components, with `live` reserved. A snapshot
records the batch generation. `roots` reports name, generation, entry count
and file count. Prefix a list, get or extents request with `at NAME` to
select a root.

```sh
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
```

`owners [SLOT [COUNT]]` returns each slot, its reference count and
`root:inode:page` triples. A page shared between roots must belong to
the same inode number and page index in each. Multiple links in one
root contribute just one owner. An edit can check this count before
a write with `refs SLOT EXPECTED`. Shared pages require free space to
overwrite. A slot becomes free when no root references it.

The [owner fixture](fixtures/owners.txt) begins with one nonzero block
under a. After saving a and b as links in s and removing live b, the
expected row is `0 2 live:1:0 s:1:0`. The check also builds a scratch
copy that increments by the number of names. It requires a mismatch
only in the count, 3 instead of 2. A separate [draft test](fixtures/brand.vva)
passes a length hole through a helper. Changing its direct call to use
the other draft must fail at 11:5 with E_BRAND.

## Version 1

All integers are little-endian u32 unless given a different width. Offsets
are decimal. At 0 are the four bytes TREE, then version at 4, generation at
8, metadata length at 12, root count at 16, next inode at 20, metadata
checksum at 24 and pool checksum at 28. Both use 32-bit FNV-1a for accidental
damage detection. The metadata checksum includes the header with bytes
24–27 zero. The pool starts at 32 plus metadata length and runs to EOF.

Metadata begins at 32 with 16 bytes of allocation bits, least significant
bit first. Each root has a length-prefixed name, generation, entry count,
inode count, entries and inodes. Entries contain parent entry number
(1-based, 0 for root), inode (0 for directory), and length-prefixed name.
Inodes contain id, byte length, link count, page count and one byte per
logical page. Physical slots start at zero. Unused pool bytes are zero.
For the example above entry a starts at 68, its inode starts at 98
and map byte 114 selects slot 0. Pool byte 115 is the first byte of abc.

## Check

```sh
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B examples/programs/treeimage/check.py "$engine" --through 3
done
```
