# Defect Scan

From the repository root set VALVALIA_COMPILER to the absolute path of valvalia
with its library alongside. Put rustc and Python 3 on PATH.

```sh
V=$VALVALIA_COMPILER
"$V" run examples/programs/defectscan/main.vva --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out < examples/programs/defectscan/fixtures/bad.in
for engine in interpreter native; do
    python3 -B examples/programs/defectscan/check.py "$engine" --through 12
done
```

Send decimal width 1..4096 and up to a billion rows of dots and hashes.
Terminate each line with LF. Send `end` after the last row of each roll.
Append ` runs` to the width for runs alone. A runs reply gives the zero-based row and half-open column intervals.
Append ` 4` (default) or ` 8` for streaming components.
After the rule use `-` or one to three ascending cut columns separated by commas.
The owner resolves vertical overlaps, then horizontal contacts and diagonals across cuts.
Append `trace` after the layout for a line per installed run with row, strip,
local number, left, right, first row and first column before the ordinary reply.
Eight neighbours connect corners without sharing sides.
Groups list key row and column, pixel area, top, left, exclusive bottom and right, and exposed unit sides.
After a good row, newly closed groups in key order precede `row Y COUNT`.
At end the remaining groups precede `end COUNT AREA PERIMETER` for the entire roll.
With `stats`, the cost line gives tested pairs, connected pairs, logical batch
bytes, logical reply bytes, largest combined row of messages and most live
groups. Each field occupies eight bytes in this accounting. A batch has nine
header fields plus two per run and three per local contact. A reply has three
plus four per assignment. The representation counts no vector capacity,
allocator overhead or transport traffic. Workers and owner share an address
space. Tests include every candidate overlap considered by the sweep and
one horizontal edge pair per cut, plus both diagonal pairs under rule 8.

With `4 stats` or `8 stats` a peaks line before the end reply counts
two rows of runs, forest nodes and combined forest plus result summary slots.
For width W the counts are at most 2W, 2W and 4W. These exclude spare capacity.
Every current run receives a dense group number before the old links disappear.
The balance line gives runs, successful unions, emitted groups and abandoned
live groups. Each pending summary is linear between rows. The indexed forest
uses ordinary optional records and verifies that every slot is drained.
Errors terminate the stream with the zero-based row, column and reason.
The 80-byte header has its own column numbers at row zero.

## How a row advances

1. Each nonempty strip finds maximal half-open runs in its columns. A worker
   keeps the runs and sends the owner a batch of spans, local contacts and
   edge labels. An old label is a group number. A new one is local to its
   strip and row. A spanning run can supply both edge labels.
2. The owner adds one node per new run to a forest containing one node per
   old group. Every run of length n starts with area n and perimeter 2n+2.
   Union by size chooses a storage location. The earlier key chooses the
   public name, even when its strip no longer contains any of the group.
3. In a strip, overlap of consecutive rows removes twice the overlapping
   length. At a cut two new edge pixels remove two sides. Each diagonal can
   join components under rule 8 and removes zero sides. These are all possible
   neighbouring pairs apart from adjacent pixels within one run, whose sides
   were accounted for at creation.
4. Walk the new labels in strip and run order. Number each newly encountered
   root once. Its summary survives, even if several old groups reached it.
   Every other remaining root closes because a future row can reach the past
   only through the current row. The end marker closes the remaining roots.
5. Check the row, strip, local number and target group on every assignment.
   Reject late, missing or repeated messages before modifying any inbox.
   Return one assignment per local run. The trace reads installed labels
   after delivery. It reports the earliest pixel known at this moment, so a
   later bridge may change the key without changing a previous reply.

The Rust comparison accepts valid rolls. Scoped workers label each strip,
and a column table supplies neighbours to the owner. The cumulative checks
compare the installed keys and closed groups against the Python pixel walk.

```sh
mkdir -p target
rustc --edition=2021 -O examples/programs/defectscan/scoped.rs -o target/scoped
target/scoped < examples/programs/defectscan/fixtures/square.in
```

The executable keeps no previous input rows. The Python reference walks each
whole test roll, counts each exposed side and computes closure from the last
occupied row. For key traces it repeats the walk on each prefix. The square
fixture also runs against a scratch version that forgets to remove shared
sides at a redundant horizontal union. Both the group and final perimeter
must change from 8 to 10 while every other byte stays fixed.

## Measurements

[The workloads](speed.py) have 64 columns and 96 rows under rule 4.
They use a solid roll, a checkerboard and single-column scratches four
columns apart with solid bridges in rows 28, 62 and 94. The two layouts
are one full-width worker and four serial workers cut at columns 16, 32
and 48. A separate stats run checks every counter with [Python](metrics.py).
Use `check.py ENGINE --through 11` to repeat.

The timer covers a process from launch through output capture. The native
and Rust images are already built. The interpreter loads fresh checked IR.
These are single runs on a shared machine. The checkerboard closes 32
groups per row. The [small reproduction](fixtures/reduced.vva) emits just
the 3,072 group lines with a separate format and write per line. The program
now builds one reply per row in a reusable buffer, skips sorting groups
already in key order and excludes corners from the four-neighbour sweep.

One devmain run with compiler af337a960 and Rust 1.97.0 gave these wall
times in milliseconds. Rust used the serial strip path next to the native
run. The ratio is interpreter time divided by native time.

| Pattern | Strips | Interpreter | Native | Rust | Ratio |
|---|---:|---:|---:|---:|---:|
| solid | 1 | 1419.375 | 0.579 | 1.040 | 2451.4 |
| solid | 4 | 2240.749 | 1.703 | 0.729 | 1315.8 |
| checker | 1 | 12358.963 | 1.389 | 1.441 | 8897.7 |
| checker | 4 | 12155.585 | 2.494 | 1.668 | 4873.9 |
| scratches | 1 | 3796.483 | 0.808 | 0.850 | 4698.6 |
| scratches | 4 | 4487.292 | 0.802 | 0.767 | 5595.1 |

## Ownership controls

[Six edits](mistakes.py) alter passing fixtures that return 6. Both engines
must reject the altered source at the checked site, before producing output.
The Rust comparison uses scoped threads for the paired call and ordinary
non-Copy values in place of linear tokens.

| Mistake | valvalia | Rust |
|---|---|---|
| Give both edge loans the same run | E_BORROW | E0499 |
| Grow the vector under an edge loan | E_BORROW | E0499 |
| Emit a group again after consuming it | E_MOVE | E0382 |
| Leave a live summary on the error exit | E_OBLIGATION | Drop allowed |
| Install a moved mapping a second time | E_MOVE | E0382 |
| Lend the same strip to both workers | E_BORROW | E0499 |

The compiler accepts two optional mutable loans as a tuple from
`split_at_mut`. It refused a returned array of these loans and consecutive
back then front yields from a custom mutable iterator. It also refused
moving a pair of linear tokens whole on one branch and by fields on the
other. Both branches in [the merge](ownership.vva) now transfer the fields.
