# Cagesum

Each LF-delimited stdin record describes one killer Sudoku. The last LF is
optional. The program reads the batch into memory. Use single ASCII spaces
between fields, decimal numbers of one to nine digits, and no extra whitespace.

```text
4 100000 ................ 10:0,1,2,3 10:4,5,6,7 10:8,9,10,11 10:12,13,14,15
```

The fields are width (4 or 9), node limit, row-major grid and one or more
cages. A dot leaves a cell open. Givens are digits 1 through the width.
A cage specifies its target followed by a colon and comma-separated zero-based
row-major cell indices. Cages partition the grid and may have any shape.
Each cage has at least one cell and at most as many cells as the grid is
wide. Its digits must be distinct and sum to its target.
Targets range from 1 through 10 or 45 respectively. A target inside this
range may still be impossible for the specified cells.

Each output line is `error` for malformed input or a class, the number of
nodes entered and zero or more completed grids. Errors are local to a record.
A well-formed contradiction gives `none`. A complete search with one
solution gives `unique` and its grid. Two solutions give `multiple` and both
grids in discovery order. On the example above the record is

```text
multiple 21 1234341221434321 1234341223414123
```

## Search and uniqueness

Rows, columns and square boxes use digit masks. Each cage starts with every
distinct digit set of the required size and sum. After placing a digit, take
the union of all sets containing the digits now placed in that cage, then
remove those digits. Intersect with the unused row, column and box digits.
Every completion must survive these tests. At a full grid each cage matches
one of its sets exactly and each Sudoku unit is a permutation.

Apply givens in row-major order without charging nodes. A rejected given
ends the search at zero. Otherwise count every entered state once, including
the root, dead ends and complete grids. Scan empty cells in row-major order,
retaining the first minimum candidate count and stopping at the first count
of zero or one. Try digits in ascending order. Undo the masks and cell
on every return. Branches partition the possible completions by the digit
at the chosen cell. Thus after one solution, exhausting the remaining
branches proves uniqueness. A second solution ends the search immediately.

If another node would exceed the limit, return `exhausted` with any grid
already found. For example, limit 20 on the example gives
`exhausted 20 1234341221434321`. No conclusion about uniqueness follows.

## A unique 9×9 puzzle

[unique.txt](unique.txt) retains four givens from seed 73002. Run
`target/cagesum/native < examples/programs/cagesum/unique.txt` after building.
The solution, in row-major order, is

```text
unique 166 367521948251498367948637251896375124124986735735214896683752419572149683419863572
```

At 165 nodes the solver already has this grid but still has an alternative
to check. At node 166 the cage `15:70,79` needs either 6 and 9 or 7 and 8.
In this branch the last row already contains 9, 8 and 6, and the eighth
column contains 7. Cell 79 has no candidate. This closes the last branch.
The driver checks both limits and the independent cage-first search also
finds exactly one grid.

## Reproduce

From the repository root with `VALVALIA_COMPILER` set to the released
executable and its matching library alongside it, use a fresh output directory.
Run each build separately, in order.

```sh
P=examples/programs/cagesum
B=target/cagesum
V=$VALVALIA_COMPILER
L=${V%/*}/library
mkdir -p "$B"
"$V" check "$P/main.vva" --no-store --library-dir "$L"
"$V" build "$P/main.vva" --grant input --grant out --no-store --library-dir "$L" -o "$B/native"
rustc --edition=2021 -O "$P/reference.rs" -o "$B/reference"
"$V" ir "$P/main.vva" --no-store --library-dir "$L" -o "$B/solver.vvair"
python3 -B "$P/check.py" "$B"
```

The source check is silent on success. The driver requires clean stderr and exit status
for each run. It compares both engines byte for byte. A separate Python
stack of grid snapshots replays the order and node counts. Rust ignores
the node budget and searches by cage in descending digit order. Compare
unique grids exactly and normalize multiple solutions to the count class
after checking distinctness. The Rust verifier checks all returned grids
directly against the puzzle. A second Rust mode checks each reported class and
grid, including a refusal for a changed given or a changed class. The snapshot
search checks the node counts and unfinished work. The driver also tests a
bad grid.

The 4×4 families enumerate all 125 blank-or-digit assignments in three
positions and all 100 pairs of in-range targets in two cages. The 9×9
generator permutes a solved grid and grows adjacent cages with distinct
digits. The driver prints seeds, batch digests, counts and same-host
medians. Execution includes process startup and, for the interpreter,
loading and checking serialized IR. Compilation is separate.

## Replay catalog

Run `python3 -B examples/programs/cagesum/catalog.py` to write the 309 ordered
JSON lines. Each includes the input, batch and one-based index, parsed width and
limit (null on unreadable fields), class, node count and SHA-256 of each ASCII
witness without a separator. The script checks the catalog and stream digests.
Pass `ordinary` or `budget` to obtain the original stdin bytes. The 279 ordinary
records end with LF. The last of the 30 work-limited records has no final LF.
Keep the embedded carriage return in the last malformed ordinary case.

Run each stream on all three routes, cutting after at most 32 records per
process. The driver checks for unexpected files in a fresh working directory,
stderr, status, framing, class, witness and ordering differences. Only the
two standard streams are granted to the solver. Timed runs alternate route
order and use identical inputs after one warmup.

## Additional evidence

See [record formats](RECORDS.md) for completed-grid validation. After the
same builds above, run `python3 -B "$P/regress.py" "$B" 2` to repeat the
60 classifier controls and check all 1,670 validation records.

Use step `3` for all width-four and width-nine unused masks and the 100
seeded undo sequences. Each step from `6` onward reruns all preceding
suites in full, including the classifier catalog and its changed-given test.

Step `4` replays the catalog, ordered traces and three changed preconditions.
Step `5` compares completed classes with the unbounded Rust search and tries
missing siblings, changed contradictions, truncation and false claims.

The supplemental step `6` controls bind 20 new 9×9 proofs to their puzzles.
They swap proofs twice, retaining the wrong header and then rewriting it.

Step `6` produces 120 records and checks them, 120 single-byte alterations,
26 limit, binding and coverage cases and five framing checks on all three
routes.

Step `7` compares 100 small and 32 large seeded sources, checks each
complete grid again with `V` and rejects malformed geometry. For example,
`printf 'G\t4\t0\t8\n' | "$B/native"` prints a source with proof limit 8.

Step `8` reconstructs all 1,484 trials on 32 small and 12 large boards,
checks refusal and exhaustion separately and repeats each final proof.
The test also enumerates all 288 completed 4×4 grids. For seed 97001
each zero-credit trial has just one possible grid, while the two trials
left open with one credit have multiple grids. In both cases the journal
keeps the clue until a complete proof permits its removal.
Run `printf 'J\t4\t97001\t8\n' | "$B/native"` to see a journal. Send one
journal request per process to bound the batch size. The comparison
driver allows 900 seconds per journal process, including interpreter
startup and all trials for one board.

Step `9` checks the [two hand audits](RECORDS.md#two-hand-audits), the
required witness pairs, bounded unknowns and 14 report changes. Try
`printf 'M\t8\t%s\n' "$(cat "$P/unique.txt")" | "$B/native"`.

## Streaming packs

Use [pack.py](pack.py) with the same build directory. Run in a fresh
directory for the seed and pack files, with `P` and `B` pointing to the
source and build directories. An example from the repository root follows.

```sh
D=$(mktemp -d)
printf '4\t98021\t8\n' > "$D/seeds"
python3 -B "$P/pack.py" "$B" native create "$D/seeds" "$D/pack"
printf '9\t98001\t3\n' >> "$D/seeds"
python3 -B "$P/pack.py" "$B" native resume "$D/seeds" "$D/pack"
python3 -B "$P/pack.py" "$B" rust replay "$D/seeds" "$D/pack"
```

The library exposes `transfer(command, seeds, pack, mode, timeout=900)`
for binary streams. Start at offset zero with a readable, seekable pack
and grant write access for create and resume. Use `--timeout` on the
command line to set the per-command allowance in seconds. Time is reported
separately for generation including removals, solving, verification and
replay. See [pack format](RECORDS.md#puzzle-packs) for limits and recovery.

Run `python3 -B "$P/regress.py" "$B" 10` for all stages, including the
309 original cases and a pack of 20 new 9×9 and two 4×4 boards. The
driver compares clean and resumed bytes and replays the complete
pack read-only. It reconstructs all 1,652 trial decisions, validates
their witnesses and checks damaged journals. Every large proof is also
tested on the next puzzle with its original header and a rewritten one.
The driver reports phase timings, proof sizes and memory. The suite
runs one board at a time for journal and pack operations.
