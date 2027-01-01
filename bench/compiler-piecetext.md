# Standalone Piecetext checks

## Attribution

The Piecetext root at `18574b0c7` has 45 local files. With its source
library the driver reported 104 files, 7,419 definitions, 962 valvalia IR
functions and 60,706 operations. On devmain (AMD Ryzen 9 9955HX), seven
initial checks took 4.390834 s at the median, including 2.282063 s in type
inference and 1.129453 s in lowering. Only the paired trials below measure
a speedup.

Three separate checks used a compiler built with `--profile`.
All 13,951 CPU samples mapped to functions. Reading the shared counters
at roughly 25 ms intervals isolated the interiors of the two phases. Each
active function counts once per tick, so nested functions overlap. Allow
one in-flight tick per endpoint.

| Phase | Samples | Inclusive samples by function |
| --- | ---: | --- |
| Type inference | 7232 | `verify_batch` 4978, `validate_qualified_headers` 1350, `refine_applied_parameter_bounds` 929, `solve_obligation` 653, `derived_coherence` 461 |
| IR lowering | 3505 | `compile_function` 2301, `infer_demanded_definitions` 901, `end_loans` 625, `solve_obligation` 266 |

Once any applied trait appeared, the generic verifier copied two maps of
facts accumulated for the entire batch on every refinement iteration.
Of 7,232 type samples, 929 included the refinement loop. Only 96 included
`assume_bound_with_equalities` anywhere in the type phase.

## Proposals tested

The [timings](compiler-piecetext.tsv) include round 0, which warmed both
images. Each row is one fresh process on devmain.
A and X ran the same parent. B ran a candidate. Each trial compares
images on one CPU with its SMT sibling reserved against other jobs.

**Empty headers, declined.** The first trial skipped replay when there were
no bounds on non-lifetime parameters, no resolved where predicates and
no outstanding retirements.
Median wall times on CPU 0 were 4.161376 s for A, 4.117801 s for B and
4.091160 s for X. The median absolute A−X gap was 312.57 ms. B beat both
controls in three of seven rounds and took 50.69 ms longer than the
faster parent within a round at the median. A separate ABBA run showed
8.40% fewer user instructions. Elapsed time remained inconclusive.

**Compare written keys.** The second trial started from the parent and
kept every iteration. Each open pass records the original value of an
application or equality on the first write to its key. Absence is a value.
A key can change twice and finish as it began. Both complete maps agree
with their old snapshots exactly when each recorded key has its initial
value, since all other keys are unchanged. The verifier pops the pass
before propagating an error. A dense pass can still require an entry per
key and adds lookups. The change affects elaboration only.

The written-key trial ran on CPU 8. All times below are medians in seconds
over the seven measured triplets. The last column is the median absolute
within-round difference between the two executions of the parent.

| Metric | Parent A | Candidate B | Parent X | Absolute A−X |
| --- | ---: | ---: | ---: | ---: |
| Elapsed | 4.097569 | 3.893223 | 4.445555 | 0.142444 |
| User + system | 4.021251 | 3.791808 | 4.403648 | 0.111326 |
| Type | 2.197704 | 1.896807 | 2.430810 | 0.094018 |
| Build IR | 1.020138 | 1.071633 | 1.067599 | 0.047461 |

Relative to A, the check saved 204.35 ms (4.99%). The precise size is
uncertain. The two parent medians differed by 347.99 ms.
B was faster than both in six rounds. Omitting any one round left both
differences of medians positive. The middle halves of elapsed times were
4.076–4.532 s for A, 3.848–4.071 s for B and 4.235–4.608 s for X.
The paired median savings were 241 ms against A, 386 ms against X
and 241 ms against the faster parent in each round.
B used less CPU and spent less time in type inference than both controls
in every round. A separate user-mode instruction count in ABBA order was
52,520,648,850, 47,694,475,796, 47,694,475,487 and 52,520,648,437
without multiplexing, down 9.19%. Peak RSS medians were 343140, 335988
and 343956 KiB for A, B and X. Lowering took 51.50 ms longer than A and
4.03 ms longer than X at the median. No lowering improvement is claimed.

Three checks using a separate profiled build of the written-key compiler
put `refine_applied_parameter_bounds` at 8, 12 and 14 inclusive samples,
34 of 6025 (0.56%) inside type inference. The earlier count was 929 of
7232 (12.85%). The separate timing trial above measures the wall change.

## Correctness checks

In the [verifier](../src/elaborate/generic_check.vva) an application key
includes the receiver, source type and captured substitutions. An equality
key includes the receiver, full trait identity and associated member.
[Resolution](../src/elaborate/associated_bindings.vva) can install an
equality and retirement can remove it. The verifier still uses the prior
application set to find obsolete applications.

The [focused test](compiler-refinement.py) extracts the update methods
and compares against two full snapshots using a reduced trait identity.
It starts with one key present and one absent, on the same receiver.
Four writes straddle two nested passes. Each write chooses a key and
one of two equality values, deletion or one of two sets of applications.
All 10,000 sequences agreed at both pass boundaries and returned the
previous application sets on both valvalia compilers and Rust.

Run in the changed checkout after bootstrap. Set `V` to the absolute
compiler path. The optional last argument runs the same test on Rust.

```sh
python3 -I bench/compiler-refinement.py "$V" "$(command -v rustc)"
```

The compilers agreed on 18 accepted and 19 refused source checks.
The associated binding, positional trait and trait equality inference
suites passed. Each trial reproduced all 13 roots below, including the
check streams, 18,716,186 bytes of valvalia IR and 7,352,019 bytes of
native ELF files. The stored seed reached a fixed point for each candidate.
The retained compiler passed all 46 local
[handoff suites](../docs/handoff-check.md) with two workers and watchdog
scale four.

For a small source check, run the [mixed headers](compiler-refinement.vva)
with each compiler. After an applied bound, the file includes a plain
function, an unbounded parameter, a lifetime and a constant parameter.
The final generic function has a where predicate.

```sh
"$V" check bench/compiler-refinement.vva --no-store --no-library
```

Expect success. In two separate copies, expect `E_TYPE` for each change.

- Insert `fn unused<T>(x: T) -> bool { x }` after `plain`.
- In `after`, replace `Output = A::Item` with `Output = bool` and replace
  the body of `probe` with `{ 42 }`. The unused `after` must still fail.

## Reproduction

Build each producer from its own checkout with `sh tools/bootstrap.sh`. Keep
both fixed points. Run from `18574b0c7` with the same programs and source
library for both producers. Set `V` to the absolute compiler path.

```sh
env -i PATH=/usr/bin:/bin LC_ALL=C VALVALIA_COMPILER="$V" \
    "$V" check examples/programs/piecetext/main.vva --stats --no-store --library-dir "$PWD/library"
```

Use one machine and CPU allowance. Open the streams first, then measure
`posix_spawn` through `wait4` on the monotonic clock. Record user plus system
time and the compiler's `type_ms` and `build_ir_ms`. Use fresh processes with
the same working directory, no cache flush and no persistent compiler store.
Run parent A, candidate B and the same parent X once, then measure seven
triplets in order ABX, BXA, XAB, BAX, AXB, XBA, ABX. Compare the median
elapsed times and paired shifts against A minus X. Quartiles use inclusive
interpolation. Historical timings describe the earlier host state only.

For parity, check each `examples/programs/ROOT/main.vva` without `--stats`.
Also run `ir` and `build` with `-o` and fresh output files. Keep `--no-store`
and the same library. Require successful exits, identical stdout and stderr,
and byte-identical valvalia IR and ELF outputs. Use one `--grant` per word in
the following table for `build` only. Use the same absolute directory `$G`
with empty `src` and `dst` children and no socket. Do not run the programs.

| Roots | Build grants |
| --- | --- |
| piecetext | `source=$G/src dest=$G/dst input out threads=1` |
| recalc | `root=$G/dst input out threads=1` |
| termhub | `root=$G/dst control=unix:$G/term.sock ready clock out` |
| treeimage | `source=env:TREE_SOURCE dest=env:TREE_DEST input out workers=2` |
| patchstack | `source=$G/src store=$G/dst input out threads=1` |
| runroutes | `output root=$G/src scratch listener=127.0.0.1:0 clock ready stop threads=1` |
| rowquery | `tables=$G/src input out threads=1` |
| deletepreview, ordermatch, spottrack, lockplan | `input out threads=1` |
| ttyread | `args out threads=1` |
| seamcut | `input out threads=4` |

For [CPU samples](../docs/ir.md#native-cpu-profiles-and-selected-ir),
build a separate producer in each checkout and repeat the same check with
that producer. Use a fresh absolute output path in `P`. Pass each resulting
`P.samples.PID` path to `"$V" profile` for whole-process counts.

```sh
"$V" build src/main.vva --no-store --library-dir library \
    --runtime-source library/runtime.vva --inline-limit 64 \
    --stack-bytes 4294967296 --profile --stats -o "$P"
```

For phase counts read the new process's mapped counters without writing.
Keep a snapshot if the serial is stable throughout the read and equals the
sum of the instruction counts. Bound the compiler's first clock read by
spawn and wait time minus `total_ms`. Raise the lower bound to the last
probe begun before the profile header and file size were complete.
Advance both bounds by the earlier marks in driver order, allowing 999 ns
of truncation per mark on the upper side. Subtract the first snapshot from
the last, requiring both reads to fall wholly after the latest possible
phase start and before the earliest possible phase end.
