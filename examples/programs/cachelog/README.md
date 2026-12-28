# Cache Log

Run from the repository root with `VALVALIA_COMPILER` set to a built valvalia.
The [checks](check.py) need Python 3, Git, tar and three commits in local history.
They export Build Mill at
`760d8633fa37e709013dcda71631b80b958cdd6f`, Cache Carry at
`ef4307932d5a22375814a7a417f6896d7e43825e`,
and Run Routes at `3b27145fa6e2cdf5f88cdc4d235726071d56b156`,
including LICENSE and NOTICE, into temporary directories under target.
The default subprocess timeout is 45 seconds. For a shared host set it
to 120 as below. The native thread check uses Linux /proc.

```sh
export VALVALIA_CACHELOG_SECONDS=120
nice -n 19 ionice -c 3 python3 -B examples/programs/cachelog/check.py interpreter --through 40
nice -n 19 ionice -c 3 python3 -B examples/programs/cachelog/check.py native --through 40
mkdir -p target
root=$(mktemp -d target/cachelog.XXXXXXXX)
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/cachelog/main.vva \
  --engine native --grant listener=127.0.0.1:0 --grant clock --grant ready --grant out --grant "store=$root"
```

The writer prints its loopback port. Use disposable private roots and trusted
local clients only. No authentication. The RESP subset takes arrays of one to
17 bulk strings. Command names are ASCII case insensitive unless specified.
GET, DEL and INCR take one UTF-8 key of 1..64 bytes. SET adds a raw
0..4096 byte value. INCR parses
signed i64 decimal, starting missing counters at zero. DEL returns 0 or 1.
STOP is a test hook that sends OK and exits, closing all peers.

Eight clients share a 64-key table. The [readiness loop](service.vva) uses
30-second deadlines per receive and reply phase, 8192 queued bytes per peer,
up to eight requests per borrowed batch and four digits per RESP length.
Framing errors close a peer after an error. A complete invalid ordinary command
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
state in memory. After an uncertain write or sync error, restart before resolving the mutation.
Blindly resending an ordinary INCR can increment twice. Use ONCE for retryable mutations.

Each [frame](journal.vva) has big-endian u32 body length and bitwise inverse,
body, then big-endian FNV-1a-32 over header and body. Body fields in order are
u64 ID, u8 opcode (1 SET, 2 DEL, 3 INCR), u8 key length, key and remaining
value bytes (SET only). Plain body size is 11..4170. Opcode 4 is described below. The tail holds at most 256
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
  be present. FNV-1a-32 covers all preceding bytes. Limit 343,003 bytes.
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

## Pull replication

For a complete disposable run including the pinned client, three writer
lifetimes, a lost fenced reply and three live follower lifetimes, use the [demo](demo.py).

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/cachelog/demo.py native
```

To keep two roots, choose a fresh nonzero eight-byte stream ID once, before
opening either directory. The local-only writer above defaults to stream zero
and rejects pulls. The example uses Python to provision two private roots.
Keep the same roots and stream for later restarts.

```sh
mkdir -p target
pair=$(mktemp -d target/cachelog-pair.XXXXXXXX)
mkdir "$pair/leader" "$pair/follower"
python3 - "$pair" <<'PY'
from pathlib import Path
import secrets, sys
stream = (secrets.randbelow(2**64 - 1) + 1).to_bytes(8, "big")
for role in ("leader", "follower"):
    (Path(sys.argv[1]) / role / "stream").write_bytes(stream)
PY
echo "$pair"
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/cachelog/main.vva \
  --engine native --grant listener=127.0.0.1:0 --grant clock --grant ready \
  --grant out --grant "store=$pair/leader"
```

In another shell at the repository root, set `pair` to the printed directory
and `PORT` to the announced writer port. Start the [follower](follower.vva).
Give the follower an exact Connector grant. In finite mode relaunch after
STOP to pull again, setting PORT to the current leader port if it restarted.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/cachelog/follower.vva \
  --engine native --grant listener=127.0.0.1:0 --grant clock --grant ready \
  --grant out --grant "store=$pair/follower" --grant "peer=127.0.0.1:$PORT"
```

By default the [exchange](transfer.vva) has one 15-second deadline from connect through
the last reply byte. The follower makes one request, publishes a validated
candidate and announces its own port. GET, MGET, SYNC, STATUS and STOP work there. All
client mutations return `-ERR readonly`. STATUS treats the follower's latest
publication as a checkpoint. A failed pull refuses startup. A retry starts
from the last published file. A directory sync error after rename can leave
the new file visible. The role and stream are fixed by `identity` at first
open. The operator must keep one writer per unique stream and keep the
files together. No election, automatic failover, expiry or Redis
replication compatibility.

### Wire and follower file

[Protocol](replication.vva) integers are big-endian. PULL1 is a RESP array
of three bulk strings containing the command, u64 stream and u64 last ID.
A cursor above the writer's last ID or the wrong stream returns an error.
Success is one bulk string, at most 1,413,627 bytes, with these fields.

| Bytes | Field |
| --- | --- |
| 4 | `43 4c 50 01` |
| 8 each | stream, final ID |
| 4 each | snapshot byte count, journal frame count |
| variable | snapshot when the cursor predates the checkpoint |
| variable | contiguous frames after the cursor or included snapshot |
| 4 | FNV-1a-32 over the preceding reply payload |

The [candidate](catchup.vva) must end at the advertised ID. A full snapshot
must advance the cursor. An incremental response can redeliver a contiguous
prefix. Already committed IDs are skipped, and divergent bytes for a retained
ID refuse the batch. [Follower storage](replica.vva) retains up to the last
32 applied frames since the latest full snapshot. Older duplicates refuse
the batch. The `replica` file stores `43 4c 46 01`, u32 snapshot size,
u8 history count, the current snapshot including cursor, recent frames and
a final FNV-1a-32. It uses the same sync and rename protocol as a checkpoint.
The file is bounded by 487,304 bytes.

The checks use independent RESP and journal parsers and compare exact snapshot,
batch and replica bytes. They split replies, drop transfers and reject a bad
version even on a duplicate. In a scratch follower the duplicate branch
applies ID 2 again after SET n 7 and INCR n. The unchanged test requires 8
at cursor 2 and detects 9 with the same cursor. The compiler's obligation
check only guarantees settlement of the reserved fields. Replay needs its
own sequence and state checks.

## Build traffic

MGET takes 1..16 raw 1..64-byte keys and returns an ordered RESP array,
including repeated keys. Missing entries are null. Empty values are zero-byte
bulks. Writes retain the UTF-8 key rule including embedded NUL and CRLF.
The [quota file](quota.vva) named `quota` in either root is optional.
It contains a u8 connection limit (1..8), u8 requests per turn (1..8)
and big-endian u32 receive bytes per peer (32..8192). Defaults are the
upper bounds. A complete request at the window limit succeeds. An incomplete
one filling that window gets a framing error and disconnects. Responses are
bounded by one batch, with no further reads until drained.

## Retry receipts

Send `ONCE client sequence INCR key`, `ONCE client sequence DEL key` or
`ONCE client sequence SET key value` as one RESP array with the uppercase
names shown. Use a unique private 1..32 byte client name. Start at decimal
u64 sequence 1 and advance by one only after learning the result. A semantic
failure consumes no sequence. The complete array must fit 4352 bytes.
[Receipt lookup](receipt.vva) happens before testing the current counter or
table capacity. Retry exactly the original bytes after a lost reply. A match
returns the saved RESP result without logging a new mutation. Changed bytes
at the latest number get `conflict`, an older number gets `forgotten`, and
a skipped number gets `sequence` (`fresh` for an unknown client). Each of
16 clients retains one receipt and its sequence indefinitely until replaced
by that client's next receipt. A seventeenth client gets `clients`.
The caller must serialize each identity. After a storage error reopen first.

Opcode 4 stores the ID, opcode and one [packet](packet.vva). The packet
contains a big-endian u32 length and original request followed by another
u32 length and exact RESP reply (1..128 bytes). Recovery recomputes that
reply and checks sequence continuity. A checkpoint with receipts uses CLS
version 2, adding a u8 client count and these packets in registration order
after the last ID, before the rows. A checkpoint without receipts uses v1.
The [refill test](refill.vva) overwrites a pipeline before committing its
two owned mutations. The [length twin](receipt_test.vva) abandons the hole
on failure. The harness removes that settlement in a scratch copy.

Tests allow 45 seconds per operation (override with `VALVALIA_CACHELOG_SECONDS`).
For repeated native writer restarts the harness builds with
`--grant store=env:VALVALIA_CACHELOG_ROOT` and supplies the private path
at launch. Peer addresses remain exact numeric grants.

## Automatic rotation

Before appending a frame that would exceed 240 physical entries or
1,000,000 bytes, [the writer](database.vva) checkpoints the previous
committed state, including every high-water mark and exact receipt.
An optional root file named [rotation](rotation.vva) supplies two
big-endian u32 budgets, frames (1..256) and bytes (23..1,070,592).
Equality fits. A single frame larger than the configured byte budget
gets `record-size` before any checkpoint or append. Reopening with a
smaller budget still checks the existing log against the physical bounds.
Changing policy never excuses a malformed complete record.

## Continuous replication

Write a [poll file](watch.vva) in the follower root before starting the
same command to enable recurring pulls. Its two big-endian u32 fields
give an absolute per-attempt budget (50..15000 ms) and the normal interval
(10..1000 ms). For example, use the following before starting the follower.

```sh
python3 - "$pair/follower/poll" <<'PY'
from pathlib import Path
import struct, sys
Path(sys.argv[1]).write_bytes(struct.pack(">II", 2000, 100))
PY
```

This mode opens immediately on the last durable replica or an empty table.
A failure retries from the same cursor with exponential backoff starting
at the interval, capped at one second. SYNC reports a bulk string with
the last attempt's operation, `idle` or `ok`. STATUS remains the committed
cursor. An older duplicate with no byte evidence returns `unverifiable`.
A writer whose checkpoint is ahead supplies a fresh snapshot automatically.
Only complete, contiguous, checked batches can replace the visible view.
A connect may wait at most 20 ms. Subsequent socket work takes one
nonblocking read or write per readiness event. Validation and durable
publication run synchronously and can delay readers. These checks use
one local leader per provisioned stream, with no freshness guarantee while
it is unavailable.

## Recovery cuts

The [interruption checks](cuts.py) instrument scratch sources only. The
test arms a named operation in the private root, waits for its reached
marker, kills the exact interpreter process or native ELF, reaps it, then
reopens with the ordinary binary. Stops bracket tail sync, snapshot rename,
snapshot directory sync and follower file publication. These are process
cuts with a live kernel page cache. In particular the pre-sync barrier comes
after a complete write and sees that frame again. The separate short-tail
checks cover lost suffix bytes. An injected EIO checks the uncertain write
path. A malformed later batch must leave independent readers and the
published file on the previous view.

## Build Mill generations

Stage 10 exports the direct entry, LICENSE and NOTICE from local Git object
`760d8633fa37e709013dcda71631b80b958cdd6f` into a fresh directory under
target. The [integration check](mill.py) runs a join, archive and empty
copy before and after one changed input, compares both with cold builds,
and fetches both generations from a follower after rollover.

For an existing Build Mill work directory, stop its writer first. Set
`mill` to that directory, `PORT` to the Cache Log writer port and use a
fresh build name. Keep the whole directory stable through upload.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/cachelog/upload.vva \
  --engine native --grant args --grant "root=$mill" --grant "peer=127.0.0.1:$PORT" \
  --grant clock --grant ready --grant threads=2 --grant out --grant status -- build1
```

The [uploader](upload.vva) reads the one-byte binary selector `current` once,
then opens files1 or files2 through ReadDirectory. Supply a small trusted
directory. Listing collects names before enforcing the 1..16 output bound.
Build and output names use ASCII letters, digits, dot, dash and underscore,
excluding dot and dot-dot. Build names take 1..15 bytes, outputs 1..48.
Each output must fit 4096 bytes. After local validation, the client sends
SETs in byte order under `build/output`, then publishes `@build` last.
The [link](upload_link.vva) requires a +OK per SET within one 15-second
network deadline. A failed upload can leave orphan files. Never reuse a
build name with different bytes. Readers should require the manifest.

The [manifest](artifact.vva) returned on stdout and stored as `@build`
contains CLM, byte 1, u8 selected slot, u8 count, then u8 name length,
name, big-endian u32 value size and big-endian FNV-1a-32 of the value
for each entry. Paired descriptors use concrete host-free par arms.
A stored closure owns the namespace prefix outside those arms. Tests grant
Threads widths 1 and 2. Scheduling permission gives no evidence of overlap.

## Atomic groups

`ONCE client sequence BATCH mutation...` takes 1..4 bulk strings, each
containing one complete uppercase RESP SET, DEL or INCR array. Each inner
array fits a 4096-byte bulk and the whole request still fits 4352 bytes.
The [executor](keyspace.vva) applies them in order to a private candidate.
Later commands see earlier results, including repeated keys. Any error
discards the candidate and leaves the sequence available. Success produces
one RESP array of replies, one receipt and one cursor advance. The
[checks](atomic.py) include an error after a staged deletion, a changed
retry, checkpoint recovery and follower publication.

## Finite subscriptions

On a dedicated writer connection send `SUBSCRIBE cursor count` as an
uppercase RESP array with a decimal cursor and a count of 1..16. Use a
fresh connection, with no other requests. After +OK, read one bulk string
per journal frame strictly after the cursor, then EOF. The [feed](subscription.vva)
waits for new commits as necessary. It queues only one frame and never
pins the log. If compaction overtakes the cursor, the next reply is
`-ERR gap BASE` followed by EOF. Fetch a snapshot via PULL1 with the
provisioned stream and old cursor, then resume from its through ID.
Local-only roots lack PULL1 and need a separate resync after a gap.
A future cursor or invalid count is refused. On any early EOF, including
the 30-second idle deadline, reconnect using the last complete ID.
[Tests](subscriptions.py) compare the full journal bytes across live
writes, retries, automatic compaction and resumption.

## Restore a build

After CHECKPOINT, pass a complete snapshot on stdin to [restore](restore.vva).
Use the expected decimal stream ID (0 for a local writer) and build name.

```sh
dest=$(mktemp -d target/restore.XXXXXXXX)
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/cachelog/restore.vva \
  --engine native --grant args --grant input --grant "root=$dest" --grant out --grant status \
  -- 0 build1 < "$root/snapshot"
```

The [reader](bundle.vva) verifies sorted CLM names, sizes and checksums in
one snapshot before staging any files. It restores only listed outputs.
Use an exclusive private destination. The lock protects a disposable
`.partial` directory there. Retry clears up to 16 leftover files after
an interruption. A no-replace rename publishes the synced directory as
`ready`. Success writes the CLM bytes. A refusal exits 1. If the final
directory sync fails, inspect ready before retrying. Listing assumes a
small trusted directory. [Checks](restore.py) interrupt after the first file.

## Stream-bound resume

`RESUME stream cursor count` uses the same finite connection as SUBSCRIBE
with an extra eight-byte big-endian nonzero stream. Use uppercase names
for SUBSCRIBE, RESUME, WATCH and TOUCHES. A mismatched stream,
a frozen writer or a bad cursor or count gets a subscription error.
Advance a local cursor only after consuming the entire frame. [Checks](resume.py)
disconnect without reading the batch reply, compact, reopen and compare
both replay paths with a separate map and subscriber positions. A scratch
checkpoint that omits the only client increments both keys a second time.

## Conditional groups

`ONCE client sequence CAS mutation...` uses BATCH framing. Append the
expected decimal u64 version as the last bulk of **each inner array**.
All versions refer to the same pre-commit view, including repeated keys.
A mismatch gives `-ERR version` and consumes no sequence. `VERSION key`
returns a decimal bulk. Enroll an absent key at zero. Existing untracked
values give `untracked` and must be removed before enrollment. Every
successful mutation of an enrolled key increments its counter, including
ordinary writes and deletes. A tombstone keeps the counter. Enrollment
stops at 64 distinct keys, and exhausted counters refuse further writes.
Each ONCE mode name (BATCH, CAS or JOIN) must be uppercase.

CLS version 3 adds the [version table](revision.vva) between receipts and
rows. A u8 count precedes entries in enrollment order, each with u8 key
length, key and big-endian u64 counter. [Checks](compare.py) compare local
and replicated application, a failed final condition and checkpoint bytes.

## Two-buffer groups

`ONCE client sequence JOIN first second` takes two nonempty RESP pipelines
as bulks, together 2..4 mutations in BATCH order. [Preflight](groups.vva)
chains borrowed fields, then retains validated mutations and the exact outer
request for replay. It never concatenates the two inputs. Network reads
still accumulate in a bounded contiguous queue. [Refill](refill.vva)
checks every short prefix of two small buffers and overwrites both owners.
[Socket tests](fragments.py) interleave single-byte writes. TCP may coalesce them.

## Prefix subscriptions

`WATCH stream cursor count prefix...` adds 1..4 raw prefixes of 1..64
bytes to RESUME. A match on any key emits the **entire frame** once,
including unrelated keys in the same transaction. This is a selector,
never an access control. The [closure](selection.vva) owns each prefix.
Each feed skips unmatched IDs independently, waiting for at most the
usual idle deadline. Reconnect at the last received ID. A queued reply
holds at most one 4,509-byte frame plus nine bytes of bulk framing.
Kernel buffers are separate. [Tests](prefixes.py) defer reads across
rotation and reconnect between frames.

## Snapshot verification

[Verify](verify.vva) checks the stream, checksum, metadata and rows, then
writes a canonical snapshot. Use `serial` or `pair` followed by the
expected decimal stream. Over 32 rows, the paired path finds the middle
boundary, validates the two intervals independently and checks strict
order across the seam. Both paths retain the 64-key cap. [Tests](paired.py)
grant widths 1 and 2 and check identical bytes and duplicate refusals.
These grants permit scheduling without proving concurrent execution.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/cachelog/verify.vva \
  --engine native --grant args --grant input --grant out --grant status --grant threads=2 \
  -- pair 0 < "$root/snapshot" > "$dest/verified"
```

## Writer fencing

After recovery under the stable advisory lock, each writer atomically
publishes and syncs a [generation](generation.vva) file (nonzero big-endian
u64 and FNV-1a-32). Exhaustion refuses startup. Never unlink lock or remove
generation from a provisioned root. `GENERATION` returns a decimal bulk.
Send `FENCE generation request` with one complete ONCE array in the last
bulk (up to 4096 bytes). A stale generation fails before receipt lookup.
After takeover obtain the new generation and rewrap the **same inner bytes**.
Unwrapped requests remain unfenced. [Tests](fencing.py) kill the lock holder
after a reply and compare two overlapping calls with both possible orders.
This assumes cooperative local writers sharing one directory and inode.

## Rotation persistence model

[Batch cuts](persistence.py) stop a process either side of log sync,
snapshot rename and directory sync. Separate synthetic restart images
discard unsynced bytes or directory names. Assume prefix persistence of
an append, atomic same-directory rename and atomic truncate. A successful
sync persists file contents, and directory sync persists the switch.
The old log remains complete until that switch is durable. An uncertain
append may be absent, torn or complete. Reopen and retry the same ONCE
bytes. The tests reopen each image twice. They neither power-cycle a
host nor cover reordered sectors or a device that ignores sync.

## Rejoin checks

A replacement snapshot must preserve all previously seen receipt identities
and tracked versions. Counters cannot regress. Equal receipt numbers require
identical request and reply bytes. A [scripted link](rejoin.py) cuts real
leader responses during a batch and at the last byte after compaction.
Readers keep the previous pair until complete publication. A jump to a
higher receipt number cannot prove ancestry of discarded intermediate
records. Keep the one-writer, trusted-stream assumption.

## RESP relay

[Pipeline](pipeline.vva) reads 1..8 uppercase SET, GET, DEL or INCR
arrays (8192 bytes total) on stdin, forwards them on one exact Connector
and writes scalar replies verbatim. Use the default writer quotas.
The exchange deadline is 15 seconds. A failure can follow committed
operations, so never retry ordinary increments blindly.

```sh
printf '*2\r\n$3\r\nGET\r\n$1\r\nx\r\n' | \
  nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/cachelog/pipeline.vva \
    --engine native --grant input --grant out --grant status --grant clock --grant ready \
    --grant "peer=127.0.0.1:$PORT"
```

[Peer checks](peers.py) use an independent Python byte model and socket.
When redis-server is installed they also use an isolated Unix socket
with TCP and persistence disabled. Compare canonical decimal inputs,
binary values and UTF-8 keys containing NUL and CRLF. Each peer's
overflow error has its own spelling.

## Atomic build publication

For small, fixed sets of 1..3 outputs use the same upload command with a
second argument, the canonical decimal generation starting at 1. Use an
unused namespace. Reserve `@build` as the client name. Each
[publication](publication.vva) compares the previous generation on every
file and the CLM entry in one CAS. The usual 4096-byte inner and 4352-byte
total request bounds include all framing. On a lost acknowledgment retry
the identical files, slot and sequence. Use MGET for one consistent read
of the known keys and index. Never mix ordinary upload with this mode.
[Checks](publication.py) run the pinned builder, fail one build, hold a
writer just before sync while reading the follower, then reopen both.

## Invalidate selected cache entries

On a dedicated writer connection send `TOUCHES stream cursor count` with the
same eight stream bytes, decimal exclusive cursor and 1–16 count as RESUME.
After `+OK`, each RESP bulk contains an eight-byte big-endian commit ID then
one to four keys, each prefixed by its one-byte length (268 payload bytes
maximum). Keys appear once in first-touch order. A write of an equal value
or a committed delete of an absent key still invalidates. Refused operations
and receipt replays issue no new notice. There are no values in this feed.
Advance the cursor only after the complete bulk. On a gap discard stale
entries and use PULL1 to obtain a fresh image and cursor before resuming.

## Compare replicated reads

Use `OBSERVE key...` on a writer or follower with 1..7 UTF-8 keys. One
RESP array gives the stream (eight bytes), decimal last ID, then decimal
version and value for each key, all as bulks. A null version means a live
untracked value. A never-enrolled absent key returns version 0. A missing
value is null even if its version survives as a tombstone.

[Replica tests](two_replicas.py) split different pulls to two followers
across two writer rotations. They compare each old or new view with the
observed commit ID and check both persisted files against the same model
when the replacement snapshot and retained suffix coincide. Replicas
at the same ID can otherwise retain different duplicate evidence.

## Inspect a retry before sending

`RECEIPT stream client` on either role takes exactly eight big-endian stream
bytes (zero for a local root) and 1..32 raw client bytes. The two RESP
bulks are the observed decimal cursor and the latest [receipt](receipt.vva)
packet or null for an unknown client. The packet contains a big-endian
u32 byte length and original ONCE array, then a big-endian u32 byte length
and original reply. Compare the full request before accepting a replay.
A stream mismatch or uncertain write returns an error.

A follower can lag. Its null or older packet does not establish that the
writer missed a request. Check with the writer or retry identical bytes
under the current generation. This command exposes values to any peer,
so use trusted clients. [Checks](lookup.py) also send a replacement with
a newer receipt and a regressed key version, then verify that only a
valid replacement becomes visible.

## Focused checks

Run either engine with one selector. Omitting it runs every checkpoint.

```sh
nice -n 19 ionice -c 3 python3 -B examples/programs/cachelog/check.py interpreter --stage 27
nice -n 19 ionice -c 3 python3 -B examples/programs/cachelog/check.py native --through 27
```

Each focused run includes three old assertions, once each. They check a
filled length (2.length), refusal to drop a live hole (2.unsettled) and
the empty-reply boundary and settlement (6.packet). Checkpoint 27 also
verifies that omitting 6.packet fails accounting. The first 26 checkpoints
now report 56 IDs because length and refusal used to share one result.
Only stages using a peer export it. Every run uses a fresh scratch directory.

## Resnapshot a local read cache

Give [resnapshot.vva](resnapshot.vva) a separate private directory containing
the eight stream bytes in `stream`. With a running writer and its port set,
run from the repository root.

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/cachelog/resnapshot.vva \
  --engine native --grant args --grant out --grant status --grant clock --grant ready \
  --grant "root=$cache" --grant "peer=127.0.0.1:$port" -- 2
```

The first run, count 0 or a compaction gap fetches PULL1 from zero.
Otherwise wait for 1..16 TOUCHES notices (15 seconds per exchange).
Complete pages evict touched keys. A miss requires a writer read.
The locked client replaces `cache` with the stream, cursor and remaining
rows in one CLS1 file and writes those bytes to stdout. Short replies,
bad IDs or wrong streams fail before replacement. Reopen on a sync error.
Checkpoint 28 kills a test copy before and after rename and compares both
resumptions against the next cut. This tests process death on a local
filesystem with atomic rename, file sync and directory sync.

Checkpoint 29 captures three rotated PULL1 replies, stalls readers at
different cuts and checks every file before and after GET, OBSERVE and
RECEIPT. Its changed guard accepts any positive version. Only the exact
wrong GET (1 instead of 2) and the installed stale file count as detection.

Checkpoint 30 sends empty, NUL, absent and increment fields through JOIN,
then reopens both roles. The tested compiler still needs the lifetime on
Visitor, an owned follower outcome and associated error, and an explicit
empty slice in groups. Both forms of static error in the associated
result were refused.

## Reconcile batches

[reconcile.vva](reconcile.vva) accepts concatenated validated journal
frames from one trusted stream on stdin. Grant input, out and status.
The total input must fit MAX_SNAPSHOT and at most 256 unique consecutive
positions. It writes each original frame once in order, or fails on a
gap, changed bytes or malformed frame before emitting any frames.

Use `--stage 31` with the check command above. [shared.py](shared.py)
exports Run Routes at `3b27145fa6e2cdf5f88cdc4d235726071d56b156` with
LICENSE and NOTICE. A [second entry](routes_adapter.vva) calls its HTTP
history handler on an archive with one evicted view and one live view.
Both entries use identical [ReceiptSet](receipt_set.vva) bytes.
Pin stream, filter and paging policy for each set. Different page starts
can end at the same cursor with different bytes, which this set rejects.

WATCH stores a [returned closure](watcher.vva) over the original stream
and owned prefixes. A later stream with identical IDs cannot match the old
predicate. Empty keys remain invalid. Checkpoint 32 exercises both stored
predicates and real subscriptions including deletion.

## Inspect a complete packet

Pipe one stored packet to [drain.vva](drain.vva) with input, out and
status grants. Each step through the [borrowed iterator](reader.vva)
emits three RESP bulks, the key, the operand (empty for DEL or INCR),
and null until the last step returns the full ticket. Inspect the ticket
for opcodes. This is a structural decoder. It does not establish durability
or replay the operations. Trailing data or truncation fails before output.

## Check a proposed replacement

[candidate.vva](candidate.vva) requires a read-only follower root with
stable stream and identity files, input, out and status. Send one RESP bulk holding
a CLS image (whole wire input bounded by MAX_SNAPSHOT). It prints the
durable and proposed IDs or the old ID and a refusal. Truncation, malformed
RESP, incompatible stream, bad checksum and regression remain distinct.
It never installs the candidate. Recheck against the latest cut before
switching. Checkpoint 34 compares all root bytes on each path.

## Compare follower histories

[audit.vva](audit.vva) reads one fixed directory containing stream and
three CLF files named reference, left and right. Grant root, threads=1
or threads=2, out and status. Supply stable copies from the same stream,
with neither follower ahead. Each output in left then right order has
four big-endian u64s (overlap count, first byte divergence or zero,
cursor and pending commits), then the CLS3 version section. Zero overlap
proves no agreement. At most 32 recent records per file are compared.
Checkpoint 35 observes Linux task IDs in its own native child and checks
that overlapping writes are refused. Scheduling depends on host capacity.

## Confirm a stored receipt

[confirm.vva](confirm.vva) takes a stopped follower Directory (root),
input, out and status. Supply a RESP bulk containing an observed packet.
Its client ID selects a stored receipt. The [sealed result](durable.vva)
can be issued only by the member that locks, validates and syncs the file
and directory. Output is the eight-byte cursor then the exact stored packet,
possibly older than the observation. Absence, contention and corruption
fail. Use a trusted root with a stable lock and stream, local Linux sync
semantics and cooperating writers. Checksums detect accidents. They do
not authenticate a hostile file. Use RECEIPT for live readers.

[Backlog](backlog.vva) uses usize positions on the supported 64-bit
host. Checkpoint 37 rejects a direct 5-of-4 call, traps a counted replay
on the result clause, and checks zero and one pending. An ahead file
gets a normal input error before either arm starts.

## Retain batches for a lagging follower

Before opening a replicated writer, optionally set `pin` to one follower's
last applied ID as eight big-endian bytes. PULL1 can then replay the last
32 rotated frames after that ID plus the live suffix. A missing predecessor,
restart, or combined count or size over the existing transfer limits falls
back to the checkpoint plus suffix. The extra window is process-local,
bounded by 32 times MAX_FRAME and available to all matching readers.
It never blocks rotation. TOUCHES and WATCH still use the checkpoint
boundary. Checkpoint 38 tests the oldest serviceable cursor and one before it.

## Promote a stopped follower

First fence the old writer externally, stop polling and confirm the exact
stream, last committed cursor and highest former writer generation.
A local lock cannot stop a writer on another root. With those decimal
values and a private follower directory, run

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/cachelog/promote.vva \
  --engine native --grant args --grant out --grant status --grant "root=$follower" \
  -- "$stream" "$cursor" "$generation"
```

Use a nonempty validated replica, an empty tail and an existing lock.
A successful promotion publishes intent, the generation floor and the
checkpoint before switching identity. Only that last rename selects
the writer. Restart the exact command after an interruption, keeping the
root offline. A different intent fails. An identical retry after switching
leaves subsequent writes alone. Start main.vva on the promoted directory.
Its next generation advances past the supplied floor. Use FENCE on retries.
This is a one-way local operation. The old replica becomes inert.

[Checkpoint 39](promotion.py) kills the tool at each side of the role
rename. The separate name-loss model permits any synced prefix of the four
replacements. Until the role changes the saved replica governs, afterwards
the writer snapshot and tail govern. This assumes atomic rename and effective
file and directory syncs on one local filesystem. No power loss was induced.

## Avoid stale evidence after promotion

The offline preview and locked confirmation both require an intact follower
identity for the selected stream. [Checkpoint 40](authority.py) leaves the
former replica file in place and changes only the identity. Read-only
preview requires an operator-stable role during inspection. Stop it before
promoting. A promoted root must serve fresh receipts through its writer.
