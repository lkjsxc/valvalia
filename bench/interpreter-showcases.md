# Interpreter timing on three showcase programs

The input programs are on independent branches. Pin each source tree before
emitting IR so an algorithm change cannot count as an interpreter improvement.
For the December 29 run the baseline was `cfe8a5c943ddfdee1553a053c79067694bc9a4a8`.
Its verified compiler produced the candidate from source with the same library,
`--runtime-source library/runtime.vva --inline-limit 64 --stack-bytes 4294967296`
and `--no-store`. Both ran on the same shared Ryzen 9 9955HX host.

Use a clean worktree with each program commit available, a baseline compiler in
`$A` and the candidate in `$B`. Each compiler has its own matching adjacent
`library`. Prepare the three inputs once.

```sh
mkdir -p target/input
git archive 336ffa244e1de94c586eb3f03e12214fbb7a9881 examples/programs/logmerge | tar xf - -C target
git archive 01ee593d9a4a1b2fb581fa00136fc64c0660a03b examples/programs/rollbackduel | tar xf - -C target
git archive eb0c2c90b5991d52b0e273600c309212fdfd2c27 examples/programs/patchcover | tar xf - -C target
for program in logmerge rollbackduel patchcover; do
    src=main
    if [ "$program" = patchcover ]; then src=bench; fi
    "$A" ir "target/examples/programs/$program/$src.vva" --no-store \
        --library-dir "$(dirname "$A")/library" -o "target/input/$program.vvair"
    for engine in native interpreter; do
        VALVALIA_COMPILER="$B" python3 -B "target/examples/programs/$program/check.py" \
            "$engine" --through 10
    done
done
```

Run the [paired timing harness](interpreter-showcases.py).

```sh
python3 -B bench/interpreter-showcases.py "$A" "$B"
```

For each IR file use the candidate's `build` command once to obtain the native
output oracle. Run each input with the two compilers in AB, BA, AB order.
Invoke `run FILE --engine interpreter` in a fresh process with input on stdin.
Both commands use `--no-store --library-dir DIR --grant input --grant out`,
switching `input` to `clock` for Patch Cover. Leave the thread count at its
default. Include loading, checking and collecting stdout in each elapsed time.
Sum the three-sample medians across the inputs of each program. The separate
intervals inside Patch Cover overlap that program's elapsed time.

- Log Merge uses the eight cases from `speed.py`'s `workloads(80)` with four
  jobs. Compare the full published rows, counters and peaks with native
  execution and the publication oracle. The stalled K=1 sort here performs
  55,180 comparisons. An earlier program that sorted unconditionally performed
  274,000 comparisons on this input.
- Rollback Duel uses `bench MODE SCHEDULE\n` for all six pairs returned by
  `timings.py`'s `trials()`. Check all output against `expected` and native.
- Patch Cover runs the four series in `bench.vva` once per process with empty
  stdin. Compare all 64 weighted sums with `speed.py`'s `answers()` and native.
  Remove just the final clock measurement from each line before comparing.

## Combined result

The direct comparison used the December 29 baseline and the compiler
containing all seven changes. Each compiler ran the 15 inputs three times
on the same shared host. All process medians fell and every output matched
the program oracle and the native control for its input. The combined
result fell short of the 5× goal.

| Program | Inputs | Baseline s | All changes s | Speedup |
| --- | ---: | ---: | ---: | ---: |
| Log Merge | 8 | 97.435 | 50.551 | 1.927× |
| Rollback Duel | 6 | 20.434 | 11.309 | 1.807× |
| Patch Cover | 1 | 10.050 | 5.607 | 1.793× |
| Total | 15 | 127.920 | 67.467 | 1.896× |

Totals use unrounded medians. Patch Cover's shared update interval fell
from 2.249 to 1.235 s (1.821×). The smallest process speedup was 1.358×
for saved wrong delivery, the largest 2.103× for stalled K=1 heap.
Each incremental comparison below used a separate run on the shared host.

After all changes, dispatch still accounted for 9.3–12.7% self time
across the three profiled inputs. Cell and type lookups together took
12.8–13.9% self time. Resolving places took 9.5–13.3% inclusive. Checking
loans took 15.9% inclusive on Patch Cover and copying general values took
14.5% inclusive on Rollback Duel. Inclusive shares overlap.

## Frame dispatch

Sampling the independent interpreter at 1 ms on the stalled K=1 sort, full
history with immediate delivery and all four Patch Cover series gave 19,024,
6,430 and 10,003 CPU samples. Dispatch took 15.3%, 16.0% and 14.1% self time.
Fetching and cloning instructions took another 5.4%, 5.7% and 4.8% inclusive.
With a borrowed instruction and a frame retained between work boundaries,
dispatch fell to 10.8%, 11.0% and 9.8% self time. These profiles exclude the
CLI. The elapsed times below use the ordinary unprofiled compiler.

| Program | Baseline seconds | Retained frame seconds | Speedup |
| --- | ---: | ---: | ---: |
| Log Merge | 75.577 | 66.026 | 1.145× |
| Rollback Duel | 21.813 | 18.864 | 1.156× |
| Patch Cover | 10.143 | 9.644 | 1.052× |

All 15 process-level medians improved. Patch Cover's shared update interval
fell from 2.226 to 1.963 s, while its shared rebuild interval rose from
1.285 to 1.440 s. Three samples on a shared host give limited precision.

## Loan checks and scalar copies

On the three profiled inputs, access checks still took 24.1%, 21.9% and
28.2% of samples inclusive after the dispatch change. For a root with no
parent, a zero count of loans below it rules out every overlapping target.
The count includes loans on retired occupants. The interpreter still
checks allocation, initialization and write permissions. Moving a whole
local this way also requires that it have no holes. Other accesses retain
ordered conflict checks.

A copy of a scalar needs no work list for type traversal or child cells.
The interpreter still allocates and releases its scratch slot in order.
This preserves identity exhaustion, free-list order and peak cell counts.
Reference copies still validate the loan and retain a holder.

| Change | Log Merge seconds | Rollback Duel seconds | Patch Cover seconds |
| --- | ---: | ---: | ---: |
| Unborrowed roots after dispatch | 59.067 → 47.145 | 17.197 → 12.863 | 8.844 → 6.471 |
| Scalar copies after unborrowed roots | 48.413 → 45.479 | 11.505 → 10.683 | 5.946 → 5.662 |

Each row is a separate paired run. Both changes reduced all 15 process
medians. The second increased Patch Cover's disjoint update interval from
0.608 to 0.642 s. Each change passed the six program suites and matched
182 direct interpreter observations, including interruption sites and peak
cell counts. In `tests/conformance/ir/range_owner_write.vvair` the write
outside the borrowed interval returned 3. Changing its index from local 9
to local 10 on line 14 preserved the refusal naming loan 0 on location 5.

## Entering and retiring frames

Frame entry checks each local type when computing the frame charge.
Reusing those checks saves a temporary type list and a second lookup per
slot. Frame exit still checks escaping references and leaked locals before
freeing the distinct empty slots. The program and its type declarations
are immutable for the duration of the run.

Against scalar copies, the sums of wall medians fell from 46.609 to
43.691 s for Log Merge, 11.585 to 10.768 s for Rollback Duel and 5.844
to 5.715 s for Patch Cover. Both K=8 heap inputs and the saved wrong
delivery input slowed. Patch Cover shared update rose from 1.293 to
1.351 s and disjoint rebuild from 0.951 to 0.981 s.

## Local cleanup

Dropping an initialized, unborrowed scalar or reference local can stay
in the running frame. The interpreter still polls for interruption before
consuming the value and releases reference holders. Cleanup for projected
places, types with destructors, dynamic payloads and single-step runs
still goes through the work list.

With frame checks as the baseline, wall medians summed to 53.945 and
49.489 s for Log Merge, 11.633 and 11.600 s for Rollback Duel and 6.737
and 6.011 s for Patch Cover. Four Rollback Duel inputs slowed. All four
Patch Cover intervals improved.

To compare [the exact boundaries](interpreter-boundaries.py), place the
baseline and candidate source trees in `$OLD` and `$NEW` and use one
compiler with its adjacent library.

```sh
python3 -B bench/interpreter-boundaries.py "$A" "$OLD" "$NEW"
```

The original interpreter and the version with local cleanup matched on
32 frame and 85 cleanup outcomes. The probes include the 287/288 and
351/352 byte stack limits, invalid type declarations, escaping references,
interruption before each cleanup, double drop and a trapping destructor.

## Held text slices

Each loop appends four bytes per entry to a string, then takes a view
of the string for each token. One variant retains the three-byte slices
in a vector. The control retains their lengths. Run the [paired
measurement](interpreter-loans.py) with compilers immediately before
and after the loan index change.

```sh
python3 -B bench/interpreter-loans.py "$A" "$B"
```

At 256 entries both shapes checked 263,168 bytes. On the held input the
interpreter collected 202,638,337 indexed tags while checking reads.
None could deny a read because they were all shared. Doubling the token
count from 128 to 256 multiplied these visits by 7.95. Each call to
`as_str` validates the full string, and each byte read was gathering an
increasing number of loans.

Loan mode stays fixed until retirement. Keeping mutable tags at the
front of each slot's list lets indexed reads collect only those tags.
Writes still collect both kinds. Sorting the selected tags preserves
the first conflict. Full scans when a descendant may be borrowed are
unchanged. At 256 entries, 255 such scans still visited 196,095 shared
tags on reads. The byte checks and all 1,024 mutable write tests remained.
The [loan tests](../tools/ir-loan-model-test.sh) exercise a recycled
mutable tag beside a shared reborrow, with exact refusals and controls.

| Retained slices | Source before s | Source after s | Fixed IR before s | Fixed IR after s |
| ---: | ---: | ---: | ---: | ---: |
| 128 | 4.827 | 1.801 | 2.418 | 0.0145 |
| 192 | 10.182 | 1.835 | 8.765 | 0.0237 |
| 256 | 24.321 | 1.832 | 22.138 | 0.0435 |

All 112 observations returned the expected counts. The 256-length
control took 2.348 and 2.291 s from source. The 128-length control
slowed from 2.087 to 2.232 s. The usual three showcase totals changed
by factors of 1.059×, 0.989× and 1.014× respectively. Three Rollback
Duel inputs slowed.

## Numeric scans

The [timing script](interpreter-numeric.py) emits IR with the earlier
compiler and uses it for both engines on both compilers. Each program
times just the loop. The seven rounds alternate forward and reverse
order. For Shortcut Check take the median of the three intervals within
each process before taking the median over runs.

```sh
python3 -B bench/interpreter-numeric.py "$A" "$B"
```

| Input | Unit | Units per interval | Expected answer |
| --- | --- | ---: | ---: |
| Upload Pace | Client visited | 2,862 | 2,385 idle |
| Delete Preview | Field examined | 1,104 | 46 proposals |
| Shortcut Check | Pair compared | 10,400 | 8,000 equal |
| Map Back | Row visited | 2,304 | Sum 1,128 |
| Patch Cover | Retain and replace | 1,024 | Sum 6,144 |

After the loan index change, whole-run sampling on the first four
programs attributed 13.9–20.4% inclusive to resolving places, 14.2–18.9%
to copying values and 12.4–15.3% to stores. These shares overlap.
Between clock calls one Delete Preview comparison executed 70 IR
instructions and made 184 type lookups, 313 cell lookups and 58 value
checks on average.

A copy of scalar bits can validate the pattern once for both stores if
the destination is vacant and its storage and declared types agree with
the read. An initialized, unborrowed root needs no permission path.
Other reads still resolve the place and check permissions. The scratch
slot is still allocated and released before writing the destination.
Aliasing, occupied destinations and non-scalar values retain the general
copy path. The [boundary comparison](interpreter-boundaries.py) matched
287 observations against the original interpreter, including 170 scalar
read cases at different interruption budgets.

The seven-round comparison against the preceding change gave these
medians. Counts are calls to the interpreter's type and cell lookup
helpers in a separate instrumented run. Instruction counts, allocations,
reused slots and releases were unchanged on all four inputs.

| Input | Before µs/unit | After µs/unit | Calls to kind per unit | Calls to cell per unit |
| --- | ---: | ---: | ---: | ---: |
| Upload Pace | 13.928 | 11.122 | 128 → 94 | 141 → 100 |
| Delete Preview | 26.298 | 25.057 | 184 → 158 | 313 → 286 |
| Shortcut Check | 21.143 | 16.773 | 157 → 113 | 225 → 171 |
| Map Back | 83.096 | 70.041 | 427 → 384 | 824 → 781 |

The short driver comparison had shown a slowdown on Delete Preview.
In the seven paired rounds with ordinary compilers, six Delete Preview
runs improved. For the showcase programs, the summed wall medians fell
from 77.118 to 71.334 s. Four inputs slowed, the frequent K=1 sort,
both stalled K=8 inputs and history with immediate delivery. The shared
update interval in Patch Cover fell from 1.563 to 1.201 s.
