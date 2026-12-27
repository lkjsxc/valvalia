# clox

This valvalia translation of Robert Nystrom's [clox](https://github.com/munificent/craftinginterpreters/tree/71981404a0e283ef6a9981fbc9c71c1e57c8f23b/c)
keeps a local variable alive after its function returns. Both closures still
use the same cell, even when the Lox collector runs at every guest allocation.
The C code and Lox tests use the [MIT license](LICENSE).

Run from the repository root with a built compiler.

```sh
target/valvalia run examples/clox -- --stress-gc <<'LOX'
var put;
var get;
fun make() {
  var local = "before";
  fun write() { local = "after"; }
  fun read() { print local; }
  put = write;
  get = read;
}
make();
get();
put();
get();
LOX
```

This prints `before` and then `after`. To interpret the same program, add
`--engine interpreter` before `--`. Omit `--stress-gc` for ordinary collection.

## What gets collected

The [scanner](scanner.vva) and [compiler](compiler.vva) translate Lox source to
[bytecode](op.vva). Function bodies, constants and names belong to the script.
A closure contains a function index and handles to captured cells. The [VM](vm.vva)
retains the 64-frame limit, one-byte constant and slot operands, and two-byte
jump distances.

In [heap.vva](heap.vva), an open cell names a frame and an absolute stack
index. Repeated capture returns the existing arena handle. Before popping
the slot or its frame, `Cell::close` copies the value into that same cell.
The sealed enum keeps its variants private to its methods. No borrow of a
stack slot survives a pop.

The collector traces the value stack, frame closures, open cells, globals and
the new object using an explicit work stack. It follows closed values, closure
captures, methods, fields, classes and bound receivers. Sweeping removes dead
objects from the arena. A reused slot gets a different generation. Normal
collection starts at 64 objects and sets the next threshold to twice the
live count with a floor of 64. Stress mode collects on every guest object
allocation. Host vector growth and compiler storage are outside this heap.

## Check against clox

The focused tests exercise shared mutation, stack slot reuse, collection of an
unreachable cycle, arena slot reuse and number formatting. The separate
[comparison](check.py) requires Python 3.9 or later, a C99 compiler named
`cc` and a checkout of the pinned upstream revision.

```sh
target/valvalia test examples/clox
git clone https://github.com/munificent/craftinginterpreters.git target/craftinginterpreters
git -C target/craftinginterpreters checkout 71981404a0e283ef6a9981fbc9c71c1e57c8f23b
python3 examples/clox/check.py target/valvalia target/craftinginterpreters
```

The check hashes the paths and contents of the 20 C and header files and all
265 Lox files. Following the [upstream runner](https://github.com/munificent/craftinginterpreters/blob/71981404a0e283ef6a9981fbc9c71c1e57c8f23b/tool/bin/test.dart#L697),
it excludes benchmarks, scanning and expressions, then checks for `// nontest`.
That leaves 246 tests with 568 expectations. The normal C build and a copy
with `DEBUG_STRESS_GC` enabled must meet the annotations and agree byte for
byte. Both valvalia engines must match the C stdout, full stderr including
line numbers and stack traces, and status in both collection modes.

Each native run uses a separate process. The interpreter checks the same
valvalia IR once per batch. Each NUL-terminated input starts a fresh compiler
and VM. Its record is one status byte followed by NUL-terminated stdout and
stderr. Separate interpreter invocations also check process exits 0, 65 and 70.

Finally the check removes the lookup that reuses an open cell. This version
still compiles. On [assign_to_closure.lox](https://github.com/munificent/craftinginterpreters/blob/71981404a0e283ef6a9981fbc9c71c1e57c8f23b/test/closure/assign_to_closure.lox)
it must print `local` in place of `after f` on line three, and fail the upstream
expectation on both engines with both collection settings.

## Scope

The [entry](main.vva) reads one UTF-8 script from stdin, buffers its output,
and requests only the [listed capabilities](program.vva). It has no file
loader, interactive prompt or debug disassembler. Lox `clock()` measures
monotonic elapsed seconds from VM startup. C uses process CPU time. The suite
prints the function object without comparing clock readings. Dynamic strings
compare by contents. NaNs print as `nan` because valvalia canonicalizes NaN
signs. The tests establish agreement on these inputs. They cannot establish
collector completeness for arbitrary guest graphs.
