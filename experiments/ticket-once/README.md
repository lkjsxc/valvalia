# Spending a ticket in a predicate

A terminal test visits the **whole** upstream iterator. It takes an explicit
linear ticket. If the iterator is empty, the caller gets the same ticket back
in `Err`. A single item goes to the named predicate with the ticket. Either
Boolean spends it. A second item would require a second ticket.

This is an external experiment on checked valvalia IR. The compiler, library
and ordinary `filter` keep their current behavior.

## Write a request

[The input file](requests.vva) contains this example.

```rust
#[derive_test_once]
fn study(t: Ticket) -> Result<bool, Ticket> {
    (0i32..4i32).take(1usize).test_once(t, equal)
}
```

The [expander](expand.py) takes one file, with unindented attributes and
function headers on their own lines. Use a final expression indented by four
spaces and an unindented closing brace. Supply an already owned first
parameter `t`, a named function of the item and ticket, and optionally a
third argument naming a shared context parameter. This leaves capture
construction outside the operation. A prior `cursor.next()` can be discarded
before constructing `take`. The expansion evaluates the source once, matches
the first pull and, after testing a present item, checks a terminal pull.

Use Python 3.10+ and the Linux x86-64 compiler from
`427460cfcd06fa8efc0d024409890a09c0bb3448` with embedded library. The
executable SHA-256 is
`394f737633c9156967fd28b4564626aa364ebafd3f56d01846bc95f5672455e4`.
From the repository root, set `V` to that compiler and run

```sh
python3 -B experiments/ticket-once/derive.py "$V" experiments/ticket-once/requests.vva
python3 -B experiments/ticket-once/replay.py "$V"
```

The [first command](derive.py) writes advice to stderr. It emits ordinary
source on stdout only if every request passes. Keep the four companion
modules beside the resulting file. The [second command](replay.py) includes
the [hand-written controls](controls.vva) and [test driver](driver.vva).
It retains private candidates, checked IR, traces and standalone binaries
in a fresh directory under `target/`. It runs refused and unknown controls
only as tests. Both commands accept an optional `--pace FILE` to run each
compiler invocation through a Python scheduling helper.

## What the reader checks

[The reader](reader.py) follows numeric operands in the admitted,
unoptimized program. The claims are external inputs, never IR facts.

* `#[check_test_once(equal)]` asks the same question of a supplied body.
  The reader tracks one i32 range, prior cursor pulls, one standard take,
  and direct calls. For constant endpoints it subtracts earlier pulls,
  floored at zero. A dynamic range can use a known take of zero or one.
  It explores each possible occupancy. It demands a final empty pull,
  the actual delivered item and input owner at the named call, and the
  corresponding result variant with the returned Boolean or original owner.
* `#[check_filter_once]` asks only if the ordering bounds calls to the
  reusable filter callback **for any answers it gives**. The two supported
  compositions end in `count()`. An earlier take caps the input. A later
  positive take can search all the way to the end for a match. Taking zero
  downstream asks this particular filter for no items. A refusal here
  concerns the structural bound, even if the sampled predicate succeeds on
  the first item. The tool never substitutes a consuming closure into filter.
* [Library fingerprints](library.json) identify the measured range, take,
  next, filter and count paths. Each entry binds the defining file, operation
  identity, arity, result and local shapes, metadata and instruction operands.
  Numeric calls contribute the corresponding callee digest recursively,
  stopping at the filter callback. Source coordinates are omitted. The
  replay changes a predicate target and a guard inside the standard pull
  while retaining the original claims. Recheck the library bodies before
  changing these pins.

The checker still owns linearity. This analysis concerns direct calls and
normal returns in the supported forms. It assumes the pinned printer and
source binding. It cannot establish source equivalence for an arbitrary
producer, a predicate's own behavior, termination, trap cleanup, effects of
unknown adapters or correctness of generated machine code. Unrecognized
bodies and dynamic take counts give `unknown`. Traces cover concrete inputs.

## Evidence

[Instrumentation](observe.py) inserts calls to the test logger immediately
after the actual range construction, prior source pull, take construction and
each take pull. The ordinary checker admits that separate IR before replay.
A loop with an `Option<Ticket>` is the reference. Both traces and the original
program are checked against independent expectations. A trace row gives
the input length, mode (fresh, advanced, take zero), key, both results and
both event strings. For example, `124750679` records entry, range, take,
pull, predicate, spend, inner drop, terminal pull and outer drop. Digit 3
records a prior source pull and 8 records recovery of an unused ticket.

The two other applications use unchanged modules from the base commit.
[Twinhold cargo](cargo.vva) comes from `examples/programs/twinhold/`.
Buildmill's [pending reply](pending.vva), [dispatch](permit.vva) and
[completion](replies.vva) come from `examples/programs/buildmill/`.
Replay checks all four file digests. The wrappers exercise a left move
against the other hold and a reply against the current revision. The tests
cover these operations in isolation.

## A sealed one-item input

[One](single.vva) is ordinary source. It holds the ticket and either an
already evaluated `Option<i32>` or a lazy standard `Take<Range<i32>>`.
`first` and `zero` take the current cursor by value. Only `test` pulls it.
The consumer macro uses one body for three concrete owners because a
generic opaque `?Drop` owner cannot cross the predicate call.

```rust
let one = One::first(t, start..end);
one.test(log, equal)
```

[The program](paired.vva) compares the operation with a loop that stores
both ticket and callback in options. Run the [single-program replay](single_replay.py)
from the repository root with the same compiler as above.

```sh
python3 -B experiments/ticket-once/single_replay.py "$V"
```

It checks the emitted unit digest, admits each edited unit through the
ordinary checker and compares interpreter, native and standalone output
with independent expectations. Look in the printed directory for the IR
and trace files. Each row contains mode, length, key, both results and
both logs. Modes 0 through 5 pair direct and lazy inputs for Ticket, Crate
and Pending. Modes 6 through 9 cover prior consumption, zero demand,
a captured destructor and an effectful empty pull. The three search rows
compare early and late take with a reusable filter.

In the separately admitted logged unit, 1 marks the source factory,
2 a prior pull, 3 completion of packaging, 4 capture construction,
5 a pull including the terminal one, 6 predicate entry, 7 environment
destruction, 8 caller recovery and 9 the empty source's side effect.
For an unused capture, both sides give `134578`. Eagerly packaging an
effectful empty input moves 9 before 3. The result stays the same.

[The reader](single_check.py) follows numeric calls and slot projections
in this fixture. The external request table pins entry, constructor,
consumer and predicate separately. It replays the actual range, take,
option and call bodies. A direct option has two tags. One prior advance
and one possible source pull distinguish zero, one and at least two
remaining items at entry. A further comparison in the last class gives
`unknown`. The reader requires the original owner or the opaque Boolean
and checks order separately. For filter it explores both first answers
and stops at a second invocation. The replay changes every non-entry
function label in one control. The answers must stay the same.

Replacing the ticket in the constructor and moving the terminal pull
before the predicate both lose the claim despite unchanged results.
Changing the literal cap to two reaches the terminal assertion on the
second item. Empty-pull effects and destructor-bearing captures remain
outside the static claim. These observations apply to the pinned
program, normal transfers and the measured assertion path. They give
no permission to change filter, erase cleanup or trust arbitrary IR.
