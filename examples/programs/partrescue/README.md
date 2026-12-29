# Part Rescue

From the project root with `VALVALIA_COMPILER` pointing at a valvalia executable
beside its library, run the sample or the cumulative checks.

```sh
p=examples/programs/partrescue
V=$VALVALIA_COMPILER
"$V" run "$p/main.vva" --no-store --library-dir "${V%/*}/library" --engine native --grant input --grant out < "$p/fixtures/pack.txt"
python3 -B "$p/check.py" interpreter --through 12
python3 -B "$p/check.py" native --through 12
rustc --edition=2021 -O "$p/witness.rs" -o target/comparison
target/comparison < "$p/fixtures/pack.txt"
```

Send one LF-terminated `P columns width hex` per file. Use `-` for empty bytes.
The reply starts with `G rows columns width length`, then `D row column hex`
for each block in row order, then the bytewise XOR checks `R row hex` and
`C column hex` in increasing order, then a line with a dot. Coordinates start at zero.
Use 1–32 columns and width 1 or 16 bytes. At most 32 rows fit, so 16,384
bytes is the largest file. The final row is zero-filled. Supply decimal numbers
of one to five digits, ASCII spaces and hex in either case. Lines over 33,000
bytes end the session. The Rust witness expects valid commands.

Send an archive with an optional `list` after its header fields to read it
back in canonical order. Replace lost data by `?`, even for padding. Every
position and check must occur once, in any order. The first invalid record
gets `error record reason`, counting the header as 1. The dot locates a
missing record. Archive lines have a 96-byte limit and a frame has at most
1,089 lines before its dot. Exceeding these limits ends the input session.

Header suffix `scan` traces one snapshot. Each `offer R row r c hex`
or `offer C column r c hex` comes from a line with exactly one unknown.
A complete line whose residual is nonzero reports `bad R row` or
`bad C column`. Rows take priority over columns.

Suffix `step` checks that snapshot and prints one `put r c hex` per
accepted cell in row order. A complete-line error, conflicting offers
or nonzero padding cancels the entire step.

Without a suffix, read and restore the archive. Every accepted block updates
the two incident counts and XOR residuals once. Each round starts after
the whole previous step is installed. When no line can propose a block,
the program prints `missing r c ...` in row order or, only after all lines
check and every position is known, `file hex` with padding removed.
Use `trace` to see all offers and installations, including the final round
without offers. Diagnostic modes reveal block bytes. They are for testing.

After `missing`, send `U row column hex` for any listed block. Try any
one first. A bad coordinate, size, hex or supplied padding leaves the
current round unchanged. Send another block if still stalled. `Q`
abandons the session. A new archive or EOF also drops it.

Assume surviving records and supplied bytes are intact. In a 2×2
rectangle a common XOR change to all four corners cancels on both axes.
For example, erase all of `ABCD` and supply `40` at (0,0). The checks
admit `40434245`. With `ABC` and a zero pad, that change would make the
pad 01 and is rejected. See [the input](fixtures/resume.txt).

Suffix `audit` adds `counts installed retired discarded` per round.
A good pair installs one and retires one. Failure discards all offers,
even those for unrelated coordinates. The owner converts each proposed
block to a linear boxed array. Explicit returns in each match arm
discharge the token. The checker enforces consumption on normal return.
It does not infer which cell owns that value, or whether two copies
agree. The program checks those facts and compares the counts.

An optional worker count from 1 to 4 follows the mode (`restore` is
the default mode). Number the lines with rows first. Worker `i` owns
all line IDs congruent to `i` modulo the count. Workers retain separate
line records across requests, including while stalled. A request names
the archive and round. Each installation sends one update for each
incident line, even if the same worker owns both.

The owner validates every parcel before dispatch. It requires one parcel
per worker, both axes exactly once per accepted coordinate, matching
request, destination and bytes, and no prior installation. `retry`
rehearses duplicate, stale, missing, altered and misdirected messages before
resending the complete step. Two adjacent completed `retry` archives can
also replay the last update of the first against the second. No other
mode keeps an old update. A fresh round must confirm each line complete
and clean before a file can leave the owner.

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
"$V" run "$p/main.vva" --no-store --library-dir "${V%/*}/library" --engine interpreter --entry timed --grant clock --grant input --grant out < "$p/fixtures/damaged.txt"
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
