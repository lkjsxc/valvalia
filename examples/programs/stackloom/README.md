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
