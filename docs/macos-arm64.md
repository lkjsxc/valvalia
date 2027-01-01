# Mach-O objects for Apple silicon

The Linux compiler can write a relocatable macOS arm64 object. It needs
no Apple SDK to emit the file. The final link needs Apple's tools and
libSystem. All six smoke tests and 136 extended cases
[passed on Apple silicon](#apple-silicon-checks).
The compiler and the stored seed still run on Linux x86-64.

Build on Linux with the [usual compiler](../README.md).

```sh
target/valvalia build examples/hello.vva --target aarch64-macos --no-store -o target/hello.o
```

On a Mac with the Xcode command line tools, link the object in the
current directory and check all 25 output bytes.

```sh
clang -arch arm64 -mmacosx-version-min=11.0 hello.o -o hello
./hello > actual
printf 'Hello from valvalia.\n\000\377A\n' | cmp - actual
```

For a fuller check, the Linux compiler can prepare six objects and a test
script in a new directory. No compiler executable or SDK travels with it.

```sh
bash tools/macos-test.sh target/valvalia --bundle target/mac-check
```

Copy the directory to an Apple silicon Mac with the Xcode command line
tools and run `bash mac-check/macos-smoke.sh`. It checks the file digests,
links each object with Clang and compares binary output, exit statuses
and a located stack trap. It reads a static slice of two strings after
linking and exercises clocks and entropy without assuming specific clock
values or random bytes. The Linux model runs these same checks before
its own deterministic fault tests.

## Apple silicon checks

At `a6425bd4d`, Apple Clang 21.0.0 and the macOS 27.3 SDK linked all
six objects on an arm64 Mac with 16 KiB pages running macOS 27.3.
Each program passed its output and exit checks. The 40,256-byte hello
object also linked with `-Wl,-dead_strip` and produced the same 25 bytes.
With dead code stripping enabled, Apple's linker used `LC_DYLD_INFO_ONLY`
for the nested string test at deployment target 11.0 and
`LC_DYLD_CHAINED_FIXUPS` at 27.3. Each executable read both strings
correctly in three launches. Running on macOS 11 remains unverified.

At `e6ec971be`, the same compiler emitted 129 more objects. On macOS
27.3, all 136 runs matched the Linux references in each of the three
link configurations below. One program ran 33 closed compiler checks.
The rest covered 17 inputs across ten examples and 118 conformance
cases, including 35 traps. Linux separately refused 17 thread grants.
For each deployment target with dead code stripping, the linked bytes
and fixups matched 64,913 address calculations, 4,229 imported calls
and five constant pointers in the objects.

For the extended tests, prepare a new directory on Linux x86-64 with
Python 3.11 or later. The [runner](../tests/fixtures/aarch64/macos_hardware.py)
records the interpreter's output for each example input. For the fixtures
it checks the declared values and trap locations on Linux x86-64, then
records the exit status and both streams. Thread grants must fail during
emission on Linux and produce no object.

```sh
python3 -I -B tests/fixtures/aarch64/macos_hardware.py prepare target/valvalia target/mac-cases
```

Copy the `mac-cases` directory to an Apple silicon Mac with Python 3.9
or later and the Xcode command line tools. From its parent directory,
verify the contents and link for macOS 11.0. Repeat with dead code
stripping, then set the deployment target to the host version. Before
linking, the runner checks that the manifest lists every object, both
scripts and the expected results exactly once with matching digests.
It compares each exit status and both output streams byte for byte.

```sh
(cd mac-cases && shasum -a 256 -c SHA256SUMS)
python3 -I -B mac-cases/macos_hardware.py run
python3 -I -B mac-cases/macos_hardware.py run --check-link --dead-strip
python3 -I -B mac-cases/macos_hardware.py run --check-link --dead-strip --deployment-target "$(sw_vers -productVersion)"
```

The optional [link check](../tests/fixtures/aarch64/macos_link.py)
decodes each address calculation and follows each imported call through
its stub. It compares the rest of the text byte for byte with the object.
For nested constants, it checks every pointer against the rebases
reported by `xcrun dyld_info -fixups` and compares all other bytes.
It assumes a single object linked as a position-independent executable,
an intact symbol table, fixed-width stubs and unrelaxed `ADRP`/`ADD`
pairs. Omit `--check-link` to run just the execution comparison.

With both directories present, check the six smoke objects at deployment
targets 11.0 and the host version. The nested string test must reject
changes to a call, both parts of an address, the entry instruction, one
string byte and two rebase observations. It changes only in-memory copies.
The stream tests exercise failed writes and binary command inputs against
the real kernel.

```sh
python3 -I -B mac-cases/macos_link.py mac-check
python3 -I -B mac-cases/macos_hardware.py streams mac-check
```

On macOS 27.3, writing to a pipe's read end, a full nonblocking pipe and
a pipe with no reader each produced exit 1 and an R0007 at
`examples/hello.vva:3`. The errors were `EBADF (9)`, `EAGAIN (35)` and
`EPIPE (32)`, respectively. The command test preserved empty and non-UTF-8
arguments, distinguished an empty environment value from an absent one,
and copied 1,048,832 input bytes before cleanup and exit 7.

## Boundary

`build` defaults to `SOURCE.o` and leaves the object non-executable.
`ir` and `check` select `target_arch = "aarch64"`, `target_os = "macos"`,
the Unix family, 64-bit pointers and little endian. `check` validates
the program. `build` also checks the selected platform's capabilities.
A `.vvair` file already has its source configuration resolved. The
[checked IR](ir.md), sealed runtime, scalar data layout and AArch64
instruction encoder are shared with [Linux AArch64](native-targets.md).
The store, profiling, unit linking and `run` have no macOS route.

The initial system layer accepts command arguments, a named environment
value, standard input and output, standard error, exit status, clocks and
entropy. A `World` entry can use those operations. Emission rejects
other effects and grants, including files, networking, terminal control,
child images and concurrency.

The checker still validates the whole program. The emitter checks every
entry grant and every operation in each selected body, including branches
that a given run might skip. Selection follows direct calls, function
items, all slots of emitted witness tables and destructors. An empty
`Vec<File>` still needs file cleanup code and gives `E_TARGET`. Unused
functions outside that set need no host support. Only selected clock and
entropy operations add their libSystem imports.

## Link and call contract

The [Mach-O header](https://github.com/apple-oss-distributions/xnu/blob/main/EXTERNAL_HEADERS/mach-o/loader.h)
declares an arm64 `MH_OBJECT` with a macOS 11 minimum. `__TEXT,__text`
holds code, jump tables and constants that need no pointer relocation.
`__DATA,__data` holds mutable state. Each section stays whole. Internal
branches and jump-table differences remain in text. The [arm64 relocations](https://github.com/apple-oss-distributions/cctools/blob/main/include/mach-o/arm64/reloc.h)
use `BRANCH26` on imported calls and paired `PAGE21` and `PAGEOFF12` on
each address calculation. Diagnostic tables use row-relative offsets.

Images with embedded pointers start a `__DATA_CONST,__const` section.
Each `UNSIGNED` relocation names the section's first byte. Its aligned
64-bit slot holds the offset of the referent within that same section.
The linker chooses final addresses. The loader adjusts them for the image
slide and makes the segment read-only. A reference to an empty value
still has a reserved byte. The emitter checks signed 32-bit relocation
sites, 24-bit symbol indices and 32-bit file offsets.

`_main` saves the host frame record, argc, argv and envp in 48 bytes. It
uses round-to-nearest with subnormals enabled. It always terminates via
`_exit`. The [Apple ABI](https://developer.apple.com/documentation/xcode/writing-arm64-code-for-apple-platforms)
reserves X18. X29 holds the host frame. The host stack stays 16-byte
aligned. Each libSystem call uses 64 bytes to preserve X10 through X17,
including the logical stack pointer X13 and the two linker temporaries.
X9 receives the result. The callee preserves X19 through X28. The wrapper
extends integer results before testing for failure and reads
[Darwin errno](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/errno.h)
on failure. A refused write can report `EAGAIN (35)`.

The [logical stack](native-stack.md) uses a private
[anonymous mapping](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/sys/mman.h).
The bottom 16 KiB is inaccessible. On map or guard refusal, retry with
half the usable size rounded down to 4 KiB after releasing any unguarded
mapping. The accepted ceiling stays fixed. Exhaustion preserves the
calling site. Heap resizing allocates a replacement and copies the live
prefix before releasing the old mapping.

`clock_gettime` uses [Darwin clock IDs](https://github.com/apple-oss-distributions/Libc/blob/main/include/_time.h)
0 and 6. The [monotonic clock](https://github.com/apple-oss-distributions/Libc/blob/main/gen/clock_gettime.3)
includes time asleep. The existing `unix_nanoseconds` range check still
returns 75. [getentropy](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/man/man2/getentropy.2)
receives at most 256 bytes per call. An empty slice makes no call.

## Linux checks

```sh
bash tools/macos-test.sh target/valvalia --emit-only
bash tools/macos-test.sh target/valvalia --model
```

The separate [Linux self-build](native-targets.md#reproduction) also
compares the macOS hello and [string slice](../tests/conformance/container_views/static_slice.vva)
objects emitted by the native x86-64 compiler and the AArch64 compiler
under QEMU, byte for byte.

The [source comparison](native-targets.md#compiling-hello-from-source)
also runs the compiler under the interpreter. At `a6425bd4d`, all three
compiler hosts produced the same 40,256-byte hello object from source
and the same 30,600-byte string slice object from serialized IR.
The interpreter invocation for hello took 12,693 seconds with peak RSS
of 7,179,526,144 bytes on a shared x86-64 Linux host. This includes
preparing the compiler.

The ordinary gate runs `--emit-only`. A rejected IR borrow must give
the same diagnostic under `check` and under `build` for every target.
A separate Python reader inspects the sections, symbols, entry
instructions, relocation pairs and all three pointer slots in the
string slice, then rejects damaged objects. The optional model needs Linux x86-64,
Clang, `ld64.lld`, `ld.lld`, Python 3 and QEMU AArch64 user mode. Set
`VALVALIA_QEMU_AARCH64` to the emulator path if needed.

LLD links against a list of symbol names. The model places the resulting
`__TEXT` bytes unchanged in a Linux test image. It reads the rebases from
`LC_DYLD_INFO_ONLY`, adjusts constant pointers for the new base and maps
`__DATA_CONST` read-only. It checks every pointer against the original
object, then verifies the actual ELF text, pointers and segment protections
before execution. It fills the lazy import pointers in data with
test functions that check host alignment, X18, X29
and the floating-point control register, then clobber caller-saved
registers. Tests cover binary I/O, arguments, environment lookup, cleanup,
clock and entropy results, heap resizing and recursion. Injected failures
exercise signal setup, interrupted and short writes, guard rollback and
diagnostics. A refused heap resize must leave the original allocation
readable until the allocation trap exits.

The model runs the [closed compiler checks](../src/closed_semantics.vva)
from serialized IR containing unused file and process helpers. At
`a6425bd4d`, all 33 checks passed from the same 20,959,320-byte IR on
the interpreter, native x86-64, QEMU AArch64 and this model. The
separate interpreter comparison took 4,835 seconds on Linux x86-64.

```sh
target/valvalia ir src/closed_semantics.vva --no-store -o target/closed.vvair
target/valvalia run target/closed.vvair --engine interpreter --no-store
```

The model also runs the [example inputs](../tests/fixtures/aarch64/programs.py)
against the interpreter. For the [conformance cases](../tests/fixtures/aarch64/conformance.py)
it compares expected results, trap sites and output bytes with x86-64.
A thread grant must give `E_TARGET` and leave no object. The model uses
fixed test data for entropy and clocks. It cannot validate Apple's linker,
loader, SDK, libSystem or kernel.
