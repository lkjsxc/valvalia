# Run store

An offline metadata snapshot fits in one binary image. The program can load
that image, answer a batch of queries and write another image. The caller
owns the files. This example makes no claim about durability, concurrent
access, devices or recovery after a power failure.

## Demo

From the repository root, set `VALVALIA_COMPILER` to a built valvalia binary.
The [first batch](fixtures/partial.txt) writes `k=old`, deletes it in a later
run and writes `z=other` in a third. It compacts the two newest runs.
The [second batch](fixtures/reopen.txt) reads the saved bytes.

```sh
set -e
d=examples/programs/runstore
mkdir -p target/runstore
"$VALVALIA_COMPILER" run "$d/main.vva" --engine interpreter \
  --grant files="$d/fixtures" --grant input --grant out --grant err --grant status \
  < "$d/fixtures/partial.txt" > target/runstore/partial.bin
"$VALVALIA_COMPILER" run "$d/main.vva" --engine native \
  --grant files=target/runstore --grant input --grant out --grant err --grant status \
  < "$d/fixtures/reopen.txt" > target/runstore/reopened.bin
cmp target/runstore/partial.bin target/runstore/reopened.bin
```

Both query streams on stderr should be identical. The first dot ends the
empty lookup of `k`. The range contains only `z=other`.

```text
.
7a 6f74686572
.
```

## Batch protocol

Stdin is UTF-8, at most 160 KiB. Start with `new` or `open PATH`. The path is
one whitespace-free token beneath the read-only `files` grant. Then supply
up to 256 commands, one per line. Fields use ASCII whitespace. Encode keys
and values as pairs of hex digits. Keys contain 1–32 ASCII bytes, including
control bytes. Values contain 0–256 arbitrary bytes. A single `-` encodes
the empty value.

| Command | Effect |
| --- | --- |
| `put KEY VALUE` | Replace any previous update for KEY in memory. |
| `delete KEY` | Place a deletion marker, even if the key is absent. |
| `get KEY` | Search memory then runs from newest to oldest. Stop at the first match, including a deletion. |
| `range LOW HIGH` | Emit visible keys in byte order with LOW ≤ key < HIGH. |
| `flush` | Freeze a nonempty buffer as the newest run. Empty flushes do nothing. |
| `compact I J` | Flush, then replace runs [I,J) with their newest record per key. Number runs from zero, oldest first, after the flush. Use single digits with 0 ≤ I < J ≤ run count. |
| `save` | Flush and encode a snapshot. At batch end stdout contains the last successful save, or no bytes if none succeeded. |

Each get or range returns zero or more lowercase `KEY VALUE` lines on stderr
followed by a line containing `.`. Empty values still use `-`. A malformed
batch, failed read or corrupt image sets exit status 2 and suppresses stdout.
An image error reports `image BYTE FAULT` with a zero-based byte position
(EOF for a short payload). Validation finishes before the first query.

Recoverable command errors go to stderr and processing continues. An invalid
run interval reports `interval` after flushing. A ninth immutable run would
report `capacity` and leave the entire buffer queryable. This also blocks
compact and save until the batch ends. Compact before filling the last slot
if more writes need to be saved. An image exceeding 128 KiB also reports
`capacity`. Its flushed runs remain available for compaction and retry.

## Image version 1

All integers are unsigned little-endian. Offsets are absolute byte positions.
There is no padding, unused space or trailing data.

| Bytes | Contents |
| --- | --- |
| 0–3 | ASCII `RSTR` |
| 4–5 | version 1 |
| 6–7 | run count N, 0–8 |
| 8–11 | exact image length in bytes |
| 12 onward | N pairs of u32 run offset and u32 record count, oldest first |
| Each run | One u32 offset for every record in index order, then the records in the same order |
| Each record | u8 tag, u8 key length, u16 value length, key bytes, value bytes |

Every run has at least one record. Keys increase strictly within each run.
Tag 0 stores a value. Tag 1 marks a deletion and requires a zero value
length. The [reader](reader.vva) checks each offset against a running cursor
and bounds each field before lending slices of the immutable image.
The [writer](image.vva) uses `std::antivalue::Draft` to reserve the length
and run offsets. A normal return must settle all the holes. An oversized
image gives them up and cannot finish. Ordinary integer fields in Rust or C
carry no such normal-return obligation.

[Merge](merge.vva) advances every equal key together and selects the newest
source. [Compaction](compact.vva) retains deletions whenever I is positive.
Only a merge starting at the oldest run can safely forget them. If that
leaves no records, the interval disappears. The compiler's hole checks
cannot establish this visibility rule.

## Verification

Run these in order. The native pass reads the interpreter's saved image
from `target/runstore/interpreter.bin`.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/runstore/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/runstore/check.py native
```

The [harness](check.py) computes query answers with a dictionary and checks
each image with Python's `struct`. It corrupts copies of the demo image,
exercises the exact image limit and a failed save followed by compaction,
and checks two scratch edits. An unsettled length must fail compilation
with `E_OBLIGATION`. Dropping every deletion during partial compaction must
compile and expose `k=old` in both queries, before and after reopening.
