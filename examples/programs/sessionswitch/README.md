# Session switch

This client gives a command stream access to two viewer connections. Focus
selects the recipient of input. Explicit receives advance either connection by
one packet. The program treats the screen as data and uses no PTY or renderer.

From the repository root on Linux x86-64, set `VALVALIA_COMPILER` to a built
valvalia executable. Run the [demo script](fixtures/demo.txt) with two
temporary Python peers and print the checked record stream.

```sh
P=examples/programs/sessionswitch
nice -n 19 ionice -c 3 python3 -B "$P/demo.py" interpreter
```

With two responsive viewers listening at absolute socket paths in `A` and `B`,
run a script prepared for those peers. Each receive blocks until its peer
supplies a packet or closes. Allow for the viewer's first snapshot and the
fresh snapshot after each resize.

```sh
"$VALVALIA_COMPILER" run examples/programs/sessionswitch/main.vva --engine native \
  --grant "a=unix:$A" --grant "b=unix:$B" --grant input --grant out <commands.txt
```

## Records

Use LF between commands, single ASCII spaces and uppercase session names A
and B. The last LF is optional. Initial focus is A. The client writes
`ready S` after successfully attaching and resizing S to 3 rows and 8 columns.

| Command | Response |
| --- | --- |
| `focus S` | `focus S` even for a closed session |
| `send-hex HEX` | `sent S N` for N bytes to the focus, one to 4088 hex pairs |
| `resize S ROWS COLS` | `resized S ROWS COLS` for decimal dimensions in 1..65535 |
| `receive S` | `pending S N`, `frame S P N` plus bytes, or `exit S CODE` |
| `inspect S` | `empty S` or `last S P N` plus bytes |
| `detach S` | `detached S` |

Each record header ends in LF. Read exactly N **bytes** after a frame or
last header. The next header follows immediately. P counts PTY bytes consumed
by the viewer. Pending counts include the frame prefix. Inspection stays
available after detach, exit or failure. EOF on stdin drops both connections.

At most 128 lines of 8185 bytes each are accepted. `script LINE REASON OFFSET`
uses one-based lines and zero-based byte offsets. Long lines are drained.
Malformed lines have no command effects. Read and Limit stop processing.

`error S FAULT OFFSET` ends only S. Packet errors locate the first missing
or offending byte or field in that socket's incoming stream, starting at
zero. FrameSize, FrameTail, FrameEof and Utf8 locate the length, extra,
missing or invalid bytes within the concatenated frame including its prefix.
Write points at the attempted outgoing packet. Blocking and Closed use zero.
EXIT reports status even if a partial frame or failed reply also produces an
error. Later operations requiring that socket report Closed.

## Wire contract and checks

The reference is `examples/abduco/session.vva` at `544c1a11d`. Integers are
little-endian. Each packet starts with u32 kind and u32 length up to 4088.
Content (0) carries outgoing command bytes or part of one incoming frame.
Attach (1) carries four zeros, detach (2) has no body, resize (3) carries
u16 rows then u16 columns. Echo EXIT (4) and its u32 status once to the
sender and close. A frame starts with u32 P and u64 N, followed by at most
131072 bytes of UTF-8. A packet cannot cross a frame boundary.

The [decoder](frame.vva) owns pending bytes and replaces the published
snapshot only on completion. Its empty [authority ceiling](../../../docs/language.md#declared-authority-ceilings)
rules out host calls through helpers. The [router](router.vva) must still
choose the correct socket. The test moves the EXIT reply to focus in a
temporary copy and requires exactly that difference in both byte streams.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/sessionswitch/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/sessionswitch/check.py native
```

[Checks](check.py) cover fragmented in-memory reads, interleaving, split
UTF-8, invalid frames, truncation, size and script boundaries, and detach.
The [oracle](oracle.py) compares all records and socket bytes. Use a checkout
path short enough for Unix socket names under target. The harness sets
40-second socket and process timeouts. These are blocking, trusted fixture
peers. The check exercises neither a live child nor unresponsive peers.

## Snapshot recipe

The two hex files preserve spaces and the final dot line. With the reference
commit available locally, reproduce them from one feed ending in byte FF.

```sh
mkdir -p target
git archive 544c1a11d examples/avt | tar xf - -C target
printf 'build\r\nOK\377test\r\n🙂\377' | \
  nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run target/examples/avt/screen.vva \
  --engine native --grant input --grant out >target/screens
python3 - <<'PY'
from pathlib import Path
frames = Path("target/screens").read_bytes().split(b"\n.\n")
assert frames.pop() == b""
for name, data in zip(("build", "test"), frames, strict=True):
    path = Path("examples/programs/sessionswitch/fixtures") / (name + ".hex")
    assert bytes.fromhex(path.read_text()) == data + b"\n.\n"
PY
```
