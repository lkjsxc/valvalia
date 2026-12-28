# How many slots cover cancellation?

This experiment reads [source requests](plans.vva) and checked valvalia IR
outside the compiler. It measures one initially empty, serial logical pool.
The ordinary compiler treats the attribute as inert metadata. A refusal here
is advice and cannot change admission or execution.

Use Python 3.10 or later and a Linux x86-64 valvalia compiler. From the
repository root, replay every example and control with one command.

```sh
python3 -B experiments/reserve/replay.py target/valvalia
```

The replay saves source and IR in a new directory under `target/` and
prints the path, input hashes, predictions, observations and coverage.
Use `--out PATH` to name a fresh directory. The replay has its own
expectations and requires both engines to match each scalar result or
located trap. It also builds and hashes eight standalone executables,
then checks their exit status and empty streams. It runs with no library,
store, optimization or inlining.

To ask about two explicitly supplied orders, run

```sh
python3 -B experiments/reserve/reserve.py target/valvalia experiments/reserve/plans.vva --compare package reversed
```

This reports minima of seven and eight, then exits 1 because the second
claim of seven fails. Omit `--compare` to check all requests without ranking
them. The command returns 0 only if every selected request is accepted.
It never changes the order of calls. A programmer choosing between the
plans must decide whether their different intermediate states are legal.

## Request and scope

```rust
#[reserve(pool, cancel_after_each, slots = 7)]
fn package(pool: &mut Pool, stop: usize) {
    let a = Held::acquire(pool, true);
    if stop == 1 { a.finish(pool, true); return; }
    let b = Held::acquire(pool, false);
    b.finish(pool, stop == 2);
    a.finish(pool, stop == 2);
}
```

Omit `, slots = 7` to ask for the minimum alone. The single-file adapter
expects this top-level signature and ordinary strings, line comments and
no other attributes. Use the three-word `Pool` in the fixture. The request
binds to the emitted function, named parameter, numeric type and field
layout. The reader follows direct call indices, scalar arithmetic, struct
fields, branches and exclusive reborrows of that pool. Traces use
`fFUNCTION.INSTRUCTION@LINE:COLUMN` with zero-based numeric indices.

Each direct acquisition on the pool returns a linear owner and makes one
positive charge. At checkpoint k, `stop == k` selects cancellation of the
first k owners. Zero selects completion. The reader requires equality
tests against exactly those positive indices on the completion path, so
other selector values take that path too. Each settlement takes the
owner, pool and Boolean cancellation flag. It must use the right flag,
take the most recent owner, release any nested temporary charges in
reverse order and then release the owner's charge. A successful settlement
uses no scratch. The flag specifies the requested disposition. The reader
does not establish the application meaning of the settlement.

The reader follows the provider's actual stores. A live increase requires
a matching `next > cap` guard, and its failure must lead to a trap. All
other uses of the capacity that could influence control or arithmetic
are outside this fragment. On a full-capacity path, a new peak of P after
a previous peak of Q gives the same first failure for capacities Q through
P−1. The reader follows the failing branch too and requires a terminal
trap without another capacity test. It lists these intervals per exit
and reports the earliest failing checkpoint, starting with cancellation
after one acquisition.

For owner i let n be the observed increase and h the largest simultaneous
temporary increase while cancelling it. A later owner has already been
released at this point. Hence each required peak is the held prefix through
i plus h, maximized over the acquired owners. The reader checks this
calculation against every exit and requires the same h for the same owner
in longer prefixes. It takes no cost summary as input.

## Fixtures and limits

- `package` and `reversed` have equal completion peaks. The replay inserts
  a second temporary in `save`, verifies that only that emitted function
  changed, then moves the call past the first temporary's release.
- `extend_files` uses the page calculation from
  [treeimage](../../examples/programs/treeimage/inodes.vva) and the
  overlapping zero fill and replacement copy from
  [truncate](../../examples/programs/treeimage/pages.vva). The fixture
  stages full files and rolls back one allocated partial tail.
- `encode` and `short_png` use the stored stream size from
  [pngstream](../../examples/programs/pngstream/zlib.vva) and the
  [container calculation](../../examples/programs/pngstream/encode.vva).
  Both buffers are live while emitting the image. The short claim misses
  the final partial chunk's twelve bytes of framing.

The examples isolate these calculations and add a logical pool and
explicit cancellation. They do not run either whole application.
The reader answers unknown for a loop in cancellation and for a changed
provider guard. It supports neither general recursion, arbitrary aliases
and destructors nor asynchronous or failing cleanup. Python memory and
recursion limits and valvalia's checked arithmetic and runtime limits
still apply. Logical slots imply no physical heap or stack reservation.
