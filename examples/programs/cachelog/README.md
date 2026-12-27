# Cache Log

Run from the repository root with `VALVALIA_COMPILER` set to a built valvalia.
The [checks](check.py) need Python 3, Git, tar, and Cache Carry at
`ef4307932d5a22375814a7a417f6896d7e43825e` in local history. They export that
client and its license under a temporary directory in target.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/cachelog/check.py interpreter --through 3
nice -n 19 ionice -c 3 python3 -B examples/programs/cachelog/check.py native --through 3
mkdir -p target
root=$(mktemp -d target/cachelog.XXXXXXXX)
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/cachelog/main.vva \
  --engine native --grant listener=127.0.0.1:0 --grant clock --grant ready --grant out --grant "store=$root"
```

The writer prints its loopback port. Use disposable private roots and trusted
local clients only. No authentication. The RESP subset takes arrays of one to
three bulk strings. Names are ASCII case insensitive. GET, DEL and INCR take
one UTF-8 key of 1..64 bytes. SET adds a raw 0..4096 byte value. INCR parses
signed i64 decimal, starting missing counters at zero. DEL returns 0 or 1.
STOP is a test hook that sends OK and exits, closing all peers.

Four clients share a 32-key table. The [readiness loop](service.vva) uses
30-second deadlines per receive and reply phase, 8192 queued bytes per peer,
up to eight requests per borrowed batch and four digits per RESP length.
Framing errors close a peer after an error. A complete invalid command
returns an error and leaves later requests usable. Earlier accepted commands
stand. The [decoder](resp.vva) and [visitor](command.vva) release all borrowed
slices before [compaction](peer.vva). The implementation uses the readiness
and bulk framing conventions of the earlier mini-redis specimen at
`6a2fa9403`. Cache Log uses its own parser and table.

## Journal and recovery

One process holds the advisory exclusive lock on `lock`. Every accepted SET,
DEL (including absent) or INCR gets the next u64 ID, starting at one. After
semantic checks the [writer](storage.vva) appends the complete frame to
`tail` and syncs it before applying the plan and queueing a reply. Write or
sync errors freeze further writes. Reads then show the previously acknowledged
state in memory. A client that missed a reply must check after restart.
Blindly resending an INCR can increment twice.

Each [frame](journal.vva) has big-endian u32 body length and bitwise inverse,
body, then big-endian FNV-1a-32 over header and body. Body fields in order are
u64 ID, u8 opcode (1 SET, 2 DEL, 3 INCR), u8 key length, key and remaining
value bytes (SET only). Body size is 11..4170. The tail holds at most 256
records and 1,070,592 bytes. Checksums detect accidental changes with
possible collisions. Assume trusted private files, a single writer, and
storage that honors sync. There is no authentication or power-loss proof.

[Recovery](recovery.vva) verifies the contiguous sequence, record contents
and replay preconditions. A short last frame is truncated and synced before
serving. A bad complete frame or corrupt length pair refuses startup.
A refusal prints `REFUSED operation byte-offset errno` instead of a port.
The [length control](hole.vva) must reject a normal return with the hole
still open. [Queue reuse](refill.vva) commits a retained encoded record
after the original key and value slices have been released and overwritten.

## Checkpoints and import

* STATUS returns a bulk string of three space-separated decimal numbers.
  They give the snapshot ID (zero initially), count of subsequent records
  and last committed ID.
* CHANGES takes a decimal ID between checkpoint and last inclusive. It
  returns a bulk string of complete journal frames strictly after that ID.
  The [selection](inspect.vva) stores an owned closure capturing the cursor.
* CHECKPOINT writes and syncs `.next`, renames it to `snapshot`, syncs the
  directory, then truncates and syncs `tail`. The snapshot starts with
  `43 4c 53 01`, big-endian u64 stream and last ID, then the Cache Carry
  count and records without CCM magic. Count can be zero. All values must
  be present. FNV-1a-32 covers all preceding bytes. Limit 133,273 bytes.
  [Recovery](recovery.vva) checks the physical sequence even under overlap,
  skips through the snapshot ID and finishes a pending rotation when the
  old log ends there. A mixed old prefix and newer suffix consume physical
  slots together until the next checkpoint.
* IMPORT reads `import.ccm` in a fresh root with no commits. The entire
  [manifest](manifest.vva) must validate before publication as checkpoint 1.
  This initial transaction includes present entries only. Cache Carry v1
  starts with `43 43 4d 01`, u8 count 1..32 and strictly byte-sorted rows.
  Each row stores u8 key length, u8 presence, big-endian u16 value length,
  UTF-8 key and raw value. Absent (0) requires length zero. Present (1)
  permits zero. The file must end exactly and fit in 133,253 bytes.
  A later IMPORT refuses an occupied instance. The pinned client can also
  restore named keys over RESP.
