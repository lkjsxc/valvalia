# Cost of a rejected inline candidate

The baseline is `e597fad99463f97bd5ae608f779e407e62e41b36`. This benchmark
uses the stored producer and unmodified checker, IR and optimizer sources.
The retained build spent 82.881 s rechecking a candidate it discarded.
The first error came after only 599 of 18,844 changed functions. A separate
profile attributes 82.72% of candidate CPU samples to body checking.

## Small reproductions

Run from the repository root with the baseline sources and seed.

```sh
set -eu
mkdir -p target
d=$(mktemp -d target/admission.XXXXXX)
b=bench/compiler-admission
gzip -dc seed/velvalia.gz > "$d/seed"
chmod +x "$d/seed"
"$d/seed" ir "$b/first.vva" --no-store -o "$d/first.vvair"
for limit in 0 36 37 64
do
    "$d/seed" build "$d/first.vvair" --no-store --entry probe \
        --inline-limit "$limit" --stats -o "$d/first-$limit"
done
cmp "$d/first-0" "$d/first-64"
for limit in 36 37
do
    "$d/seed" build "$d/first.vvair" --no-store --entry probe \
        --inline-limit "$limit" --profile --profile-ir "$d/selected-$limit.vvair" \
        -o "$d/profile-$limit"
done
cmp "$d/first.vvair" "$d/selected-37.vvair"
for limit in 36 64
do
    for engine in native interpreter
    do
        "$d/seed" run "$d/first.vvair" --no-store --entry probe \
            --inline-limit "$limit" --engine "$engine"
    done
done
```

[The slice loop](first.vva) returns a reference from the first iteration.
Its eight functions contain 132 instructions. Both engines return 42 at 36 and 64.
Limit 36 rewrites five functions at five sites and the candidate passes.
At 37 and 64 there is one more expansion in the same five functions.
The candidate fails. The selected IR at 37 and the native image at 64
match their unoptimized counterparts byte for byte. The wrapper
`__velvalia_next` has one parameter and, after rewriting, 36 instructions.
In [the inliner](../../src/optimizer.vva), the two returns of the 28-instruction
`Iter::next` expand to transfers and breaks. The new loop, parameter transfer
and three remaining wrapper instructions account for the rest. At 37 the
wrapper fits inside `first`. The replay at 64 reports
`2:19 E_BORROW $for:5:iterator conflicts with shared borrow held by $::Some.0`
at the iterator drop before return. The copied borrow originates at
[iter.vva line 34](../../library/iter.vva#L34).

[The two-function IR](sealed.vvair) isolates a different refusal. Inlining
copies the constructor at 11:2 from member 0 into nonmember 1. Adding 1
to the membership list makes the candidate legal. The ordinary driver
reports `inline_rejected` or `inline_accepted` under `--stats`. Both routes
return 42 on each case. [The scaling control](scale.py) adds unrelated
types and callers of a second, unsealed helper. Only `probe` calls the
sealed member. It checks the fallback image against limit 0, checks
acceptance after granting membership or removing the seal, and compares
both engines with 42. For 512 types and 128 changed callers run

```sh
python3 "$b/scale.py" "$d/seed" "$d/scaled" 512 128
```

Its `check_body_ms` column includes all admissions for the current limit.

## Isolate the second check

Continue in the same shell. The compiler workload takes several minutes.
The measured run reused the exact IR export identified below.

```sh
"$d/seed" ir src/main.vva --library-dir library --runtime-source library/runtime.vva \
    --no-store -o "$d/compiler.vvair"
sha256sum "$d/seed" "$d/compiler.vvair"
cp -R src "$d/src"
cp "$b/replay.vva" "$d/src/"
"$d/seed" build "$d/src/replay.vva" --no-store --no-opt --profile -o "$d/replay"
python3 "$b/observe.py" "$d/seed" "$d/replay" "$d/first.vvair" "$d/first-profile"
python3 "$b/observe.py" "$d/seed" "$d/replay" "$b/sealed.vvair" "$d/sealed-profile"
python3 "$b/observe.py" "$d/seed" "$d/replay" "$d/compiler.vvair" "$d/full" --through 689
head -25 "$d/full/candidate.tsv"
```

| Input | Bytes | SHA-256 |
| --- | ---: | --- |
| Unpacked seed | 45,217,296 | `577394606fc9cbf2766b54e943fb42c6838f6f58654cb77d6c55da4776d57fef` |
| Compiler IR | 84,194,726 | `7a496fca7e82621cb07c4c52625d29e81f1f4c1b8a5a0e8539d24a1cea690e47` |

[The replay](replay.vva) parses once, checks the original, inlines at
64 and calls `recheck_all` against the admitted original. It independently
counts whole-function differences under the same shared graph before the
recheck. `--through` reports a prefix ending at a zero-based function slot.
Selection and reporting happen after timing. On rejection, releasing the
candidate inside the checker is part of the measured interval.

[The observer](observe.py) reads the shared
[VVAPROF4](../../src/native/profiling.vva) table while the host pauses
for input. It subtracts each symbol’s starting CPU counters from its ending
counters for each admission and checks the finished profile with the normal CLI. The requested sample
period is 1 ms. Inclusive counts overlap, and the small cases can receive
zero samples. The profiled replay ranks work within a phase. Its wall
times cannot be substituted for those of the complete producer.

## What the retained build measures

The baseline instrumented driver timed `build src/main.vva --library-dir library
--runtime-source library/runtime.vva --inline-limit 64 --no-store`. The
342.859 s build spent 111.272 s admitting the original, 3.506 s transforming
it and 82.881 s on the second admission. That last interval is 23.64 times
the transform and 24.17% of the build. It covers the whole call to
[`check_reusing_with_prior`](../../src/check/driver.vva#L2830), including
cleanup. No store keys or differential verification were requested.
The two admissions together explain `check_body_ms=194153.116` to within
0.03 ms. The next mark, `check_optimized_ms=0.016`, measures the tail
after the inner timer has already advanced. Successful results alone
update `checked_local_reused` and `checked_rechecked`. Their values of 0
and 29,493 omit all work on the rejected candidate.

The [kernel](../../src/check/kernel.vva#L5300) checks structure before
comparing shared tables and parameter signatures. It then compares whole
functions under that graph. Exact bodies retain their mutation observations.
Changed bodies go through `check_function_observed` in numeric order,
including unreachable shape checks. The checker records a failure and
continues. With sealed types present, every successful body also gets a
`seal_denials` vector and a separate seal walk. Fifteen borrow errors and
two seal errors prevent the final pure-binding, mutation-summary and
invariant passes. No candidate reaches the backend.

One concrete repeated cost is independent of instruction count. There is
one sealed type, `ir_binary::Reader` at slot 7450 in 20,972 types. The
constructor at [248:38](../../src/ir_binary.vva#L248) belongs to member
7100. Inlining it at 545:21 and 551:21 moves the constructor into slots
1666 and 1667, both outside its membership list. Even a body with no
representation access gets a full type scan. The original needs
29,493 × 20,972 = 618,527,196 predicate evaluations. The candidate needs
(18,844 − 15) × 20,972 = 394,881,788. The two seal errors occur after
vector construction. These counts alone do not establish time shares.

## Where the replay spends CPU

One profiled replay on a shared host took 109.883 s for the original,
3.354 s for the transform and 81.036 s for the candidate. All 17 codes,
line and column pairs and messages matched the retained diagnostics in
order after removing the driver's root path and the replay's file IDs.
The retained N2a `parent-intervals` log has SHA-256
`07d5baf8c47b8f7bf9c51182606e95f51c34afd6c5c22ae19abc72882faada9a`.

| Inclusive CPU samples | Original (108,060) | Candidate (79,086) | Candidate share |
| --- | ---: | ---: | ---: |
| [check_function_body](../../src/check/kernel.vva#L3281) | 35,572 | 65,418 | 82.72% |
| [access](../../src/check/kernel.vva#L1785) | 9,866 | 18,098 | 22.88% |
| [resolve_origin](../../src/check/kernel.vva#L909) | 6,369 | 11,807 | 14.93% |
| consume | 5,472 | 9,312 | 11.77% |
| merge | 4,789 | 8,850 | 11.19% |
| normalize_sources | 3,761 | 6,551 | 8.28% |
| check_shape | 2,157 | 2,771 | 3.50% |
| [seal_denials](../../src/check/kernel.vva#L2555) | 18,026 | 11,733 | 14.84% |
| check_sealed_function | 534 | 871 | 1.10% |
| check_structure | 705 | 512 | 0.65% |
| same_check_graph | — | 51 | 0.06% |
| mutations::finish | 45,261 | — | — |
| check_pure_bindings | 7,905 | — | — |

Body checking dominates. The largest helper inside it, `access`, checks
liveness and projections, resolves origins, checks effects and looks for
conflicting loans. Several callers share `resolve_origin`. Its inclusive
samples overlap those of `access`. Outside the body check, building the
denial vector costs over 13 times as many samples as walking the function
with that vector.

The inliner expanded 105,576 calls. The checker could reuse 10,649 exact
bodies. For the other 18,844, the N2a caller census (`observe-1-counts`,
compiler at 64) gives 2,122,264 instructions and 1,108,580 locals before
rewriting. The replay counts 4,491,014 instructions and 2,441,097 locals
afterwards. The changed bodies alone now exceed the original program's
2,436,636 instructions.

The first failure is `45:213:27 E_BORROW written.*` in
[units::packages::exports](../../src/units/packages.vva#L213), slot 689.
The exported IR has `@213:27 borrow 149 shared 145 deref` in file 45, with
`written` at local 145. This 447-instruction caller cannot itself fit at
64. The prefix through that slot contains 599 changed bodies with 354,325
instructions. The checker continues through **18,245 more changed bodies**
(96.82%) containing 4,136,689 instructions (92.11%). These are static
counts. Individual failures can end a body walk early.

## Proposed experiments

For the ordinary optimizer decision only, let the checker return failure
as soon as one changed body or seal check has failed. Use the existing
checker loop with a private diagnostic policy. The driver consumes only
the decision in this case and already retains the admitted original.
The candidate must be discarded in full. Do not accept on a prefix,
trust the optimizer's changed set, weaken a loan or grant a copied
instruction the callee's seal. Keep structural checks, graph equality,
every required body and all global passes on success. Leave full error
collection in `check_all`, `recheck_all`, their cached counterparts and
all differential or roundtrip paths, including propagation of `E_TEST`.
The stored path must still bind accepted code to the exact prepared keys.

A second experiment can simplify the repeated permissions check on both
admissions. In the whole-program checker, derive sealed type indices once
from the validated types and allocate one all-false mask. Before each seal
walk overwrite **every** sealed slot with `!ty.seal_member(index)`. All
other slots stay false. This is pointwise equal to the current predicate,
including missing member lists and must-consume types. Keep the mask local
to this invocation. Unit imports and package policies have additional
denials and should retain their own rules.

For a separate test within the largest helper, a place with no `Deref`
cannot follow a loan in `resolve_origin`. Return its one exact local
source with the original projections, no partitions, parents or effects,
and `absent = false`. This avoids the worklist and normalization for a
singleton. Keep every liveness, projection, effect and conflict check in
`access`. Keep the full walk for dereferences, including aliased origins.

Compare changes independently on the same pinned input, host and
inline limits. Include an accepted graph, first and last failures, several
simultaneous failures, changed signatures, unchanged bodies, alternating
members and nonmembers, and no sealed types. Require identical public
diagnostics in order, original interpreter behavior, selected IR, native
bytes, located traps and store behavior. Use the existing
[recheck controls](../../src/semantic_tests/recheck.vva). Count actual
body visits on rejection separately. Measure wall time independently of
the skipped-body count.
