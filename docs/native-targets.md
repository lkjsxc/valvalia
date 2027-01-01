# Native Linux targets

The toolchain and the stored seed run on Linux x86-64. The same compiler
can emit a whole-program, static Linux AArch64 executable. Select the target
explicitly, including when running a cross-built compiler. The default is
always `x86_64-linux`. No external assembler, linker or target libraries are
required. [Apple silicon](macos-arm64.md) uses the same instruction
encoder and a separate object format and system interface.

```sh
target/valvalia build examples/hello.vva --target aarch64-linux --no-store -o target/hello-arm
qemu-aarch64 target/hello-arm
```

`build`, `check` and `ir` accept `--target x86_64-linux` and
`--target aarch64-linux`. Source selection uses the corresponding
`cfg(target_arch)`. The two targets agree on `linux`, `unix`, little-endian
bytes, 64-bit pointers and scalar sizes. Compiling a serialized program
checks it again. Its source configuration was already resolved when the IR
was written. To interpret an AArch64 source selection, write IR with
`ir --target aarch64-linux`, then use `run --engine interpreter` on that
file. Target selection adds no instruction, capability or trust to
[valvalia IR](ir.md).

## Supported boundary

AArch64 selects the ordinary checked whole-program backend and the sealed
runtime. Cross-builds disable the store. Explicit store options, indexing,
roundtrip builds, profiling, child images and foreign-command grants are
unavailable. Unit linking, reusable native bodies, launch by the compiler,
test workers, the published compiler and firmware images retain their
own x86-64 contracts. A cross-built program can still use ordinary
World process operations on its Linux host.

The AArch64 route requires Linux with 4 KiB pages, A64 integer and scalar
floating-point instructions and Advanced SIMD register loads and stores.
The ELF64 image is an executable with machine 183. Its first instruction at
0x401000 saves the Linux stack pointer. Code and read-only bytes share an
RX segment. Mutable state starts on a fresh page in an RW segment. The
stack is non-executable. Label addresses use signed 21-bit page differences
and a 12-bit page offset. Direct branches use signed 26-bit word distances.
A conditional branch skips one direct branch on the inverse predicate.
Unaligned or unrepresentable branch targets fail emission at the use site.

`src/target.vva` defines source and ABI facts. The shared assembler in
`src/x86.vva` owns the register, stack and label operations used by the
native selector. `src/x86/aarch64.vva` encodes them. X9 through X17 and X19
through X25 hold the sixteen logical registers in order. X18 stays free.
X26 through X28 and X30 are scratch. Calls and returns follow the internal
[stack contract](native-stack.md). Linux system calls use X8 for the
number and X0 through X5 for arguments. The platform layer adapts open
flags, stat mode, event layout and process creation. The sealed runtime
keeps its Linux operation identifiers for diagnostics.

Byte dots use the scalar path. Floating reductions retain the defined lane
order. Paired calls use the existing single-lane fallback. The sibling
publication protocol relies on x86 memory ordering. Linux kernels or
emulators without `epoll_pwait2` use `ppoll` on the epoll descriptor,
then a nonblocking `epoll_pwait`. Filesystem traversal on hosts without
`openat2` uses the same component-by-component refusal of symlinks.

## Reproduction

```sh
bash tools/aarch64-test.sh target/valvalia --emit-only
bash tools/aarch64-test.sh target/valvalia --run
bash tools/aarch64-test.sh target/valvalia --programs
bash tools/aarch64-test.sh target/valvalia --conformance
bash tools/aarch64-test.sh target/valvalia --self-build
```

The first command runs in the ordinary gate. The others need QEMU Linux
user mode and Python 3.11 or later. The interactive tests in `--run`
and `--self-build` also require private loopback sockets and a PTY.
Set `VALVALIA_QEMU_AARCH64` to the emulator path when neither
`qemu-aarch64` nor `qemu-aarch64-static` is on PATH. The run checks
compare all seven top-level examples on x86-64, emulated AArch64 and
the interpreter. They also vary the stack ceiling to force exhaustion
inside a shared host helper and check its reported caller.
`--programs` separately compares the output, diagnostics
and exit status of ten larger examples, including QOI, puff, BLAKE3,
micrograd and clox, using one serialized program per example.
`--conformance` compares runnable register allocation, scalar, bulk, trap
and task fixtures. It checks declared values, floating-point bits, output
and trap sites, and compares the two native diagnostics byte for byte.
The self-build command extends `--run` and asks the emulated compiler to reproduce
both hello images and its own executable. It then runs the compiler as
a program on each of the three hosts, rechecking and compiling one
serialized hello program. `VALVALIA_AARCH64_COMPILER_TIMEOUT` controls
each of these last invocations in seconds, default 3,600. The stored-seed
fixed point remains a separate x86-64 bootstrap check.

The optional Linux ABI check needs Clang on Linux x86-64 and both Linux
UAPI header sets. On Debian or Ubuntu with the arm64 cross headers, run
`python3 -I tools/aarch64-abi.py /usr/aarch64-linux-gnu/include`.
It checks the number of every translated operation against the kernel
definitions, plus the flag bits and record layouts used by the runtime.
The check compiles assertions for each target without linking or running
a C program.

To measure this host, run `python3 -I tools/aarch64-measure.py target/valvalia`
on a reserved CPU. It checks the output of each launch and prints JSON with
all measured times. After two warmups it alternates x86-64 and QEMU. Hello
latency is the median of 32 launches through process exit. Integer-loop
throughput divides the difference in iteration counts by the median of
12 paired differences in elapsed time. The loop input is 1,024 or 4,194,304
iterations of a dependent 64-bit xorshift. Ratios include QEMU overhead
on the named x86-64 host. They cannot predict native ARM hardware speed.

## Compiler reproduction

The stored seed produced two identical x86-64 compiler generations. At
`ebad73141`, the x86-64 compiler and the resulting AArch64 compiler under
QEMU 8.2.2 both emitted the same 84,555,585-byte AArch64 executable. Its
SHA-256 was
`8121ed4a6bfe8f939a41840b5cc4b466847174cd0f364b44263e7b3e1e440724`.
The compilers also agreed byte for byte on the x86-64 and AArch64 hello
executables.

Given the same 4,844-byte hello IR, the compiler on native x86-64, under
QEMU AArch64 and under the interpreter wrote the original IR unchanged
and emitted the identical 47,158-byte ARM64 hello executable.
The [launch and loop measurements](optimization-ledger.md#linux-aarch64-through-qemu)
use the same compiler sources.

With the macOS target included at `a6425bd4d`, the cross-build and
QEMU self-build again matched. Both Linux ARM64 compilers were
84,544,426 bytes with SHA-256
`e89c9b7af55b92250237f7f4f1f46a04465631c3a4aeaf6c0e4c00f71a6bfd99`.

### Compiling hello from source

The same three hosts also built [hello](../examples/hello.vva) directly
from source with the standard library. This longer comparison is separate
from `--self-build`. The initial 1,800-second limit was too short.
On a shared Linux x86-64 host, the interpreter invocation including
compiler preparation took 17,768 seconds at `6b9787d05` with peak RSS of
5,089,480,704 bytes. At `a6425bd4d`, it took 12,969 seconds with peak
RSS of 7,262,912,512 bytes. Both runs produced the same executable.

Run from a checkout with the bootstrapped Linux compiler. To compare
[Apple silicon objects](macos-arm64.md) instead, set `target` to
`aarch64-macos` below. In either case the second compiler runs under
QEMU on Linux and the interpreter runs `src/main.vva`.

```sh
set -eu
qemu=${VALVALIA_QEMU_AARCH64:-qemu-aarch64}
target=aarch64-linux
target/valvalia build src/main.vva --library-dir library --runtime-source library/runtime.vva \
    --inline-limit 64 --stack-bytes 4294967296 --no-store --target aarch64-linux -o target/compiler-arm
target/valvalia build examples/hello.vva --target "$target" \
    --no-store --stats -o target/hello-native
"$qemu" target/compiler-arm build examples/hello.vva --target "$target" \
    --no-store --stats -o target/hello-emulated
cmp target/hello-native target/hello-emulated
target/valvalia run src/main.vva --engine interpreter --library-dir library \
    --no-store --stats --stack-bytes 4294967296 -- \
    build examples/hello.vva --target "$target" --no-store --stats -o target/hello-interpreted
cmp target/hello-native target/hello-interpreted
```

The Linux ARM64 executable matched the earlier build from IR. Its
SHA-256 was `681e44c520eb707aad30ea10c29d54293fb437d3f20a6cc7bbbf8e5c4d17eb90`.
Under QEMU it wrote the expected 25 bytes.
