# Next failure

Which terminal session should get attention next? In [this example](demo.txt),
`build` fails first, then `tests`. Closing and reopening `build` cancels the
original failure. Even when the new `build` fails, `tests` still comes first.

From the repository root, set `VALVALIA_COMPILER` to a built valvalia binary
or use the default below.

```sh
d=examples/programs/nextfail
export VALVALIA_COMPILER="${VALVALIA_COMPILER:-target/valvalia}"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$d/main.vva" \
  --engine interpreter --grant input --grant out < "$d/demo.txt"
```

```text
tests
build
-
tests
```

The third selection finds no pending failure. The last selection follows
a new failure of `tests` after its earlier acknowledgment.

## Protocol

Supply up to 128 lines on standard input, ending the batch with EOF. Names
are case-sensitive and contain 1 to 16 ASCII letters.

- `open NAME` starts a session under an available name.
- `fail NAME` queues a live session once. Repeats keep its place.
- `close NAME` ends a live session and frees the name.
- `next` prints and acknowledges the oldest pending live session, or prints
  `-` if none remain.

Malformed events, invalid lifecycles and oversized batches produce a single
`invalid` line. [The processor](main.vva) needs only input and output. It
doesn't start processes, open PTYs or draw a terminal.

## Why queue handles?

The name map finds the current session for incoming events. The FIFO holds
the handle issued at open. Closing removes the session from the arena and
leaves its handle in the FIFO. At selection, `get_mut` skips stale handles
even when a new session occupies the same slot. The session owns its name
and a flag recording whether its handle is queued.

The [brand rule](../../../docs/language.md#branded-arena-handles) catches a
different mistake. The producer can see when a handle belongs to another
arena of the same kind. A stale handle from the right arena still needs
the runtime generation check.

## Check

```sh
nice -n 19 ionice -c 3 python3 examples/programs/nextfail/check.py interpreter
nice -n 19 ionice -c 3 python3 examples/programs/nextfail/check.py native
```

[The Python check](check.py) assigns a fresh serial number to every open,
removes it from the queue immediately on close and compares every output
line. A queue of names would select the reopened `a` too early in both
[reopen](reopen.txt) and [order](order.txt). The [arena test](arena.vva)
confirms index reuse with a changed generation. The check then changes
one lookup in a temporary copy and requires `E_BRAND` at that use.
