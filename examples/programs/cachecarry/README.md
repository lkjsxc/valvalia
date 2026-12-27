# Cache Carry

Copy a named set of keys between private, disposable mini-redis instances.
From the repository root, set `VALVALIA_COMPILER` to a built valvalia executable.
The [demo](demo.py) starts one server at a time, captures three keys, compares
against changed data, restores into a fresh instance and checks the result.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/cachecarry/demo.py interpreter
```

The demo and [checks](check.py) need Python 3, Git, tar and the local Git object
`6a2fa94030a84279367b359e7597d29a995e56a5`. They export its complete
`examples/mini-redis` directory including the MIT license under a fresh
`target/` directory, prepare valvalia IR and run the original server with
`--grant listener=127.0.0.1:0 --grant clock --grant ready --grant out`.
The client and server use the same engine. Only the announced port is used.

## Client

For a disposable server with its announced port in `PORT`, the complete
[entry](main.vva) command is

```sh
carry() {
    "$VALVALIA_COMPILER" run examples/programs/cachecarry/main.vva \
        --engine interpreter --grant args --grant "peer=127.0.0.1:$PORT" \
        --grant input --grant out --grant err --grant status -- "$@"
}
```

* `carry capture c a b > copy.ccm` saves the binary output. Use a fresh path.
  Supply 1 to 32 distinct nonempty UTF-8 arguments, each at most 64 bytes.
  Arguments cannot contain NUL. The client sorts names by byte sequence and
  pipelines all GETs before reading replies.
* `carry compare < copy.ccm` reads a manifest and emits one line per difference
  in manifest order. Fields are kind (`added`, `removed` or `changed`), zero-based
  index, old length, new length and lowercase hex key, separated by spaces.
  A dash means absent. For example, `changed 2 4 4 63` means key `c` has new
  bytes of the same length. No differences produce no output.
* Set `PORT` to the fresh destination's port before `carry restore < copy.ccm`.
  All named keys must be absent, including those missing in the manifest.
  [Restore](restore.vva) reads all preflight GET replies before any SET,
  sends present entries one at a time and requires an exact `+OK` for each.
  A second GET pipeline verifies every byte and absence. Success is silent.

Use only successful captures. An error exits with status 1 and writes the
stage, index and reason to stderr, then the acknowledged SET indices and any
uncertain index. Indices count from zero in sorted order, or in argument order
for key input errors. Global errors use zero and trailing data uses the record
count. An interrupted SET may already have taken effect. An acknowledged write
can still fail verification. Inspect the destination before retrying.

The Connector grant fixes a single address. Use only numeric loopback grants
and peers you control. The client uses blocking I/O with no Clock grant.
The fixture bounds waits at 90 seconds and cleans up its own processes.
This example assumes no concurrent changes. It offers no atomicity, rollback,
key discovery, deletion or TTL preservation. Restored values are persistent.

## Manifest version 1

[Writer](writer.vva) and [reader](manifest.vva) use exact byte counts.
The first five bytes are `43 43 4d 01` and a one-byte record count in 1..32.
Each record contains the following fields in order.

| Field | Encoding |
| --- | --- |
| Key length | u8, 1..64 |
| Presence | u8, 0 absent or 1 present |
| Value length | big-endian u16, 0..4096, zero required for absence |
| Key | UTF-8 bytes, strictly increasing across records |
| Value | Arbitrary bytes, including NUL, CRLF and FF |

The input must end immediately after the last record and fit in 160 KiB.
The largest valid encoding is 133,253 bytes. A present empty value has tag 1
and length 0. The reader borrows slices from the validated input. Its
`#[authority()]` ceiling excludes host operations through helpers as well.

## Checks

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/cachecarry/check.py interpreter
nice -n 19 ionice -c 3 python3 -B examples/programs/cachecarry/check.py native
```

The [Python oracle](fixture.py) checks exact requests, replies and binary
records. [Scripted reads](fragments.vva) also force each possible split in
one short transcript, independent of TCP packet coalescing. A scratch validator
that calls a socket writer must fail the ceiling check. A separate scratch
decoder changes null to empty during capture. The unchanged restore then
writes both `a` and `b` where only `b` was present. The authority ceiling
cannot detect that data error.
