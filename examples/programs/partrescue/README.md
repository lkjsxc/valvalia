# Part Rescue

Split supplied bytes into a rectangular archive with a check block per row
and column. Replace lost blocks by `?`. The receiver prints the whole file
as hex once it passes every check, or lists what is still missing.

## Run

From the project root, set `VALVALIA_COMPILER` to the valvalia executable
beside its library. The sender reads raw bytes from standard input. The
two arguments are the column count and block width in bytes.

```sh
p=examples/programs/partrescue
V=$VALVALIA_COMPILER
printf ABCD | "$V" run "$p/main.vva" --no-store --library-dir "${V%/*}/library" --engine native --entry send --grant args --grant input --grant out -- 2 1
"$V" run "$p/main.vva" --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out --grant threads=4 < "$p/fixtures/damaged.txt"
```

In [the damaged archive](fixtures/damaged.txt) only D survives. The first
round restores B and C. Both checks propose A in the next round. The
receiver accepts it once and prints `file 41424344`.

For a stall, keep the receiver open and send one or more original blocks.
The receiver can suggest a shortest list of requests with the `ask` mode.
In [this example](fixtures/ask.txt) all six blocks of ABCDEF are missing.
The first suggestion is `ask 0 0 0 1`. Pass those coordinate pairs to the
sender after the dimensions to get two supply records.

```sh
{
  cat "$p/fixtures/ask.txt"
  printf ABCDEF | "$V" run "$p/main.vva" --no-store --library-dir "${V%/*}/library" --engine native --entry send --grant args --grant input --grant out -- 3 1 0 0 0 1
} | "$V" run "$p/main.vva" --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out --grant threads=4
```

The receiver recovers D when it gets A. Its next suggestion is `ask 0 1`.
Supplying B unlocks the rest and the file is `414243444546`. The sender
validates the whole request before writing a supply. It takes up to 1,024
distinct coordinate pairs in the desired order. A bad pair is numbered
from 1 in the diagnostic.

## Text format

Use LF endings, single ASCII spaces, unsigned decimal numbers of one to
five digits and hex in either case. The receiver handles any number of
commands on one input stream. Use `-` for an empty byte string.

* `P columns width hex` packs one file, as in [pack.txt](fixtures/pack.txt).
* `G rows columns width length [mode [workers [schedule]]]` starts an
  archive. Use 1–32 columns, width 1 or 16 bytes and the fewest rows that
  fit the original length in bytes. Zero rows represent an empty file.
  At most 32 rows fit, giving a maximum of 16,384 bytes.
* `D row column hex` holds one block. Coordinates start at zero. Zero-fill
  the end of the final row. Mark a lost block with `?` in place of hex,
  including when all its bytes are padding.
* `R row hex` and `C column hex` hold the bytewise XOR of all blocks in
  that row or column. Empty columns have zero checks.
* A line with a single dot ends the archive. Every position and every
  check must occur once. They may follow the header in any order. The
  sender writes data in row order and then rows and columns by index.

The first invalid record in a complete frame gets `error record reason`,
counting the header as 1. The dot locates a missing record. Commands have
a 33,000-byte limit. Each archive line has a 96-byte limit and each
archive allows 1,089 lines before its dot. Exceeding these bounds, a read
error or a truncated frame ends the session.

## Recovery

The default mode is `restore`. Each worker keeps a count, a mask of
unknown positions and the XOR of its check with all known blocks on each
line. All lines inspect the same snapshot. One unknown makes the residual
its proposed value. With more unknowns the line waits. With none, the
residual must be zero. Complete-line errors take precedence in row then
column order. The owner next checks proposals in coordinate order. A
conflict or nonzero recovered padding cancels the entire step.

Every accepted block updates both incident lines once. A round with no
offers ends in `missing r c ...` in row order or, once every line checks
and all cells are known, `file hex` trimmed to the original length.

After `missing`, send `U row column hex` for any listed block. Try any one
first. Bad coordinates, known positions, wrong sizes, bad hex and invalid
supplied padding leave the saved state unchanged. Send another block if
needed. `Q` abandons the archive. A new archive or EOF also drops it.

In `ask` mode, [the planner](plan.vva) adds a suggestion after every
`missing` line. Each unknown is an edge between its row and column.
A forest peels by leaves. A cycle always needs at least one supplied
edge because each line on the cycle has at least two unknowns. Removing
the edges outside a spanning forest leaves the most edges that can peel,
so the suggested set has minimum size under these rules. Padding marked
unknown follows the same rule as any other block.

**Assume surviving records and supplied bytes are intact.** An identical
XOR change at four corners cancels on both axes. Erase all of ABCD and
supply `40` at (0,0). The checks admit `40434245`. With ABC and a zero
pad, the same change would make the pad 01 and is rejected. See
[the input](fixtures/resume.txt).

## Workers and diagnostics

One to four workers follow the mode, defaulting to one. Number the lines
with rows first. Worker `i` owns all line IDs congruent to `i` modulo the
count. Slots keep their line records across steps and stalls. A thread
grant is a maximum independent of the slot count.

| Schedule | Slot order and delivery |
| --- | --- |
| `parallel` (default) | Inspect and update in separate joined passes, deliver by worker index |
| `serial` | Run the same slot operations in serial loops |
| `reverse` | Reverse slots and deliver highest worker index first |
| `rotate` | Reverse slots, rotate the first reply at each join and reverse updates within parcels |

Workers leave owned batches in their slots. After the join the owner
checks the archive and round ID, source, line coverage, positions and
values against the retained lines. It requires a parcel for each worker
and exactly two updates per accepted coordinate, even if both go to the
same worker. The request, destination and bytes must match. The owner
checks all parcels before dispatch and all receipts before installation.
Only the owner performs I/O.

A future `phase` could handle the private mailboxes and ordered drain in
[join.vva](join.vva). A `Pool` could also own the slots, version requests
and return states at shutdown. This version uses only
`std::slice::par_for_each`. The application would still check line
assignment, coordinates, agreement, padding, delivery and the final
clean round. The tested library has no `std::task`.

Diagnostic modes can reveal block bytes and are intended for testing.

| Mode | Output |
| --- | --- |
| `list` | Canonical archive after structural checks |
| `scan` | One round of `offer R row r c hex` or `offer C column r c hex` and any complete-line error |
| `step` | One snapshot plus accepted `put r c hex` records |
| `trace` | Every round, including the final round with no offers |
| `audit` | Trace plus `counts installed retired discarded` per round |
| `stop` | Stop after gathering one snapshot and count all discarded offers |
| `stale`, `foreign`, `omit` | Damage a request ID, source or coverage mask after the join |
| `repeat`, `redirect`, `alter` | Duplicate an offer, change its coordinate or change its bytes when one exists |
| `retry` | Refuse duplicate, stale, missing, altered and misdirected updates, then retry the full step |

Two consecutive completed `retry` archives can replay the previous last
update against a new archive. A good offer pair installs one block and
retires one. Failure discards all offers, even those for unrelated cells.
The owner converts each proposal to a linear boxed array. Explicit returns
in each match arm discharge the token. The checker enforces consumption
on normal return. The program checks the correspondence to proposals,
counts, coordinates and byte values.

## Checks

Run the cumulative suite on Linux with Python 3, rustc and the same
compiler and library. The interpreter run can take several minutes.
Temporary sources, IR and executables live under `target/`.

```sh
mkdir -p target
python3 -B "$p/check.py" interpreter --through 13
python3 -B "$p/check.py" native --through 13
rustc --edition=2021 -O "$p/witness.rs" -o target/comparison
target/comparison < "$p/fixtures/pack.txt"
sed '1s/$/ trace 4/' "$p/fixtures/damaged.txt" | target/comparison keep
```

[Python](oracle.py) counts ones at each bit and rescans the grid after
every step. [Enumeration](exhaustive.py) tries all 64 originals and all
64 loss masks of a 2×3 binary grid. It checks every recovered value
against every possible original. There are 3,456 unique cases and 640
stalls. A scratch mutation discards both matching offers. The intact
control must still pass and the damaged ABCD fixture must stall at
`missing 0 0` instead of returning the file.

[The schedule tests](parallel.py) inspect fresh valvalia IR for paired
calls and compare each trace with serial execution and the oracle at
thread grants 1, 2 and 4. They sample `/proc/PID/task` on repeated native
runs. A sample can miss short-lived threads. For a smaller run append
`--section matrix --threads 2` or `--section exhaustive --start 0 --stop 4`
to a stage 13 check. The range covers original indices, excluding the end.

### Timing

The separate `timed` entry takes a clock. Each archive runs twice, first
rebuilding lines each round, then retaining lines. Times are monotonic
nanoseconds from initial line setup to a decision, excluding frame
parsing and hex formatting. The `work` fields count bytes XORed into
line checks, proposals, installed cells, rounds including the last
inspection and logical message bytes. Each integer field costs 8 bytes
and each block costs 16. Per slot, inspection uses 16 for the request and
40 for the reply, plus 32 per offer and 8 per error. Each retained update
round uses 24 per parcel, 48 per line update and 32 per receipt. The Rust
comparison reports the same logical traffic. These counts exclude vector
and allocator metadata. The small inputs in the following commands also
work with the 16×16 workloads generated by [speed.py](speed.py).

```sh
"$V" run "$p/main.vva" --no-store --library-dir "${V%/*}/library" --engine interpreter --entry timed --grant clock --grant input --grant out --grant threads=1 < "$p/fixtures/damaged.txt"
target/comparison timed < "$p/fixtures/damaged.txt"
target/comparison keep < "$p/fixtures/damaged.txt"
```

Rust accepts well-formed pack, restore and trace inputs. Its default is a
fresh scan. `keep` updates retained line records and uses scoped Rust
threads for multiple workers. Python independently rescans every round.

### Ownership controls

[The controls](twins/) each return 42. [Six edits](mistakes.py) duplicate
a writable check region, grow a live input, consume an offer twice, skip
consumption on disagreement, reuse a moved batch and lend one mutable
line to both workers. Each refusal is checked by diagnostic and source line.
Rust runs the same controls with ordinary structs in place of linear ones.
It rejects five edits and allows the offer to drop on disagreement.
