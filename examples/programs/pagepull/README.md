# Page Pull

[main.vva](main.vva) fetches up to 32 opaque bytes over one TCP connection.
Each request starts with `47` hex and gives the number of bytes already
received. The reply echoes that cursor, then gives a count and that many
bytes. Counts 1 through 4 advance the cursor. A matching zero count releases
the buffered bytes to stdout, even when the buffer is exactly full.
A bad echo, invalid length, overflow or early EOF exits with status 1 and
empty stdout.

## Demo

From the repository root, use Python 3 and a built valvalia compiler.
The demo starts a peer on a fresh loopback port and prints the client's
raw output in hex.

```sh
export VALVALIA_COMPILER=target/valvalia
python3 examples/programs/pagepull/check.py interpreter --demo
# 41 00 42 ff
```

| Request (hex) | Reply (hex) |
| --- | --- |
| `47 00` | `00 03 41 00 42` |
| `47 03` | `03 01 ff` |
| `47 04` | `04 00` |

The launcher selects the peer with `--grant peer=127.0.0.1:PORT`.
The [Connector](../../../docs/language.md#world-and-capabilities) fixes
that destination. Reply bytes cannot select another address or port.
The client calls `connect()` once and gives only the resulting stream and
a buffer to `pull`. The other grants let the entry write stdout and set
the exit status. The client uses blocking I/O. The harness gives each
compiler invocation a 30-second deadline.

## Check

```sh
"$VALVALIA_COMPILER" authority examples/programs/pagepull/main.vva
python3 examples/programs/pagepull/check.py interpreter
python3 examples/programs/pagepull/check.py native
```

[check.py](check.py) checks the three grants and the refusal without
`peer`. Its eleven loopback cases compare every request, exit status and
output byte. The demo splits replies into byte writes. TCP can combine
writes, so [tests.vva](tests.vva) also feeds the same reader one byte per
call. Finally the check changes a scratch copy to advance by one per page.
It must receive `47 01` in place of `47 03` on the second request.
