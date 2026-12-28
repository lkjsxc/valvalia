# Route Serve

A finite HTTP/1.1 fixture server. The byte driver and TCP listener both use
`connection.vva`. The reader stores offsets and the partial chunk payload
between reads. After framing, the line, fields and path captures borrow the
receive buffer. The response writer finishes copying reply bytes to its
bounded output before the connection removes the consumed prefix.

## Routes

| Method | Path | Result |
| --- | --- | --- |
| GET | /echo/:text | Raw bytes of the segment |
| POST | /echo/:text | Decoded request body |
| GET | /item/new | create |
| GET | /item/:id | 1 copper, 2 silver, 3 gold |
| GET | /empty | 204 |

HEAD uses the GET selection and length and omits the payload. Literal
segments have priority in either registration order. A missing path returns
404 and a known path with a different method returns 405. An ID outside
0–999 or containing a non-digit reports the zero-based byte offset. Other
unknown IDs return 404. Query text is ignored for matching. Captures are
opaque and are never percent decoded or used as file names.

The erased handler returns an owned plan. A concrete implementation of
`Route<'a>` can then return a borrowed echo or an owned lookup. The compiler
used here rejects an erased trait with a lifetime parameter and an erased
method with a lifetime parameter. Explicit `map_err(Failure::from)?` converts
the parameter error tuple. Two callbacks own their counter and body limit.
The trace records the sequence number, admission decision and number of
calls per handler.

## Bounds and input profile

- HTTP/1.1, strict CRLF, token methods and an origin-form target with valid
  percent escapes. Fragments are refused. Request line up to 256 bytes before
  CRLF. This example checks framing and basic syntax, not full URI or DNS
  validity.
- Exactly one Host with ASCII hostname labels of 1–63 bytes or bracketed
  IPv6, optionally followed by a decimal u16 port. Up to eight fields
  and 512 bytes including the empty line, 128 bytes per field before CRLF.
  Names are tokens and values allow visible ASCII, spaces and horizontal
  tabs. No folding. Expect receives 417.
- One decimal Content-Length or one chunked Transfer-Encoding. Neither
  means an empty body. Reject repeats and conflicting framing. Up to 2048
  decoded bytes and 128 nonempty chunks. Chunk sizes have up to 16 hex
  digits without extensions. Trailers have the field limits above and may
  not specify Host, Connection or framing. Handlers accept up to 1024 bytes.
- A framing error closes the connection. Route and parameter errors consume
  a complete request. Connection close tokens and the last allowed response
  select close. EOF with an incomplete request yields 400.
- The listener accepts three connections sequentially with three requests
  each, an 8192-byte receive limit and a shared 20-second monotonic deadline.
  It prints its assigned port and the number of complete requests or an
  errno. All sockets are owned and dropped on return. Tests grant only an
  ephemeral IPv4 loopback listener. No files or outgoing connections.

## Replay

Input records have a one-byte stage, one-byte option, big-endian u16 split,
big-endian u16 size and up to 8192 raw bytes. Zero delivers all input, 65535
delivers one byte per read, and any other split marks a two-part delivery.
Output records use a big-endian u16 length then exactly that many bytes.
The driver reads one bounded record at a time. A truncated or oversized
record emits a diagnostic frame and stops.

Stages 1 and 2 return line metadata or normalized fields. Stages 3 and 4
return consumed bytes, close flag and decoded length followed by LF, body
and unused input. Stages 5 and 6 return route and capture or handler bytes.
Option 1 reverses registration. Stage 7 traces a sequence with option as
body limit. Stage 8 serializes one response with option as maximum write
width (minimum one). Stages 9 and above take the request budget as option.
Their result starts with a line of three space-separated values giving
request count, close decision and response byte count, then concatenated
responses and remaining input. The close flag describes server policy,
independent of peer EOF.

## Commands

To make a two-request fixture before the replay command, run

```sh
mkdir -p target
python3 - <<'PY' > target/requests.bin
import struct, sys
raw = b"GET /echo/one HTTP/1.1\r\nHost:x\r\n\r\nGET /item/2 HTTP/1.1\r\nHost:x\r\n\r\n"
sys.stdout.buffer.write(struct.pack(">BBHH", 9, 3, 0, len(raw))+raw)
PY
```

From the repository root, put rustc, Python 3 and the selected compiler
on PATH, or set VALVALIA_COMPILER to the compiler's absolute path.

```sh
export VALVALIA_COMPILER="${VALVALIA_COMPILER:-$(command -v valvalia)}"
p=examples/programs/routeserve
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 13
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 13
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/main.vva" --engine native --grant input --grant out < target/requests.bin
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run "$p/listen.vva" --engine native --grant listener=127.0.0.1:0 --grant ready --grant clock --grant out
```

The cumulative checker compiles a separate Rust parser and linear route
scan under target. It compares both programs to the same Python expectations.
Rust operates on complete records, so a split never changes its expected
result. Use `--through 9` for replay only. Stage 10 starts the sequential
listener. At stage 11 the timer entry adds the clock grant to replay.
Use `--through 11 --timings-only` for just the three measured workloads.
Stage 12 checks five diagnostic sites and their passing twins. Rust uses
TcpStream for the moved File. No connection is opened by the ownership tests.

## Paired connections

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/routeserve/paired.vva --engine native --grant listener=127.0.0.1:0 --grant ready --grant clock --grant out --grant threads=2
```

Stage 13 admits two pairs in succession. Connect both clients of a pair
before waiting for replies. Each slot handles up to 64 requests. The
deadline covers both pairs. The reactor retains socket ownership, watches
each direction separately and stops reading a slot until the previous
reply batch has drained. One client's EOF leaves the other slot live.
The server prints a completion line per slot containing ticket, handled
count, consumed bytes, server close flag and middleware refusals.

The parallel contract excludes capabilities and erased calls. Each
`par` arm receives a mutable request queue slot and one row of statistics.
Both arms borrow shared limits and use the same parser, routing table,
concrete handlers and serializer as replay. The paired entry calls the
handlers directly. The join returns before the reactor writes responses
or reuses either slot. Width two includes the calling thread. The
interpreter supplies ordered reference execution. Native may fall back
to serial execution when it cannot start a sibling.

The client deliberately withholds one byte of each next request until it
has read earlier replies, then completes the connections in opposite orders.
It checks exact bytes, counts and EOF and samples task counts of its own
native invocation on Linux. A sample can miss a short-lived worker.
