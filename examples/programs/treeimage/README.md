# Tree Image

Tree Image stores named trees in a shared pool of 256-byte pages. Version 1
has 128 slots. Version 2 has 8–320 and version 3 has 8–384.
For imports and exclusive exports, use disjoint directories, a stable source and an empty private destination.
Start in the repository root with
`VALVALIA_COMPILER` set to a valvalia binary. Run the shell blocks below
in order in the same shell, or run the [demo](demo.sh) with
`sh examples/programs/treeimage/demo.sh`.

```sh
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
echo get a | treeimage "$work/v1" "$work/out"
```

The source grant is a ReadDirectory. The destination is a Directory.
Use `pack` for v1, `pack2` for v2 or `pack3` for v3. All read names in
ASCII order, depth first, allocating one inode per regular file. Empty
directories survive.
The maximum is four components, 32 files, 96 entries including directories,
and 32,768 bytes per v1 file, 81,920 per v2 file or 98,304 per v3 file.
Each component is 1–63 printable ASCII bytes excluding spaces, slash and
the names `.` and `..`. File contents are arbitrary.
The directory listing primitive materializes each directory before the
entry cap can be checked. Use small source directories. Import discards host
metadata and hard-link identity. Descendant symlinks and special files refuse.

Queries and exclusive edits read `tree.img` from source. Stdin holds
one UTF-8 request of up to 131,072 bytes, except for the binary
[offline request](#offline-restore). Stdout is the entire response. `check` validates,
`list` returns directories and files with inode, length and link count.
`get PATH [START COUNT]` writes raw bytes and `extents PATH [START COUNT]`
reports logical byte offset, physical slot and byte count. Holes are
255 in v1 and 65535 in v2 and v3.
Requests past EOF fail. Errors are `error CODE POSITION LINE` on the same
stream. A successful binary extract can look like an error. Check the image
and path first. There is no exit-status grant. Positions are byte offsets
for disk fields, errno for I/O, or operation-specific indices or bounds.
The line is one-based within an edit or query batch and zero otherwise.

For unambiguous binary responses use `batch` on its own line, followed
by 1–64 queries (check, list, get, extents, at, owners or roots). Success
starts with the four bytes DATA, then the u32 little-endian length and
exact bytes of each response in order. A failed batch returns only the error.

Exclusive publication reopens the encoded bytes in memory before creating a private
exclusive file named `pending` under dest. It writes, syncs and renames
without replacement to `tree.img`. Keep dest private and unused throughout.
Exclusive exports have no crash recovery or directory durability guarantee.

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

## Inspection and recovery

`scan` reads records independently of the normal decoder. It traverses each
tree from the implicit directory, binds every reachable file name to exactly
one inode row, then checks slot identities, padding, free data and allocation
bits. Its summary gives generation, roots, entries, inode versions, references
and occupied slots. `scan detail` adds records in disk order. Each row starts
with a kind and an absolute byte offset.

| Kind | Remaining fields |
| --- | --- |
| root | name, generation, entries, files |
| entry | number, parent, inode, depth, name |
| inode | id, length, stored links, observed links, first entry offset |
| page | logical page, physical slot, data offset, byte count |
| hole | logical page, byte count |
| slot | number, inode, logical page, root bit mask (live is bit 0) |
| fix | code, stored value, derived value |

`repair` accepts only incorrect link counts or bitmap bytes. It requires an
intact pool checksum. Either the metadata checksum must already match or the
derived corrections alone must restore it. Repair keeps the generation and
payload, rechecks both readers and publishes a new file. A clean image has
nothing to repair. Duplicate names, cycles, missing inodes, conflicting
owners, invalid sizes, unclaimed nonzero bytes and damaged payloads block
publication. Checksums cannot establish intent or detect every coordinated
change. These checks cover offline images under the stated input assumptions.

For example, clear the first allocation byte in a disposable copy of v1.
The scan should identify `missing-bit` at byte 32. The repaired image should
match the original, including the file tail and unused pool.

```sh
mkdir "$work/bad" "$work/fixed"
cp "$work/v1/tree.img" "$work/bad/tree.img"
printf '\000' | dd of="$work/bad/tree.img" bs=1 seek=32 conv=notrunc status=none
echo scan detail | treeimage "$work/bad" "$work/out"
echo repair | treeimage "$work/bad" "$work/fixed"
cmp "$work/v1/tree.img" "$work/fixed/tree.img"
echo scan | treeimage "$work/fixed" "$work/out"
```

## Version 1

All integers are little-endian u32 unless given a different width. Offsets
are decimal. At 0 are the four bytes TREE, then version at 4, generation at
8, metadata length at 12, root count at 16, next inode at 20, metadata
checksum at 24 and pool checksum at 28. Both use 32-bit FNV-1a for accidental
damage detection. The metadata checksum includes the header with bytes
24–27 zero. The pool starts at 32 plus metadata length and runs to EOF.
The reader caps metadata at 65,536 bytes and the full image at 98,336 bytes.

Metadata begins at 32 with 16 bytes of allocation bits, least significant
bit first. Each root has a length-prefixed name, generation, entry count,
inode count, entries and inodes. Entries contain parent entry number
(1-based, 0 for root), inode (0 for directory), and length-prefixed name.
Inodes contain id, byte length, link count, page count and one byte per
logical page. Physical slots start at zero. Unused pool bytes are zero.
In v1 above, entry a starts at 68, its inode starts at 98
and map byte 114 selects slot 0. Pool byte 115 is the first byte of abc.

## Version 2

Use `pack2` for a new 320-slot pool or `upgrade` on a checked v1 source
to widen it without changing generations, roots, inodes or physical slots.
Ordinary edits keep the input format. Both versions support scan and repair.

Version 2 stores a u32 slot count at byte 32, then one bitmap byte per eight
slots. The count must be a multiple of eight from 8 to 320. Map entries are
little-endian u16 with 65535 for a hole, including in extents output.
Logical file size is capped at 81,920 bytes regardless of pool capacity.
Metadata including the capacity word is capped at 131,072 bytes. Both
readers bound counts before multiplying and require exactly the declared
pool length. All other fields follow version 1.

## Bounded reads

`batch` caps the full DATA reply, including lengths, at 262,144 bytes.
Each get reserves a zeroed frame. Only requested non-hole fragments have
copy destinations. The reader validates metadata, streams the entire pool
once on the same ReadFile, checks each free slot and every shared tail,
compares the pool checksum and requires EOF before returning any frames.
It holds one 256-byte pool buffer plus metadata, the reply and per-fragment
routing records. Use `batch stats N` to limit individual reads to 1–4096
bytes and append a final frame `read BYTES peak PAGES` with LF. The page
count covers pool input buffers only. The test changes the data predicate
for physical slot 255 in a scratch reader and requires 00 instead of 5a
at offset 65,280 with unchanged slot 254 and hole responses.

The [borrow fixture](fixtures/borrow.vva) isolates the earlier generic iterator
for sparse files. The test runs it with both a helper and local construction.
The ranges remain usable after the iterator is dropped. Mutation follows
the final use of the borrowed data.

## Ustar

`untar` reads `tree.tar` under source and writes a fresh v2 image to dest.
`tar ROOT` writes a complete archive of the named tree to stdout. Regular
files (type 0), earlier file links (1) and explicit directories (5) use
printable Tree Image paths with an optional ustar prefix.
Directory names may have one trailing slash. Parents precede children.
Export sorts by path and writes bytes only for the first name of an inode.
Sparse files expand to bytes. Import allocates those zeros as data.

The 196,608-byte archive limit includes 512-byte headers and zero padding.
Require ustar with NUL and version 00, octal sizes with eleven digits and
NUL, six checksum digits followed by NUL and space, zero-filled path fields
after the name and prefix, no extension records, and two or more complete
zero records at EOF. The sum treats its field as spaces. Ownership, modes
and timestamps are ignored. Export uses mode 0755 for directories, 0644
for files, uid, gid and timestamp zero. No paths are extracted on the host.

## Private generation updates

`update EXPECTED` followed by the same operations as `edit` works entirely
in dest. Start with a published image. Reserve `tree.lock` and `tree.next`
in this private directory. All writers must use this protocol and preserve
the lock inode. Readers open the image once under a source grant. Use a
filesystem that supports advisory flock, same-directory atomic replacement,
file sync and directory sync. The lock waits for earlier writers.

The writer locks before checking the current image and expected generation.
Stale or invalid operations leave leftovers alone. A successful preparation
discards only a regular reserved temporary file. It writes a new one,
compares its disk bytes, reopens the format, syncs the file, replaces the
image and syncs the directory before success. An `error uncertain ERRNO 0` reply
after rename or a lost reply requires reopening before deciding to retry.
A linear generation must be published or cancelled on normal exits.
The [decision fixture](fixtures/decision.vva) checks explicit cancellation
on an ordinary early return. Removing that call must give E_OBLIGATION at
10:9.

The checks insert lock waits in a scratch build to kill processes at seven
boundaries, check the visible image with the Python parser and Tree Image,
then race ordinary writers. This tests interruption under a live kernel. Power loss and lying
storage are outside the evidence.

A scratch directory sync returns errno 5 after a real rename. The reply
must report uncertainty. Reopening must show the new generation and a retry
with the original expected generation must fail as stale.

## Compaction

`compact SLOTS [SAVED ...]` keeps live and the listed saved roots in that
order. Use `update EXPECTED compact SLOTS [SAVED ...]` for private replacement.
Both advance live by one generation. Saved generations stay fixed. Request
a multiple of eight from 8 through 320 for v1 or v2 input, or through
384 for v3. Compaction promotes v1 to v2. A small pool can hold long
sparse files. The required size is the number of distinct retained physical
slots rounded up, with a minimum of eight. Pages move in old slot order.
Equal content has no effect on the mapping.

All invocations now take an explicit Threads grant, e.g. `--grant workers=2`.
The two host-free calls enumerate the occupied halves of the old pool.
Width 1 and 2 checks compare the complete output. The grant permits
scheduling, without evidence of actual overlap.

## Patch Stack

`history COUNT` reads one to four consecutive files `rev0`, `rev1` and
so on under source. Put the raw results of Patch Stack `export REV` in
those files, in the chosen order. The last becomes live, earlier ones keep
their input names. Each input advances the generation. Publication of the
whole set requires a fresh destination and an intact last member.
`tree ROOT` writes the canonical file archive for that root. Empty directories
are omitted and each link is represented as an independent file.

Headers use ASCII, one space, decimal without leading zeroes and LF.
`tree COUNT` precedes sorted, distinct `PATH SIZE` records each followed
immediately by SIZE raw bytes. The limit is 32 files and 65,536 payload bytes
per revision, with an archive cap of 73,728 bytes. Components have 1–48 ASCII
letters, digits, dots, underscores or hyphens excluding dot and dot-dot.
All versions must fit together in 320 slots. Consecutive versions of the same
path keep an inode. An unchanged logical page may share any matching earlier
page of that inode, including after a revert. The archive has no rename
identity. A new path gets a new inode even if all bytes match another path.

Stage 10 needs Git object `be886a527a8ae32853fd2597d39cd47e48259ec5` locally.
It exports Patch Stack, LICENSE and NOTICE to a temporary directory and runs
that peer unchanged with source, store, input and out grants on the selected
engine. It compares all four peer exports before and after compaction.

## File changes

`changes FROM TO` writes a change stream over the canonical tree projection.
`apply FROM` reads `changes` beside the image, verifies FROM and writes the
reconstructed tree archive. Both operate on checked images. The first line
is `changes 1 SOURCE_GENERATION SOURCE_SUM TARGET_SUM`. Sums cover the exact
canonical archives. Sorted records have `OP PATH OLD NEW` then OLD preimage
bytes and NEW result bytes. Additions (`add`) require absence, removals
(`remove`) require zero new bytes and replacements (`edit`) require a change.
All preimages are checked byte for byte. The 147,456-byte input cap includes
headers. The checksums detect accidental damage only.

## Resuming a scrub

`scrub N` holds the writer lock on dest, verifies metadata, then seeks to
the next unexamined page and reads at most N pool pages through a single
regular descriptor. Choose 1–320 pages. Replies give partial or complete,
generation, start slot, exclusive end and slot count. A partial result
makes no claim about the whole pool. Completion requires the full rolling
pool checksum and all tail and free-page checks. `scrub reset` discards
private progress. Use it after a stale or damaged cursor.

Reserve `scrub.next` and `scrub.pos`. A step syncs a new file before
replacing the cursor and syncing the directory. Each cursor stores eight
little-endian u32 words. They hold format 1, generation, checksum of the
exact header and metadata, modification time in nanoseconds (low then high
word), next slot, running FNV-1a and checksum of the first seven words.
Resume requires matching generation, metadata and modification time. Use
only cooperative writers and private storage. Earlier checked pages are
not reread, so damage there that leaves those identifiers unchanged may
escape a resumed pass.

## Keeping and exchanging revisions

These commands continue the example with two small canonical archives.
The [demo](demo.sh) also exercises upgrade, ustar, locked edits and a
comparison of the reconstructed bytes. It then restores an offline image,
writes the last byte of a sparse v3 file and repairs a damaged copy.

```sh
mkdir "$work/revisions" "$work/history" "$work/packed"
printf 'tree 1\na 3\nabc' > "$work/revisions/rev0"
printf 'tree 1\na 3\naXY' > "$work/revisions/rev1"
echo history 2 | treeimage "$work/revisions" "$work/history"
echo compact 8 rev0 | treeimage "$work/history" "$work/packed"
echo tar rev0 | treeimage "$work/packed" "$work/out" > "$work/saved.tar"
echo changes rev0 live | treeimage "$work/packed" "$work/out" > "$work/delta"
cp "$work/delta" "$work/packed/changes"
echo apply rev0 | treeimage "$work/packed" "$work/out" > "$work/replayed"
cmp "$work/revisions/rev1" "$work/replayed"
echo scrub 2 | treeimage "$work/src" "$work/packed"
echo scrub 6 | treeimage "$work/src" "$work/packed"
```

## Offline restore

Send the literal line `offline` with LF followed by one complete binary image
on stdin. This request bypasses text decoding and permits the maximum
header, metadata and pool size. Both wire readers check it before an exact
copy is published to empty dest and the directory synced. A failed directory
sync leaves publication uncertain. Start scrub afresh on the receiving side.
Stage 13 passes a Linux anonymous shmem file on a second device as stdin,
then reopens and scrubs in fresh processes. This tests transport across
filesystems and restart. The memory copy has no persistence guarantee.

## Sibling repair

`mend GENERATION SLOT` holds the dest writer lock. Supply a stable,
independently checked copy as source/tree.img. The images must agree on
the exact header, all metadata, and every byte outside one damaged,
allocated page. A partial scrub must match and the visited prefix is
rechecked. Reset first if damage precedes the cursor. All references move
together to the lowest free slot if available.
A full pool reuses the old number in a freshly staged image. The live
generation advances on publication. Use `scrub reset` after repair before
starting a new pass. Neither checksums nor a matching sibling authenticate
the sender. Use trusted copies only. Missing, stale, unrelated or damaged
witnesses cannot supply bytes from a bitmap alone.

The [generic settlement check](fixtures/settle.vva) must reject abandonment
on a validation error. A separate scratch program changes just the first
reference. A shared second root then reads `!hare` instead of `share`
even though a private repair still works.

## Comparing extents

`compare LEFT RIGHT PATH START COUNT` reads the same interval in two roots.
Each row gives byte offset, length, each side's allocation kind and byte
equality. A hole and a stored zero page compare equal as bytes.
`dense ROOT PATH` compares against the exact file `reference` in source,
reporting length and number of holes on equality. The [page family](reader.vva)
selects borrowed bytes or a borrowed range with its allocation flag.
The [lifetime fixture](fixtures/family.vva) keeps the dense reader alive
while its slices are used.

## Physical deltas

`delta` compares source/tree.img with source/next.img, checked images with
the same format and capacity and successive generations. Save stdout as
`runs` in source. `replay` checks the exact base and publishes to empty dest.
An unchanged zero page may still change ownership through the new prefix.

RUN1 contains the four magic bytes, three little-endian u32 counts for base
bytes, target prefix bytes and runs, then the entire base and target prefix
through metadata. Each run has a u32 start and exclusive end slot followed
by whole pages. Changed pages form maximal increasing intervals, including
cleared free slots. The full preimage costs space and exposes old bytes.
Transfers are buffered up to twice the image cap plus 16 and eight bytes
per pool slot. Truncation, overlaps, adjacent or unchanged runs and extra
bytes fail before publication.

## Retention

`relocate AGE [PIN ...]` prints old slot, new slot and reference count
for each retained page. `update EXPECTED retain SLOTS AGE [PIN ...]` uses
the same selection under the private writer lock. It keeps live and any
snapshot up to AGE generations behind the current image or named by a pin.
Saved roots stay in disk order. Duplicate pins, live and unknown labels
fail. A reader already holding the old image descriptor can still read a
discarded root after publication. New opens see the selected roots.

## Paired scrub

`audit pair` counts references in two disjoint root sets with concrete
host-free calls. The join checks physical identity, intersects valid tails,
checks metadata and scans through the last free page. Each occupied row
contains slot, inode, logical page, reference count and whole-page checksum.
`audit serial` counts in one pass. The test compares both modes at worker
widths 1 and 2 including a resealed cross-partition alias. Each arm returns
one bounded table. There is no worker-to-worker traffic or overlap claim.

## Paged maps

`pack3` creates 384 slots and supports files of 98,304 bytes, including
sparse files in smaller compacted pools. V3 keeps the v2 layout with a
four-byte MAP3 marker before the capacity word. Each inode's u16 map is
stored in 256-byte pages of 128 entries, padded with 65535. The count is
the number of logical entries. Empty maps take no pages. The decoder
reads one map page at a time into an owned map with at most 384 entries.
Both readers require canonical padding. The writer checks the full padded
metadata cost against 131,072 before encoding. V3 compaction preserves
the version. Older limits, 320-page scrub steps and v2 tar imports remain
unchanged.

## Refreshing writers

`guarded GENERATION` followed by edit lines takes a stable read snapshot
as source and a private store as dest. It verifies the supplied generation
and requires exact current bytes under the writer lock. After a
`refresh` refusal, take a new snapshot, re-evaluate the edit against it
and use its generation. The checker races disjoint writes, kills a refreshed
writer before rename and reopens the surviving parent before retry.

## Recovery after a lost reply

`recover` locks dest, checks the current image with both readers, removes
only a regular reserved tree.next, syncs the directory and returns the
generation. Failure to sync leaves durability uncertain. A missing or
invalid image requires a trusted restore. Even a complete temporary file
does not prove a committed update.

The separate storage model assumes a durable initial parent, file sync
covering the entire replacement before atomic rename, and directory sync
making that rename durable. Before file sync, staged bytes may be short,
missing or missing a metadata or payload region. Before directory sync
the old or new name may survive and unsynced temporary names may vanish.
The checker reopens representative states, compares the full pool and
each root, and separately injects a short write. Process kills test live
restart only. There was no physical power interruption.

## Long ustar paths

The prefix may contain up to 155 bytes and the name up to 100. The
separator is an implicit slash. Both fields must form one valid Tree
Image path. Export requires a split at a component boundary. Link targets
still have only 100 bytes. The checker compares Python tarfile and the
host `tar -tf -` listing, without extracting files to host paths.

## Resuming a revision transfer

Start with the exact base in dest. Grant a stable source with the
`runs` file. `fetch N` checks the full delta and advances a private
prefix by up to N bytes. Partial replies report saved and total lengths.
Reserve transfer.pos and transfer.next. Each step revalidates the source,
checks the previous prefix and rewrites the cumulative prefix under the
writer lock. The budget bounds new progress only. The offline protocol reads
the full source on every restart.
After completion use the normal lost-reply recovery procedure. `fetch reset`
discards progress. The checker uses the pinned peer exports for three-
and four-revision compacted images and resumes after a killed receiver.

## Resumable shrink

`shrink PAGES SLOTS [PIN ...]` works entirely in dest. It keeps live
and the named saved roots, and requires a smaller pool. The transfer
prefix contains SHR1, the exact current image, the planned metadata
and the copied pool pages. Each step rechecks and reconstructs the plan
under lock. The page budget bounds additional saved pages, with full
parent and prefix I/O each time. Resume with the same arguments except
for the page budget or cancel with `fetch reset`. Keep the transfer
names private. A generation change or different plan invalidates progress.

## Predicting reuse

`available N` reports the first N free slots in allocator order as
little-endian u16 values. Insufficient space returns a single error with
no partial list. The prediction applies only to the observed image.
Alternating copy-on-write edits and snapshot drops check the next actual
allocations and the complete free list against an independent owner map.

## Repairing a full pool

With no spare page, `mend` retains the existing slot number. The complete
replacement is still staged, checked, synced and published under lock.
Stage 26 repairs the last byte shared by two roots, refuses a same-generation
wrong sibling and corrupt witness, and checks that an already open descriptor
still sees the original bytes.

## Incremental RUN1 receive

Put an immutable RUN1 file at `incoming.runs` in the private destination.
Use `receive N` repeatedly with 1–256 bytes. The writable directory
allows a seekable regular file. A read-only source grant lacks seek.
Keep both names private and freeze the input until completion or reset.
Under the writer lock, each step reads the 16-byte header and at most
N new bytes. It compares each parent fragment before appending to
`received.runs`. The saved length is the next offset. Partial writes
resume from the actual length. On completion the receiver loads the
saved stream and current parent, validates the full delta and publishes
atomically. This final validation and installation still need whole
buffers. After a lost reply check the visible generation before removing
a stale prefix with `receive reset`. Never swap inputs mid-transfer.

## Repair during shrink

An interrupted shrink may leave a prefix for an older generation.
Keep the old reader open and use a verified sibling for `mend`. A
damaged sibling fails before replacement. Checkpoint 29 repairs slot
15 shared by live and pin, rejects the stale shrink prefix, then uses
`fetch reset` and restarts at page zero. The retired root remains
readable through its old descriptor after shrinking from 16 to 8 slots.

## Sparse page boundaries

`compare` and `dense` traverse concrete page iterators. The iterator
is built where the borrow starts. The dense projection keeps a named
source through the last comparison. Checkpoint 30 crosses a zero hole
and compares all three bytes of a short final page.

## Reference retirement

`release LABEL` forecasts slots freed by dropping a saved root. The
reply contains sorted little-endian u16 numbers. The live root cannot
be dropped. Use the ordinary edit to commit the drop. Reference counts
include an inode once per root regardless of hard links.

Checkpoint 31 exports Patch Stack at
`781f769b7be5292659579e4d8503ee23f031be58` with LICENSE and NOTICE
into private scratch. It copies [the adapter](fixtures/peer.vva) and
[the same library](references.vva) alongside its modules, compares
library bytes and runs the adapter with only stdout. Use `--stage 31`
on each engine to reproduce the peer and image cases.

## Comparing retention policies

`policies PIN AGE PIN AGE` reports the surviving roots of each
policy in order. PIN is a generation. Each row gives pin, root label
and generation. Live always survives. A saved root survives if pinned
or no older than AGE generations. A removed pin has no effect.

## Extent copy

`copy LABEL PATH N` drains a borrowed page cursor in groups of
1–8 extents. Each record has a little-endian u16 slot (65535 for
a hole), a little-endian u16 length and exactly that many bytes.
The cursor is in memory and the reply is buffered. Reads resume
between groups within one request.

## Strict relocation

`rescue GENERATION SLOT` uses the same verified source and private
destination as `mend`. It requires a spare slot. A witness from another
generation reports `witness-generation`. A full pool reports `no-spare`.
Both refusals preserve the selected inode and bytes. Use `mend` when
keeping the slot number in a new image is acceptable.

## Parallel mirror comparison

[parallel.vva](parallel.vva) reads `tree.img` and a verified `mirror`
with identical metadata. It compares the pool including free slots,
prints the first differing slot (capacity when equal) and all reference
counts. Both workers see the same table and pool. Even and odd roots
write separate count slices. Only the join formats output.

```sh
mkdir -p "$work/mirror-check"
cp "$work/v1/tree.img" "$work/mirror-check/tree.img"
cp "$work/v1/tree.img" "$work/mirror-check/mirror"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/treeimage/parallel.vva \
    --engine interpreter --grant "source=$work/mirror-check" --grant out --grant threads=2
```

Prepare both files in the source directory first. Use `--stage 35` for
both widths, damaged and clean copies and a refused overlapping write.
The checker samples Linux task IDs on its own native child. A missed
short-lived thread or serial fallback can fail this observation.

## Sealed plans

Strict repair derives the destination and ordered snapshot names and
generations from the verified sibling. Only the plan's methods can
access these fields. A different pin table reports `pins-changed`.
The locked repair still compares the other bytes and independently
checks the next free slot before rewriting references.

## Free space contract

`available` counts occupied bitmap bits and checks that the used
count fits the pool. The returned free count, computed independently
from references, must equal capacity minus used. A completely full
pool permits `available 0`. The [focused driver](fixtures/contract.vva)
runs beside the actual [capacity module](capacity.vva) in scratch.
The checker submits nine used slots in eight and changes one addition
to count a shared page twice.

## Sparse tail relocation

`reshape PATH CUT LENGTH SLOTS [LABEL ...]` shrinks live to CUT bytes,
regrows to LENGTH with zeros, and compacts into an empty destination.
CUT must fit both the input file and the new length. The old pool needs
room for a copy if a retained partial page is shared. A new generation
is published once. The selected saved roots keep their original lengths.

## Interrupted revision relocation

Checkpoint 39 builds the three- and four-revision inputs from the same
archives checked against Patch Stack in checkpoint 10. It omits two
roots during compaction, relocates a renamed file and keeps a repeated
object shared by live and rev0. A real receiver dies after stage sync
and before rename. A second writer reloads the complete transfer under
the same lock. Both exports must match before rev0 can be dropped.
The first two shared pages stay live and only the old path's slot is
reclaimed. The old descriptor remains open across both replacements.

## Group retirement

Use `release LABEL [LABEL ...]` to forecast several saved roots together.
The command borrows each distinct root, then removes its references from
one local count table. The sorted little-endian u16 list includes a slot
held by two retiring roots only when no survivor needs it. Live, unknown
and repeated labels fail the whole request. No image changes.

## Check

Use Linux with flock and memfd on a different device from the checkout,
Python with tarfile extraction filters, a system tar and Git with the
pinned peer object. The [driver](check.py) compares decoded records
and the entire physical pool
with a separate model of paths, file bytes and saved roots. It caches freshly
emitted valvalia IR under `target/treeimage` by compiler, entry path and source digest.
Ordinary commands have a 90-second test deadline. Writer and peer tests
allow 120 seconds. Under heavy host contention, set
`VALVALIA_TREEIMAGE_TIMEOUT_SCALE` to a positive integer to multiply
these deadlines (default 1). Run one engine at a time. Use `--through N` to stop at any checkpoint from 1 to 40.
Use `--stage N` for one checkpoint plus three fixed stage 1 probes
(`1.pack`, `1.get-z-255-2`, `1.range-256`). Stage 27 checks the complete
inventory and deliberately omits a refusal to test accounting.

```sh
for engine in interpreter native; do
    nice -n 19 ionice -c 3 python3 -B examples/programs/treeimage/check.py "$engine" --through 40
done
```
