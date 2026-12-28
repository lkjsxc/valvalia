# Module Step

Feed a binary batch to standard input. Each frame has a one-byte tag, a
u32 LEB128 payload length and that many bytes. Tags 0–3 decode one u32,
s32, u64 or s64 respectively and print its decimal value and consumed byte
count. WebAssembly permits padding up to the width limit. A continuation at
that limit is Overlong. Invalid high bits are Overflow. Errors print
`! Reason offset` with a zero-based payload offset (first missing byte for Eof).
Use well-framed batches. Input and output are the only grants.

From the repository root with VALVALIA_COMPILER pointing at valvalia and rustc available,

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/modulestep/check.py interpreter --through 13
nice -n 19 ionice -c 3 python3 -B examples/programs/modulestep/check.py native --through 13
"$VALVALIA_COMPILER" run examples/programs/modulestep/main.vva --engine native --grant input --grant out < target/modulestep/input.bin
```

The driver writes Rust expectations and actual output to target/modulestep.

Tag 4 lists sections as `id@payload_offset+size` after checking magic,
version 1, bounds and order. At most 64 sections, IDs 1 through 11 in
strictly increasing order, with opaque custom sections (0) anywhere.

Tag 5 prints types (i32, i64, f32, f64), function imports, function type
indices, exports and expanded locals with instruction byte ranges. This is
a structural dump, so bodies may still fail validation. Each top-level standard
vector has at most 128 entries, with at most 16 arguments, one result,
256 local groups and 256 extra locals per body. Names use up to 64 printable
non-space ASCII bytes. Only functions can be imported and exported.

Tag 6 invokes the nullary export `run`. Results are unsigned decimal bits
prefixed by `= ` (zero for void). Trap offsets locate the opcode. Integer
constants, comparisons, counts, arithmetic, shifts, rotates, i32.wrap_i64,
i64.extend_i32_s/u, drop and locals are supported. Bodies are limited to
4096 instructions. All functions are validated before execution.

Blocks, loops and if/else have no inputs and at most one result. Branch
depths include the implicit function label. br, br_if, br_table, return,
select, nop and unreachable are supported. Maximum nesting and br_table
entry count are 128 each. Execution has a 100,000 instruction fuel limit.

Tag 7 checks the module and prints `valid` or a located error. Unreachable
code can consume unknown operands at its frame height. Concrete operands
above that height must still type-check. The 40 validation fixtures use
20 expected accepts and 20 expected refusals. Rust checks each nested arm
in isolation and supplies the exact reason and offset.

One memory with up to four 64 KiB pages supports all scalar integer load
and store widths, memory.size, memory.grow and active data at i32.const
offsets. A missing maximum uses the implementation ceiling. Failed growth
returns 4294967295. Successful calls with memory append its size in pages
and up to the first 16 bytes. Bounds checks use the full effective address.

Direct calls and call_indirect share a maximum of 32 active calls,
including the entry. One funcref table of up to 256 slots accepts active
element segments (up to 256 function indices each) at i32.const offsets.
Indirect calls check structural signatures. Mutable and immutable globals
are initialized with matching constant expressions.

All MVP f32 and f64 arithmetic, comparisons, constants, conversions,
reinterpretations and memory operations use unsigned raw bits for output.
Arithmetic and numeric float conversions canonicalize NaNs to 0x7fc00000
or 0x7ff8000000000000. Literals, memory, reinterpret, abs, neg and copysign
preserve payloads. Truncation traps on NaN (InvalidConversion) or a result
outside the target after rounding toward zero (IntegerOverflow).

The host supplies env.sum and env.weighted, both (i32, i32) -> i32 with a
byte offset and length into memory. They fold a borrowed slice from zero
by multiplying by 1 or 31 and adding the next byte modulo 2^32. Successful
runs with imports append `host calls bytes`. Linking checks every import.
The callback record implements Host with an associated ledger and owns a
boxed closure capturing the multiplier. The compiler currently refuses
`dyn Host<State = Ledger>`, so only the closure is erased.

At stage 11 the driver also runs bench.vva with an extra `--grant clock`.
The median of three wall-clock samples includes loading, validation,
preparation, instantiation, execution and result formatting. It excludes
compilation, frame transport and printing. Rust uses rustc -O. Each sample
runs the sieve below 32, factorial of 12 or a 64-byte copy. To repeat only
those timings after a check, run
`nice -n 19 ionice -c 3 python3 -B examples/programs/modulestep/speed.py native`.
After validation, straight-line local operations can share a dispatch.
Their original instruction indices remain available for control transfers,
fuel boundaries and bounds faults.

Stage 12 checks five pairs of short shared sources with both compilers.
Each swaps the order of two lines, testing dropped code, overlapping
mutable memory during a host call, popped labels, growth while borrowed,
and a call after moving an instance. The driver checks Rust diagnostic
codes and valvalia codes and locations. See target/modulestep for sources
and diagnostics.

## Session and parallel execution

Tag 8 invokes up to 64 named exports on one instance. Its payload is the
module length and module bytes, then a count and that many calls. Each
call has a length-prefixed name, argument count and typed arguments. Use
u32 LEB128 for counts and lengths. Each argument is a WebAssembly value
type byte followed by four or eight little-endian bytes. Results follow
`=` in call order, with `void` for an absent result. Memory, globals,
the host ledger and fuel persist until the frame ends. The first failure
ends the frame. Request errors use payload offsets and module faults use
module offsets. See `series` and `sessions` in fixtures.py for examples.

Stage 13 also runs two independent instances of one prepared import-free
module with nullary exports `left` and `right`. Each instance reads and
changes its own memory and global. Both serial answers must match both
parallel orders and separate Rust runs. The Linux native check samples
the built child's task directory to confirm two live tasks. The interpreter
uses reference scheduling. The parallel entry takes a raw module.

```sh
"$VALVALIA_COMPILER" run examples/programs/modulestep/parallel.vva --engine native --grant input --grant out --grant threads=2 < target/modulestep/paired.wasm
```

## Scope

Use small fixture batches on a 64-bit host. The program buffers stdin and
uses normal valvalia heap and stack limits. The independent Rust program
is a test oracle for the generated cases. It uses a recursive instruction
tree, while valvalia keeps borrowed body bytes, indexed instructions and
control frames. This subset excludes start sections, imported memories,
tables and globals, passive segments, multiple results, reference values,
SIMD, atomics and prefixed instructions. Active segments use a literal
zero flag byte. Fuel counts dispatched WebAssembly opcodes, including
visited delimiters, across the entire instance.
