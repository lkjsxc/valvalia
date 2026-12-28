# Taking a field before cleanup

An external experiment for private structs. The programmer requests one movable
field and names the initial fields that custom cleanup may use.

```rust
#[may_take(data)]
#[cleanup_with(key)]
struct Frame<'a> { key: Piece<'a>, data: Piece<'a>, tail: Piece<'a> }
```

[Frame](frame.vva) includes the ordinary destructor and constructor. The
[caller](clients.vva) still writes `return Some(f.data)`. The transformer
gives the key its own complete owner with the destructor, followed by data and
tail in declaration order. The outer struct has ordinary structural cleanup.
A caller taking data leaves the leading owner and tail to drop on return.

From the repository root with Python 3.10+ and the Linux x86-64 compiler, run

```sh
python3 -B experiments/field-cleanup/split.py experiments/field-cleanup/frame.vva
python3 -B experiments/field-cleanup/check.py target/valvalia
```

The first command prints a provider fragment. The second assembles the programs
in a fresh directory under `target/`, checks the emitted IR and four one-edit
variants, and runs all entries through the interpreter and native engine. It
also records a separately built ELF digest and checks a silent, successful
exit for each entry, then checks the stock move diagnostics on both routes.
The numeric expectations refer to compiler commit
`427460cfcd06fa8efc0d024409890a09c0bb3448`. Changes to
IR numbering or lowering need review. The embedded library is used for source.
There are no grants, store, optimization or compiler modifications.

## What the check covers

* [Network](network.vva) retains the broker reset and field order from
  [host_network](../../src/host_network.vva#L507). Affine markers replace
  the optional connection and file. No process or socket is opened.
* [ExtractIf](scan.vva) keeps the [map cursor](../../library/hash_map.vva#L352)
  and its call to `release_holes`. A [small model](support.vva) keeps the
  [compaction threshold](../../library/hash_map.vva#L122) and resulting slot
  count. An affine predicate marker has its own lifetime. Both examples use
  private, specialized types.
* [Source preparation](cases.py) keeps the unsplit providers under distinct
  names in the same unit. [The reader](reader.py) checks numeric field types,
  order after flattening, the destructor registrations, direct receiver uses
  and the two bodies including numeric callees. It follows constructor operands
  back to arguments, then checks which field the selected client moves and the
  residual drops on both exits. The [handwritten versions](handwritten.vva)
  expose an order change on the untouched path and a move of a different field.
* A second unit runs unsplit controls with no taking client. Changing the
  destructor to read data breaks the request here. Passing the whole receiver
  to a helper gives `unknown`. In either case the tool emits no split.

## Limits

The stock compiler has no semantics for the requests. Use one private provider
per ASCII fragment without comments. Supply named lifetimes, a flat list of
fields, one simple Drop body and one constructor moving already prepared
arguments in order. The transformer declines visible layout, reflection, whole-value invariants, returned aliases
and interrupted construction. It rejects unsupported syntax conservatively.
The harness supplies the remaining definitions and the readers select specific
functions. Keep the rest of the program free of representation observers,
alias escapes and additional construction paths. Other clients can still move
unguarded outer fields. There is no whole-program enforcement.

The advice concerns ordinary exits in this source and IR fragment. It proves
no equivalence for arbitrary helpers, loans, traps, partial initialization,
layout, optimized programs or separately compiled clients. Host Python memory
and the compiler's ordinary resource limits apply.
