# Which machine states implement this valvalia IR instruction?

Proposal and two offline experiments. No compiler option, stored format, runtime
operation or new way to admit a program.

## Start at the executable

Ask for the set of placements of a piece of code that implement a particular
checked operation. A placement assigns addresses to its blocks, locations to
its live values and concrete targets to its transfers. The useful answer might
be a family, for example every placement where the carry test consumes the
flags of the right addition, the two successors fit and the overflow edge
reports the original site. A scheduler can search the family for a good address
on this CPU. The checker only needs to establish membership for the final
bytes. Move the trap by one byte without fixing the branch and the answer
must change even when the hot path still runs.

[Rattle's example compiler](https://github.com/anthropics/rattle/blob/main/rattle/examples/exprc/README.md)
connects a register result to a statement about the output of a Linux process.
Its theorem quantifies over launches and assumes successful writes.
The [machine model](https://github.com/anthropics/rattle/blob/main/x86-model/README.md)
separates x86 execution from the user process. Its
[trust analysis](https://github.com/anthropics/rattle/blob/main/rattle/docs/THREAT_MODEL.md)
distinguishes trusting the machine specification from trusting the built compiler.
Take the explicit observations and premises from that approach. For valvalia,
check a particular translation after linking. A proof about all executions of
the compiler would be a much larger undertaking.

## What changes

Today [check_shape and check_function_body](../../src/check/kernel.vva)
check the operand and result types of a binary operation, consume its operands
and initialize the destination. The [driver](../../src/check/driver.vva)
rechecks optimizer output and can keep the original. That establishes IR
admission. Equivalence to the original remains a separate question. The
[interpreter](../../docs/ir.md#backend-contract-and-trust) remains independent.

For unsigned 64-bit addition [scalar_binary](../../src/native/scalar.vva)
selects an add and condition 2. [trap_if and finish_cold](../../src/native.vva)
defer the trap and restore its site. The [assembler](../../src/x86.vva)
resolves signed relative references and checks range. The
[ELF writer](../../src/native/platform.vva) emits an executable segment,
writable data and a non-executable stack. An in-range displacement can still
point at the wrong trap. A compiler could read OF instead of CF without changing
one character of the checked IR. Neither defect requires an ill-typed program.

Expose three related objects to compiler queries, derived afresh from the
checked program and file. Keep text as the stored projection.

1. **Observation.** At each IR edge, what can the continuation observe?
   Include live scalars, initialized owner paths, loan origins and lifetimes,
   drop order, allowed effects and possible terminal outcomes. A trap is an
   outcome with a code, location and prior effect trace. Include divergence.
2. **Realization.** At each relevant machine PC, how do registers, flags,
   reachable memory, stack credit and pending runtime obligations represent
   those observations? Map a reference to allocation identity, incarnation,
   offset, extent and permission. A recycled address alone proves no origin.
   Ghost ownership has no physical register. Its realization can entail a
   particular drop bit, an initialized field and exclusive use of its storage.
3. **Transport.** Which changes to locations, instruction order and addresses
   preserve that relation? Report the equations a move would have to satisfy.
   For a branch these include the end of the instruction, signed width,
   resolved destination, live flags and every predecessor's state. For a
   reused body they also include its imports, actual layouts and relocations.

Composition is the point. Ask which stores could invalidate a borrowed value
at a PC, or which instruction placements implement the same guard. Return the
chain of obligations back to a checked projection. An agent could change the
placement without re-proving an unrelated library body. A false universal
claim about the family must never authorize an unexamined instance.

## Rule for a checked region

For each allowed entry and **every** related concrete state, every finite path
to the next boundary must have the same observable trace as a permitted IR
path and establish the relation at the corresponding exit. A fault, escape,
extra write, unsupported instruction or missing successor fails the check.
Internal steps must make progress toward another boundary, by a finite
acyclic path or a checked decreasing measure. A native infinite loop must
correspond to infinite IR progress. To claim equality of possible outcomes
also check the reverse direction or prove determinism under a fixed schedule
and host replies. Do not infer this from one trace.

* Begin with a static Linux x86-64 ELF, single thread, immutable executable
  mapping, explicit entry, no asynchronously modified memory and a fixed ISA.
  Bind actual file offsets to loader-visible addresses and permissions. Reject
  overlap, writable aliases, malformed extents and arithmetic wrap. Decode
  reachable instructions from all admitted roots, including runtime dispatch
  and table targets. Split on incoming edges before interpreting flags. Reject
  mid-instruction entries, unexplained indirect transfers and overlapping decodes.
* Require the invariant on entry **and** the backedge. For the
  [Llama loop](../../examples/llama/math.vva), initially `i = 1`, `best = 0`.
  At the test require `0 <= best < i <= len` and that the saved bits came
  from `x[best]`. The next element replaces the winner only on ordered
  greater-than. Equal values and unordered pairs keep it. Check both emitted
  tests when [loop_test](../../src/native.vva) duplicates one, and try a
  `continue` to the second. Test ties, NaN in slot zero, a last-slot winner
  and a one-element input. The measured workload below tests ties only.
* Prove the call frame and saved registers on return, including the
  [stack charge](../../docs/native-stack.md) before the first write. Delete
  that charge and test a formerly valid frame just at the ceiling and the
  first R0008. On a normal owner exit require transfer or destruction exactly
  once. On a terminal trap require the already-visible writes, correct live
  trap arguments and no invented unwinding. Test a moved array slot through
  an alias and a destructor that traps before its sibling.
* Keep the loader, ABI, runtime and host boundaries explicit. A call to a
  sealed operation consumes only its granted capability, range and lifetime.
  A partial write advances the trace by the actual count. Test a short write
  and a refused allocation before crediting a claim about a process. Leave
  concurrency, UEFI, self-modification and unspecified ISA extensions outside
  the first model. A later SIMD rule must verify the startup feature and OS
  state test, all possible selected paths and forced supported fallbacks.

## Cost and failure policy

Keep the [checked IR boundary](../../docs/direction.md#semantic-boundary).
The existing selector, encoder and linker remain trusted today. For completely
covered regions their choices could become untrusted suggestions. Trust moves
to the independent decoder, architectural and IR transition rules, loader and
entry model, relation checker and its executable, plus the stated sealed
runtime, OS and hardware assumptions. Neither a profile, the interpreter,
a disassembler, a solver nor an emitter-generated map may confer admission.
Test this by changing only the alleged target in the map. Machine replay
must derive it again. A proof from selected IR still needs a separate argument
to connect optimized IR to the original.

Budget by decoded bytes, edges, live facts per edge and proof steps. With
supplied invariants and constant-time fact comparisons, one pass costs
O(bytes + edges × live facts + proof steps). Alias sets, variable-width
expressions and invariant discovery can exceed this estimate. Charge their
actual sizes and work separately. Bound and stream per-function records,
retain only cross-function summaries, and record peak storage and replay CPU
against a matched cold and warm build. Test a diamond with two possible origins
and a long loop with a tiny budget. Exhaustion or unsupported semantics means
no proof. Discard a speculative layout, reuse the ordinary checked route
under its existing trust policy and label it unproved. If proof is required,
refuse publication with the first uncovered site.

Key reuse to the exact checked body and its type, ownership, authority and
import projections. Bind the machine result additionally to the model version,
CPU features, runtime, live locations, entry set, layout, relocation targets
and final loaded bytes. A [fragment](../../src/native/cache.vva) can retain
relative facts across a move. Re-evaluate addresses and incoming edges after
every link. Test a one-byte displacement edit, a same-size field reorder and
an unchanged function with a new incoming edge. Keep performance observations
in a separate host-specific record. Timing cannot discharge a semantic premise.

## Reproduce the experiments

Use the repository root at base `4fe2afefdc78851189162cfcb72ffec24dc7615a`
with these fixtures, Linux x86-64, Python 3.10 or newer, gzip, sed, sha256sum
and Bash. Use a fresh repository-owned `target/machine`. The short tests use
the stored seed, SHA-256
`d95ec0943e7d0940a9d4b457be058c6fce2535ff1576f89fb905864184100051`
after decompression. **The source review above covers the current backend.
The native observations below cover this seed only.** Its inline trap blocks
differ from the current cold path.

```sh
sh bench/machine/prepare.sh
python3 -B bench/machine/check.py
python3 -B bench/machine/measure.py
python3 -B bench/machine/measure.py --control
```

[prepare.sh](prepare.sh) writes two checked programs without the library.
It extracts the last function and its contracts verbatim from
[math.vva](../../examples/llama/math.vva), so source lines here refer to the
extracted file. [check.py](check.py) runs the interpreter and native engine
on that IR with optimization disabled. All six short comparisons passed.
[add.vva](add.vva) produced the largest u64 on success and exited 1 with
`add.vva:1: R0001 integer overflow` on failure. [driver.vva](driver.vva)
found index 317 twice, returning 634. The 2,048-element input has equal maxima
at 317 and 1,900. The first wins. The longer native run returned
`317 × 8192 = 2596864`. Only the repeat count differs from the short test.

Inspect the actual single-use native test process via its parent's Linux
`children` file and the child's `/proc/PID/exe`. A missed observation or
unavailable procfs fails the experiment. Capture only the expected image
and require the reviewed digests before replay. For an independent listing
with GNU binutils, after the first two commands above, run

```sh
PYTHONPATH=bench/machine python3 -B - <<'PY'
import check
(check.ROOT / "driver.bytes").write_bytes(check.witness())
PY
sha256sum target/machine/driver.{vvair,bytes}
readelf -l target/machine/driver.bytes
objdump -D -b binary -m i386:x86-64 -M intel --start-address=0x408c \
    --stop-address=0x43b3 target/machine/driver.bytes
```

| Input | SHA-256 |
| --- | --- |
| `driver.vvair` | `db056553535f3175bc594117ed768721a06d4e47d4b7ff3114b251608b8a8c55` |
| Native engine child | `90bb649620d002ec21f51fff9eeac062222517b6f0bb3bb716d2b6afcd5b21b9` |
| Matched baseline | `11b61f32744093f904b3d933fcb4ad0557cc819d7f5b44ccbc4bec7cebf64119` |
| Aligned | `e7426a6d3ee1a07a963eca09ca4103f18463582f9c7a53778d46b42b10be614d` |

## Experiment 1. Two paths in the real loop

[slice.py](slice.py) is a small executable argument using the
[AMD64 instruction rules](https://docs.amd.com/api/khub/documents/j44LvPXzuuXgM0WyHKQfeQ/content#page=125).
It recognizes a closed subset of instruction forms, computes actual branch
targets, reconstructs the three zero-extending trap writes and checks the
following relations. Number functions and instructions from zero in the
pinned text. Treat the mapping from those instructions to the two ranges as
a reviewed premise. Offsets in this section refer to the original file.

| Function 3, file 1 | Native range, end exclusive | Required observations |
| --- | --- | --- |
| Op 20, `@10:12 read 15 copy 0 deref index 14` | `423b..426c` | RAX = i, R11 = n, R10 = base on entry. R8 receives the zero-extended f32 bits on success. Else jump to 11da with (R14, R15, RAX) = (10, 1, 3) and no element read. |
| Op 44, `@14:9 binary 28 "+" 27 26`, through the following assignment | `42f6..432a` | R15 = x on entry. On success R15 = x + 1. Else jump to 11da with (R14, R15, RAX) = (14, 1, 1). |

* **Read.** Assume a live, initialized, readable, immutable loan for n
  contiguous f32 values at base, valid alignment and no address wrap.
  The comparison sets CF exactly for unsigned i < n and ZF for equality.
  Check less, equal and greater separately. Only less may reach the load.
  The decoded stride and width must both be four. Then
  `base + 4*i + 4 <= base + 4*n <= 2^64` on that edge. The low multiply
  and add are exact and the load covers precisely the permitted four bytes.
  No store is in the vocabulary. A 32-bit comparison would wrongly exclude
  a previously legal i = 0, n = 2^32 even though the measured array fits.
* **Increment.** Split all 64-bit inputs at the decoded addend's wrap
  threshold and the specified threshold. Isolate the possible zeros. Within
  each interval CF and ZF are constant and the result is x plus a constant.
  Compare the selected exit and that constant with checked addition by one.
  This covers all 2^64 words, including the maximum even if the enclosing
  loop cannot reach it. The successful exit includes the write back to R15.

The test found both relations on all three images. Each also accepted
equivalent CMP and ADD encodings with reordered trap setup. Each refused
16 changes for the intended reasons, including the narrower comparison,
an equality admitted by JBE, an eight-byte read, wrong flags, changed
registers, wrong trap state and a new jump past the flag producer. These
controls go to the rules directly so the input digest cannot reject them
first. Both relocated copies also refused a stale external displacement.

This is a local check implemented in Python. Trust those rules, the
IR/file association, the live-in values and the assertion that all other
changed scratch registers and flags are dead on exit. The checker does
not establish loan origins, effective descriptor construction, preceding
branches, the postcondition, return ABI, stack guard, trap handler or
the whole function. No Lean theorem or change to program admission follows.
A useful next proof for the existing independent validator would establish
the descriptor and the lifetime at this read from a real borrowed frame.
Try a nonzero sub-slice, two copied origins and a recycled address with a
different allocation incarnation before expanding the instruction set.

## Experiment 2. Loop placement

[layout.py](layout.py) works only on the reviewed static Linux image.
Assume the file maps once, immutably and without writable aliases, at
0x400000 for the RX range [0, 0x6000). Data starts at 0x6000. There are
three program headers, the last ending at byte 232. The entry is 0x401000.
Use only initially zero space after the headers before the entry. No
self-inspection, signals, re-entry, concurrent modification or unusual loader
behaviour is covered. Both placements require the existing x86-64 user ABI
and ISA, including the scalar SSE comparison in the loop.

Copy [0x408c, 0x43b3), including the stack guard, through the return. The
call at 0x3ff3 now targets the copy. Leave the original body unreachable in
both images. The RIP-relative LEA at 0x40a6 points inside the moved body.
All internal transfers including both branches back to 0x41c5 retain their
displacement. Rebase the stack recovery jump to 0x184b and seven trap jumps
to 0x11da. Verify each resolved address. Scan all RX byte positions for
potential rel32 CALL, JMP and near conditional edges into the copy and the
two checked ranges. Require exactly the reviewed edges. The listing and
closed fixture supply the remaining assumptions about instruction boundaries,
fallthrough, return and stack recovery, no short branches into the ranges,
and no other indirect or address-taken entries. A byte scan can overcount
data and cannot certify these assumptions for other programs.

Place the function at 0x40c to retain the original address modulo 64, then
at 0x447. The loop starts at offsets 0x545 and 0x580 respectively, moving
from residue 5 to 0. Both copies occupy the same RX page and have identical
size and instruction selection. This also moves the function entry and
changes other branch addresses. It tests the whole placement. The choice
of 64 is a trial boundary, without assuming an op-cache indexing rule.

### Method

The short local test ran on devmain, Linux 7.3.11-arch1-2, Ryzen 9 9955HX,
family 26 model 68, pinned to logical CPU 0. Its SMT sibling and other users
of the host were uncontrolled. [measure.py](measure.py) creates sealed
in-memory copies and uses the native engine result convention on descriptor
3. Each child has the same argv and empty environment. A warm-up of each is
followed by eight alternating AB/BA pairs, with fresh processes. Every
process must return the exact expected word and exit status without stderr.
The control compares two copies of the baseline. All pairs completed on
both runs.

Use the [Linux perf API](https://raw.githubusercontent.com/torvalds/linux/master/include/uapi/linux/perf_event.h)
directly. The pinned group starts on exec of the test child. It counts
user execution including startup and exit. Read the group together and
refuse missing, zero, short or multiplexed samples. Use the [CPU map](https://raw.githubusercontent.com/torvalds/linux/master/tools/perf/pmu-events/arch/x86/mapfile.csv)
and [Zen 5 events](https://raw.githubusercontent.com/torvalds/linux/master/tools/perf/pmu-events/arch/x86/amdzen5/decode.json).
AA/02 and AA/01 count dispatched ops by source. They do not measure a
hit rate. 1A0/01 counts unfilled slots due to front-end supply. This Linux
PMU puts high event bits in config[35:32], as reported by
`cat /sys/bus/event_source/devices/cpu/format/event`. Require permission
to count a child in user mode. A different processor requires a new review.

### Results

All numbers are percentages relative to the paired baseline,
`100 × (B/A − 1)`. Report median and inclusive interquartile range.
Negative means fewer events. “Lower” counts pairs with a decrease.

| User event | Aligned median [Q1, Q3] | Lower | Identical baseline median [Q1, Q3] |
| --- | ---: | ---: | ---: |
| Cycles | +4.55 [−2.45, +15.42] | 4/8 | −0.83 [−3.99, +0.96] |
| Retired instructions | +0.00000 [+0.00000, +0.00001] | 1/8 | +0.00000 [−0.00001, +0.00000] |
| Op-cache dispatch | −0.017 [−0.059, +0.007] | 5/8 | +0.004 [−0.002, +0.017] |
| Decoder dispatch | +37.63 [−1.89, +78.02] | 2/8 | +3.20 [−15.88, +9.40] |
| Empty front-end slots | +20.53 [−20.11, +70.77] | 4/8 | −4.41 [−25.37, +4.21] |

**Keep the current layout.** Cycle direction split evenly, and the control
itself showed substantial decoder and slot variation. The small op-cache
change and the relative decoder swing have different denominators.
These runs support neither a general alignment benefit nor a causal claim
about cache behaviour. A follow-up should reserve an idle physical core,
repeat the control and choose the offsets before measuring. Test another
loop and a held-out workload before considering a heuristic.

### What failed

* The checker rejected a direct call with the maximum u64 at compile time
  (`E_OVERFLOW`). Loading that value from an array let the runtime test
  reach its trap.
* The desktop declined a build. I cancelled the queued standalone build
  after capturing the exact native test child on devmain. An initial attempt
  to observe the separate tiny increment exited too quickly. The loop
  supplied both the checked addition and the memory access in one image.
* The host had no perf executable. The underlying API worked. Host load
  and the simultaneous shift of other addresses limit interpretation.

No production file depends on these fixtures. Delete `target/machine` from
this experiment to discard its local artifacts.

## Derive the loan at a real read

From the same prepared tree run `python3 -B bench/machine/loan.py`. This
extends the local read check on all three pinned images. It discharges the
loan premise for function 3, op 20 **on the first loop iteration of the
first call**. The earlier universal guard check still applies at other
visits under its own premises.

[loan.py](loan.py) starts the [instruction model](x64.py) at `main` in the
actual test child, file offset 0x3c97. Assume normal user-mode execution,
a writable aligned stack with 16 KiB available below entry RSP, no address
wrap, and the standard entry convention. Model R13 at this lower bound.
The three successful stack checks stay above it. A lower floor gives the
same decisions. Skip startup, asynchronous intervention, stack growth,
traps outside the two checked cuts and observations after the selected read.

Registers carry integers, opaque saved words or pointers expressed as
offsets from the unknown entry stack pointer. The decoder handles only
the forms needed by the fixture. An unknown opcode, missing value, access
at the wrong width, overlapping invalidation or unsupported addressing
cannot supply a missing word. A low-byte SETcc can be read back only at
byte width. Calls push actual return offsets and restrict subsequent writes
to the new frame. We start with no initialized stack cells.

| Checked IR, zero-based | What the replay establishes |
| --- | --- |
| `main` op 1, `scan` ops 0–14 | The call passes 8192. All 2,048 f32 cells of local 3 in [BP−8192, BP) are initialized in this invocation, with 9.0 at 317 and 1900 and zero elsewhere. |
| `scan` ops 27–32 | Freeze that byte range. Check the addresses of both borrows and the exact base and length of the range and outgoing descriptor. The owner stays in its frame. |
| `scan` op 33 | Check the direct target, return offset, pointer argument and copy at the new BP−16. The caller keeps the owner. No store, through any alias, may overlap the frozen range. |
| `argmax` ops 3 and 20 | Read exactly four bytes at offset 0 and four at offset 4 of that same array. At the second guard R10 is the derived base, R11 is 2048 and RAX is 1. The loaded bits match the initialized slot. |

Induct over the decoded prefix. Each store requires writable live frame
space and invalidates overlapping cells. A pointer copy preserves the exact
relative address. RSP never rises on this prefix, so no frame can be reused.
At the loan start the entire range is initialized, and subsequent writes
are disjoint. These facts identify the live source of the two reads even
if another slot contains the same bits. This argument depends on the
reviewed IR-to-PC and slot association, normal stack mapping and sealed
entry assumptions. It does not generalize to recycled allocations, mutable
loans or arbitrary callers. Python and the small decoder remain trusted.

All three images passed, including a second encoding of the pointer copy.
Each rejected nine edits, including a short initialization missing just the
last cell, an alias store, early frame release, a shortened view and a
parameter copy overwriting the base. The normal input still has the two
winners under the shortened initialization. A successful result alone
would miss the uninitialized final element.

## Sweep every offset

Use one quiet physical core on devmain or the Ryzen 7 7840HS desktop.
Take the first complete quiet run. Keep hosts separate. The desktop is
family 25, model 116. Its [Zen 4 events](https://patchew.org/linux/20221214082652.419965-1-sandipan.das@amd.com/20221214082652.419965-2-sandipan.das@amd.com/)
use the same three event numbers and masks above, with the
[Linux AMD event field](https://raw.githubusercontent.com/torvalds/linux/master/arch/x86/events/amd/core.c).
A separate loop-buffer source on Zen 4 means the two dispatch counts
need not cover all dispatched ops.

Reserve the core on devmain. The desktop job environment exposes no
sysfs topology. On both hosts require exactly one sibling in
`/proc/cpuinfo` with the same package and core IDs. When several logical
CPUs are available, select the allowed thread with the least combined
core activity over one second before sampling. Check both threads again
over the timed run. Run the following from a prepared tree. Choose a
fresh path for each capture and keep the raw file outside the tree.

```sh
python3 -B bench/machine/sweep.py capture /path/to/pairs.jsonl
python3 -B bench/machine/sweep.py report /path/to/pairs.jsonl
```

[sweep.py](sweep.py) places the function at 0x40c through 0x44b inclusive.
Each copy passes the relocation and two local site checks. Warm up all 64.
In each of eight shuffled rounds compare each loop residue to residue 5
(AB) and place an identical baseline pair (AA) beside each comparison.
Balance which pair goes first and which member runs first within each
four-round half. The seed is 394918. Each row records the zero-based round,
residue, control and reverse flags, then the two counter vectors in logical
A, B order. Reject incomplete runs and runs with over 5% unaccounted CPU
time on the chosen thread or over 3% busy time on its sibling, estimated
from Linux tick accounting over the entire timed section.

Decide on cycles. Rank offsets by the median paired percentage change in
each half. Require Spearman correlation at least 0.5, exceeding the absolute
AA correlation, and the eight lowest first-half offsets to beat the other
56 by at least one percentage point in second-half medians, exceeding the
absolute control spread by the same selection method. These are screening
thresholds for a repeatable order. Even a pass requires a second workload
before proposing a layout rule. Report the four other events descriptively.

### Sweep result

**Keep the current layout and stop this trial.** The cycle ranking partly
repeated. The size of the difference failed the prespecified screen.

The first run completed 1,024 pairs on devmain CPU 1, but sibling 17 was
73.09% busy. Reject that entire run. Reserving both threads against other
scheduled jobs did not exclude unrelated work.

The desktop ran revision `8d90b50e2` on Linux 7.4.0-rc7-1-cachyos-rc,
Ryzen 7 7840HS, CPU 0. Unaccounted activity was 0.30% and sibling 8 was
0.01% busy. All 512 placement and 512 identical-image pairs passed the
counter and output checks. The retained raw desktop file has SHA-256
`da3fcdca87939c6c780b22a544e5f98acdab37fb012daf6d082c4e0ca097add3`.
Its 64 image hashes match the copies checked by the whole-function
argument below at every residue.

For each row independently, rank the offsets by that event in rounds 1–4.
Report Spearman correlations with rounds 5–8 for the placement and the
control. The last two columns are medians of the second-half placement
changes for that row's first eight offsets and the remaining 56. All
changes are percentages relative to residue 5 in the same pair.

| Event | Placement ρ | Control ρ | First eight | Other 56 |
| --- | ---: | ---: | ---: | ---: |
| Cycles | +0.5543 | −0.2366 | −0.01165% | +0.00523% |
| Retired instructions | −0.1536 | −0.0870 | +0.00000% | +0.00000% |
| Op-cache dispatch | +0.7019 | +0.0776 | −0.00080% | +0.00032% |
| Decoder dispatch | +0.4347 | +0.0365 | −1.41372% | +1.30815% |
| Empty front-end slots | +0.8880 | −0.1565 | −8.97330% | −0.46747% |

The first-half cycle leaders were 34, 50, 42, 46, 37, 51, 44 and 45.
Their second-half advantage was 0.016885 percentage points. That exceeded
the absolute control gap of 0.005824 points but fell far short of one
point. Residue 0 changed cycles by +0.0108% and +0.0036% in the two
halves. The relatively strong ordering of empty slots concerns a different
event and denominator. This one loop gives no case for aligning loops by
default or for attributing the small cycle changes to the op cache.

## Check one complete function

Run `python3 -B bench/machine/function.py` after preparation.
[function.py](function.py) checks function 3, `argmax`, from file offset
0x408c through RET at 0x43b2, and both relocated copies. It decodes all
185 instructions, checks direct branch boundaries and uses the same
reviewed ELF, entry restrictions and IR digest as the experiments above.
Addresses below name the original image.

### Contract and argument

Assume a call with an aligned return slot, a valid continuation, an R13
stack floor and the descriptor address in RDI. The two descriptor words
describe an immutable, initialized, aligned slice of n binary32 elements
with canonical nonwrapping readable addresses. The descriptor and input
stay live outside the callee frame. Assume normal x86-64 execution with
SSE2, masked floating exceptions and denormals treated as numbers. The
observer sees the result, memory outside the private frame, preserved
registers and terminal trap transfers. Scratch registers, flags and sticky
floating status are unobserved. No concurrent mutation or signals.

* The decoded [stack guard](../../docs/native-stack.md) charges 240 + 16
  bytes before the first write. Subtraction with borrow selects the stack
  trap. Equality with the floor enters directly. One byte short selects
  the sealed growth helper at 0x184b. Check its continuation at 0x40b2,
  failure with R0008 at line 6 and successful re-entry. Trust the helper
  to preserve the arguments and saved registers, to provide the new floor
  and space on success and to follow that continuation. Forget scratch
  values at the common prologue. All stores must fit the live frame.
* An empty slice must reach R0009 at line 3 without an element read.
  On positive length, ops 0–7 establish the loop state at 0x41c5. R15
  holds i = 1, RBX holds b = 0 and R14 holds the bits of x[0]. Check the
  descriptor, length, saved registers and return slot. Erase all other
  frame facts and scratch values before the induction step.
* For ops 8–51 assume 0 ≤ b < i ≤ n and that b is the winner after
  scanning the first i elements, with the bits of x[b] in R14. If i < n,
  op 20 reads exactly x[i]. The address and increment fit because all
  4 × n bytes fit. Split UCOMISS at 0x427f into less, equal, greater
  and unordered. Only greater assigns b = i and reads x[i] again at
  op 30. All four backedges restore the invariant with i + 1 and reduce
  n − i by one. This is a left-to-right comparison. A NaN in slot zero
  leaves b = 0 even if later values are ordered.
* With i = n check the exit from the test through ops 54–59. The result
  satisfies b < n. Require RAX = b, restoration of BP, BX and R12–R15
  (including the post-growth floor), the caller's SP and RET to the
  original continuation. The shared input remains with the caller.
  This function has no owned resource to destroy.

The paths above visit 164 instructions. The local read and addition rules
check 16 more in the three R0003 exits and the R0001 exit, unreachable
under the invariant. Injecting b = n checks the four instructions for
R0010 at line 4. Each trap transfers to 0x11da with file 1, the exact line
and error number. The remaining jump at 0x432f targets the header but has
no predecessor. The model checks that as well.

### Results and limits

All three copies passed. For the first real call in each, replay from
`main` through return to 0x3ff8 established the frozen loan, all 2,049
element reads and result 317. The extra read is the winner update. Six
synthetic calls per image checked a singleton, first and later NaNs, a tie,
signed zeros and the least positive subnormal. These run in the model.
Two equivalent encodings per image passed and 51 of 51 defective copies
were refused by the rules without using the digest. Edits included a
257-byte charge excluding a permitted frame, updating on equality, a
misdirected backedge, the wrong saved word and a lost RET.

This is a hand-written induction argument with executable checks. It
trusts the Python decoder, symbolic cases, reviewed IR-to-machine
association, entry and runtime contracts. The proof for arbitrary slices
assumes a valid loan. Only the concrete call constructs it. Startup, helper
internals, trap reporting after transfer, later caller actions and other
functions remain outside. This adds no trusted rule to valvalia.
