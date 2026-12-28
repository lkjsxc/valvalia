# Leaf Store

Leaf Store orders byte strings lexicographically. Keys have up to 23 bytes
and values up to 24. Write each as pairs of lowercase hexadecimal digits,
or a single dash for zero bytes. Commands arrive on standard input, one per
line. A put replaces an existing value and prints nothing. A get prints the
value or `?` for absence. A scan includes its lower bound and excludes its
upper bound. Use `*` in the upper position for no upper bound. Each row has
a key and value separated by one space. A single dot ends the scan.

From the repository root, set VALVALIA_COMPILER to the valvalia executable.

```sh
mkdir -p target/leaf-demo
printf 'put 00 61\nput 0000 -\nget 00\nscan - *\n' |
  "$VALVALIA_COMPILER" run examples/programs/leafstore/main.vva --engine native --grant input --grant out --grant work=target/leaf-demo
printf 'get 00\nscan - *\n' |
  "$VALVALIA_COMPILER" run examples/programs/leafstore/main.vva --engine interpreter --entry small --grant input --grant out --grant work=target/leaf-demo
for engine in interpreter native; do
  python3 -B examples/programs/leafstore/check.py "$engine" --through 13
done
```

Each invocation on the initially empty demo directory prints

```text
61
00 61
0000 -
.
```

Page zero is reserved. A branch
points to each child by its exact minimum key. Descent takes the greatest
minimum at or below the search key, defaulting to the first child. A split
divides ten slots equally and propagates the new right minimum up the path.
Leaves also link forward so scans need one descent. Input and output are
buffered in memory. The test uses a fixed random seed and computes the
entire response independently with a Python dictionary and sorted keys.

`delete KEY` silently removes a key if present. When a child drops below
five entries, it takes a spare from its neighbor or merges with it. A root
left with one child yields its place to that child. The test starts with
`audit` to check the structure after every subsequent command. This walks
the entire tree, checks occupancy, ordering, separators, equal leaf depth,
forward links and reachable pages, and stops on the first invariant failure.
The cumulative test adds a random drain, both directions of borrowing and
mixed writes and deletes to the original workload.

## Page image

`image` writes the entire image on one line in hexadecimal. `reload` replaces
the tree with one decoded from those bytes in memory (memory entry only), checking its structure
before use. Both commands need enough memory for a complete copy.

Page numbers are zero-based, each 512 bytes. All multi-byte integers use
little-endian order. The first page begins with ASCII `LEAF0001`, then the
root number, total page count, last applied transaction and head of the
free list as four u32 values. A node stores a one-byte
tag (1 leaf, 2 interior), a one-byte entry count and a u32 next-leaf number
at offset 4. Zero ends the chain. Free pages have tag zero and use the same
link offset for the next free page.

Slots start at offset 16 with stride 49. Each stores a one-byte key length,
23 key bytes, a one-byte value length and 24 value bytes. Unused space is
zero. Interior values are four-byte child numbers. At most nine entries
persist, leaving a temporary tenth slot during splits. Borrowed leaf and
interior views read the same frame format without allocating keys.

Each page, including the header and free pages, ends with a little-endian
u32 checksum at offset 508. Compute FNV-1a with the same constants as
the journal over the little-endian u32 page number followed by the first
508 bytes. This covers padding and binds a page to its physical position.

The test constructs a complete four-page image independently, including
padding, a split at a prefix key, both child numbers, and a value shortened
to zero. It compares the bytes before and after reloading and checks all
lookups and a scan. The random workload reloads after insertion and again
after deletion and reinsertion.


## Files and cache

Give the program a dedicated directory. The default entry uses 16 frames.
Use `--entry small` with the same grants for four frames. The `memory`
entry takes only `--grant input --grant out` and keeps the tree for one
invocation. All entries use the same search, split, balance and audit code.

The disk entries lock the stable file `lock` exclusively and keep the lock
through directory sync. Each invocation checks and copies `tree` to a private
working image named `tree.next`, or initializes a new image when `tree` is
absent. The holder discards any previous working image first. The working
file allows indexed writes, including eviction of dirty frames. Closing a
successful session flushes the frames, writes page zero, syncs the file,
renames it to `tree` and syncs the directory before returning output.
A failure before rename leaves the old data file in place. The journal
can already contain committed changes. After rename, a failed directory
sync leaves publication of the new tree uncertain. An error prints
`error NUMBER OPERATION PAGE` and ends the session. Only cooperating users of this lock
in a trusted directory are supported.

The clock hand skips pinned frames and clears a recent bit on first visit.
For two-page mutations, pinning the first frame protects it during the
second lookup. Once both are resident, splitting the frame slice gives
disjoint mutable views. Pins are released after use and also on a failed
second lookup. Single-page views borrow the cache exclusively. The
`evicted` diagnostic requires both an eviction and a dirty write-back.
A file has at most 4,294,967,295 pages including the header. An audit uses
a visited bit or flag per page and a bounded stack of separator keys.
Opening and publishing take linear file I/O and space for a second image.

The check emits fresh valvalia IR under `target/` and uses the requested
engine for every invocation. It compares the same mutations and scans in
memory and at both cache widths, verifies dirty eviction and identical
files, then opens each file in another invocation for all gets and scans.

## Borrowed ranges

`select FROM TO MINIMUM LIMIT` prints up to LIMIT keys whose values occupy
at least MINIMUM bytes. Both numbers are decimal. Bounds and the closing
dot follow `scan`. For example, `select - * 1 10` lists the first ten keys
with nonempty values.

`Tree::range` returns an iterator over borrowed key and value slices. It
locates both ends before yielding the first row. The selection predicate
captures the minimum in a boxed closure held by a record. The caller
filters, takes the requested count, maps rows to keys, then uses the
borrowed keys after the iterator has been consumed.

In memory the cursor follows links in the original tree. A mutable cache
refill cannot coexist with references to rows in a frame it could evict.
The disk cursor therefore saves the leaves between the bounds in a stable
buffer owned by the tree. The live frame pool stays at four or sixteen
frames. The extra buffer can grow to 512 bytes per leaf in the largest
selection, even with a small limit. The next disk range reuses that space.
For `scan` on disk, the caller finishes one leaf before requesting another.
That path requires no extra leaf buffer. Both commands buffer text output.

## Transactions and write-ahead log

Each disk `put` or `delete` commits separately. Use `batch NAME` to commit
multiple changes together. NAME must be a single regular filename under
the work grant, separate from `tree`, `tree.next`, `lock` and `wal`. The
file must contain at least one change. Blank lines are ignored. Validation
of the entire file precedes logging. A later failure in another command
does not roll back any previous commit.

```sh
mkdir -p target/leaf-batch
printf 'put 01 61\nput 02 62\ndelete 01\n' > target/leaf-batch/changes
printf 'batch changes\nscan - *\n' |
  "$VALVALIA_COMPILER" run examples/programs/leafstore/main.vva --engine native --grant work=target/leaf-batch --grant input --grant out
```

On a fresh directory the scan prints `02 62` followed by the dot line.
The memory entry does not open files or assign transaction numbers.

A record in `wal` contains two little-endian u32 fields (total record
length and transaction number), four bytes (tag, key length, value length,
zero), key and value bytes, then a little-endian FNV-1a 32-bit checksum
of all preceding bytes in that record. The offset basis is 2166136261 and
the multiplier is 16777619. Tag 1 puts a value. Tag 2 deletes a key with
zero value length. Tag 3 commits the group. Its two four-byte payloads are
the change count and the FNV-1a checksum of the concatenated change records
including their checksums. Transactions start at one. The maximum number
of transactions and the maximum changes per batch are each 4,294,967,295.

The writer syncs the journal directory entry before use, appends all
changes, syncs the log, appends the marker and syncs again. Only then does
it apply changes to the working tree. A failed marker write or sync can
leave a complete marker, so reopen to discover the outcome. The stop model
allows any prefix of the last append and assumes earlier synced bytes
survive. It assumes a local filesystem honoring sync and atomic rename.

On open the store validates records and group checksums, applies complete
groups newer than the tree header in serial order, and truncates an
incomplete tail to the last commit boundary before appending. A checksum
mismatch in a complete record stops recovery with error 74. These checks
detect accidental damage and do not authenticate files. Log bytes and
the current batch are read into memory. Committed log records remain until
an explicit checkpoint.

## Checkpoints and page reuse

On disk, `checkpoint` publishes the working image including the last
applied transaction, syncs the directory, truncates the journal to zero
and syncs it. The lock remains held while the next working copy opens.
A stop before publication leaves the journal available for replay. A
stop after publication can leave an old journal, whose transaction
numbers allow recovery to skip previously applied groups.

On a merge or root collapse the detached page is cleared and linked to
the head of the free list. Allocation consumes that list before extending
the file. The tree file retains its high-water size. An audit requires
each page after the header to appear exactly once in either the tree or
the free list.

The test fills and drains a three-level tree three times across sessions.
All six images must contain 15 pages. Each drain leaves the header, a
single leaf and 13 linked free pages. The checker also exercises replay
before and after publication, invalid free links and the first append
after truncation within a session.

## Simulated stops

The `faults` entry takes only standard input and output. Its in-memory
`Storage` implementation checks the order of data, barriers and markers
and can fail an append after retaining a prefix. The entry calls the same
commit and recovery functions as the file-backed store. It discards the
writer and reopens an empty tree using only the surviving journal bytes.

```sh
"$VALVALIA_COMPILER" run examples/programs/leafstore/main.vva --engine interpreter \
  --entry faults --grant input --grant out < examples/programs/leafstore/fixtures/stopped.txt
```

The first line chooses `stop N` (keep N complete records), `tear N` (omit
the last byte of record N, numbered from one), or `matrix` (every stop
and tear). Each following group of one or more changes ends with a
`commit` line. Both changes and markers count as records. A single case
prints a full scan. Matrix cases prefix the scan with the mode, N, byte
length, committed byte length and recovered transaction number.

The [fixture](fixtures/stopped.txt) stops after the first two of three
puts. Its only output is the dot line. The checker builds a scratch copy
of the program that also applies pending changes at end of log. It runs
the identical fixture and comparator and requires a successful process
whose only extra rows are `61 31` and `62 32`.

The cumulative check also generates 60 changes in 20 transactions.
It compares all 81 stops and 80 torn writes against an independent
commit history, including complete contents, order and both byte
lengths. This models interrupted appends. It does not simulate a
filesystem losing previously synced data.

## Typed commands

Prefix a `put`, `delete`, `get` or `scan` with `as bytes`, `as text` or
`as record`. These are three interpretations of the same byte store.
Choose one per directory. There is no type tag or namespace in a key.
The ordinary byte commands can inspect the encoded rows. A typed read
fails with error 74 if it cannot decode one of the requested fields.

| Codec | Key | Value |
| --- | --- | --- |
| `bytes` | Hexadecimal or `-` | Hexadecimal or `-` |
| `text` | UTF-8 prefixed by `@` | UTF-8 prefixed by `@` |
| `record` | Unsigned decimal u64 | `quantity,cents,label` |

Only the command syntax uses the `@` prefix. An empty string is `@`,
a literal star is `@*` and the unbounded scan endpoint is still `*`.
Text and labels use `%hh` with lowercase hexadecimal digits for each
UTF-8 byte of whitespace, control characters and percent signs. For
example, `as text put @a%20b @100%25` stores `a b` and `100%`. Ordering
uses the stored bytes without normalization. The size limits apply after
decoding escapes.

A record key occupies eight big-endian bytes to preserve numeric order.
The first two value fields are decimal u32 numbers, each stored in four
little-endian bytes. The remaining zero to sixteen bytes are the UTF-8
label. Only the first two commas separate fields.

```sh
printf '%s\n' 'as record put 256 12,350,black%20tea' 'as record put 2 8,125,milk' 'as record scan 0 *' |
  "$VALVALIA_COMPILER" run examples/programs/leafstore/main.vva --engine native --entry memory --grant input --grant out
```

```text
2 8,125,milk
256 12,350,black%20tea
.
```

The generic `Store` prepares byte changes for the usual commit path.
Its `Decoded` iterator borrows the codec and the page cursor and decodes
one owned pair per step. Typed disk scans therefore have the same leaf
buffer cost as `select`. The checker compares the journal against an
independent encoder, then reopens at a different cache width to compare
typed ranges and raw rows. It also checks overflows, invalid UTF-8,
malformed records and rejected writes.

## Verification and errors

`verify` checks the entire tree and free list, then prints `ok` on
success. On disk it also flushes the working copy and reads it back
outside the cache to check its length and every page checksum. The
ordinary disk open checks every page before the tree is used, so a
damaged file can fail before the first command executes. In memory
`verify` checks structure alone. The `reload` command additionally
checks the serialized bytes.

An error discards buffered replies. The first field after `error` is
a numeric code, the second identifies the operation and the last gives
a zero-based page number or `-` when no page applies. For example,
`error 74 checksum 0` identifies a damaged header. A structural error
reports the page or link target at which the walk detected a violation.
File errors outside page operations use `io` and preserve the host code.

The checker changes one byte per trial in a five-page image. The trials
cover the header, a value, free space, an interior child number and a
stored checksum. Each error must identify the correct page and leave
the damaged file and journal unchanged. Other trials exchange pages,
truncate the image and reapply a valid checksum over a broken leaf link.
The last case exercises the independent structural walk.

## Timing the tree

The cumulative check runs a separate in-memory workload of 100,000
sequential puts, 100,000 random successful gets and a full ordered scan.
It uses a clock grant for monotonic nanoseconds. The timed operations
include generating keys and collecting output bytes. They exclude the
final structural audit, hexadecimal formatting, process startup and file
I/O. The correctness workloads still audit after each change. This speed
run audits once after timing so the cost of a full walk after every put
does not dominate the measurement.

To run just this workload with a different positive u32 count, pass the
count on standard input. Pick a size that leaves room for all pages and
the output buffers. The two raw result buffers use 12 bytes per row in
total, and the hexadecimal output requires another 24 bytes per row.

```sh
printf '100000\n' |
  "$VALVALIA_COMPILER" run examples/programs/leafstore/main.vva --engine native --entry measure --grant input --grant out --grant clock > target/leaf-times.txt
head -n 1 target/leaf-times.txt
"$VALVALIA_COMPILER" run examples/programs/leafstore/fixtures/route.vva --engine native --grant clock --grant out
```

The first line gives elapsed nanoseconds for puts, gets and the scan.
The next two lines contain the concatenated get values and scanned key
and value pairs. Keys are big-endian u32 numbers starting at zero.
Values are the low 32 bits of the key times 2654435761, little-endian.
Each get advances a u32 state from seed 1731 by multiplying by 1664525
and adding 1013904223 modulo 2³². The key is that state modulo the count.
Python compares both lines in full. The [routing probe](fixtures/route.vva)
isolates one branch lookup per random key and prints the sum of child
indices followed by elapsed nanoseconds.

A session remembers the rightmost leaf ID after visiting it on a put.
An insertion strictly above its maximum can append directly when there
is room. All other cases use the regular descent. A split transfers the
hint to the new right leaf, and a delete clears it before any page can
be retired. The audit checks the hint against the final leaf. Interior
search starts at child zero and finds the greatest matching minimum in
one binary search.

## Borrow checks

Stage 12 adds [five checks](fixtures/loans.vva) to a temporary copy of
the cache module so the tests can use its private pin operations.
The passing entry uses a fresh work directory, output and two permitted
threads. It reads a pinned leaf before unpinning, consumes a cursor before
dropping its store, finishes one frame edit before the next, and reads a
value before overwriting it. Two parallel writers use disjoint halves of
the cache's frame array.

The harness reverses each of the first four pairs separately and then
tries giving both writers the same mutable slice. Each variant must fail
with E_BORROW at the conflicting operation and identify the expected
shared or exclusive loan and its holder. A parse error, a trap or a
different refusal fails the test.

## Four readers and one writer

Use the `snapshots` entry with one `batch NAME` per line. It runs the
same recovery and takes the same exclusive file lock as the ordinary
disk entry. It prints four full scans of the recovered generation, then
four for each new committed generation. Each starts with `reader N SERIAL`
for N from 0 through 3 and ends with a dot. Empty input gives four scans.

```sh
mkdir -p target/leaf-readers
printf 'put 01 61\nput 02 62\n' > target/leaf-readers/add
printf 'delete 01\nput 02 63\n' > target/leaf-readers/edit
printf 'batch add\nbatch edit\n' |
  "$VALVALIA_COMPILER" run examples/programs/leafstore/main.vva --engine native --entry snapshots --grant work=target/leaf-readers --grant input --grant out --grant threads=8
```

The coordinator loads the recovered pages through a four-frame cache.
All four readers share a single immutable tree. While they scan it, the
writer copies those pages and applies one batch to its own copy, checking
the tree after every change. The lock stays held across the join, the
journal commit and the final image replacement. Only a successful journal
commit advances the snapshot for the next round. On error, earlier commits
can still be recovered even if the whole session's output was discarded.

The [parallel calls](../../../docs/language.md#paired-calls) share ordinary
page data. The file handles stay with the coordinator. Each fork divides
the native thread budget between its arms, so a width of eight gives the
reader arm four slots. The writer uses just one. The interpreter runs
the same calls in order. Native execution can fall back to serial calls.
This entry needs memory for two whole generations during updates and
for all buffered output. Use the ordinary disk entry for bounded page
residency.

Stage 13 holds the lock externally and checks that a blocked writer leaves
an incomplete log alone. It then compares every scan with the dictionary
for that precise commit, including an empty tree between deletion and
refill, and compares the published bytes with an ordinary replay from the
log alone. For a separate native scheduling observation on Linux, run

```sh
python3 -B examples/programs/leafstore/observe.py
```

This builds a temporary executable and samples its task count through
`/proc`. The observation requires five simultaneous tasks and 100 matching
scans. It can miss a brief overlap on a busy host. The cumulative
correctness check has no scheduling or timing threshold.
