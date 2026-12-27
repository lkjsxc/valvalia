# mini-redis expiration

A SET can return OK and read back correctly, then disappear when a previous
timer fires. This translation of [Tokio's mini-redis](https://github.com/tokio-rs/mini-redis/tree/3d93b42bc363220f85af4fc9e1bebd35b588a4a3)
([MIT](LICENSE)) finds the shortest client that sees that mistake.

[server.vva](server.vva) handles GET and SET with optional EX seconds or PX
milliseconds. [search.vva](search.vva) uses the same [command parser and reply
writer](resp.vva) and [database](db.vva) without any clock or socket access.
It runs four timer policies on each client, starting from an empty database.

| Timer update | First differing client | What the final GET sees |
| --- | --- | --- |
| Remove the previous timer before inserting its replacement | None through four actions | Matches Rust |
| Leave timers queued and check the current generation on purge | None through four actions | Matches Rust |
| Skip the generation check | `Ab.g` | Null instead of B |
| Insert before removing the previous timer | `AA.g` | A instead of null |

The alphabet in search order is `AbBag.`. Uppercase writes A or B to key
`k` for one second. Lowercase `a` and `b` write the same values persistently.
`g` reads the key. A dot advances one second and runs the expiry worker.
Time stands still between advances. For example, `Ab.g` runs
`SET k A EX 1`, `SET k B`, advances and purges, then runs `GET k`.

Each mistake changes four of the 1,555 clients of length zero through four.
The second mistake loses the only copy of the same (deadline, key) pair in
the ordered set. A separate client `AB-g+g` writes two different values at
one instant, advances 999 ms, reads B, advances the last millisecond and
reads null. These bounds leave longer clients and other schedules open.

## Run from the repository root

```sh
python3 examples/mini-redis/check.py target/valvalia
```

The check runs the search on both engines, compares the exact reply transcript
by SHA-256 and checks both wrong policies' counts and shortest clients. Each
row contains the client, a vertical bar, its RESP replies and a newline.
The two controls `Ab.g` and `AB-g+g` precede the enumeration. Search writes
rows to stdout and a summary to stderr. The separate TCP test splits a SET
across deliveries, pipelines requests, checks binary data, isolates a bad
frame and compares replies in each client's own order. It uses no sleeps.

To reproduce the reference with Cargo and a local mini-redis checkout
containing the pinned commit, choose a new output path.

```sh
sh examples/mini-redis/reference.sh /path/to/mini-redis target/expected.resp
python3 examples/mini-redis/check.py target/valvalia --reference target/expected.resp
```

[reference.sh](reference.sh) exports that revision, uses its Cargo.lock,
runs the upstream server and frame validation tests and drives the original
server through the same loopback test. It then adds [a test](reference.rs)
beside the private database code in the temporary copy. With Tokio's clock
paused, the test checks every incomplete request prefix, applies commands
through the original parser and command handlers, and reads the original
writer's bytes over TCP. After each advance it explicitly purges due entries
before the next command. It checks that socket activity never advances time.
The optional comparison checks all 34,842 bytes directly.

To serve on loopback, run the following command and use the printed port.

```sh
target/valvalia run examples/mini-redis/server.vva --grant listener=127.0.0.1:0 \
  --grant clock --grant ready --grant out
```

## Scope

The example replaces Tokio tasks and notifications with nonblocking readiness
and a wait until the next deadline. It purges before dispatch. The loop accepts
up to 250 clients and closes excess connections. Each request must fit in
65,536 bytes. Values can be binary, keys must be UTF-8, and durations and
absolute deadlines must fit in `usize` nanoseconds. The parser requires decimal
digits and CRLF bulk terminators even where upstream accepts a numeric prefix
or skips the terminator. Unsupported commands, malformed frames and out-of-range
deadlines close that connection. This example omits nested arrays, pub/sub,
PING, the unknown-command reply and graceful shutdown. It does not bound
total stored data or reproduce Tokio scheduling. The generation counter is
used only in the bounded search.
