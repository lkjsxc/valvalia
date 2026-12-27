# Stack Loom

Stack Loom compiles a script directly to stack bytecode and executes it in a
fresh machine. A script can define functions, retain local bindings and build
cyclic collections. The only script effect is printing.

Run from the repository root with the path to a valvalia compiler in
`VALVALIA_COMPILER`.

```sh
p=examples/programs/stackloom
"$VALVALIA_COMPILER" run "$p/main.vva" --engine native \
  --grant args --grant out --grant files="$p/fixtures" -- 03-counter.loom
"$VALVALIA_COMPILER" run "$p/main.vva" --engine interpreter \
  --grant args --grant out --grant files="$p/fixtures" -- --stress 05-open.loom
```

The arguments are file names relative to the read-only directory. The only
other grants above are program arguments and standard output. Each file gets
its own globals and heap. Output concatenates in argument order. A fault
discards that file's buffered output, prints a diagnostic on standard output
and continues with the next file. Lines and UTF-8 byte columns start at one.
Call sites appear innermost first.

## Script syntax

```text
fn counter(n) {
    fn bump() { set n = n + 1; return n; }
    return bump;
}
let next = counter(0);
let data = map();
put(data, "ticks", [next(), next()]);
print data["ticks"][1];
```

- Use ASCII letters or underscore followed by the same or decimal digits
  for names. A hash starts a line comment. Strings use double quotes, with
  literal UTF-8 inside and no escapes or newlines.
- Use `let name = expr;` to bind a global or function local, `set name = expr;`
  to change one, `print expr;` to write one line, and `expr;` for effects.
  A repeated declaration writes the existing slot. Blocks share their
  function's locals. Names are resolved at compile time against declarations
  seen so far, then looked up as globals. A skipped local declaration leaves
  its slot initialized to nil.
- `if expr { ... } else { ... }` and `while expr { ... }` need braces.
  The else arm is optional. Only `false` and `nil` are false in conditions.
- Functions accept positional arguments. `return expr;` exits a function.
  Falling off the end returns nil. A captured local moves to a cell shared
  with its declaring frame and all functions that capture it.
- From tightest binding to loosest, use calls and indexing, unary `-` and
  `!`, then `* / %`, then `+ -`, then `< <= > >=`, then `== !=`. Binary
  operators group left. Decimal literals fit nonnegative signed 64-bit
  integers. Arithmetic checks overflow, division truncates toward zero,
  and remainder takes the dividend's sign. String addition concatenates.
  Equality compares strings by content and mutable objects by identity.
- Lists use `[a, b]` and zero-based integer indices. Create an empty map
  with `map()`. Map keys are strings. Missing keys read as nil.
  `put(collection, key, value)` replaces a list item or sets a map entry
  and returns the value. `push(list, item)` appends and returns the list.
  `keys(map)` makes a list in insertion order. `len(x)` counts entries or
  string bytes. `str(x)` uses print formatting, with short tags for functions
  and collections so printing cycles terminates. `clock()` returns the
  captured test epoch 1729 and needs no system clock.
- Use the statement keywords and literal, map and put forms only in their
  designated positions. Native names can be rebound.

## Storage and limits

The scanner reads one token ahead. The compiler patches branch targets in
one flat instruction vector. Function bodies sit behind jumps. The operand
stack holds arguments, local slots and intermediates. One vector holds the
return address, base, closure and open-cell boundary of each active call.

Compilation allows 128 nested expression and block levels combined. Calls
allow 4,096 frames. The program reads complete files and buffers output in
memory. There is no script instruction budget. Use a host deadline for
untrusted loops. The host's allocation and stack limits still apply.

The collector runs after insertion with the new object rooted. `--stress`
enables collection on every arena allocation for subsequent files.
The mark stack occupies a temporary suffix of the value stack. A returned
iterator borrows one heap object at a time and skips non-reference values.
Sweeping releases unreachable slots, advancing their generations and
retiring a slot permanently at generation exhaustion. `--audit` checks
rejection of a handle after reuse.

## Listing and execution

Use `--dump` to print the instruction count and one line per instruction
with its offset, source position and operands. Switch back with `--run`.
Use `--plain` to retain constant arithmetic or `--fold` to fold it again.
A constant operation that would fail still executes at its source location
if control reaches it.

```sh
"$VALVALIA_COMPILER" run "$p/main.vva" --engine native \
  --grant args --grant out --grant files="$p/fixtures" -- \
  --dump --plain 09-fold.loom --fold 09-fold.loom
```

The machine has a direct-mapped cache of 256 integer results. It applies
only to top-level unary functions whose instructions read the argument,
literals and their own global binding, perform arithmetic and control flow
or call one argument. The global must still point at the same closure.
This excludes writes, other globals, captured inputs and native dispatch.
It stores only integer arguments and integer results, with exact key
checks on lookup. The cache is private to one execution.

Maps, interned strings and globals use one open-addressing table. Its
bucket array indexes a dense insertion-ordered vector, doubling at 75%
occupancy. Only literals and map keys are interned, so building a string
does not retain every intermediate result in the table. The table is weak. After tracing, sweeping removes
dead strings before a handle can be reused. Map keys are strong edges to
canonical strings, so a key remains valid while its map is live.

## Checks

Run the following from the repository root. The compiler uses its embedded
library. The harness emits fresh checked IR under `target/`. It compares
each fixture's stored output with a separate Python expression-tree evaluator
and compares the complete byte stream from each engine with the stored
answers. The evaluator covers the fixture dialect, including the ten error
cases, and uses Python's parser for expressions. It is not a general loader
for arbitrary scripts. The benchmark's two single-function Fibonacci inputs
use a Python cache.

```sh
for engine in interpreter native; do
  nice -n 19 ionice -c 3 python3 -B "$p/check.py" "$engine" --through 13
done
```

The default runs all checks. On a busy host use `--part scripts`, `--part threads` and
`--part controls` separately. Split `scripts` further with `--part normal`
and `--part stress` if needed. Controls match the location, diagnostic code
and reason for each refused source in [mistakes](mistakes/) and run its
corrected twin. The arena control checks valvalia's standard arena brands.
The script heap uses its own generation check inside one machine.

The [timing entry](bench.vva) embeds the [four workloads](speed/) and needs
only a clock and output. It prints workload, stress mode, execution time
in nanoseconds and result. The timed interval includes machine creation
and cleanup and excludes script compilation and output. Use the same
host for comparisons. Individual short samples are sensitive to scheduling.

```sh
for engine in interpreter native; do
  "$VALVALIA_COMPILER" run "$p/bench.vva" --engine "$engine" \
    --grant clock --grant out
done
```

## Parallel files

The batch entry reads the requested files on the caller's thread. Each
worker compiles and runs one script in an independent machine. Workers
write disjoint slots of a shared output vector. The caller prints the
slots in input order after the join. The scheduling grant sets the maximum
concurrency. Use width one for sequential execution. The optional
`--stress` flag applies to the whole batch.

```sh
"$VALVALIA_COMPILER" run "$p/batch.vva" --engine native \
  --grant args --grant out --grant files="$p/fixtures" --grant threads=4 -- \
  --stress 01-sum.loom 02-recursion.loom 03-accumulator.loom 04-heap.loom \
  05-open.loom 06-natives.loom 08-trace.loom 11-intern.loom
```

The ordinary runner registers boxed implementations of a native function
trait. Its clock wraps an owned closure. A parallel arm in valvalia needs
a closed call graph, so the batch entry selects a statically dispatched
library with the same native operations and an owned clock value. Both
entries share the compiler, interpreter, heap and collector.

The [open-cell test](fixtures/05-open.loom) intentionally overwrites the
only helper closure referring to a live local. At the empty-list allocation
the open-cell vector is the only remaining root for the counter. To check
the test, copy this directory under `target/`, delete only the
`for binding in open` loop in [collect.vva](collect.vva) there, and run
the copy with `--stress 05-open.loom` on both engines. The copy reports
`11:11: stale handle` with the caller `in run at 15:4`. The original prints
1, 2 and 3 on separate lines.
