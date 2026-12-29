# Clone Scan

Find every maximal pair of token runs that agrees up to a one-to-one
renaming of identifiers. Inspect the two source spans to check a finding.
Two renamed runs can have very different effects. There is no parser,
scope analysis or claim of semantic equivalence.

## Run

From the repository root, point `VALVALIA_COMPILER` at a valvalia compiler
with the matching `library` beside it. This example uses the scoped task
surface at revision `68b1964e6`. The program reads a framed stream from
standard input. This command writes a single request from two files.

```sh
P=examples/programs/clonescan
V="$VALVALIA_COMPILER"
mkdir -p target/clonescan
python3 - "$P/fixtures/left.txt" "$P/fixtures/right.txt" 3 >target/clonescan/request <<'PY'
from pathlib import Path
from struct import pack
import sys
def frame(b):
    return pack("<I", len(b)) + b
a, b, n = sys.argv[1:]
sys.stdout.buffer.write(frame(pack("<BI", 7, int(n)) +
                              frame(Path(a).read_bytes()) + frame(Path(b).read_bytes())))
PY
"$V" run "$P/main.vva" --no-store --library-dir "${V%/*}/library" \
    --engine native --grant input --grant out <target/clonescan/request
```

```text
match 0 3 0 3 0 5 0 5 3 a=x b=y
complete 1
.
```

### Input

A word is an unsigned 32-bit little-endian integer. A frame is a word
giving a byte length followed by exactly that many bytes. Concatenate
request frames without separators. The body of each request holds
a one-byte mode number, the positive minimum in tokens as a word,
a left source frame, a right source frame and any mode-specific suffix.
Lengths exclude their own four bytes. The final LF in each example file
is part of the input.

Both files must be ASCII. A maximal name starts with an ASCII letter or
underscore and can continue with those or digits. `let`, `if` and
`return` are keywords. A maximal run of digits is one number.
Each character in `()+-*=,;{}` is one token. Spaces, tabs, CR, LF and
comments beginning with adjacent `//` through the next CR, LF or EOF
are skipped. Other bytes outside a comment fail at their original offsets.

### Evidence

Each row begins with `match`, followed by nine decimal fields and then
the list of `left=right` spellings in order of first use. Identical names
are included. All intervals are zero-based and exclude their upper bound.

| Fields | Meaning |
| --- | --- |
| 1–2 | Left token range |
| 3–4 | Right token range |
| 5–6 | Left byte range, first token start through last token end |
| 7–8 | Right byte range |
| 9 | Number of tokens on each side |

Within one alignment fixed tokens must agree literally, including leading
zeros. The mapping resets at each start pair. No kept match can grow by one
token on either end under the whole mapping, even by adding a fresh pair.
Overlaps and matches at other alignments remain. Rows sort by left start
then right start. A successful search ends with `complete COUNT`. Empty
sources yield `complete 0`. Each response ends with a dot on its own line.

`error REASON DOMAIN POSITION` replaces the entire reply on refusal.
For `left`, `right`, `request`, `report`, `batch`, `proposal`, `session`
and `plan`, positions are byte offsets in the named data. A report row
error points at its start. A truncated outer frame ends the batch.
`error exhausted work N` means the search did not finish. Other resource
domains report counts. Slot, row, hit and audit errors describe failed
internal consistency checks.

### Operations

Use mode 7 for an indexed report. Only diagnostic and session modes need
a suffix. A plan consists of three words giving 1–4 slots, layout (0 for
consecutive blocks, 1 for interleaved starts) and positive per-slot work
per pass. A group suffix adds an order word (0 for forward, 1 for reverse)
to a plan. A budget, where allowed, is an optional word limiting total
search work. The CLI never reads file paths, the environment or a clock.

| Mode | Suffix | Reply |
| --- | --- | --- |
| 1 | none | File byte counts and minimum before lexing |
| 2 | none | Side, byte start, end, kind and spelling for each token |
| 3 | Two start words | Accept and mappings, or first conflicting offset and both absolute token positions, for exactly the requested length |
| 4 | Budget | Unindexed positions as left start, right start and length |
| 5 | none | Unindexed evidence |
| 15 | Raw evidence including final LF, excluding the dot | Check each row against both files, then compare with the complete unindexed search |
| 6, 16 | none | Indexed name table, with ordinary codes or all codes forced to zero |
| 26 | none | Each left window, its sum and right bucket in order |
| 7 | none | Indexed previous-occurrence search |
| 17 | none | Check all spans up to length three against the table and count all, valid and left-maximal spans |
| 8 | Plan | Resumable serial slots |
| 9 | Plan and budget | Serial pages, totals and evidence |
| 10 | Plan then session commands | Revision and retry log |
| 20, 30 | Group then session commands | Parallel or serial retries of whole groups |
| 13, 23 | Group and budget | Parallel or serial coverage totals and evidence |
| 33, 43 | Group and budget | Also list every finished candidate and its compatible prefix, with counts of locally checked hits and bindings |
| 53, 63 | Group and budget | Parallel or serial page log before the coverage totals |

Mode 10 accepts a sequence of single ASCII command bytes. `H` holds one
owned page from the first unfinished slot. `A` proposes it for acceptance
and can be repeated after a lost acknowledgement. `S` prints work, closed
pairs, pending pairs and hits. `F` runs to completion and prints the report.
`L` or `R` followed by a file frame replaces one side. `M` followed by a
word sets the minimum. Each edit discards hits and cursors. The right index
is reused exactly when right revision and minimum still agree. A retained
reply carries left revision, right revision, minimum, generation, slot and
pass. The generation prevents an old reply becoming current after changing
the minimum twice.

Modes 20 and 30 apply the same commands to rounds. `H` saves every
producer's reply after joining. `A` checks all their tags against live
slot state before committing any, even when delivery is reversed. A
group receipt lists the event, `group`, both file revisions, minimum,
generation, common pass and slot count. `F` includes coverage totals.
For example, `HAAS` retries the first delivery and shows the same
committed work as `HAS`. Holding a group across an edit tests stale
delivery without retaining a borrow of the old file.

## Bounds and progress

A batch is capped at 2 MiB before processing. Each source can contain
16,384 bytes and 1,024 tokens. Per search, the limits are 65,536 candidate
pairs, 500,000 work units and 65,536 reply bytes before the final dot.
A session has at most 64 commands. Mode 17 allows 40 tokens per side.
Diagnostics, index construction, optional proof checks and formatting
have their own finite input bounds outside the search work counter.

The direct searches charge one unit per candidate and token comparison,
plus each bucket lookup for indexed searches. A resumable cursor charges
one unit each for looking up a row, opening a candidate, comparing a token
and closing a candidate. Closing includes at most one predecessor comparison.
An empty bucket and a collision both cost work. The cursor never copies a
file. Previous and next distances clipped to the current run capture
the name history needed to extend in either direction.

A page prints slot, pass, work, number closed, hits, phase, left row,
bucket ordinal, right start, successful prefix length and comparisons.
All earlier assigned rows and earlier entries in the current bucket are
finished. Compare and close both mean the pair is pending. Ended slots
can have zero work. The serial total gives work, closed pairs, comparisons,
resumptions and peak simultaneous pending cursors at page boundaries.
Coverage gives left windows, closed pairs, token comparisons and work.
The owner checks each right offset against its ordered bucket and accounts
for each pass using the two cursor positions before merging any final output.

## Scoped execution

Use `--grant threads=N` on the main command for N of 1, 2 or 4. The grant
limits concurrent execution. A slot is a persistent logical partition,
independent of which OS thread runs it. Two slots use `std::task::spawn`
and join once, even for an empty group. Three and four use disjoint records
with `std::slice::par_for_each`. Both files and the index are read-only.
A job can construct a borrowed table and verify it locally. Only positions,
counts and owned batches survive. The owner checks all identities, delivers
in the selected order after joining, sorts hits only after completion and
performs all I/O.

In a two-slot trace over `a+b` and `x+y` with minimum three, layout one
and budget three, slot zero first returns no hits and a one-token prefix.
Its next page contains the match. An eventual stream API would have to
send an empty page for the first result. Returning `None` there would
retire the producer too soon. A phase could gather messages per producer in
input order. A pool could reject old replies, but such rejection would
leave worker mutations in place. This program commits proposed state only
after acceptance. It would still need both file revisions and the minimum
to validate a page. These comparisons describe possible APIs. Only the
scoped and slice calls are used here.

## Reproduce

Run one engine at a time from the repository root. Python 3.10 or later
and rustc on PATH are required. Inputs, expected text, IR and scratch
copies go under `target/clonescan`.

```sh
P=examples/programs/clonescan
python3 -B "$P/check.py" interpreter --through 13
python3 -B "$P/check.py" native --through 13
```

`--through N` runs the cumulative fixtures through N. At 11 the harness
also runs the [clock entry](profile.vva) with `--grant clock`, compares
[the Rust model](model.rs) and prints timings after checking every report
and counter. The interval covers index and link preparation, matching and
rendering, excluding compilation, I/O and lexing. Modes 11, 21 and 31 of
that entry are all pairs, indexed table and indexed distances with a
single slot and eight units per pass. The four workloads are in
[the tab-separated fixture](fixtures/speed.tsv). These are single samples
on small inputs. At 12 each ownership case is checked both ways. At 13
the harness inspects emitted IR, checks serial and grouped results at three
grants and samples Linux task counts on repeated native runs.

Run the additional comparisons separately. The 3,200-case batch can be
slow under the interpreter.

```sh
for engine in interpreter native; do
    python3 -B "$P/check.py" "$engine" --through 4 --mutation
    python3 -B "$P/check.py" "$engine" --through 5 --exhaustive
    python3 -B "$P/check.py" "$engine" --through 7 --alphabet
done
rustc --edition 2021 -O "$P/model.rs" -o target/clonescan/model
```

The Rust program takes the same framed valid inputs for mode 5 and the
three profile modes. Mode 5 uses scoped workers and two dictionaries per
comparison. The Python oracle enumerates all equal-length intervals and
checks every pair of name positions for equal repetition on both sides.
It removes candidates with a one-token extension before deriving evidence.
The alphabet check packs every triple over `a`, `b` and `+` into a single
walk and compares every span pair up to length three. The mutation check
edits only a scratch copy, removes the reverse guard, and requires the
exact extra `a + b` / `x + x` finding before any evidence checker runs.
