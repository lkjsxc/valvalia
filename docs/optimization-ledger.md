# Optimization ledger

Compare repeatable measurements against a matched baseline and an independent
output oracle. Recheck transformed IR and compare optimized native execution
against interpretation of the original checked IR. Judge performance changes
by the measured benefit, costs and regressions of the affected workloads.
See [Direction](direction.md#build-optimizer-passes-then-measure).

Historical trials used a 10% wall-time bar and a 12% CallSRA census screen,
then about 5% wall-time reduction from 2026-11-25. The historical Rust
`-O` goals and the pass-count limit describe those trials.

Record every optimization approach here when evaluated, including retained,
weak, counterproductive, superseded, reverted, census-cut and reopened approaches.
Preserve the original decision and append later results with their workload and
revision. Positive reductions mean lower wall time.

## Linux AArch64 through QEMU

These [samples](../bench/aarch64-linux.json) at `213386497` use one
reserved logical CPU on an AMD Ryzen 9 9955HX 16-Core Processor.
The [measurement](native-targets.md#reproduction) alternates a native x86-64
process with QEMU AArch64 8.2.2. Each process must return the expected
bytes and exit successfully.

| Workload | Native x86-64 | AArch64 in QEMU | QEMU / native |
| --- | ---: | ---: | ---: |
| Hello, launch through exit | 0.155 ms | 1.803 ms | 11.60× |
| Dependent integer loop | 703.96 M iterations/s | 144.94 M iterations/s | 0.206× |

The ratios include emulation on this x86-64 host. Measure physical ARM
hardware separately before making claims about native AArch64 speed.

## Per-pass verification of applied bounds

On [standalone Piecetext checks](../bench/compiler-piecetext.md) at
`18574b0c7`, skipping empty refinement passes gave 4.161 s → 4.118 s, with
the identical parent at 4.091 s. Declined within noise. Independently,
retaining the first value of every written key during each pass preserved
the full convergence test and reduced the median from 4.098 s to 3.893 s
(4.99%). A second series with the same parent gave 4.446 s. The
candidate beat both parent runs in six of seven triplets. The median
absolute within-round difference between parent runs was 142 ms.
Type inference improved. Lowering showed no gain.

## Interpreter dispatch and storage

[Showcase workloads and reproduction](../bench/interpreter-showcases.md)
compare checked IR from three pinned programs on both engines. Each time is
the sum of per-input wall medians in seconds, in Log Merge, Rollback Duel
and Patch Cover order.

| Change | Baseline | Before | After | Decision |
| --- | --- | --- | --- | --- |
| Borrow instructions and retain the frame between work boundaries | `cfe8a5c94` | 75.577, 21.813, 10.143 | 66.026, 18.864, 9.644 | Keep. Matched all 15 outputs. Shared rebuild slowed within Patch Cover. |
| Reuse the loan count on unborrowed interpreter roots | `4efe2cb22` | 59.067, 17.197, 8.844 | 47.145, 12.863, 6.471 | Keep. All 15 wall medians fell. |
| Skip interpreter copy work lists for scalar leaves | `6c7865113` | 48.413, 11.505, 5.946 | 45.479, 10.683, 5.662 | Keep. All 15 wall medians fell. Disjoint update slowed within Patch Cover. |
| Reuse frame checks on entry and exit | `26eb22762` | 46.609, 11.585, 5.844 | 43.691, 10.768, 5.715 | Keep. Three of 15 wall medians rose. |
| Drop unborrowed scalar and reference locals in the active frame | `4f8114b99` | 53.945, 11.633, 6.737 | 49.489, 11.600, 6.011 | Keep. Rollback Duel was nearly flat. Matched 117 boundary probes. |
| Gather only mutable tags for indexed reads | `8b9a6f403` | 47.167, 14.835, 7.073 | 44.523, 15.007, 6.975 | Keep. Held 256 slices fell from 24.321 to 1.832 s from source. Rollback Duel slowed slightly. |
| Validate a scalar read once for both stores | `67d29d23b` | 56.373, 13.435, 7.310 | 53.031, 12.300, 6.003 | Keep. Four wall medians rose. Matched all 287 boundary observations. |
| [All seven changes](../bench/interpreter-showcases.md#combined-result) | `cfe8a5c94` | 97.435, 20.434, 10.050 | 50.551, 11.309, 5.607 | Direct comparison. All 15 medians fell, 1.896× overall against a 5× goal. |

Two earlier experiments stayed out of the series. Deferring construction
of lookup errors improved the three-program total by 2.1% in one paired
run, but the stored seed rejected the error conversion. Choosing the
lowest conflicting tag without sorting helped in isolation. On the
stalled Log Merge driver, it reduced the local cleanup gain from 1.216×
to 1.157× when combined. Keep sorted conflict selection.

In the scalar read trials, specializing only unborrowed roots slowed
two of three standalone interpreter drivers. Specializing only resolved
places improved those drivers by 0.5–4.5%. Combining both paths led to
the full comparison above. The [numeric scans](../bench/interpreter-showcases.md#numeric-scans)
show the change in lookup counts and the slower Delete Preview pilot.

## Llama loop placement

In the [offline placement trial](../bench/machine/design.md#experiment-2-loop-placement)
at `4fe2afef`, two copies of the stored seed's native `argmax` moved the loop
from offset 5 to 0 modulo 64. On devmain Zen 5 the median paired changes
were +4.55% cycles and −0.017% op-cache dispatch. Cycles fell in four of
eight pairs and the identical-image control also varied. Inconclusive.
Keep the current layout.

The [64-offset sweep](../bench/machine/design.md#sweep-result) at
`8d90b50e2` on the Ryzen 7 7840HS desktop passed the quiet-core screen
with 512 placement pairs and 512 interleaved identical controls. Cycle
ranks correlated across halves (ρ +0.554, control −0.237). The eight
first-half leaders beat the rest by 0.016885 percentage points in the
second half, below the predeclared one-point threshold. Discarded a
busy-sibling run on devmain. Stop the trial and retain current placement.

## Frozen compiler workload

The fixed compiler workload builds `26bf2c3c021dd79810a81fa1d9054d59f3768b06`
and checks its exact output bytes. In the paired producer trials the measured
executions use `--inline-limit 0 --no-store`. The experimental policy applies
when constructing the producer. Construction cost is outside the execution
means. Historical measurements retain the bar of their own predeclared trial.

| Idea | Hypothesis / Bar | Method | Measured Result | Verdict | Why | Commit / Report Link |
| --- | --- | --- | --- | --- | --- | --- |
| `inline8` | Small acyclic bodies could shorten a self-build enough to enable inlining by default. | Recheck the transformed IR, reuse proofs only for exact unchanged bodies, compare with original-IR interpretation and check native fixed points. | 17.32 → 19.74 s in one self-build comparison. Ten optimizer contracts passed. | Cut as a default. The opt-in pass remained. | The measured build took longer and call-boundary copies remained. | `a33db55e1` |
| Inline argument and result forwarding | Remove call-boundary copies from inlined code. | Map dead unique argument temporaries and fresh result slots injectively. Exercise six forwarding groups against the interpreter and time an aggregate microbenchmark. | 3.54 → 2.60 s on the 100M-iteration aggregate case at inline64. A separate profile drops from 2,031 to 1,326 copy samples. | Kept as part of inlining. | The fixture exposed fewer copies and preserved observable behavior. | `810484101`, [Inline64 attribution](../bench/compiler-profile-inline64.md) |
| Inline small acyclic wrappers | Inline a small wrapper even when it calls a larger body. | Retain calls to larger bodies in the bottom-up pass. Compare same-source wrapper compiler builds and run the original-IR/native contracts. | 22.42 → 19.78 s in the two inline16 variants. The no-opt baseline for that follow-up was 17.11 s. A separate 0/16 edit pair was 18.39 → 18.04 s. | Kept in the opt-in pass. Default stayed zero. | The wrapper change improved the matched inline16 variant and passed the oracle. The no-opt comparison kept the default decision open. | `8af5fd899` |
| `inline16` | At least 10% fixed-workload wall reduction. | Three paired producer builds at 0/16, with identical output and the recovered frozen original-IR differential. | **7.03%** (18.910 → 17.580 s). The isolated matching-policy hash diagonal improved 1.47%. | Cut under 10%. Superseded by inline64. | The historical wall result clears the new nominal bar. Inline64 already cleared the stronger bar, and the separate cohorts supply no direct 16/64 timing. | `fb602e099`, [inline16](../bench/compiler-native-inline.md) |
| `inline64` | At least 10% fixed-workload wall reduction. | Three paired 0/64 producer observations, exact outputs and the frozen original-IR/native oracle. | **13.466%** (17.2533 → 14.9300 s). The producer grew 41.623%. | **Kept as pass 1.** | All three pairs improved and the oracle passed. Bootstrap explicitly uses 64 and ordinary output defaults to zero. | `ae9ed50e3`, `aab265745`, [inline64](../bench/compiler-native-inline64.md) |
| `inline128` | At least 10% further reduction over inline64. | Three paired 64/128 producer observations with exact outputs. The broad differential was conditional on timing. | **−1.118% reduction** (14.906667 → 15.073333 s, a 1.118% slowdown). The conditional oracle did not run. | Cut. | Slower execution and larger producer. | `df46bea4e`, [inline128](../bench/compiler-native-inline128.md) |
| Copy-only local scalar replacement | Fresh, flat, nonescaping Copy aggregates might remove a significant share of surviving copies. | Join all sampled copy sites to exact selected IR and inspect complete bodies of the fixed first 20 functions. | Zero eligible families among 64 Struct constructors. The selected functions accounted for 469 of 1,503 copy samples. | Cut at census. | Move, reference, enum and whole-value uses blocked the fixed subset. The separate Move-capable experiment below tested broader rules. | `61049544e`, [Copy-family census](../bench/compiler-copy-sites-census.md) |
| `scalar-simplify` | At least 10% from exact Bool and integer simplification. | Independent recheck of folds, identities and branch rewrites, original-IR/native differential, cold gate and three paired inline64/control executions. | **0.703%** (15.180000 → 15.073333 s), exact outputs. Construction peak RSS rose 47.411%. | Cut. | Below the original and current bars. | `5b5ce7759`, `330272b97`, [scalar simplification](../bench/compiler-scalar-simplify.md) |
| `scalar-replace` | At least 10% by splitting local Move aggregates. | Split fields, preserve loans and partial moves, reconstruct whole values at calls/returns and independently recheck. Run three paired executions, focused engine comparisons and the frozen optimizer oracle. | **2.722%** (18.733333 → 18.223333 s), 5,393 locals decomposed, exact outputs and 4.993× Rust `-O`. | Cut. Experimental source removed from production. | Below both bars. The reconstruction retained the aggregate call ABI. | `a6be3deed`, [field decomposition](../bench/compiler-scalar-replace.md) |
| CallSRA | Call-boundary scalar replacement could remove at least 12% of sampled self time under the original census screen. | Join the exact post-Inline64 IR to the retained copy map. Inspect 10,072 functions and 26,224 call sites for flat primitive parameter, result and combined families. | **0.000%** eligible (0 of 14,658 samples). All 1,503 mapped copies together account for **10.25%**. Six authored eligibility controls passed. | Cut at census under either bar. | No parameter, result or combined family met the rules. | `18676d626c5b872ac1d642bb4b886120176a8c08` (`src/optimizer/call_sra/` and `bench/compiler_call_sra.sh`), [fixed profile](../bench/compiler-profile-copy-sites-cohort-2.md) |
| `regalloc` | Reduce scalar moves and spill traffic. The original screen was 10%. The 2026-11-25 trial used about 5% measured wall. | Constrain joint exclusive samples over same-bank move coalescing, opcode-specific volatile clobbers, disjoint spill homes and scalar zero-frame leaves. No emitted function qualified for the zero-frame rule. | At most 1,299 of 14,658 samples (**8.862%**). Optimistic wall proxy **8.708%**. Candidate wall timing and differential are pending. | **NO-GO at 10%. Reopened to GO for a trial** on 2026-11-25. | The ceiling supports testing near 5%. Spill-home reuse alone removes no memory operation and simultaneous nominations can conflict. | `7eed10dc812a90a93f7dee3f7bdc08add3961ab6:bench/compiler-regalloc-design.md`, [fixed profile](../bench/compiler-profile-copy-sites-cohort-2.md) |
| Same-bank copy coalescing | Use a dying source's register for the destination. | Require a same-block transfer and a register free for the destination's entire interval. | 62 emitted transfer opportunities and at most 266 exposed move samples. | Reopened within regalloc. | The emitter already skips self-moves. The census bounds exposure before allocation and timing. | `7eed10dc8:bench/compiler-regalloc-design.md` |
| Opcode-specific volatile clobbers | Promote spills across instructions that preserve part of the register pool. | Test eligible primitives against baseline register occupants and refined masks for three operations. | 12,202 individually feasible promotions in emitted code and at most 1,033 exposed frame samples. | Reopened within regalloc. | Individual nominations can conflict or introduce moves. | `7eed10dc8:bench/compiler-regalloc-design.md` |
| Disjoint scalar spill homes | Reuse same-size, same-alignment frame locations for strictly disjoint intervals. | Census plain unaddressed scalar locals in one block before any spill promotion. | 18,406 emitted reuse opportunities. Reusing a slot alone removes zero loads or stores. | Reopened within regalloc, with no direct sample credit. | A smaller frame may have secondary effects that need measurement. | `7eed10dc8:bench/compiler-regalloc-design.md` |
| Zero fixed-frame scalar leaves | Omit unused scratch for an eligible scalar leaf while preserving its stack check and frame record. | Require an emitted leaf with all used locals in registers and no saved registers or frame-using operations. | 13 eligible IR functions and zero emitted in the witness. Zero prologue samples credited. | Reopened within regalloc, with no direct sample credit in the witness. | Focused fixtures can qualify the mechanism. The frozen workload supplies no proven emitted opportunity. | `7eed10dc8:bench/compiler-regalloc-design.md` |
| Native register allocation trial | Same-bank transfer affinity, refined volatile clobbers and equal-width spill-home reuse could reduce moves and frame traffic. The trial applied the roughly 5% frozen-workload bar and compared against original-IR interpretation. | Reconstruct matched historical Inline64 producers, compare the retained selected IR and run B/C/R in three serial interleaved blocks. Compare native values, trap payloads and effects against the independent interpreter and inject four native faults. | **−3.807% reduction** (27.843333 → 28.903333 s). C was 6.357× Rust `-O` versus B at 6.124×. All nine builds emitted the exact frozen image. | Cut. Restore the baseline allocator. | The image shrank by 131,072 bytes, but measured wall time and CPU rose. The combined trial gives no separate timing for its three mechanisms. | `37fcc6e75`, [native register allocation trial](../bench/compiler-regalloc-impl.md) |

The first copy-site attribution cohort refused at preflight and produced no
measurements. The second supplied the sample coordinates for the Copy-only
census, CallSRA and regalloc. [First cohort](../bench/compiler-profile-copy-sites-cohort-1-refusal.md),
[second cohort](../bench/compiler-profile-copy-sites-cohort-2.md).

## Direct backend and hashing

The SHA experiments time matched exact-byte hashing at the stated input size.
Their original 10% continuation decisions apply to those isolated comparisons.
Retain the gaps in whole-workload and differential evidence when reconsidering
the historical cuts under the new policy.

| Idea | Hypothesis / Bar | Method | Measured Result | Verdict | Why | Commit / Report Link |
| --- | --- | --- | --- | --- | --- | --- |
| Direct x86-64 lowering | Native checked-IR execution could remove the prior VM/runtime overhead. | Emit ELF directly with natural layout and kernel-backed allocation. Compare native generations and run the full gate. | Aggregate benchmark 42.6× faster. Complete self-rebuild took 59.08 s. | Kept as the backend foundation. | Exact native twin bytes and the gate passed. | `57ea0dcfd` |
| Baseline register, trap and allocator reductions | Reduce scalar memory traffic, hot trap setup and allocator growth cost. | Add full-function scalar linear scan, cold trap-location setup, enum operations, geometric region growth, size-class reuse, large remapping and stack reservation recovery. | Scalar benchmark 0.938 → 0.262 s and frontend 16.74 → 9.32 MB for the bundle. | Kept. | Fixed points, the gate and 16,384 IR mutants passed. The paired result covers the bundle. | `7d99c2270`, [direct native direction](compiler-rules.md#ir-interpreter-and-native-execution) |
| Builtin scalar/shared-reference `Clone` as `Read` | Remove a trivial call without changing custom clone behavior. | Lower only builtins and compare exact values, traps, views and ownership against the interpreter and Rust fixtures. | Self-build 16.33 → 16.75 s in one pair. Seven functions and 496 IR instructions removed, executable 4,096 bytes smaller. | Kept as lowering simplification. | Smaller compiler and ordinary IR for an effect-free operation. This pair showed a wall regression. | `df5cf3e4f` |
| Last-use aggregate slot coalescing | Avoid same-block copies without sharing ownership flags. | Share same-type storage only for a final unborrowed source transfer to a fresh destination. Compare against original-IR interpretation. | 4,740/28,527 → 3,365/25,029 copy samples and 544,768 fewer image bytes. Native self-build was still 1.775× Rust opt0. | Kept. | The change preserved checked ownership and native/witness identity. The sample comparison did not isolate a wall gain. | `a49aceb34` |
| Fully unroll SHA rounds | Avoid loop and constant lookup costs. | Unroll 64 rounds with literal constants and rotate variable names in source. Hash the same bytes in two paired runs. | 226.615 → 345.231 and 224.233 → 341.374 ms/hash. Image 112,150 → 177,686 bytes. | Cut, source restored. | Both pairs regressed and dynamic bounds checks remained. | `f9e8eb6e5`, [source trials](../bench/hash.md#discarded-source-only-trials) |
| Hoist SHA buffers | Initialize the round constants and schedule buffer once per hash. | Change only source buffer placement and compare two matched hash runs. | 226.694 → 255.158 and 239.024 → 230.734 ms/hash. | Cut, source restored. | Mixed directions and neither pair cleared the original bar. | `f9e8eb6e5`, [source trials](../bench/hash.md#discarded-source-only-trials) |
| Literal instruction selection | Remove avoidable dynamic checks for proven literal operands. | Recognize single-write, unaliased shift/index constants after IR admission. | **6.68%** (222.540 → 207.671 ms/hash). | Cut under 10%. | Above the new nominal number on isolated SHA, with no qualifying whole-workload result. | `f9e8eb6e5`, [selector trials](../bench/hash.md#instruction-selection-experiments) |
| Word32-only selection | Reduce wide machine operations on proven 32-bit words. | Compare the isolated backend word32 change on exact-byte SHA. | **7.21%** (228.764 → 212.271 ms/hash). | Cut under 10%, followed by canonical-result selection. | Isolated SHA evidence applies to this narrower variant. | `f9e8eb6e5`, [selector trials](../bench/hash.md#instruction-selection-experiments) |
| Literals plus word32 | Combine the two smaller selector changes. | Run the combined backend change on exact-byte SHA. | **15.23%** (224.773 → 190.536 ms/hash). | Superseded and removed. | The rotation trial began from the restored baseline and selected a different mechanism. | `f9e8eb6e5`, [selector trials](../bench/hash.md#instruction-selection-experiments) |
| Exact rotate selection | Replace checked shift/mix sequences with a machine rotate when exact. | Recognize the checked sequence, preserve invalid paths and compare interpreter and native outcomes. | **29.02%** (260.475 → 184.880 ms/hash). | Kept. | The isolated gain cleared its bar and the differential controls passed. | `f9e8eb6e5`, [rotation selection](../bench/hash.md#exact-rotation-selection) |
| Canonical scalar results | Use typed loads and width-canonical native operations after rotation. | Select exact signedness/width and preserve overflow and shift checks where required. | **14.68%** (179.126 → 152.821 ms/hash). The combined retained selectors changed the frozen compiler comparison from 18.620 to 18.515 s. | Kept. | The isolated gain cleared its bar and exact original-IR/native checks passed. | `f9e8eb6e5`, [canonical results](../bench/hash.md#canonical-scalar-results) |
| Direct operand reuse | Reduce moves in scalar instruction selection. | Reuse existing operand locations on a matched SHA trial. | **5.33%** (167.857 → 158.903 ms/hash). | Cut under 10%. | The isolated trial exceeded the new nominal number. Regalloc evaluates a separate mechanism. | `f9e8eb6e5`, [selector trials](../bench/hash.md#instruction-selection-experiments) |
| Scaled address selection | Avoid explicit address arithmetic where the hardware can encode it. | Select scaled addresses on the fixed SHA input. | **6.87%** (156.532 → 145.781 ms/hash). | Cut under 10%. | The measured result covers the SHA workload. | `f9e8eb6e5`, [selector trials](../bench/hash.md#instruction-selection-experiments) |
| Eight-round SHA source blocks | Lower loop overhead with bounded source unrolling after native selection. | Group eight rounds in source and retain all paired SHA rows. | **9.09%** (162.585 → 147.802 ms/hash). | Cut under 10%, source restored. | The historical result clears the new nominal bar on isolated SHA. Whole-workload qualification remains open. | `f9e8eb6e5`, [eight-round trial](../bench/hash.md#eight-round-source-trial-after-native-selection) |
| Copied-operand fusion | Fuse two scalar reads into a following binary operation. | Match a three-instruction sequence on the integrated producer. Keep alias, type and trap controls. | **2.86%** (178.747 → 173.637 ms/hash). | Cut and reverted. | Below both bars even on the intended hot workload. | `a4b4ae4b7`, [fusion follow-up](../bench/hash.md#integrated-producer-follow-up-and-discarded-copied-operands-fusion) |
| Range/overwrite proofs and wrapping-add `LEA` | Remove provably redundant index checks or schedule zeroing, or use a non-destructive add. | Source/profile review identified bounded SHA loops, complete-overwrite obligations and the wrapping-add case. | No candidate timings. | Proposed. | A trial requires a concrete implementation with the original overflow, bounds, shift and effect behavior. | [SHA follow-up](../bench/hash.md#remaining-work-indicated-by-the-existing-profile) |

## Compiler and tooling costs

These experiments measured compilation, authenticated storage or command latency.
Their own workload and acceptance criteria govern their verdicts.

| Idea | Hypothesis / Bar | Method | Measured Result | Verdict | Why | Commit / Report Link |
| --- | --- | --- | --- | --- | --- | --- |
| Direct check after a live query | Avoid repeating source elaboration on exact hits without hashing the executable on a stale module. | Alternate five pairs on `examples/hello.vva` and three pairs per edit. Compare diagnostics and body counts. | Median 1.491 to 0.866 s and peak RSS 196 to 26 MB. Filtering on the entry alone raised module-edit time from 2.899 to 4.365 s. | Replaced entry-only filter with authenticated input checks. | Both entry and module edits now skip the expensive probe. All four bodies are checked on hits. | [Measurements and regression](../bench/live-query-catalog.md#direct-checks-after-a-live-query) |
| Live query catalog | Answer a second question on the same tree in under 2 s on devmain. | Compare three separate invocations per compiler on `examples/hello.vva`, starting empty. Compare stdout, stderr and status. | Second question 34.438 to 1.129 s, third 28.652 to 1.273 s. Repeating each question separately took 0.840 to 1.524 s warm. All answers matched across cold, warm and `--no-store` runs. | Kept | Revalidate the input closure and recheck original IR. First use still builds and writes the catalog. | [Measurement and costs](../bench/live-query-catalog.md#devmain-measurement-2026-12-26) |
| Ordered native preparation | Bound discovery work while preserving the exact emission order. | Compare each route against `e597fad9`, including fragment hits. Count visits separately from production builds. | The frozen compiler matched all 32,174 events and bytes. 605,580 slot tests became 32,156 pops with 694,094 heap comparisons. Feature predicates fell from 31,323,397 to 2,436,636 instruction visits. | Kept for bounded discovery. | Reverse chains avoid quadratic sweeps. Broad queues cost comparisons and application timings vary. | [Traces and paired builds](../bench/compiler-native-preparation.protocol.md) |
| One depth-first traversal with full checkpoint snapshots | Reuse the completed macro expansion prefix after a blocked invocation. | Check pinned Sōzu and compare recovered syntax and origins against the retry traversal. | Bin off reaches 129.35 s native. The attempt count drops from 93,925 to 893 and retains 762 expansions. | Traversal retained. Snapshot prototype superseded. | Exact recovery parity holds. Whole-arena rollback still dominates native time. | [Sōzu recovery](real-programs.md#macro-recovery-on-the-full-sōzu-roots) |
| Sparse macro parser undo with ordinary vector truncation | Record changed capture and origin slots in place of copying every prior record. | Repeat the native bin off check and sample the compiler. | 152.20 s native. The principal retain specialization accounts for 87.9% of samples. | Intermediate form superseded. | Each speculative rollback still rebuilds the retained arena prefix with the forward-drop library operation. | [Sōzu recovery](real-programs.md#macro-recovery-on-the-full-sōzu-roots) |
| Direct suffix removal from private syntax arenas | Make rollback work proportional to discarded syntax and capture writes. | Pop inert arena entries from the end while retaining the completed prefix. Compare full diagnostics and origin tables. | Native bin off falls from the 129.35 s traversal prototype to 1.88 s. Native lib off/on takes 3.77/5.05 s. | Kept. | Diagnostic bytes and retained origins match. Application vectors keep their ordinary drop-order contract. | [Sōzu recovery](real-programs.md#macro-recovery-on-the-full-sōzu-roots) |
| Checked proof, fragment and closed-result reuse | Reuse exact prior work on same, edited and unchanged inputs. | Authenticate graph-bound proofs, native fragments and closed observations. Resume changed free nongeneric bodies. Compare emitted bytes and run cold/warm gates. | Recorded cold/edit/unchanged times 23.011/7.791/0.953 s. Cold was 13.12% slower than the no-store control. The 535.033/156.966 s gate pair still missed the cold target. | Kept with the cold overhead recorded. | One body was reconstructed, the images matched and warm reuse saved work. | `be277dab5`, `4eef8920d`, `4d7bb759b`, `4048e172a`, [reuse report](../bench/compiler-store-integration.md) |
| Pinned snapshot queries before executable hashing | Read an authenticated historical snapshot within 100 ms per command. | Bind the producer through a pinned snapshot and use the narrow reader before live executable hashing. | 38/40 of the original v2 requests below 100 ms, maximum 207.807 ms, zero producer bytes hashed. | Kept, target missed. | Results retained historical authentication and bounded replies, with two measured latency misses. | `20d5f7e98`, [v2 queries](../bench/compiler-query-v2.md) |
| Query-local validated fact-page cache | Avoid repeated authenticated lookups for the same logical page. | Cache validated pages and authenticated absence per reader. Compare the old/new reader on the exact same snapshot. | Paired slice 92.990 → 53.726 ms, exact reply. All 40 follow-up commands were below 100 ms, maximum 53.525 ms. | Kept. | Byte parity held and the bounded follow-up cleared its command target. | `6c270fd6b`, [fact-page cache](../bench/compiler-query-cache.md) |
| Lazy semantic-index serialization | Reduce peak indexed-build memory. | Serialize pages when needed, preserving rooted logical bytes and the native image. | Peak RSS 18.535% lower at 10k and 21.223% lower at 100k. | Kept. | The memory improvement preserved payloads. The stored representation and its global work remained. | `ba27e90ad`, `88c2a0890`, [index pages](../bench/compiler-index-pages.md) |
| Authenticated snapshot containers | Remove large per-file metadata work from a one-body build. | Compare v2 per-node files and v3 containers at 10k and 100k with exact images and logical facts. | 100k build 10.38 → 5.33 s. Two snapshots used 1.23 GB versus 0.62 GB. | Kept with a space tradeoff. | Ordinary-body time improved and matched outputs. Full snapshot construction remained global. | `3d091f3c7`, [containers](../bench/compiler-query-container.md) |
| No-create cache reads | Avoid filesystem writes on absent read-only locators. | Compare copied-store build, pinned outline and absent-locator controls. | No file created on a candidate miss. The two unchanged-build means were 387.553 → 423.130 ms. | Kept for the read contract. | The miss-side effect disappeared. The small timing trial showed slower builds. | `08b94d9a5`, [cache reads](../bench/compiler-cache-reads.md) |
| Conditional source-reference recording | Skip export-only vectors on ordinary compilation paths. | Retain capture when indexing or editing needs it. Compare six exact emitted images per input. | Mean compiler wall unchanged at 20.173333 s. Peak RSS fell 0.772% on the compiler and 1.367% on a 100k fixture. | Kept. | Removed work with no reader in the ordinary path and retained exact output. | `bd8a9050a`, [source-reference capture](../bench/compiler-reference-capture.md) |
| Checkpoint fingerprint indexing | Remove repeated full-source scans for each file and type node. | Index first input paths, file IDs and function groups, and compare preimages with the original. | Seventeen exact unchanged-source fixtures and the full gate passed. Isolated wall time remains unmeasured. | Kept. | Lookup complexity improved while preserving the exact fingerprint preimages. | `31f412a0a`, [fingerprint indexing](../bench/compiler-fingerprint-index.md) |
| Buffered checked linkage and command-local input reuse | Lower the 1M/100k body-edit wall ratio to at most 2×. | Buffer relocations, share runtime identity, reuse validated input hashes and verify selected claims before publication. | 3.4008×, down from 3.97× in the prior cohort. | Kept, target missed. | Relative cost fell and the complete checks passed. The edit criterion still required further work. | `9083d316b`, [buffered linkage cohort](../bench/unit-scale.md#after-buffered-linking-and-command-local-source-validation) |
| Compact unit names and retained dependency requirements | Reduce repeated unit linkage and dependency restoration. | Compare compact physical names and reuse already validated requirement vectors. | The next 1M/100k edit ratio was 2.683673×, above the 2× criterion. | Kept, target missed. | The reduction moved toward the criterion with exact output and authentication controls. | [compact unit cohort](../bench/unit-scale.md#after-compact-native-names-and-retained-dependency-requirements) |
| Bounded relocation frames and interface restoration | Reduce retained/restored work to reach the fixed-frontier body-edit target. | Use ordinal object tables and per-object frames. Compare 100k/1M with one unit checked each. | 1.791667× wall and 1.794479× CPU. Subsequent cold 10M build 2,144.58 s at 321,088 KiB. | Kept, edit criterion passed. | The paired edit and gate passed, with exact native/Rust compiler bytes. | `17141303f`, [bounded restoration cohort](../bench/unit-scale.md#after-per-object-relocation-frames-and-bounded-interface-restoration) |
| Disk-backed authenticated unit metadata | Hold compiler RSS near the fixed checking frontier as unit count increases. | Move scheduling, input claims, bindings and diagnostics to authenticated scratch. Compare 33 and 385 units with equivalent output. | At 385 units, build RSS 67,544 → 35,340 KiB and wall 13.51 → 26.93 s. | Validated candidate, publication pending at backfill. | Reduced RSS with identical emitted/stored payloads. The wall cost is recorded for follow-up. | `55b118054`, [fixed-frontier run](../bench/unit-scale.md#at-fixed-checking-frontier) |
| Stream scheduling, scratch framing and final validation | Reduce wall time of disk-backed unit metadata. | Stream ready names and final input claims, reuse the active manifest, shorten keys and frame records once. | First 385-unit cold build 31.91 → 26.24 s and 38,796 → 40,020 KiB. Exact payloads and executable at both fixture sizes. | Validated follow-up, repeat pending at backfill. | The first pair reduced the disk-backed wall cost, with the RSS tradeoff and repeat still open. | `22e65f21b`, [fixed-frontier follow-up](../bench/unit-scale.md#at-fixed-checking-frontier) |
| Resume the frontend checkpoint for a same-shape nongeneric method edit | Re-infer only the changed method under exact owner, receiver and checked call contracts. The selected trial used the then-current warm edit and roughly 5% wall-time bar. | Check one document method edit and one compiler method edit with empty and warmed stores. Compare pinned caller authority, both engines and a widened dyn ceiling refusal. | Compiler unchanged warm 8.93 s, method-edit warm 50.21 s. The edit reuses 23,297 of 23,298 IR body proofs and still elaborates 6,498 definitions. In the explicit document split only `revision` is rechecked. | Next trial selected. | The self-check spends 46.492 s in frontend phases after the edit. The unchanged compiler already resumes the checkpoint. Changed methods miss its eligibility check. | [Warm implementation re-check](../bench/compiler-warm-check.md) |
| Replay an instantiated nongeneric implementation body | Meet the 15 s compiler warm-edit target with exact cold IR and stable call contracts. | Bind actual include results and the implementation owner. Re-infer the changed method, require exact concrete closure layouts and helper IR, compare the call skeleton and independently recheck. Run both producers on the same host and pinned source. | 42.03 → 9.52 s warm, down 77.3%. Fresh definitions 6,498 → 1 with one independent IR body check. Warm exports match cold, pinned authority is unchanged and the ceiling control refuses. A generic method falls back. | Kept. | The owner and literal changes alone still missed because the pinned method contains a closure. Its unchanged helper identity can be reused after exact reconstruction. | `020020948`, [Matched warm re-check](../bench/compiler-warm-check.md) |
| Verify methods independently of instance demand | Isolate the changed definition under stable declarations and concrete call structure. | Replay called and unused Counter methods, the compiler and a dyn document. Compare cold exports and invalid edits. | Each Counter edit rebuilt one definition. Both unused cases fell from 2,014 fresh definitions to one and rebuilt zero functions. The compiler still checked 29,901 IR bodies. | Kept for reduced frontend work. | Verifier targets protect abstract callers. Shared load limits timing conclusions. | `0599ef62`, [warm method edits](../bench/compiler-warm-check.md#method-definitions-and-concrete-demand-2026-12-18) |
| Declared host ceilings as unit contracts | Reuse callers after a host body edit inside a checked declaration. | Prove body containment before exporting the ceiling; retain non-host policy facts, authenticate restored rows and pin an unbounded identity. | The cf02bbe58 free-function baseline checked both units. The candidate document edit checked 1 and reused 1 in 1.24 s at 75,088 KiB; both engines and linked variants matched. | Contract/reuse target passed; no general wall-speed claim. | Stable host promises avoid incidental body-set invalidation without erasing computation-policy evidence. | [Declared-ceiling measurement](../bench/compiler-warm-check.md#declared-authority-as-a-unit-contract) |
| Cheap-first interpreter loan checks | Interpreted gate suites spend most of their time in `access()` (about 43% inclusive of an interpreted f32 profile) and `cell()`. | Keep the same conflict conjunction and first error, but test write-or-mutable first, then same occupant, then overlap, and build the permission closure at most once per access. Make `cell()` a plain match. Bootstrap fixed point and `tools/handoff-check.sh` against the base (43 suites) passed. One serial pair per suite, same tree and host. | Profiled interpreted f32 run 4m21s → 3m17s with identical output. `tools/proved-requires-test.sh` 21m39s → 19m05s (**11.9%**); serial `tools/f32-witness.sh` 16m29s → 14m08s (**14.3%**). | Kept. | Checker semantics unchanged and both suites faster. Next profile: `validate_value` 15.5% and `cell` 14.9% self, because `put()` revalidates and reparents every child on each whole-value store. | `03ca143068` |
| Scalar fast path in interpreter store validation | `put()` was thought to revalidate whole values on every store. | Count calls on the interpreted f32 witness: 32.5M stores, 95% scalar bits, 2.66M child locations validated in total. So the cost was per call. Give scalar bits a small type-kind match before the unchanged composite match; `kind()` is still checked first, so results and errors are unchanged. `tools/f32-test.sh` stores refused and accepted edge scalars for bool, u8, char, i8 and f32; a bool mutant fails it. Bootstrap fixed point and handoff-check (43 suites) passed. The host load average was 38–60 on 32 CPUs, so the old and new compilers ran side by side, with the start order alternating. | Against `03ca143068`: proved-requires 2863 → 2778 s and 2627 → 2509 s (**3.0%**, **4.5%**); interpreted f32 program user time 385.7 → 325.4, 381.1 → 324.3 and 382.9 → 320.5 s (**15.6%**, **14.9%**, **16.3%**), identical output. | Kept. | Every pair improved. The next counted cost is `access()`: 809M loans scanned for 47.9M accesses and 1.41B `ancestor` calls. | `dcb1c039cc`, `9ce52873ab` |
| Index live interpreter loans by cell | `access()` scanned every live loan: 809M loan checks and 1.41B ancestor walks for 47.9M accesses in the interpreted f32 witness. | Track per-slot live-loan targets and a count of live loans whose ancestor walk from their target visits the slot; route every parent change through `set_parent`. When no loan is counted beneath the accessed cell, check only the targets on its ancestor walk, in ascending tag order with the unchanged test; otherwise scan every loan. `tools/ir-loan-model-test.sh` refuses a whole read under a field loan, the lowest of two field loans and a field write under a shared whole loan, each with an accepted twin; two index mutants that pass the four older loan suites fail these. Bootstrap fixed point and handoff-check (43 suites) passed. The old and new compilers ran side by side, with the start order alternating. | Against `dcb1c039cc`: proved-requires user time 1474.9 → 1360.5 and 1407.8 → 1292.5 s (**7.8%**, **8.2%**); interpreted f32 program 178.3 → 102.7 and 196.5 → 109.2 s (**42.4%**, **44.4%**), identical output. Profile: `access` 43% → 16% inclusive. | Kept. | Same conflict rule and first error. Next by self time: `allocate` 8.2% (14.7% inclusive), `cell` 7.8%, `step` 6.2%. | `304870996a` |
| Reparent only cell-owning values in the interpreter | After the loan index, `allocate` led self time (8.2%, 14.7% inclusive): every stored value was reparented, and `reparent` cloned the child list first, although 95% of stores are scalar bits. | `allocate` and `put` reparent only aggregates, sequences, read regions and boxes; `reparent` walks children by position without a clone; a recycled slot is updated field by field, since `release` leaves it with no value and no parent. The per-allocation `kind()` check stays: unused invalid types must still be admitted. `tools/ir-loan-model-test.sh` stores a pair in a box and borrows its second field, then refuses an access to the boxed pair and to the box owner, each with an accepted twin; mutants that skip the allocate or put reparent, stop after the first field, or drop Box each fail it (two only through the new fixtures). Bootstrap fixed point passed; ir-loan-model, f32, disjoint-loans, affine-arrays and cells suites passed locally (full handoff-check left to hosted CI while compiler jobs used the host). The old and new compilers ran side by side, with the start order alternating. | Against `35afe461d0`: proved-requires user time 1197.1 → 1177.6 and 1307.8 → 1294.5 s (**1.6%**, **1.0%**); interpreted f32 program 131.0 → 122.9 and 132.3 → 126.5 s (**6.2%**, **4.4%**), identical output. Profile: `allocate` 14.7% → 10.9% inclusive, `put` 12.5% inclusive. | Kept. | Same refusals and first errors. Next: inline copies are 31.4% of self samples (values moved by value through `allocate`, `put` and `take`); `cell` 6.4%, `step` 6.4%, `kind` 3.9%. | `fbd5760fc9` |
| Box rare large interpreter payloads | Inline copies were 31.4% of self samples in the interpreted f32 witness. Enums take an 8-byte tag plus their largest payload, with no niche, and a move copies the whole width. | Join sampled copy sites to the selected IR (`profile --copy-sites`): of 39,471 copy samples, `Result<_, RunError>` at 616 bytes took 19,787, because `RunError` held an optional `HostFailure` with a 512-byte identity inline. `Value` at 200 bytes took 4,757 and `Option<Value>` 1,592, because `Guard` held two 96-byte references. Box both rare payloads; `Result` falls to about 96 bytes and `Value` to about 104. Checks and diagnostics are unchanged: world-test pins the interpreter's `R0007` write lines (a mutant that drops the failure fails it); cells-test refuses a mutant that swaps guard owner and lease; a mutant without the shared-owner test is equivalent, because the owner's type must already be the guard's shared reference. Bootstrap fixed point passed; cells, ir-loan-model, f32, disjoint-loans, affine-arrays, unix-stream and world-test passed locally. The old and new compilers ran side by side, with the start order alternating. | Against `5fb8ded7ce`: proved-requires user time 1279.4 → 1208.4 and 1014.4 → 958.6 s (**5.6%**, **5.5%**); interpreted f32 program 85.2 → 62.0 and 93.7 → 68.4 s (**27.2%**, **27.0%**), identical output. In a three-way pair, guards alone gave 114.7 → 100.5 s and both 80.5 s. | Kept. | Same refusals and messages. Next: `Reference` (96 bytes, set by `Option` tags) now sets the width of `Value`; `Work` (160 bytes) and `Access` (104) are the next copied types. | `206195ec8e`, `16469f0bbf` |
| Drop enum tags from interpreter reference options | After unit 4, `Reference` (96 bytes) set the width of `Value` (104), and `Access` was 104 bytes. Their `callable`, `witness` and `extent` fields were `Option`s, each paying an 8-byte tag with no niche. | Keep table indices in `Slot` with `usize::MAX` as none, and extents in `Span` with `start == usize::MAX` as none; `count == 0` cannot mean none, because an empty range view is real and differs from the whole sequence. `Loan` uses `Span` too. No allocation is added. `Reference` falls to 72 bytes, `Value` to 80 and `Access` to 80. The unchecked-IR `empty-range-extent` case keeps `whole[1..1]` and a nested `tail[1..1]` empty. Mutants: reading `count == 0` as none fails only that case; letting index 0 collide with none fails cells, dyn-trait and borrowed-callable; a start-0 sentinel fails five suites. Bootstrap fixed point passed; ir-loan-model, affine-arrays, disjoint-loans, cells, dyn-trait, borrowed-callable, lending-callables, opaque-callable-return, f32, world-test and unix-stream passed locally. The old and new compilers ran side by side, with the start order alternating. | Against `def3b2d5ff`: proved-requires user time 1072.6 → 1060.3 and 978.3 → 967.8 s (**1.1%**, **1.1%**); interpreted f32 program 77.5 → 73.6 and 78.0 → 74.8 s (**5.0%**, **4.1%**), identical output. | Kept: a consistent gain with no added allocation or behavior change. | Same refusals and messages. Next: `Work` (160 bytes) is the widest copied interpreter type; profile its copy sites before changing it. | `2a997ce3ca` |
| Pair gate inlining policies | Batch 4,544 roots and share front-end work for 4,111. | Run two cold gates on the same four CPUs at `f24afcf5`. Compare both policies, both engines, artifacts and a one-byte dependency edit. | Paired suites used 44.2% less wall time and 44.5% less CPU. Full gate wall fell 11,868.50 → 9,467.74 s and CPU 38,778.88 → 30,312.82 s. | Kept. | All 10,538 requests ran fresh. Other suites also varied. | [Gate comparison](../bench/gate-cost/README.md) |
| Cache final callee address flags | Avoid repeated operand walks without changing an inlining decision. | Compare programs, mappings, images and paired timings at `e597fad9` with limit 64. | Compiler callee analyses fell from 105,576 to 18,386. Inlining averaged 2.565 → 2.215 s across 12 pairs. | Keep for reduced analysis work. | All decisions matched. The all-distinct transform cost 5.9% more at the median. Complete build differences were inconclusive. | [Inliner measurements](../bench/compiler-inline-analysis.protocol.md) |
| Rejected inline candidate | How much checking follows the first error? | Time a no-store compiler build at inline limit 64 and profile the second admission separately. | 82.881 s recheck after a 3.506 s transform. Body checking accounts for 82.72% of candidate samples. | Diagnosis only. | The first failure leaves 18,245 changed bodies to check. Test stopping at that failure for the private optimizer decision. | `e597fad9`, [replay and controls](../bench/compiler-admission/README.md) |
| Stop at the first ordinary candidate refusal | Can the checker skip later diagnostics when only selection consumes the verdict? | Compare both policies in one private producer, inline limit 64, no store, one reserved CPU. Check public and roundtrip diagnostics and fallback bytes. | Candidate 66.789 → 4.692 s and wall 252.841 → 187.950 s in one pair. | Pilot only. | Both images and selections match. Repeat with alternating order and accepted workloads. | `e597fad9`, [first-refusal pilot](../bench/compiler-admission/README.md#first-refusal-pilot) |
| Ordinary first refusal in the compiler | Does the fallback win survive reversing build order, and what happens on success? | Alternate uninstrumented producers on one reserved CPU and compare exact images and stable stats. | Rejected self-build wall −21.58% and −29.77%. Accepted document tree median paired wall +7.43% in 10 pairs, +1.88% in 40 further pairs. | Local candidate. | Keep the claim specific to the rejected compiler. Monitor accepted builds and memory. | `b3fe5cec`, [matched builds](../bench/compiler-admission/README.md#alternating-production-builds) |
| Admit the compiler's inline64 candidate | The checker refused 17 bodies of the compiler's limit-64 candidate, so limit 64 emitted the limit-0 image. Removing the refusals should recover the inline64 gain. | Keep a sealed type's members as calls outside that type. Copy the stored shared reference before the item borrow in the slice and ordered-map iterators. One producer builds the same source at limits 0 and 64. A private observer keeps every body's diagnostic and the previous compiler checks the whole candidate with no reuse. Time three paired fixed-source executions in the order 0,64,64,0,0,64 on one reserved CPU. | Refused bodies 17 → 0, with 106,070 expansions in 18,937 functions admitted. Mean wall 140.57 → 120.58 s (**14.22%**); the pairs gave 18.20%, 16.09% and 8.27%. All six outputs equal the fixed point. The producer grew 46.74% (45,205,469 → 66,332,637 bytes) and one construction took 257 s against 144 s. | Pilot only. The default stays zero. | Every pair improved, but the spread is wide and host load rose during the last sample. Repeat with the handoff gate before a policy change. | `53a81694` |

## Earlier execution generations

Git preserves these decisions with the workload and runtime that produced them.
Their results describe those generations.

| Idea | Hypothesis / Bar | Method | Measured Result | Verdict | Why | Commit / Report Link |
| --- | --- | --- | --- | --- | --- | --- |
| Offline PGO | Use an offline workload to select optimized code. | Compare roadmap choices for the former runtime. | No retained timing for the PGO route. | Cut by product decision. | The prior runtime selected adaptive local JIT specialization. | `f925301bf` |
| Automatic baseline JIT admission | Repeated hot native entry would pay for runtime transitions. | Compare the VM, automatic admission and forced baseline in a three-run runtime matrix. | Scalar wall medians 474 ms VM, 1,700 ms automatic, 245 ms forced baseline. Automatic `bench` 3,493 ms versus 1,005 ms VM. | Cut. A single synchronous baseline attempt replaced repeated transitions. | Automatic runs paid frequent entries and VM fallbacks on the measured route. | `24e6e3f72`, `698b40aa9:docs/performance.md` |
| Verified optimizing JIT | Checked value reuse could clear forced optimization and scalar regression criteria. | Run the forced and baseline matrices with independent result and proof checks, retaining a failed scalar sentinel and the rerun. | First native scalar sentinel 1.069928× baseline versus a 1.05 ceiling. Rerun forced workload 2.985× faster in native time and 1.479× in process wall. Post-cutover scalar and launch sentinels later failed. | First rejected, then adopted for forced runs, then removed. | A later representative matrix showed 244 versus 245 ms and 251 versus 244 ms for optimized versus baseline on the two admitted workload cells. Automatic promotion stayed disabled. | `1f9999854`, `ccf53f193:docs/decisions/proof-based-optimizing-jit.md`, `c17008ffa`, `698b40aa9` |
| Eliminate redundant native frame transitions | Reduce runtime calls at scalar frame entry and before noncollecting calls. | Cache stack bounds, skip publication for proven noncollecting scalar closures and fold the mandatory entry poll into registration. | After the poll change the focused native scalar median was 7.974070 ms, 4.264% above the retained baseline and within the 5% regression ceiling. | Kept in the historical tier. | Exact entry, poll, root and stack behavior passed. The sentinel was a regression check. | `960ac3308`, `cc967ff7e` |
| Direct rounded `I64` to `F64` conversion | Replace a heap callback with an exact machine conversion for the infallible operation. | Select `cvtsi2sd` and check numeric contracts, generated code and the historical tier sentinels. | Numeric controls passed. The same-commit proof optimization passed its speed gate and the cross-commit scalar native/process sentinels failed. | Lowering landed in that generation. Automatic promotion stayed cut. | The operation preserved numeric behavior. The bundle's sentinels supplied no isolated attribution to this change. | `ed3655937`, `c17008ffa` |
| Persistent native image cache | Cut warm first-native entry by 20% and process p50 by 10% across representative workloads. | Run 30 samples per workload/condition, including disabled, cold-miss and warm-hit arms. | Eligible warm wall ranged from 0.12% faster to 2.15% slower. Cold p50 regressed 16.92–45.82%. Two workloads had no eligible artifact. | Cut and removed. | No eligible workload met the warm or cold rules. Best measured break-even was 137 runs. | `90aae65fc`, `2b2cfbf6b:docs/vision/experiments/c8-persistent-native-image-cache-rejected.md` |
| Inline capture-free function values | Carry identity without allocating traced closure storage for this subset. | Use inline values with no environment, with focused runtime and workspace verification. | Correctness checks passed. No isolated wall result in the implementation record. | Kept in that generation. | Capture-free values need no closure environment. | `2d694a665` |
| In-place terminal moves and uniquely owned concatenation | Avoid redundant value retention and byte copies. | Use bounded liveness for terminal moves and reuse uniquely owned byte storage. | Historical implementation and correctness checks, no isolated paired wall result in the implementation records. | Kept in that generation. | Ownership and liveness supplied the required reuse proof. | `30e0455b4`, `b8b0e356a`, `0f0f4d920` |
| Native blocked generic folds | Reduce callbacks and indexed traversal on an existing entry list. | Compare matched consumer strategies and independent output/accounting on one artifact. | At 16,384 entries, standard same-list fold 522.617 ms versus blocked-eight 342.668 ms. The empty case slowed from 0.133 to 0.175 ms. | Kept as a historical opt-in implementation. | The large-case win and empty-case cost supported keeping consumer choice. | `eb421a699`, `92330dc65:examples/map-entry-projection/consumer-fold/study.md` |
| Pure tail execution in constant control space | Replace eligible graph activations when only a return continuation remains. | Derive eligibility independently in bytecode preparation and reference evaluation. Compare successful and pending-work cases. | At 256, 4,096 and 8,192 items, the VM retained two control frames and the reference retained three. | Kept in that generation. | Matched results and bounded live control state held on all three scales. | `848346ea1:docs/performance.md` |
| Exact self-tail local-slot reuse | Remove a replacement allocation from an eligible self-tail transfer. | Compare 48 processes and 480 validated invocations and assert buffer identity and custody. | One replacement buffer removed per eligible transfer. Warm medians 93.08 → 95.41 ms (mapping), 14.12 → 14.30 ms (countdown). | Accepted for allocation behavior in the prior VM. | The allocation result was exact. The timing pairs established no reliable speedup. | `0315632b1`, `58132fc98:docs/status.md` |
| Bounded native algebraic and map/fold rewrites | Simplify native emission while preserving the prior metered execution model. | Derive checked rewrites without editing metered bytecode and compare ELF execution against both evaluators. | Both 29-run verification inventories passed. No isolated wall result in the implementation record. | Kept in that generation. | Exact differential and publication controls passed. | `b83b6dd5d` |
| Raw scalar words | Avoid allocation for intermediate integer values in the maintained native emitter. | Compare both emitters for 4,096 and 8,192 iterations under an independently checked result. | Scalar and identity routes used 6 requests in the maintained emitter versus 12,297/24,585 in the Rust emitter. | Measured design advantage, further representation planning deferred. | The probe counted requests for one fixture. Invocation wall time remained open. | `7f7cdc776:docs/decisions/20261109-native-scalar-allocation.md` |
| Raw integer graph ABI and slots in the Rust emitter | Remove the boxed scalar traffic identified by the raw-word probe. | Derive slot representations across control flow. Keep adapters and boxed fallback where required, then repeat the probe. | At 8,192 iterations, scalar/identity requests 24,585 → 6 and byte-slice requests 32,777 → 8,198. | Kept in that generation. | The paired allocation probe and behavioral and source-generation controls passed. | `acf740271`, `5fa32f407:docs/decisions/20261109-native-i64-slots.md` |
| Reusable backend locals and iterative destruction | Reduce interpreter/backend transient storage and avoid recursive host destruction. | Reuse local slots and walk owned structures iteratively in the previous generator. | No matched timing in the implementation record. | Kept in that generator. | The implementation bounded host traversal stack use and reused storage. | `6998f1b5d` |
| Geometric linear-memory growth | Avoid a collection on each page-growth request in the former runtime. | Change the allocator only, retry exact size on refusal and compare matched large-list medians. | 35M total median 21.713 → 4.459 s, pressure collections 14,230 → 1. The 50M case still failed during destruction. | Kept in that runtime, retired at the direct-native cutover. | Amortized growth removed the measured cliff. The newer backend has its own allocation contract. | `c60c3cbaf`, `57ea0dcfd` |
| Operand caching, compact repeats and dead function emission | Avoid stack traffic, expanded array IR and unreachable emitted code in the prior generator. | Cache the top operand, lower repeats to one operation and omit unreachable functions. | Hello ELF 9,393,606 → 83,398 bytes for the bundle. Both 16- and 8,192-element repeats used six locals and eight operations. | Kept in that generator. | The representation and size controls passed. The bundle result does not isolate the operand cache. | `964ceae03:docs/status.md` |
| Allocator size class in the allocation header | Avoid recomputing a class on release. | Keep the class in the existing header and index release directly. Compare two native generations. | 40.39/40.15 → 36.79/35.95 s, with unchanged corpus outcomes. | Kept in that generator. | Two faster generations reproduced compiler bytes and retained native corpus parity. | `6648d4089` |

## Warm-check topology follow-up (2026-12-01)

Same source revision and native inline64 producers as the warm-check follow-up.
SHA trials were isolated 100 MiB exact-digest tests; timings are user seconds.
The earlier source-only cuts were retested on the current producer, not on the
historical frozen compiler. None changes the cryptographic implementation.

| Idea | Method | Result | Verdict |
| --- | --- | --- | --- |
| Eight-round rotating roles | Remove role assignments with limited unrolling | 1.08, 1.00 to 0.91, 1.11 | Cut: noise |
| Full scalar constant-schedule unroll | Literal constants and helper calls | 0.95, 1.00 to 1.17, 1.21 | Cut: slower |
| Wide duplicate-word rotations | Replace 32-bit shift/or with 64-bit shifts | 0.96, 0.93, 1.14 to 1.56, 1.33, 1.42 | Cut: slower; existing native rotate selection |
| Retained compression scratch | Avoid per-block schedule and constant initialization | 1.03, 0.92, 1.08 to 1.32, 1.07, 1.17 | Cut: slower |
| Canonically compact topology scalars | Preserve all fields, use minimal base-128 words and explicit collection framing | Six alternating warm edits per producer: 12.418 to 11.542 s (7.06%); key hashing 2.125 to 1.254 s; RSS +0.85% | Keep: matched paired warm reduction; single unmatched cold/warm samples remain load-confounded. [Warm-check follow-up](../bench/compiler-warm-check.md#compact-topology-encoding-2026-12-01) |

## Authored-file parse reuse (2026-12-01)

| Approach | Measured result | Verdict |
| --- | --- | --- |
| Authenticated per-file arena suffixes, temporary decoded arenas | First novel edit load/parse 3.327 -> 2.349 s, wall 11.50 -> 11.71 s | Rejected: not half the phase and wall did not improve. |
| Direct transactional suffix append, fast canonical varint decoding, individual envelopes | Six novel paired edits: load/parse 2.405 -> 1.407 s, wall 8.412 -> 7.560 s | Insufficient: 41.5% parse reduction. Individual files caused 315 budget-header probes and 575 ms metadata in one warm probe. |
| Bounded 32-file authenticated packs with exact file keys | Six paired edits: load/parse 2.216 -> 0.966 s (-56.41%), wall 7.828 -> 6.803 s (-13.09%), 312/313 files reused, 1/23,567 IR bodies checked | Kept. [Matched authored-file benchmark](../bench/compiler-warm-check.md#authored-file-parsing-follow-up-2026-12-01). |

## Resolution replay follow-up (2026-12-01)

| Approach | Measured result | Verdict |
| --- | --- | --- |
| Authenticated resolution projection and stable arena patch for resolution-inert literal edits | Six paired edits: resolution 0.652 -> 0.236 s (-63.85%), wall 5.840 -> 5.423 s (-7.13%); cold publication adds cost | Keep conservative producer-only subset; misses 0.2 s target, does not claim arbitrary body/interface incremental resolution. [Matched benchmark](../bench/compiler-warm-check.md#producer-only-resolution-replay-2026-12-01). |

| Arithmetic/binding resolution projection, synthetic iteration annotation identity, shared current frontend index | Complete six-real-edit independent run: wall 47.423 -> 40.598 s; arithmetic 38.22 -> 5.23 s, rename 42.16 -> 5.44 s, each checking one body. Four topology-changing edits still miss. Host loads differ. | Conservative partial slice; not a general source-local lookup index or half-phase reduction. [Expanded benchmark](../bench/compiler-warm-check.md#topology-preserving-arithmetic-and-binding-edits-2026-12-01). |

| Relocate authored expression, pattern and block suffixes | Pinned 315-file compiler, four structural edits: parsed files 87 to 1 per edit, load/parse mean 1.578 to 1.301 s (-17.6%); wall 62.087 to 65.662 s under changing shared load. Exact full-Program differential control passes. | Keep bounded parse reuse only; no end-to-end speedup or shifted frontend replay claimed. Other arena bases remain exact. |

## One name catalog with indexed imports (2026-12-23)

Self-hosted compilers built by the stored seed with `--inline-limit 64` check the compiler source of
`8f790251` without a store. Counts are user instructions of the whole check, so host load does not change them.

| Compiler | Instructions | Name resolution |
| --- | --- | --- |
| `8f790251` | 5,089 G | 29.5 s |
| `112d0f1c` | 6,223 G | 67.9 s |
| `112d0f1c` with this change | 3,184 G | 2.6 s |

Every macro path lookup rescanned all imports and searched the modules by name, so one catalog cost
quadratic time. Constant evaluation had added a second catalog to resolution. Imports are now indexed by
owner and alias, and resolution lists the constant uses with the catalog it has. Kept. Exit status and
output are equal before and after on all 5,552 `.vva` files in `tests`, `examples` and `library`.
A check still builds seven catalogs, most of them after resolution.

## Declaration-relative width replay (2026-12-01)

Keep the raw nonbody partition, file/module/function owner identity, exact
arena ordinals, written type spellings and all located IR coordinates.
An interior multiline literal can change its byte width without changing
these coordinates; the producer can re-infer the changed definition and
reuse independently checked peers. Focused width, header and line controls
match cold IR and diagnostics. Closure labels use their owning declaration
ordinal and structural site ordinal instead of global expression indices.
This is not arbitrary arena relocation: inserted statements and line shifts
still miss, and checker keys remain location-sensitive. Keep this bounded
slice; do not generalize it by dropping location or arena checks.

## Batch worker syntax reuse (2026-12-16)

A store-backed batch worker keeps the exact key and syntax of each embedded
library file's first eligible fresh parse while a later source row remains,
and installs it on an exact key match ([`worker.vva`](../src/syntax/parse_cache/worker.vva),
[`fragment.vva`](../src/syntax/parse_cache/fragment.vva)). Whole outcomes,
policy sharing and authenticated store restores run first; a failed
installation or a charge beyond 16 MiB falls back to the ordinary parser.
The cap counts retained paths, keys and syntax only, not encoding scratch,
allocator overhead or RSS. Statistics report table hits as
`parse_files_memo`, apart from `parse_files_parsed` and `parse_files_reused`.

| Policy | Measured result | Verdict |
| --- | --- | --- |
| Capture the first eligible parse | Four conformance streams, three rotations: worker CPU 4,791.38 -> 4,063.70 s (-15.19%), wall 1,261.40 -> 1,064.11 s (-15.64%); 1.841 ms per hit against 5.596 ms local break-even; 2,381,526 retained bytes per worker; mean peak RSS +4,187 KiB | Kept. Needs no key-only state. |
| Capture on the second compatible miss | CPU -17.00%, wall -17.41% against off; direct comparison with first changed sign across rotations (6.71%, 0.98%, -1.65%); same retained bytes | Not kept: no consistent CPU or memory preference over first. |

(measured: private staged compiler of `547193a7` at parent `1cf1adc6`,
reports/vva-worker-memo-astra-1215). The landed compiler drops the private
switches and observers; it was requalified against a control built on the
same parent for ordered output in one- to three-source, IR, edited and
mixed streams, cold, warm and without a store, and for the conformance and
diagnostics suites.

## Llama example kernels (2026-12-18)

Workload: [`examples/llama`](../examples/README.md#llama-2-inference) on
stories15M, greedy, prompt "Once upon a time", one process per run on an AMD
Ryzen 9 9955HX. Oracle: byte-identical text from upstream llama2.c.
A sampling profile of the one-row source put 83.3% of samples in
`math::matmul`; 14.0% of self samples were emitted check instructions.

| Approach | Measured result | Verdict |
| --- | --- | --- |
| Four rows share each `x[j]` load; each row keeps ascending summation | 128 tokens: decode 5.79 -> 3.09 s (-46.6%), text identical on stories260K and stories15M | Kept (`a5edda06`). |
| Eight rows per pass | 128 tokens: decode 3.19 s against 3.09 s for four rows | Not kept. |

With four rows, five interleaved 256-token runs gave median decode rates of
34.0 tok/s for valvalia and 155.9, 171.5 and 167.7 tok/s for llama2.c built
with gcc 13.3 `-O2`, `-O3` and `-O3 -march=native`
(measured: `tools/llama-reproduce.sh` at `12c3a1a8`, load average 6.9).
gcc's `-fopt-info-vec` reports the llama2.c matmul loop (run.c:224) vectorized
at `-O3` and `-O3 -march=native` but not at `-O2`, and all three builds produce
the same text. valvalia emits scalar code with per-element checks.

## Hardware square root (2026-12-23)

`f64::sqrt` was an integer root over u128 and `f32::sqrt` a binary search over
bit patterns. Both are now the checked `f32_sqrt` and `f64_sqrt` operations,
emitted as SQRTSS and SQRTSD followed by the usual NaN canonicalization. The
interpreter keeps an integer rule, so the engines stay independent.

Minimum user plus system time of five one-thread runs on devmain, load about 45,
at inline limit 0. Output bytes were identical in every row.

| Program | Before | After | Rust -O |
| --- | ---: | ---: | ---: |
| particle fluid, 400 particles, 150 steps | 2.930 s | 0.711 s | 0.120 s |

Five other programs that take no square root stayed within run-to-run noise.
Native results matched the software root on 12,000,000 random inputs and on every
exponent, zero, subnormal, infinity, negative and NaN case.

## Aggregates in the caller's storage (2026-12-23)

In the profiles of six ordinary programs, copies of returned structs led the
copy samples (39 to 52%), then copies of by-value parameters (17 to 23%). Now
a returned local is built in the caller's result storage. An unwritten by-value
parameter is read from the caller's storage. A copy of a value that is never
written again shares it. Every borrowed or uncertain case is still copied.

User instructions of one run at inline limit 0, counted by the kernel on
devmain. Output bytes were identical in every row.

| Program | Before | After | Change |
| --- | ---: | ---: | ---: |
| particle fluid | 6.69 G | 6.11 G | −8.7% |
| order report | 28.83 G | 26.93 G | −6.6% |
| SAT solver, 150 variables | 12.51 G | 11.54 G | −7.8% |
| SAT solver, 200 variables | 61.38 G | 56.61 G | −7.8% |
| script interpreter | 6.83 G | 6.47 G | −5.3% |
| ordered store | 1.62 G | 1.58 G | −2.5% |
| state explorer | 21.04 G | 20.69 G | −1.7% |

Cycles fell more than instructions, because one repeated-move instruction copies
many words, but the host was busy and the cycle counts vary by several percent.
The six executables shrank from 1,614,496 to 1,540,768 bytes. Random IR programs
matched the interpreter in 4,650 cases. The same generator found 10 differences
in 274 programs when the check for a result over an argument was removed.

## Inlining in ordinary builds (2026-12-23)

`build` now inlines bodies of at most 32 IR operations when no limit is given,
through the same rechecked candidate as `--inline-limit`. Commands that run,
test or reduce keep zero, so both forms stay under test. User instructions of
one run on devmain, with identical output bytes:

| Program | Limit 0 | Limit 32 | Change |
| --- | ---: | ---: | ---: |
| particle fluid | 6.11 G | 4.50 G | −26.4% |
| order report | 26.93 G | 23.64 G | −12.2% |
| SAT solver, 150 variables | 11.54 G | 9.22 G | −20.1% |
| SAT solver, 200 variables | 56.61 G | 45.04 G | −20.4% |
| script interpreter | 6.47 G | 6.05 G | −6.5% |
| ordered store | 1.58 G | 1.44 G | −8.9% |
| state explorer | 20.69 G | 19.44 G | −6.0% |

The six executables grew from 1,540,768 to 1,577,632 bytes. Building them took
2.4% fewer compiler instructions (241.1 to 235.3 G), although the changed bodies
are checked again.

## Six programs after the three changes (2026-12-23)

The square root, the caller's storage and ordinary inlining together. Minimum
user plus system time of four interleaved rounds (60 for the ordered store),
four processes at a time on CPUs 24 to 31 of devmain, load about 43. "Before"
is the compiler without the three changes at its old default, "after" is an
ordinary `build` now. Output bytes were identical.

| Program | Before | After | Change | Rust -O | Before / Rust | After / Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| particle fluid | 2.612 s | 0.353 s | −86% | 0.094 s | 28 | 3.8 |
| order report | 2.773 s | 1.991 s | −28% | 0.164 s | 17 | 12 |
| SAT solver, 150 variables | 1.177 s | 0.681 s | −42% | 0.061 s | 19 | 11 |
| SAT solver, 200 variables | 6.066 s | 3.882 s | −36% | 0.274 s | 22 | 14 |
| script interpreter | 0.603 s | 0.488 s | −19% | 0.128 s | 4.7 | 3.8 |
| ordered store | 0.088 s | 0.072 s | −18% | 0.007 s | 12 | 10 |
| state explorer | 1.716 s | 1.477 s | −14% | none | | |

The Rust state explorer answers a stronger question in fewer states, so its time
is not comparable.

The compiler's own build did not get slower. The compiler before and after the
square root and storage changes, each emitted at inline limit 64, built the same
source at limit 0 side by side: 3,683.7 to 3,653.4 G user instructions and 419.6
to 417.0 s of CPU time, which is within noise. The output shrank from 53,709,377
to 50,928,193 bytes. Peak memory was 2.50 and 2.58 GB.

## Enum tests that are already decided (2026-12-23)

An iterator step builds `Some(x)` or `None`, and the caller tests it at once.
After inlining, the pass in `src/optimizer.vva` drops a test when every path to
it knows the variant. When only the branches of the preceding `if` know, it
moves the test into them and copies at most 16 instructions. The payload then
goes straight to its arm, and an enum that nothing reads is deleted. The
candidate is rechecked like any other inlining. The recheck does not prove which
arm runs, so random programs compare it with the original interpreter.

A refused candidate used to lose every inlined call in the program without a
word. The first version of this pass was refused for guarded matches, which
includes the compiler itself. The pass now also decides a test that was stored
before its branch. If the recheck still refused, it checked a second candidate
that had the calls but kept the tests. [Later](#a-refused-function-costs-only-itself-2026-12-25)
only the refused functions paid. `--stats` counts every candidate. The pass visits
at most 256 instructions for each one in a function, then leaves the remaining
tests alone. Without that limit, one function with 640 tests of the same value
spent 8.7 s in this pass. It now spends 0.09 s and keeps most of those tests.

In a byte scan written with and without the enum, the two loops now take the
same time: 4.98 and 5.20 ms, minimum of 18 trials each on devmain.

The six programs gain little. User instructions of one run, with identical
output bytes:

| Program | Before | After | Change |
| --- | ---: | ---: | ---: |
| particle fluid | 4.50 G | 4.40 G | −2.2% |
| order report | 23.64 G | 23.63 G | 0.0% |
| SAT solver, 150 variables | 9.22 G | 9.21 G | −0.1% |
| SAT solver, 200 variables | 45.04 G | 45.02 G | 0.0% |
| script interpreter | 6.05 G | 6.04 G | −0.2% |
| ordered store | 1.44 G | 1.44 G | −0.1% |
| state explorer | 19.44 G | 19.42 G | −0.1% |

They keep 1,148 tests of a whole local. 655 of these start a block, such as a
later arm of the same match, and 339 follow a call that stays a call. The six
executables shrank from 1,577,632 to 1,565,344 bytes.

The compiler reproduces itself at limits 0 and 64. Side by side on devmain, the
compilers before and after built the same source at limit 64 in 640.5 and 629.3 s
of CPU time, which is within noise. That output shrank from 75,780,725 to
75,096,693 bytes. Peak memory was 2.35 and 2.37 GB. The rewrite itself, with the
tests, took 8.9 s of elapsed time, up from 6.3 s.

## Shorter native code for scalars, copies and checks (2026-12-24)

The emitter used to load both operands of every operation into fixed registers,
form the address of every place in a register, and jump over a trap call after
every check. It now does less work for the same checked IR:

- A check is one branch that is not taken. The trap call, with its own source
  position, and the replacement of a NaN result sit after the function body.
- A comparison that an `if` consumes sets the flags for one branch.
- A local with one definition that is a constant has no register and no slot.
  Instructions hold its value where it fits in 32 bits.
- Loads, stores and copies use a base register and a distance. An index is
  scaled by the address where the element size allows it.
- Copies up to 256 bytes go through registers, every load before every store.
  The limit was 128. `mem::replace` swaps words, not bytes.
- An unsigned division by a constant power of two is a shift or a mask.

No checker or interpreter rule changed. User instructions of one run on devmain
against the compiler before the enum test change, with identical output bytes:

| Program | Before | After | Change |
| --- | ---: | ---: | ---: |
| particle fluid | 4.50 G | 2.53 G | −43.7% |
| order report | 23.64 G | 17.69 G | −25.2% |
| SAT solver, 150 variables | 9.22 G | 4.62 G | −49.9% |
| SAT solver, 200 variables | 45.04 G | 22.11 G | −50.9% |
| script interpreter | 6.05 G | 4.09 G | −32.4% |
| ordered store | 1.44 G | 0.90 G | −37.4% |
| state explorer | 19.44 G | 13.91 G | −28.4% |

Minimum user plus system time of four interleaved rounds (60 for the ordered
store), four processes at a time on devmain, load about 50:

| Program | Before | After | Change | Rust -O | Before / Rust | After / Rust |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| particle fluid | 0.394 s | 0.304 s | −23% | 0.096 s | 4.1 | 3.2 |
| order report | 2.283 s | 1.576 s | −31% | 0.159 s | 14 | 9.9 |
| SAT solver, 150 variables | 0.710 s | 0.516 s | −27% | 0.066 s | 11 | 7.8 |
| SAT solver, 200 variables | 4.248 s | 2.460 s | −42% | 0.304 s | 14 | 8.1 |
| script interpreter | 0.606 s | 0.450 s | −26% | 0.143 s | 4.2 | 3.1 |
| ordered store | 0.071 s | 0.055 s | −23% | 0.008 s | 9 | 7 |
| state explorer | 1.772 s | 1.304 s | −26% | none | | |

The six executables shrank from 1,565,344 to 1,279,782 bytes.

The compiler itself gains too. Two self-built compilers, before and after, built
the same source side by side on devmain: 549.6 s became 353.0 s of user time
(−36%), with a peak of 3.76 GB against 3.86 GB. The compiler built with inline
limit 64 shrank from 75,096,693 to 63,435,521 bytes.

Random programs compared native code with the interpreter: every operator, width
and edge value, and checked IR over mixed aggregates, enums, references and
slices. They found no difference. UEFI images now use the vector registers for
copies too. No emulator was at hand, so only the hosted check runs those.

## Registers across memory accesses (2026-12-24)

A reference used to stay in the frame because it was dereferenced, and any
memory access emptied all five caller-saved registers. Samples of the six
programs showed 15% frame loads and stores and 14% register moves. Now:

- A reference to a sized place stays in a register and is the base address.
- Each operation names the caller-saved registers it changes. Operations that
  may call still change all of them.
- When registers run out, the value with the least use goes to the frame. A use
  counts eight times as much in each deeper loop.
- A copy, a whole reborrow or a cast that keeps the bits shares the register of
  its source while neither changes. `i = i + 1` is one addition and its check.
- A comparison reaches its `if` through `!` and through drops that emit nothing.
  An arm that only leaves or repeats a loop is one branch.
- `[x; n]` of scalars stores words. It was a loop over single elements, 15% of
  the samples of the state explorer.

No checker or interpreter rule changed. User instructions of one run on devmain,
with identical output bytes:

| Program | Before | After | Change |
| --- | ---: | ---: | ---: |
| particle fluid | 2.53 G | 2.01 G | −20.7% |
| order report | 17.69 G | 11.42 G | −35.4% |
| SAT solver, 150 variables | 4.62 G | 3.38 G | −26.8% |
| SAT solver, 200 variables | 22.11 G | 16.19 G | −26.8% |
| script interpreter | 4.09 G | 2.99 G | −26.9% |
| ordered store | 0.90 G | 0.55 G | −38.3% |
| state explorer | 13.91 G | 7.36 G | −47.1% |

Minimum user plus system time of interleaved rounds (60 for the ordered store)
on devmain, load about 47:

| Program | Before | After | Change | Rust -O | After / Rust |
| --- | ---: | ---: | ---: | ---: | ---: |
| particle fluid | 0.325 s | 0.268 s | −18% | 0.204 s | 1.3 |
| order report | 1.792 s | 1.220 s | −32% | 0.189 s | 6.5 |
| SAT solver, 150 variables | 0.567 s | 0.448 s | −21% | 0.070 s | 6.4 |
| SAT solver, 200 variables | 2.657 s | 2.039 s | −23% | 0.335 s | 6.1 |
| script interpreter | 0.464 s | 0.363 s | −22% | 0.162 s | 2.2 |
| ordered store | 0.055 s | 0.041 s | −25% | 0.011 s | 3.7 |
| state explorer | 1.372 s | 0.831 s | −39% | none | |

The six executables shrank from 1,279,782 to 984,870 bytes.

Both compilers were built by themselves and compiled the same source at inline
limit 64, side by side on devmain:

| Self-build | Before | After | Change |
| --- | ---: | ---: | ---: |
| User time | 368.0 s | 291.8 s | −20.7% |
| Peak memory | 3.58 GB | 3.76 GB | +5.1% |
| Compiler size | 64.6 MB | 53.9 MB | −16.6% |

## Words of small aggregates in registers (2026-12-24)

Tried and not kept. A local of at most four words that is never borrowed or
returned was split into its words, and each word competed for a register like
any other scalar. Operations that need the aggregate in memory, such as calls,
stored the words to its frame slot before and loaded them after.

Before is `03cb6dcb`, after is the same code generator with this change. Both
built the programs from the same source and library. User instructions of one
run on devmain, with identical output bytes:

| Program | Before | After | Change |
| --- | ---: | ---: | ---: |
| particle fluid | 2.01 G | 1.95 G | −2.9% |
| order report | 11.77 G | 11.89 G | +1.1% |
| SAT solver, 150 variables | 2.78 G | 2.85 G | +2.5% |
| SAT solver, 200 variables | 13.07 G | 13.38 G | +2.4% |
| script interpreter | 2.99 G | 2.98 G | −0.4% |
| ordered store | 0.44 G | 0.44 G | +0.4% |
| state explorer | 7.42 G | 7.43 G | +0.1% |

Nine runs of small loop programs stayed equal or took up to 1.7% more. Cycles
varied more between runs than between the two compilers.

The likely reason, from reading the hottest code: many small aggregates come from
a call or go to one, so a register saves a load and pays a store, and copies
that share one frame slot were already free. The change added about 630 lines to
the code generator, and two faults in it miscompiled programs before the tests
found them.
The final version passed 17 conformance groups and random programs.

An earlier comparison credited it with 16% on the SAT solver and 20% on the
ordered store. Its two sides used different libraries, and the newer library
made that difference. Build both sides with one library.

It may be worth another look if small aggregates are passed to calls in
registers.

## First capacity of a vector (2026-12-24)

`vec![a, b, c]` and a new vector followed by pushes started without storage and
grew from two elements by doubling. The emitter now counts the pushes that
follow `Vec::new()` in straight-line code and allocates that many elements once,
if there are at least two. Any other first growth takes at least 32 bytes. The
count is only a hint, so a push that it misses still grows the vector.

Before is `03cb6dcb`, after adds only this change. Both built the programs with
the same library. User instructions of one run on devmain, with identical output
bytes:

| Program | Before | After | Change |
| --- | ---: | ---: | ---: |
| literal of 16 elements in a loop | 8.25 G | 6.59 G | −20.1% |
| literal of 4 elements in a loop | 10.09 G | 9.70 G | −3.9% |
| literal of 1 element in a loop | 30.67 G | 31.11 G | +1.4% |
| breadth-first search over vectors of neighbours | 21.95 G | 21.16 G | −3.6% |

Five other small programs did not change. The six larger programs changed by
−0.9% to +0.9%, so they gain nothing. In one pair of side-by-side self-builds
user time went from 316.6 s to 320.7 s (+1.3%). The compiler grew by 4,096
bytes. Keep, for programs that build small vectors often.

## Views and tests of element loops (2026-12-25)

A loop over a slice loaded the address and the count of the view from the frame
for every element, and each iteration ended with a jump back to its test. Now:

- The address and count of a view that a loop indexes or measures compete for
  registers like scalars. The view must have one definition and must not be
  lent itself.
- A loop test of at most 12 operations is emitted again at the end of the loop.
- `slice_copy` moves up to 512 bytes with 16-byte or smaller moves. `rep movsb`
  is slow to start and remains for longer runs.

Every bounds check stays. No checker or interpreter rule changed. User cycles
per element with user instructions in parentheses, median of three interleaved
runs on devmain at load 61. Both compilers used the same library. Rust is 1.97
with `-O`. `put` and `sum` are index loops:

| Case | Rust | Before | After |
| --- | ---: | ---: | ---: |
| put 4 u64 | 1.56 (4.52) | 6.75 (25.50) | 4.09 (22.00) |
| put 64 u64 | 0.64 (1.22) | 2.67 (13.78) | 2.55 (9.81) |
| put 256 u8 | 0.07 (0.13) | 4.15 (13.21) | 1.89 (9.21) |
| sum 16 u64 | 2.08 (2.01) | 4.08 (17.75) | 3.49 (13.88) |
| sum 256 u8 | 0.63 (2.45) | 4.16 (14.24) | 2.30 (10.25) |
| `fill` 4 u64 | 0.89 (2.89) | 8.85 (29.75) | 8.09 (28.75) |
| `fill` 64 u8 | 0.08 (0.27) | 2.91 (7.94) | 1.68 (7.64) |
| `clone_from_slice` 16 u64 | 0.52 (1.63) | 5.81 (5.31) | 2.46 (8.44) |
| `clone_from_slice` 64 u64 | 0.33 (0.68) | 1.42 (1.33) | 1.20 (4.36) |
| `for x in v.iter()` 64 u64 | 0.58 (1.26) | 13.25 (50.77) | 15.53 (50.75) |

The six larger programs took 0.4% more to 4.8% fewer instructions. Keep.
`for x in v.iter()` gains nothing: its cost is the call to `next` and the
`Option` in memory. Rust also uses vector instructions in these loops.

## Inline limit of an ordinary build (2026-12-25)

An ordinary `build` now inlines bodies up to 48 operations instead of 32. The
limit covers `next` of a slice iterator, so `for x in v.iter()` no longer calls
it for each element. User instructions of one run on devmain, one compiler with
two values of `--inline-limit`, identical output bytes:

| Program | 32 | 48 | Change |
| --- | ---: | ---: | ---: |
| particle fluid | 2.01 G | 1.80 G | −10.6% |
| order report | 11.63 G | 10.78 G | −7.3% |
| SAT solver, 150 variables | 2.76 G | 2.58 G | −6.6% |
| SAT solver, 200 variables | 12.99 G | 12.18 G | −6.2% |
| script interpreter | 3.03 G | 2.87 G | −5.3% |
| ordered store | 0.43 G | 0.38 G | −9.7% |
| state explorer | 7.00 G | 6.66 G | −4.9% |
| `for x in v.iter()` over 64 u64, per element | 50.8 | 32.4 | −36.2% |

The compiler used 0.5% more instructions for the six programs, and their
executables grew from 1,022,422 to 1,046,998 bytes (+2.4%). A limit of 40
gained less. At 64 the order report took 27% more instructions than at 32, so
the limit stays below that. Keep. The bootstrap policy of 64 did not change.

## Zero counts and byte swaps (2026-12-25)

`u64_leading_zeros`, `u64_trailing_zeros` and `u64_swap_bytes` are checked IR
operations. The emitter uses BSR or BSF with a conditional move for zero, and
BSWAP, which every x86-64 processor has. The interpreter counts one place at a
time and moves one byte at a time. Every width calls the u64 forms. No
compile-time folding evaluates them. The checker grew by five lines for their
types, and the list of operations in finite transition laws by one.

Nanoseconds per call, best of five runs on devmain at load 54, equal results:

| Operation | Rust | Before | After |
| --- | ---: | ---: | ---: |
| `u32::leading_zeros` | 0.84 | 6.19 | 1.20 |
| `u32::trailing_zeros` | 0.85 | 4.69 | 1.20 |
| `u32::swap_bytes` | 0.85 | 4.43 | 1.22 |
| `u64::leading_zeros` | 0.94 | 7.92 | 1.15 |
| `u64::trailing_zeros` | 0.85 | 5.63 | 1.11 |
| `u64::swap_bytes` | 0.86 | 2.75 | 1.10 |
| `u64::reverse_bits` | 1.53 | 8.75 | 7.24 |
| `u128::leading_zeros` | 1.41 | 13.01 | 6.45 |
| `u128::trailing_zeros` | 2.22 | 9.46 | 4.53 |

The six larger programs do not use these methods and did not change. Keep.
The u128 forms still branch and join two halves, and `reverse_bits` still uses
three rounds of shifts and masks.

## Derived orders compare whole numbers in place (2026-12-25)

A derived `partial_cmp` or `cmp` called the order function of every field,
which returned a code that the caller then classified. Fields of integer and
`char` type are now compared in place: less returns, greater returns, equal
goes on to the next field. Floats keep the call, because an unordered pair
must stop the comparison.

Host devmain, shared Ryzen 9 9955HX, load 45 to 66, median of five runs,
inline limit 48. User instructions, then user cycles, in billions.

| Program | Rust | Before | After |
| --- | ---: | ---: | ---: |
| sort 20000 rows of three fields, 40 times | 0.332 / 0.185 | 2.227 / 0.995 | 2.080 / 0.918 |
| Dijkstra, 2000 nodes, 200 runs | 0.220 / 0.162 | 1.705 / 0.691 | 1.593 / 0.672 |
| Dijkstra, 60000 nodes, 6 runs | 0.270 / 0.587 | 2.281 / 1.715 | 2.120 / 1.768 |

The six measured programs execute the same number of instructions as before.
Keep. Instructions fall by 7%; the cycles of the large graph are within noise.

## Library operations that did too much work (2026-12-25)

Several library operations cost far more than their result needs: they walked
a whole sequence to reach one end, or rebuilt a collection that was already
right. This change is library source only. Nothing in the compiler or the
checked IR changes.

- `skip`, `nth`, `step_by`, `count` and `last` ask the iterator to move ahead.
  A slice iterator adds to its index and `Chars` reads only first bytes. Any
  other iterator still takes single steps, so closures run as often as before.
- `Vec::reverse`, `rotate_left` and `drain` work in place. `retain`,
  `retain_mut` and `dedup_by` leave the kept prefix where it is. `splice` moves
  only what follows the range. Refused owners are still dropped at once.
- `BTreeMap::split_off` hands over the whole map when no key is smaller, and
  otherwise searches once instead of once per entry.
- `HashMap` compacts in `shrink_to` only when there are holes, and clears its
  buckets in bulk. `trim_end` reads from the back.

Instructions per call for 16 / 128 / 1024 elements, one compiler with the old
and the new library, median of 3, Rust 1.97 `-O`, devmain at load 70 to 85.
Every result agreed. Cycles move the same way but are noisy at that load.

| Operation | Rust | Before | After |
| --- | ---: | ---: | ---: |
| `iter().skip(n).next()` | 64 / 64 / 64 | 869 / 6,469 / 51,270 | 206 / 206 / 207 |
| `iter().nth(n)` | 59 / 59 / 59 | 823 / 6,087 / 48,200 | 180 / 180 / 181 |
| `iter().last()` | 51 / 51 / 51 | 866 / 5,906 / 46,226 | 128 / 128 / 128 |
| `iter().count()` | 48 / 48 / 49 | 872 / 6,024 / 47,240 | 112 / 112 / 112 |
| sum over `iter().step_by(16)` | 53 / 91 / 372 | 1,026 / 6,710 / 52,183 | 307 / 1,021 / 6,734 |
| `chars().last()` | 0 / 0 / 0 | 1,442 / 10,335 / 81,747 | 190 / 93 / 191 |
| `chars().count()` | 167 / 287 / 1,237 | 1,454 / 10,459 / 82,767 | 546 / 3,792 / 29,779 |
| `Vec::reverse` | 102 / 326 / 2,116 | 1,302 / 5,686 / 32,136 | 388 / 2,124 / 16,013 |
| `Vec::split_off(0)` | 234 / 299 / 452 | 2,652 / 11,868 / 68,351 | 218 / 218 / 219 |
| `Vec::split_off(n / 2)`, `append` | 261 / 297 / 504 | 2,998 / 14,720 / 83,244 | 1,455 / 7,700 / 49,343 |
| `Vec::drain(..4)`, 4 pushes | 383 / 448 / 400 | 6,110 / 19,397 / 108,170 | 2,986 / 6,458 / 34,234 |
| `Vec::splice`, one near the end | 534 / 534 / 534 | 5,959 / 19,582 / 111,044 | 2,507 / 2,507 / 2,508 |
| `Vec::retain_mut`, all kept | 136 / 696 / 5,176 | 3,566 / 16,405 / 101,595 | 416 / 2,544 / 19,569 |
| `Vec::dedup_by_key`, refilled | 150 / 822 / 6,200 | 4,351 / 22,902 / 153,788 | 1,449 / 11,305 / 90,212 |
| `Vec::rotate_left(3)` | 85 / 150 / 103 | 3,313 / 12,529 / 69,011 | 829 / 4,301 / 32,077 |
| `VecDeque::from(Vec)`, with a clone | 238 / 303 / 461 | 6,720 / 32,711 / 227,288 | 4,320 / 17,359 / 116,943 |
| `BTreeMap::split_off`, all or two entries, put back | 1,002 / 1,365 / 1,673 | 13,561 / 134,983 / 1,410,241 | 2,913 / 3,970 / 5,025 |
| `HashMap::shrink_to_fit`, already tight | 337 / 337 / 338 | 7,452 / 34,196 / 228,943 | 1,426 / 1,480 / 1,531 |
| `HashMap::clear`, empty | 47 / 47 / 49 | 569 / 3,257 / 24,761 | 121 / 121 / 121 |
| `HashMap::clear`, 8 inserts | 1,442 / 1,452 / 1,445 | 7,453 / 10,141 / 31,646 | 7,480 / 7,712 / 7,944 |
| `str::trim_end` | 82 / 82 / 83 | 3,564 / 24,428 / 191,341 | 481 / 481 / 482 |

An element that holds references cannot be swapped with `mem::swap`, so the Vec
operations lend out the last element as the spare value of each exchange. That
takes about a quarter more instructions than a swap.

Of the programs fluid, orders, script and store, the first three keep their
instruction counts and store takes 6% fewer. Their executables change by +224
bytes, and store's by -2,968. The SAT solver takes 8% to 9% fewer instructions
(2.58 to 2.35 and 12.18 to 11.24 billion), measured with a compiler of this
change.

Keep. What remains is one move per element where Rust moves a block: `drain`,
`rotate_left`, `append` and `VecDeque::from` take 85 to 310 times Rust's
instructions at 1024 elements. A bulk move of any element type would need the
compiler. Sorting a Vec by key through positions, as a slice does, took from 13%
fewer to 9% more instructions and was not adopted. With cached keys it took 7%
to 37% fewer, but drops the keys in another order than Rust.

## Inserting into and removing from the middle of a VecDeque (2026-12-25)

`insert` and `remove` exchanged neighbouring slots, so each moved element was
taken out and put back several times and both positions were computed again.
They now carry one element along the shorter side, as `Vec::insert` does, and
step the position. An index at either end goes to the push or pop of that end.
Library source only.

Remove one element and insert one, at a quarter from either end, one compiler
with the old and the new library. User cycles against Rust 1.97 `-O`, median of
3, devmain at load 50 to 60. Every output agreed. Repeated runs differ by up to
half in the ratio to Rust, less between the two libraries.

| Elements | `usize` before | After | `String` before | After |
| ---: | ---: | ---: | ---: | ---: |
| 16 | 3.9x | 1.9x | 5.2x | 2.9x |
| 64 | 8.3x | 2.6x | 9.4x | 3.8x |
| 256 | 23.4x | 7.0x | 22.5x | 8.8x |
| 1,024 | 46.0x | 10.6x | 24.9x | 7.1x |
| 4,096 | 103.3x | 21.7x | 38.2x | 8.9x |

A moved `usize` takes 32.2 instructions instead of 125.6. Rust takes 0.3,
because it moves a block. At the two ends the instruction count is equal or up
to 10% lower.

Keep. The rest needs a bulk move of any element type, as for `Vec` above.

## Dense slice operations (2026-12-22)

Move the three CPUID reads and XGETBV from each full-block call to Linux
startup for images that use dense operations. The [dot benchmark](../bench/simd.vva)
compares the ordinary checked loop with `f32_dot` over two resident binary32
rows. Each sample processes 8,388,608 elements in repeated calls. Integer
products keep both orders exact and each checksum must be 83,886,080.
The clock includes the call and dispatch but excludes process startup,
array setup and output.

Median nanoseconds per call on one shared Ryzen 9 9955HX logical CPU
with AVX2, FMA and F16C, pinned with `taskset -c 7`. Each binary alternates
the loop and dot seven times per length. Run the per-call binary, startup
binary, startup binary and per-call binary in that order. Each dot column
has 14 samples per length and the loop pools all 28.

| Elements | Plain loop | Per-call probe | Startup probe |
| ---: | ---: | ---: | ---: |
| 64 | 352.51 | 164.04 | 16.38 |
| 128 | 683.21 | 171.64 | 24.23 |
| 256 | 1,359.75 | 187.13 | 39.28 |
| 512 | 2,674.68 | 216.16 | 69.43 |
| 1,024 | 5,260.13 | 269.27 | 129.28 |
| 2,048 | 10,393.96 | 388.26 | 241.14 |
| 4,096 | 21,197.78 | 634.96 | 484.91 |

Keep the startup probe. It saves 140–150 ns per call across these lengths.
The Linux entry grows by 95 bytes and the process context by eight bytes
for dense images. Each call site shrinks from 107 to 16 bytes of feature
checks. The non-SIMD hello executable stayed byte-identical. These timings
cover repeated cache-resident calls on hardware. No KVM guest was available.

Build this same benchmark with the parent and current compiler. Divide
each reported time by 8,388,608 / n to obtain nanoseconds per call.

```sh
target/valvalia build bench/simd.vva --no-store --grant clock --grant out -o target/simd-bench
target/simd-bench
bash tools/f32-test.sh target/valvalia
python3 tools/simd-witness.py target/valvalia --expect-vector
```

The [ordinary gate](../tools/f32-test.sh) compares the interpreter, original
ELF and scalar-forced ELF with a pinned digest. It traps any vector entry in
the forced copies and tests all eight fallbacks plus a cached unit link.
The optional [Linux x86-64 witness](../tools/simd-witness.py) checks all
eight vector entries in temporary copies of the conformance executable.
It masks each feature read in turn, preserving the original conditional
branches, and checks scalar results. Omit `--expect-vector` on scalar hosts.
[Arithmetic inputs](../tests/fixtures/f32/simd-oracle.vva) cover all 65,536
binary16 values in dot products, plus 8,704 fused operations and 8,704
narrowings. Python binary16 conversion and system libm `fmaf` supply the
independent expected bytes for the interpreter and both native paths.

The unmodified conformance and arithmetic binaries also passed under
`qemu-x86_64` 8.2.2 with `-cpu Nehalem`, `SandyBridge`, `Haswell-noTSX`
and the same Haswell model with each of `,-avx2`, `,-f16c` and `,-fma`
separately. Each model matched all 314,368 expected bytes.

## Exact byte dot products (2026-12-22)

The [byte benchmark](../bench/byte-dots.vva) compares a checked scalar
loop with `i32_dot_u8_i8` on unaligned, cache-resident slices. Each trial
calls each implementation `floor(4194304 / n)` times, alternating which
runs first. Divide each elapsed time by the call count. All 49 paired
checksums matched a separate calculation from the input formulas.

Median nanoseconds per call over seven trials on a shared Ryzen 9 9955HX
logical CPU. These measurements include the group bound check and exclude
packing, array setup and output. Host load varied during measurement.

| Elements | Plain loop | SSE2 |
| ---: | ---: | ---: |
| 4 | 30.57 | 7.37 |
| 8 | 49.19 | 6.94 |
| 13 | 66.40 | 7.63 |
| 32 | 176.01 | 10.24 |
| 64 | 326.03 | 13.55 |
| 256 | 1190.40 | 33.96 |
| 4096 | 18728.77 | 457.80 |

Keep the four- and eight-byte paths. Widen both operands before
`PMADDWD` so adjacent products never saturate. The
[ordinary gate](../tools/f32-test.sh) checks both signedness combinations
and counts executed blocks of each width in temporary ELF copies.

```sh
target/valvalia build bench/byte-dots.vva --no-store --grant clock --grant out -o target/bench-dots
taskset -c 7 target/bench-dots
```

## Paired log counting (2026-12-22)

The [recursive log counter](../tests/par/log.vva) splits on line boundaries
above 65,536 bytes, counts into two owned maps and merges the right result
into the left. The serial control replaces the paired calls with a tuple
and removes the scheduling grant. The [replay](../bench/paired-log.py)
regenerates the 400-line sample and repeats it 1,000 times, for 10,170,000
bytes. It computes the five service totals independently from the generated
fields and checks all 36 processes, including warmups.

One shared Ryzen 9 9955HX host, 16 logical CPUs available to the process,
Linux x86-64, native emitter at `e6876bf8`, inline limit 64. Each variant
ran once to warm up, then eight times with rotating and reversed order.
Wall time includes process startup, file input through stdin, parsing,
merging, output and cleanup. Load varied during the run.

| Program | Minimum ms | Median ms | Maximum ms |
| --- | ---: | ---: | ---: |
| Serial tuple | 282.0 | 342.7 | 410.3 |
| Width 1 | 281.6 | 359.8 | 464.3 |
| Width 2 | 188.6 | 216.7 | 250.7 |
| Width 8 | 95.2 | 131.8 | 199.8 |

At the median, width 8 was 2.73 times as fast as width 1 and 2.60
times as fast as the serial tuple. A fresh build and replay on the same
shared host returned medians of 362.1, 334.6, 239.1 and 144.0 ms in table
order. Width 8 retained a 2.32-fold speedup over width 1. The ordering of
the two serial variants reversed, so these runs do not establish the cost
of a single-threaded join.

```sh
python3 bench/paired-log.py target/valvalia
```

## Parallel slice chunks (2026-12-22)

The [library traversal](../library/slice.vva) splits the output at chunk
boundaries. [Llama matmul](../examples/llama/math.vva) keeps its four-row
kernel and shares both read-only inputs across chunks of 256 rows. The
[log example](../tests/par/log_chunks.vva) finds line endings at or after
each 65,536-byte step and allocates one map per range. Each visitor fills
one slot. The caller combines the maps in order.

Median milliseconds on one shared Ryzen 9 9955HX, Linux x86-64, 32 logical
CPUs available, compiler built from `0f60f550` with the working library
supplied explicitly, inline limit 64. One warmup and six timed processes
per cell, rotating and reversing order within each workload.

| Workload | Width 1 | Width 2 | Width 8 |
| --- | ---: | ---: | ---: |
| Matmul, sequential halves at `07de34aa` | 21.588 | 21.793 | 21.808 |
| Matmul, chunks | 19.867 | 14.174 | 6.386 |
| Log, recursive pairs at `1031f917` | 414.019 | 244.364 | 115.696 |
| Log, chunks | 406.253 | 222.807 | 115.499 |

The [matrix driver](../bench/chunk-matmul.vva) times eight calls on a
32,000 × 288 synthetic matrix and reports time per call. It checks all
rows after each call against exact small-integer dot products. The log
timing includes startup, input, output and cleanup for the same 400,000
lines as [paired counting](#paired-log-counting-2026-12-22). All 84 runs
passed their output checks.

At width eight the chunked matrix kernel ran 3.41 times as fast as the
sequential version. This measures one kernel in isolation. The log
visitor removed handwritten recursion and matched the prior width-eight
median within 0.2 ms. Shared-host variation exceeded that difference.
Keep the recursive example as a control for owned results and nested joins.

Run `python3 bench/chunks.py target/valvalia` in a checkout containing both
baseline commits. The [driver](../bench/chunks.py) reads the old sources
from Git and builds all variants with the same compiler.

## Unchanged library proofs (2026-12-24)

Growing the library raised the cost of checking an empty program by 13%,
because every check proved all library implementation contracts and walked
the generic call flow of all library bodies. Bootstrap already runs
`check-library`, which proves both. Other commands now repeat these two
proofs only when a library file differs from the embedded text.

User instructions in billions for one cold `check --no-store` on a shared
Linux x86-64 host. Before is `f6e3b7fe`, after is `f47880d7`, built by the same
compiler at inline limit 64. Both read the same library.

| Program | Before | After |
| --- | ---: | ---: |
| Empty | 29.54 | 26.14 |
| Empty, embedded library | 29.45 | 25.85 |
| [Hello](../examples/hello.vva) | 29.55 | 26.15 |
| [Deque mutation](../tests/conformance/std_collections/deque_mutation.vva) | 30.00 | 26.60 |
| [Reversed iterators](../tests/conformance/std_collections/rev_composition.vva) | 30.39 | 27.01 |
| [f32 library](../tests/conformance/f32/library.vva) | 30.60 | 27.24 |

The compiler and library before that growth, `12c0cc3a`, took 26.03 on the
empty program. Each cell is one run. Elapsed time was not measured. Four altered
libraries with a missing supertrait, a wrong method type, a growing generic
call and an overlapping implementation give the same diagnostics as before,
both from `check-library` and from checking an empty program.

Keep. Comparing an explicit `--library-dir` with the embedded text costs about
0.4 of the saving.

## Slice fill and bit counting (2026-12-24)

Programs ported from C and Rust spent most of their time in these library
functions. Every bit method widened its receiver to u128 and looped over bits,
bytes or halves. `fill` cloned and bounds-checked each element.

Bit counting, zero counts, reversal and byte swaps now use fixed sequences of
u64 shifts and masks for every width up to 64, and u128 joins two halves.
Rotation uses two shifts in the receiver's own type. Filling 64 or more
primitive scalars writes 32 elements, then copies the filled prefix after
itself in rounds of at most 2048 elements with the existing checked bulk copy.
Shorter fills and other element types keep the loop. No IR operation was added.

Nanoseconds per call or per filled element, best of several runs, on a busy
shared Ryzen 9 9955HX, Linux x86-64. The same compiler built both valvalia
columns with the old and new library, at the default inline limit. Rust is
1.97 with `-O` for baseline x86-64. Each bit row reads 4096 words of mixed
magnitude 256 times and chains the results. Every receipt matched Rust's.

| Operation | Rust | Before | After |
| --- | ---: | ---: | ---: |
| `u32::count_ones` | 1.42 | 38.3 | 2.61 |
| `u64::count_ones` | 1.58 | 53.1 | 2.57 |
| `u64::leading_zeros` | 0.83 | 33.1 | 4.95 |
| `u64::trailing_zeros` | 0.83 | 34.9 | 2.95 |
| `u32::reverse_bits` | 1.24 | 196 | 4.92 |
| `u64::reverse_bits` | 1.32 | 355 | 4.91 |
| `u128::reverse_bits` | 1.68 | 657 | 10.3 |
| `u64::swap_bytes` | 0.89 | 33.7 | 2.47 |
| `u64::rotate_left` | 0.86 | 5.50 | 0.97 |
| fill 1 u64 | 1.61 | 3.89 | 4.94 |
| fill 16 u64 | 0.111 | 0.695 | 0.617 |
| fill 64 u64 | 0.073 | 0.564 | 0.520 |
| fill 256 u64 | 0.071 | 0.595 | 0.346 |
| fill 1024 u64 | 0.079 | 0.591 | 0.133 |
| fill 256 u8 | 0.008 | 0.632 | 0.219 |

A fill of one element takes about 19 more instructions than before. From 32
elements on it takes fewer. Starting the bulk copy at 32 elements, or after
only eight, was slower than the loop up to about 128 elements.

Keep. The remaining distance to Rust in the bit methods is one instruction
against ten to twenty. The section on zero counts and byte swaps closes it for
those. Short fills need a cheaper element loop.

## Text validation and String edits (2026-12-25)

A String keeps its bytes valid, but every `as_str`, and so every coercion to
`&str`, validates the whole text again. Two changes reduce that cost without a
new IR operation. The validator in `library/runtime.vva` decodes one character
per step and accepts eight ASCII bytes with one load at every eighth byte.
`truncate`, `pop`, `remove`, `insert`, `insert_str`, `split_off`, `drain`,
`replace_range` and `String::is_char_boundary` look at the bytes at the ends of
their range and no longer validate the rest of the text.

Instructions per call on a shared Linux x86-64 host, median of three runs, one
compiler for both columns. Rust is 1.97 with `-O`. Edits are two bytes from the
end. ASCII text is all one-byte characters; every third character of the mixed
text has three bytes. All results equal Rust's.

| Operation, characters | Rust | Before | After |
| --- | ---: | ---: | ---: |
| `as_str`, 16 ASCII | 20 | 462 | 214 |
| `as_str`, 128 ASCII | 20 | 2,590 | 564 |
| `as_str`, 1024 ASCII | 22 | 19,615 | 3,365 |
| `as_str`, 16 mixed | 20 | 990 | 1,060 |
| `as_str`, 1024 mixed | 21 | 49,711 | 53,939 |
| `split_off`, 1024 mixed | 192 | 149,876 | 774 |
| `remove`, 1024 mixed | 33 | 50,024 | 652 |
| `insert`, 1024 mixed | 43 | 100,306 | 1,345 |

Mixed text takes 7 to 9 percent more instructions and about the same cycles.
Trying a word after every ASCII character instead of at every eighth byte cost
mixed text 15 to 25 percent more instructions than before, so it was not kept.

Keep. The next section removes the rest of the validation.

## Owned text (2026-12-25)

A String now owns one IR value of type [`text`](ir.md#owned-text), which only
checked operations make or change. `as_str`, `Deref`, `as_bytes` and every
coercion to `&str` read two words. Only `from_utf8` validates.

Instructions per call, devmain at load 32, median of three runs. `Before` is the
section above; Rust is 1.97 with `-O`. Mixed text as above, 1024 characters.
Every result agreed.

| Operation | Rust | Before | After |
| --- | ---: | ---: | ---: |
| `as_str` | 20 | 49,711 | 47 |
| `split_at` | 28 | 49,857 | 168 |
| `&text` as `&str` | 22 | 49,787 | 124 |
| `chars().next()` | 40 | 49,875 | 219 |
| `starts_with` | 28 | 49,968 | 310 |
| `split_off`, `push_str` | 192 | 770 | 969 |
| `remove`, `push` | 32 | 648 | 711 |
| `insert`, `truncate`, `push` | 45 | 1,341 | 1,383 |

Instructions per round of a short loop: `push` of an ASCII character 92 to 119,
of a three-byte character 189 to 221, `push_str` of 7 bytes 330 to 189, `clone`
of up to 16 bytes 1,147 to 650. A push is now a runtime call, where a `Vec` push
is inline code. An inline short path would save most of the 27 instructions but
adds trusted emitter code, so it was not taken.

## A refused function costs only itself (2026-12-25)

A build used to lose every inlined call and every removed enum test when the
recheck refused one function twice. With the String above, that happened to the
order report: the view that `Cow<str>::as_ref` returns is refused once its body
is copied into a caller, and the program ran 1.387 times its instructions. A
`Cow<[u8]>` did the same before that change.

A refusal names the file and line of the instruction, and copied instructions
keep those of their own function. The optimizer now leaves the functions that
own these lines as they were, calls them where it would have copied them, and
offers a new candidate. After four refusals the whole original runs. The recheck
judges each candidate from the start, so none of this is trusted. It has to
report every refusal at once, so the checker lost the
[entry points](../bench/compiler-admission/README.md) that stopped at the first.

The order report is accepted at the second candidate with 519 calls expanded and
119 tests removed. It runs 10.43 G instructions, against 10.41 G before the new
String and 1.387 times that without this change. Keep.

## Sets of uneven size and known positions (2026-12-25)

A hash set intersection now walks the smaller set, and an ordered one walks the
other set when that has at most a sixteenth of the values, both as Rust does. A
hash set with more values than the other is no subset of it. Ordered map, byte
and window iterators answer `last`, `count` and `nth` from their position; `nth`
on an ordered map still walks to its item.

Instructions per call at 1024 items, host and method as in the previous section.

| Operation | Rust | Before | After |
| --- | ---: | ---: | ---: |
| `BTreeSet::is_disjoint`, one value | 111 | 235,705 | 737 |
| `HashSet::is_disjoint`, one value | 127 | 436,072 | 686 |
| `BTreeMap::iter().last()` | 36 | 134,262 | 457 |
| `BTreeMap::keys().count()` | 19,491 | 169,147 | 271 |
| `str::bytes().last()` | 1 | 28,784 | 101 |
| `windows(2).count()` | 0 | 86,088 | 130 |
| `windows(2).nth(512)` | 2 | 43,227 | 236 |

Keep.

## Library syntax in every test worker (2026-12-26)

A `batch` worker with `--library-dir` or without a store parsed the whole library
again for every program. It now keeps the syntax of unchanged library files as a
store-backed worker with the embedded library did. The key holds the text read,
so an edited file is parsed again.

One compiler with a private switch, four workers, `--library-dir library
--no-store`, both engines, three alternating rounds on a shared devmain (load 16 to
24), user and system time summed over the rounds. Each pair printed the same bytes.

| Suite | Off | On | Change |
| --- | ---: | ---: | ---: |
| `trait_regions` (24 cases) | 81.4 s | 64.2 s | -21.1% |
| `invariants` (147 cases) | 599.2 s | 472.8 s | -21.1% |

The change per round was -20% to -24% and -8% to -33%. Keep.

## Mutable iterator reborrows in the interpreter (2026-12-27)

Each mutable split borrows the remaining slice again. Copying all ancestors
into each loan made a chain of depth `n` store O(n²) parent tags.
A loan now retains each direct parent once. A live child keeps its parent
alive even after the last holder drops. Access checks still follow the chain
to all ancestors, so repeated checks can still take quadratic time.

The [deque regression](../tests/conformance/mutable_iteration/deque_reborrows.vva)
rotates the deque, edits every row and checks each id and UTF-8 caption.
Both engines returned the values below before and after the change. Times
are seconds of user CPU and elapsed time per whole `run`, including the
front end. One observation per size and engine on shared devmain, with
initial one-minute loads of 41 before and 29 after.

| Rows | Value | Interpreter user before | After | Elapsed before | After |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 129 | 8965 | 5.76 | 1.44 | 8.22 | 1.57 |
| 257 | 34309 | 31.22 | 2.10 | 41.03 | 2.29 |
| 513 | 134149 | 180.13 | 6.24 | 212.43 | 7.15 |

At 257 items, a vector loop calling `next` on the mutable iterator fell from
12.86 to 2.01 user seconds. The ordinary vector loop rose from 0.88 to
1.55 and the shared deque walk from 1.72 to 1.95. Native at 513 rows took
1.50 then 1.72 user seconds including code generation. Keep for the large
interpreter gain on repeated reborrows. The smaller changes need more samples.

Set `before` and `after` to the fixed-point compilers for `686084de9` and
`354b5bedb`. The measured source differs from the regression in local names,
comments and spacing. Run this from the repository root for 513 rows.

```sh
mkdir -p target
sed 's/129usize/513usize/g; s/value 8965/value 134149/' \
    tests/conformance/mutable_iteration/deque_reborrows.vva > target/deque513.vva
for compiler in "$before" "$after"; do
    for engine in native interpreter; do
        time "$compiler" run target/deque513.vva --engine "$engine" --entry probe --no-store
    done
done
```

## Moving the original IR between test policies (2026-12-28)

After the first policy records both outcomes and witnesses any traps,
[the batch worker](../src/check/driver.vva) consumes its selection. Only
the original raw program passes to the next policy. A second miss still
checks that program and independently selects native code.

On Linux x86-64, compare stored-seed builds at inline limit 64 from
`39e5bb714` and this change. Run both engines on one reserved CPU, alternate
order after warmup and omit `--also-default` for the control.

```sh
"$compiler" test tests/conformance/mutable_iteration --also-default \
    --inline-limit 64 --jobs 1 --stats --no-store
```

A private observer counted requested allocator payload bytes in the same
worker batch for three pairs. The 17 transfers went from 11,484 allocations
(3,060,928 bytes) to zero. Median worker requests fell from 29,105,928,740
to 29,102,867,812 bytes (0.0105%). Each range spanned 64 bytes. The unpaired
control stayed at 22,555,303,488 bytes. All 112 route observations matched,
with 69 check attempts, 18 shared inputs and four trap witnesses on each
build. The [store fixture](../tools/store-test.sh) also checks the witnesses,
warm hits and a dependency edit.

Keep for the allocation reduction. Six uninstrumented pairs showed no
clear peak RSS or CPU gain. Median worker peaks were 274.15 and 274.18 MB.
Paired user time changed by a median +4.6% (−6.6% to +15.8%), compared
with +6.2% (−4.2% to +27.5%) on the unpaired control.

## Directory grant changes (2026-12-29)

Keep the grant list out of the [front-end checkpoint key](../src/check/driver.vva).
Elaboration depends on the resolved program and configuration. The driver
still checks the resumed IR, admits the current grants and includes the
grants in executable cache keys.

Compare the JSON report before and after this key change on papervalboot
`e8eee14ee`, `src/example-service`. Run three series per compiler in
alternating order on a shared Linux x86-64 Ryzen 9 9955HX. Start each
series with an empty store. In separate processes run
`valvalia authority DIR --format json-v1 --stats --store STORE --store-key KEY`
on the original, repeat unchanged, widen `config` from
`/etc/papervalboot/example` to its parent, then restore the original
manifest. Check each result against a new `--no-store` process.

The table gives medians in milliseconds. CPU includes user and system time.

| Step | Elapsed before | Elapsed after | CPU before | CPU after |
| --- | ---: | ---: | ---: | ---: |
| Original | 2,059 | 2,239 | 2,021 | 2,171 |
| Repeat | 975 | 1,120 | 969 | 1,060 |
| Wider | 1,839 | 950 | 1,774 | 942 |
| Restored | 1,176 | 1,073 | 1,107 | 1,019 |
| Four calls per series | 6,051 | 5,575 | 5,885 | 5,411 |

The last row takes the median after summing each series. The original and
repeat calls took longer. Widening reused all 7,073 definitions, up from
zero, and independently rechecked all 67 IR functions. Median peak RSS
for that step rose from 252,212 to 257,840 KiB. Without a store, widening
took 1,868 → 2,039 ms elapsed and 1,782 → 2,022 ms CPU. These samples
measure compiler invocations alone. All 34 stored results matched fresh
runs, including a missing grant and nested helper edits. The
[directory tests](../tools/authority-report-test.py) exercise the same
binding change and compare reports and refusals.

## Reusing body checks within one edit (2026-12-29)

The [edit driver](../src/check/driver/structure.vva) lends the original
checked program to the candidate check in the same attempt. Compare
`68b1964e6` with this change on the opening [structure test](../tools/structure-test.sh)
using `edit --dry-run --no-library --no-store --roundtrip`.
Changing `value + 1` to `value + 2` in `a::first` changed the checked
identity. The candidate went from three fresh body checks to one fresh
and two reused. Adding a public function instead required four fresh
checks on both compilers. Both refused the uninitialized read with
`E_EDIT_CHECK` and `E_MOVE` at `a.vva:1:47`.

Keep the reduction in repeated body checks. The checker still compares
the shared graph and entire functions, and `--roundtrip` also checks
from scratch. These [counts](structure.md#one-checked-request) measure
candidate bodies only. Elapsed edit time was not measured.
