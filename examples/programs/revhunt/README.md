# Revision Hunt

One UTF-8 request per line on standard input. Write revisions in topological
order as NAME or NAME:PARENT,PARENT, then a pipe and a semicolon-separated
script. Names are 1–24 ASCII letters, digits, underscores, hyphens or dots.
Use 2–32 revisions with up to 12 parents each. Only the first has no parent,
only the last has no child. IDs start at zero. The graph command prints IDs
and direct parents. Errors identify a revision position or a command number
(starting at one). Requests allow 16 KiB, 96 commands and 256 KiB of output.

From the repository root with VALVALIA_COMPILER pointing at the binary beside library/

```sh
p=examples/programs/revhunt
echo 'R A:R B:R T:B,A | graph' | "$VALVALIA_COMPILER" run "$p/main.vva" --no-store --library-dir "${VALVALIA_COMPILER%/*}/library" --engine interpreter --grant input --grant out
python3 -B "$p/check.py" interpreter --through 12
python3 -B "$p/check.py" native --through 12
```

The check also builds the independent witness with rustc and saves input and
expected and actual answers under target/revhunt.

The causes command prints every possible introduction with a route to the
tip. At each step back it chooses the smallest parent ID reachable from the
cause. Failure propagates through either parent.

Use pass NAME, fail NAME or skip NAME for an untested interior revision.
A skip closes only that test. Each state command reports the run, evidence
version, possible causes and ordered answers with the causes each excluded.

The singles command lists useful tests in ID order. Each entry gives the
largest group, sum of squared sizes and [pass|fail] groups in cause order.

The rank command scores singles and every distinct pair of useful tests.
Pair buckets are pass/pass, pass/fail, fail/pass, fail/fail. Smaller worst
case wins, then smaller sum of squares, fewer tests, then lower IDs.

Use plan 1 or plan 2 to limit the test budget. The recommendation gives the
top two scores when available and the successive winners in visit order,
singles before pairs. With no useful test it identifies a sole cause or
reports why each interior test cannot help.

Use issue 1 or issue 2 to open a set of tickets, pending to list them and
reply RUN TICKET NAME OUTCOME to return one answer. Numeric fields use
1–9 decimal digits. While a set is open, plans are provisional and manual
reports and new issues are refused. A refused reply leaves its ticket open.

For repeated searches on a history, play BUDGET first TAPE starts an independent
run. Supply one letter per interior revision in ID order (p pass, f fail,
s skip). Use last instead of first for reversed replies. Every step shows
[live causes] followed by the winner, then the answer used. A question mark
means there is a ticket outstanding and the following advice is provisional.

A restart cancels all pending tickets, clears evidence and increments the
run number on the same graph. Ticket serials start again at one. Run numbers
are scoped to one script.

round S B distributes singles and then pairs by position modulo S (1–4
slots), with budget B. The positions include every interior test, even
after closure. The owner retains groups between compatible rounds and checks
the proposals against a fresh scan before committing. Each slot reports its
index, useful choices examined and two best group-size vectors when present.
The audit command dumps all retained group masks, with bit i for cause i.

hold S B computes one batch without installing it. Use deliver ok to check
the delayed result. It is stale after a restart or any accepted answer,
even when the same choices would still win. The first matching reply for a
pending test remains valid after its partner reports. The script can exercise
rejection with deliver missing, slot, version, count, group or size. These
alter the last proposal only. Retry with round to use the last accepted state.

cost shows the most recently accepted round's cause placements, scores,
retained mask bytes and modeled reply bytes. Each reply has eight 64-bit
header words, six per examined choice and nine per leader. Four masks
(32 bytes) per choice stay available for reuse. These counts exclude
collection metadata and allocation overhead. Updating intersects masks
without placing individual causes again.

The speed entry additionally takes --grant clock. For each shape it
compares four rounds on one serial slot with budget two. The evidence
sequence is empty, pass A, pass B, skip C. Each measured interval covers
worker scoring, including the local top two. The owner checks the result
outside the interval. check.py compares all rows before reporting the median
sum of four intervals over three runs. Timings exclude compilation. Rust
uses parent walks and retains explicit groups. Visits count new cause
placements, excluding pruning, eligibility tests and validation.

The optional --part core runs the transcripts, mutation and timings.
--part ownership runs the six mistakes and twins independently. For the
two job cases the Rust test supplies a scoped worker and a single-use
wrapper for its completed answer. Each failure must name the expected
operation and location. The default includes both checks.
