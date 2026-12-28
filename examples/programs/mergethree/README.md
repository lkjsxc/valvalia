# Merge Three

Compute two shortest line edit scripts against a common base. Merge disjoint
edits, report competing replacements and retain a byte map for every result.
Run from the repository root with VALVALIA_COMPILER pointing at valvalia.
The program reads stdin and writes stdout. The optional threads grant controls
parallelism. Both diff workers share the immutable base line table. The join
always assigns the results to left, then right.

```sh
echo 'L 610d0a62' | "$VALVALIA_COMPILER" run examples/programs/mergethree/main.vva --engine interpreter --grant input --grant out
printf '@m 1 1 1\nabc' | "$VALVALIA_COMPILER" run examples/programs/mergethree/main.vva --engine native --grant input --grant out --grant threads=2
```

## Input and operations

Send one LF-delimited request per line, with fields separated by single spaces. Encode each
source as hexadecimal or a dash for empty. L takes one source and returns the
line count and half-open byte spans with C (CRLF), L (LF) or U (unterminated),
then the exact bytes in hex. Each source is limited to 1 MiB and 2048 lines.
Empty request lines are ignored. The last hex request can end at EOF.
A bad field produces an error line and processing continues.

To pass raw files, prefix the operation with @ and replace each source
by its byte count in decimal. Follow the header LF with the exact file
contents in order, with no separators. This works for all operations except
V. A bad header, truncated frame, read error or oversized record ends the
batch. The truncated diagnostic gives the zero-based source index and
number of bytes received for it. The next header may immediately follow an
unterminated source. For example, with three existing files in the current
directory, run the following from the repository root.

```sh
{
    printf '@m %d %d %d\n' "$(wc -c < base)" "$(wc -c < left)" "$(wc -c < right)"
    cat base left right
} | "$VALVALIA_COMPILER" run examples/programs/mergethree/main.vva --engine native --grant input --grant out --grant threads=2
```

The input reader buffers one record at a time and reads in 8192-byte
chunks. [limits.vva](limits.vva) derives the record ceiling from the largest
V request. The runtime still needs space for both traces, the sources, the
decoded output, escaped text and tables. Exhaustion can trap before a result.

D BASE SIDE returns the shortest count of line insertions and deletions.

S BASE SIDE returns the cost and script (= keep, - delete, + insert, . empty).
At each diagonal choose the edit reaching the largest base coordinate before
extending the equal run. Insertion wins equal endpoints. Thus a repeated line
already matched in the initial equal run stays matched.

H BASE SIDE reports maximal non-keep runs as base and side half-open line
ranges followed by the replacement bytes in hexadecimal.

M BASE LEFT RIGHT returns the conflict count, merged hex (dash for empty)
and K, L or R regions (unchanged, left, right). Each gives half-open line
spans for base, left and right in order.

Touching replacements are disjoint. Insertions at the start of a replacement
come before it, those at the end come after. Thus a gap between two edits
remains available. An insertion strictly inside a replacement overlaps it.

C is an overlapping component. Its ranges include any intervening unchanged
lines. It carries =left/base/right hex slices. M uses base bytes for conflicts.

Two insertions at one gap overlap, even though neither consumes a line.
If both sides of a component have identical bytes, A records agreement
and emits one copy. Otherwise the component remains a conflict.
Add `--mutation` to check.py for the focused same-gap negative control.

Lowercase b, l, r and m take the same three sources. They resolve conflicts
to base, left, right or diff3 markers respectively. Clean edits are always
retained. Each answer gives the operation, conflict count, final ending
(empty, lf, crlf or open), then a double-quoted byte string. Quote and
backslash are escaped, LF/CR/tab become \n, \r, \t and other nonprintable
or non-ASCII bytes use \xhh. No terminator is added to source bytes.

Marked conflicts use LF-terminated lines <<<<<<< LEFT, ||||||| BASE,
the separator ======= and >>>>>>> RIGHT in that order, with left, base and right between
them. If a marker would start in the middle of a line, insert an LF first.
The decoded result is limited to 4 MiB.

## Provenance and verification

Each lowercase response continues after the quoted output with two tables
delimited by spaces and vertical bars. Parse the quote first or split from
the right on the last two occurrences of space followed by a vertical bar.

* The region table uses the M line ranges without the hex suffix.
* Each piece has the form REGION:SOURCE:START-END. REGION is the zero-based
  region index. START-END is a half-open byte range in the decoded output.
  B, L and R copy the corresponding region span. A uses L. The four marker
  lines have codes <, |, = and >. N identifies an inserted LF. A deletion
  retains its empty output range.

For example, a clean one-byte result is

    m 0 open "a" | K:0-1:0-1:0-1 | 0:B:0-1

V BASE LEFT RIGHT followed by a space and a complete lowercase response
recomputes the alignment and verifies the tables and decoded result. It
reports region count, piece count and byte count or the first failure.
Locations are zero-based. Syntax, number, escape, limit and reversed refer
to receipt byte offsets. Base, left, right, kind and region refer to region
indices. Origin, source, offset, length and piece refer to piece indices.
Byte refers to a decoded offset. Decimal fields have at most seven digits.

## Paired scripts

T BASE LEFT RIGHT emits T, the left cost and steps, the right cost and
steps, then the complete m response. V also accepts this form. It checks
the paths against each pair of sources, recomputes shortest cost and
checks the tie choice before accepting the marked result. Script errors
give the side and a reason. Header errors locate a byte in the trace,
step errors locate a zero-based operation, and short paths identify the
first unconsumed line. Cost errors give the replayed edit count and
nonminimal paths report the optimum.

## Cost and timings

Myers stores the previous diagonal row for D. Reconstruction saves earlier
rows too, at most (base lines + 1) times (side lines + 1) coordinates.
After 16 edits the search counts equal lines at identical offsets. Keeping
just those lines is feasible, so an optimal script cannot use more insertions
or deletions than that alignment. Clipping leaves all optimal ties available.
Time is O((N+M)(D+1)) line comparisons plus parsing and output. Long equal
prefixes within individual lines can make a comparison expensive.

Add `--part speed` to time freshly emitted IR against Rust for 500 mostly
equal lines, 100 repeated lines, 60 alternating conflicts and two reductions.
One wall time per input includes IR loading and engine startup.

## Ownership controls

Each source in fixtures/ownership is shared with Rust. The _ok twin keeps
the base alive, moves growth before the edit, serializes cursor reborrows,
lends a fragment to the consumer or stores a longer-lived marker. The check
compares refusals by code and checks valvalia locations before running twins.

## Reproduce

Use Python 3.10 or later and rustc with edition 2021 support on PATH.
The Rust witness uses rectangular dynamic programming, computes connected
components of an overlap graph and reconstructs every result from the
source spans and generated markers. Python checks shortest cost by longest
common subsequence and replays scripts in both directions. All temporary
outputs go under target.

```sh
p=examples/programs/mergethree
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 13
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 13
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 13 --mutation
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 13 --mutation
nice -n 19 ionice -c 3 python3 -B "$p/observe.py"
```

For shorter jobs append `--part NAME` to either cumulative check. At stage
13 the complete set is pairs, regions, speed, ownership, input and threads.
The threads batch uses 100 seeded triples and their side swaps. observe.py
is a separate Linux check. It samples /proc for simultaneous tasks in one
freshly built native image and can miss very short overlaps. Engine parity
alone cannot establish simultaneous execution.
