# Link Fold

A static linker for a private bytecode format. Run from the repository root
with VALVALIA_COMPILER set to the compiler path and rustc on PATH.

    python3 -B examples/programs/linkfold/check.py interpreter --through 1
    python3 -B examples/programs/linkfold/check.py native --through 1

The driver writes requests, expected answers and both replies under
target/linkfold. To inspect a saved batch directly, use

    "$VALVALIA_COMPILER" run examples/programs/linkfold/main.vva --engine native --grant input --grant out < target/linkfold/requests

Standard input is a sequence of frames. Each frame starts with a little-endian
u32 payload length. Each reply ends with a line containing a single dot.
Request byte 1 dumps the following object, or reports a fault with the
zero-based byte offset of the failed field. All integers are little-endian.

* An object starts with L, version byte 1, u8 section count, u16 symbol count
  and u16 relocation count, followed by those three tables in order.
* Each name is a u8 count and 1–255 printable ASCII bytes excluding spaces.
* A section contains a name, u8 alignment exponent (0–15), u16 size and data.
* A symbol contains a name, binding byte, u8 section and u16 offset.
  Binding 0 is undefined, 1 local, 2 weak, 3 global and 4 common.
  Undefined symbols use zero section and offset. Common uses zero section
  and stores its requested size in the offset field.
* A relocation contains a u8 section, u16 place within it, kind byte,
  u16 symbol index and signed i16 addend. Indices start at zero.
  Kinds 0 and 1 occupy two bytes and kind 2 occupies four.

Request 2 accepts framed objects and prints winning definitions, duplicate
globals and unresolved references in declaration order. Earlier weak
definitions win ties. Locals have object scope.

An archive is byte A and framed objects. At each archive, extract the
first member defining a currently unresolved name and repeat until stable.
Earlier archives are closed. Request 3 prints input and member indices.

Request 4 prints section name, file, section, start and length. Groups
sort by ASCII name, then input order. Even empty sections align the next
address. Padding is zero. The output payload limit is 16 MiB.

Request 5 patches and prints the payload. Kind 0 stores the unsigned
16-bit symbol address plus addend. Kind 1 subtracts the patched address
and stores a signed 16-bit displacement. Kind 2 divides an unsigned 24-bit
value across the low 12 bits of successive words, least significant first.
Overflow reports name, input, section and offset.

Request 6 follows relocations from the global _start definition. It prints
keep or drop for every section in file order.

Request 7 merges .str contributions before patching. Each must be one
NUL-terminated byte string with byte alignment and no patches of its own.
Longest strings go first, with input order breaking ties. References to
a suffix or duplicate use the first matching end.

Request 8 also prints the resolved table. Strong definitions override
common, common overrides weak, and the largest common wins with first
occurrence breaking ties. Common storage follows the sections, zeroed.

Request 9 links from _start with collection and pooling. A text map of
sections and sorted exports precedes an image line containing file size,
entry and payload size. Read exactly file size binary bytes, then a newline
and the dot terminator. LF and version byte 1 precede u32 entry, payload
size and export count, then sorted pairs of name and u32 address and the
payload. All addresses are relative to payload byte zero.

Request 10 executes the reloaded payload with a 1,024-value signed i32
stack, 256 return addresses and a 100,000 instruction limit.

| Byte | Effect |
| --- | --- |
| 0 | Halt at top level |
| 1 | Push the next byte |
| 2, 3, 4 | Pop right then left, push sum, difference or product |
| 5 | Call using the displacement at the operand address |
| 6 | Return |
| 7 | Pop and print |
| 8 | Load the byte at the following u16 absolute address |
| 9 | Pop and branch on zero using a signed displacement as for call |
| 10 | Duplicate the top value |

The mutation check copies the sources under target and changes the relative
base to the section start. For the first call the operand is at 3, the
function at 8 and the invalid sentinel at 11. Only an error at 11 counts.

Request 11 retains all sections and emits the indexed binary alone followed
by newline, dot and newline. The timed batch links 400 objects with 100
global definitions and 300 relocations each. Each symbol anchors two
relative operands and one split field. The harness compares every byte
against Python and an optimized Rust build. It subtracts an empty invocation
to estimate interpreter startup. Native uses a separately built executable.
Timing includes input and output and is sensitive to other host work.

    python3 -B examples/programs/linkfold/check.py native --through 11
    python3 -B examples/programs/linkfold/check.py interpreter --through 11

For per-phase nanoseconds the separate profile.vva entry takes an additional
clock grant. Only this entry needs time authority. Its reply contains timings
and the same binary image, verified independently. Choose 1–400 objects.

    python3 -B examples/programs/linkfold/check.py interpreter --profile 1
    python3 -B examples/programs/linkfold/check.py native --profile 400

Stage 12 checks five pairs under ownership/ with rustc and valvalia.
Each passing twin runs without grants and asserts its result. The negative
forms replace a borrowed buffer, overlap exclusive table accesses, let an
iterator escape its archive, reuse a consumed writer or return a local
section. The harness checks the compiler diagnostics before the speed run.

    python3 -B examples/programs/linkfold/check.py native --through 12
    python3 -B examples/programs/linkfold/check.py interpreter --through 12

## Two readers

Requests 13 and 14 split the same ordered input arena in half and submit
the two reads in opposite orders. Each arm reads object headers, sections,
symbols, relocations and archive members from the frozen byte buffers.
Standard input is read before scheduling. The arms need no host authority.
They share the arena and return tables whose views still refer to it.
The join processes the first half first, including errors, and only then
uses archive extraction and the normal request 9 link.

    "$VALVALIA_COMPILER" run examples/programs/linkfold/main.vva --engine native --grant input --grant out --grant threads=2 < target/linkfold/thread.in

The interpreter provides the reference order. On Linux the native check
also observes the worker in /proc during a repeated run. Both orders must
match the sequential image, map and first error exactly. The full checks
include the benchmark and can take many minutes in the interpreter.

    python3 -B examples/programs/linkfold/check.py native --through 13
    python3 -B examples/programs/linkfold/check.py interpreter --through 13
