# Meet Pair

Two people each send eight half-hours of availability in time order. A `1`
means free. The server replies with the zero-based start of the first whole
hour they share. Both people get the same answer.

Run the two-client demo from the repository root with Python 3 and a built
valvalia compiler. Set `VALVALIA_COMPILER` if it lives outside `target/valvalia`.

```sh
python3 examples/programs/meetpair/check.py native --demo
```

```text
10110000 -> 2
11110000 -> 2
```

Both people are free at slot 0, but only one is free at slot 1. Slots 2 and 3
work for both.

## Wire format

To connect your own clients, start [the server](main.vva) separately.

```sh
"${VALVALIA_COMPILER:-target/valvalia}" run examples/programs/meetpair/main.vva \
  --engine interpreter --grant listener=127.0.0.1:0 --grant out
```

The server prints its decimal TCP port and LF, accepts two loopback connections
and closes the listener. Connect both before waiting for either reply. Each
client sends one line of eight ASCII zeroes or ones followed by LF. The reply
is a digit from `0` to `6`, `none` if no hour works, or `bad` if either line
is malformed or ends early. Every reply ends in LF. The driver attempts both
writes independently and exits.

Reads are blocking and bounded to ten bytes per peer, including room for one
extra digit before LF. No clock is granted. A client that stalls before
completing its line can hold up the pair.

## Check

```sh
python3 examples/programs/meetpair/check.py interpreter
python3 examples/programs/meetpair/check.py native
"${VALVALIA_COMPILER:-target/valvalia}" authority examples/programs/meetpair/main.vva
```

[The check](check.py) intersects two sets of possible starts and compares both
replies through EOF. It splits writes, half-closes truncated inputs and forces
one-byte reads in a temporary copy. A single-slot matcher must return the
wrong answer of `0` twice on the demo.

Only `listener` and `out` appear in the entry grants. The driver keeps both
accepted files. The matcher takes two bit masks and declares
[`#[authority()]`](../../../docs/language.md#declared-authority-ceilings).
The check passes the output handle into a temporary matcher and adds a write.
The compiler must reject it with `E_AUTHORITY` and accept the same write when
the ceiling allows `stdout_write`.
