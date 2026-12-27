# Session Hub

[The hub](main.vva) runs a control script against up to eight single-client
session viewers. A script can follow a build and a test on separate PTYs,
switch focus, detach and resume, search retained snapshots and collect exit
codes. The viewer owns the child and terminal state. The hub owns logical
session identity, stream scheduling, queued input and history. There is no
display or PTY allocator in the hub.

## Run

Use the repository root on Linux x86-64 with Python 3.11+, Git, tar and
a valvalia compiler with its embedded library. Set `VALVALIA_COMPILER` to
its absolute path. The [demo](demo.py) uses a private control socket and
two recorded streams. It prints JSON lines with binary fields in hex.
Add --workspace for a filtered reader, binary export and slot reuse.

```sh
p=examples/programs/termhub
nice -n 19 ionice -c 3 python3 -B "$p/demo.py" native
nice -n 19 ionice -c 3 python3 -B "$p/check.py" interpreter --through 51
nice -n 19 ionice -c 3 python3 -B "$p/check.py" native --through 51
```

[The check](check.py) accepts either `--through N` for all stages up to N or
`--stage N` for one stage (1 to 51). Both run three fixed cases first,
`brand-local`, `viewer-boundary` and `brand-foreign`. Stage 26 checks
selection, including the refusal of an incomplete result set.

1. Split every boundary of a short frame and a multi-packet UTF-8 frame.
   Compare bytes and counts against independent Python reassembly. Test
   the 128 KiB boundary, malformed packets and incomplete tails.
2. Compare focus, group subscriptions, per-peer packet order, rejection
   and cancellation. The [arena twin](fixtures/brand.vva) prints 42.
   Changing only the receiving arena must give E_BRAND at the lookup.
3. Stall headers on both a viewer and the control channel. Drain a different
   viewer through its exit acknowledgement. In a scratch copy remove only
   the generation comparison in [deferred dispatch](queue.vva). The same
   oracle must see Y and a cancellation on the original and reject XY
   with two commits on the modified program.
4. Check hand-labelled search spans, eviction, checkpoints, write receipts
   and two real PTYs. [The fixture](pty_check.py) exports the unchanged
   viewer and the abduco and avt directories from Git commit
   `544c1a11d31dc0c5cdaca886d280626796d18d0e` into a fresh target directory.
   This object must be available locally. Only the pinned viewer uses World.
   Its existing server helper supplies PTYs, acknowledges each resize and
   reports detach, detached reads and child reaping. The tiny [children](fixtures/job.py)
   compile an artifact and test it. The test child deliberately returns 7
   after success to distinguish its exit from the build child's 0.
   The viewer enforces its own 30-second deadline. The check emits IR
   before starting the pair and reuses it by compiler and source digest.

5. Register eight scripted peers. Retire alpha, reassign its socket to beta
   and reject a slot-only watch mutation. The borrowed [subscriber](fixtures/subscriber.vva)
   uses the product [lookup](readers.vva) in both arena twins.

6. Compare the exact prefix delivered before a blocked observer disconnects
   and the other reader's complete frames, receipts and exit.

7. Check all 256 masks at eight starts against a rotating model. The
   [paired sweep](fixtures/masks.vva) runs with explicit Threads widths
   1 and 2. Check three busy peers, one stalled header and exact receipts.

8. Reopen a journal, search wrapped lines across the hot boundary, compare
   all retained records and reject interior corruption.

9. Kill a detached hub with pending input and start its replacement.
   Check fresh tokens, recovered history, explicit receipt states and a
   post-restart marker from the same child PID before one reap.

10. Run [Build Mill](mill_check.py) from Git object
    `760d8633fa37e709013dcda71631b80b958cdd6f`. The test exports
    examples/programs/buildmill, LICENSE and NOTICE under target.
    Its [child](fixtures/mill_child.py) forwards exactly the fixed two-line
    manifest from the hub to the direct entry on the same engine. Only
    `--grant "src=$src" --grant "work=$work" --grant input --grant out`
    are supplied. Compare the current selector, binary joined output
    and exact cache decision after a detached edit and a no-change build.

11. Resume independent filtered readers after replacing the hub. Check
    different thresholds, cursor gaps, idempotent empty pulls and retirement.

12. Decode [range exports](export.vva) independently, including a page
    spanning connections, a gap-only result and a continuation.

13. Roll two sessions through partial and complete replacement of cold
    frames. Corrupt a cold record while the hub is idle and check that
    the next export detects the damage without overwriting it.

14. Kill the stored hub after delivery. Redeliver 7 with ack 6 and resume
    at 8 with ack 7. The [mutant](delivery_check.py) advances on send.

15. Reject an earlier [receipt](delivery.vva) after label reuse in live
    and stored hubs. Compare the [ack lookup](fixtures/ack.vva) with
    its same-typed foreign arena control.

16. Decode filtered THR1 pages across the index boundary, lose nine
    frames and check the unresolved gap through rotation and restart.

17. Change one of two overlapping [predicates](predicate.vva) during
    delivery and repeat both offers across two process replacements.

18. Compare old and indexed checksums at both scheduling widths, including
    a damaged final sum inside a valid envelope. Reopen before pulling.

19. Race a second hub against the active writer, check byte stability
    on refusal and resume the same journal after killing its owner.

20. Interrupt four publication steps. Compare fresh-process recovery
    with an independent projection that drops unsynced changes.

21. Stall an observer beside 16 readers. Check the exact prefix, turn
    count and unsent bytes at eviction and time out a split confirmation.

22. Decode every [asciicast](cast.vva) line, compare millisecond timing,
    split escapes and all C0 bytes and reject invalid UTF-8.

23. Reattach to Build Mill through a stored hub replacement. Read the
    slow subscriber's original bytes and audit exactly two manifests.

24. Resume a byte-limited page across eviction and restart. Check
    gap-only and exact frame floors, maximum and first excluded sizes.

25. Load three viewer sockets before the first read. Compare eligible
    batches, actual grants and the longest consecutive wait per slot.

26. Verify the complete case inventory and reject a missing result.
27. Replace a member at the same count. A deliberately unchecked cursor
    reads the wrong member's bytes at offset two.
28. Select across cold and hot frames of two labels at equal offsets.
29. Page hub frames and Build Mill events through one generic window.
30. Change one stored filter while another reader retains its offer.
31. Pause a lazy transfer within one frame and resume across NUL.
32. Distinguish malformed receipts from expired identities.
33. Compare two parallel scans and refuse overlapping output slices.
34. Reject a forged sealed range in the dispatcher.
35. Check the remaining length at the end, beyond it and at offset one.
36. Evict frames while a reader holds a reply.
37. Interrupt retirement and registration at each publication barrier.
38. Resume independent byte positions across restart and reader reuse.
39. Issue the last member ID and check exhaustion across restart.
40. Freeze two independent byte exports while the same member appends.
41. Restart a frozen transfer after rename and reject the live-end mutant.
42. Return borrowed frame intervals after dropping the index plan.
43. Select sealed intervals through stored callables and test representation access.
44. Exercise early exits and continued reuse of the frame buffer.
45. Compare page duplicates and conflicts through the pinned Cache Log library.
46. Pause the joined iterator, convert a late error and reject a wrong position type.
47. Compute ordered spans on one shared transcript at both thread widths.
48. Measure fixed width transcript exports at 32 and 320 frames.
49. Time lookup, clipping, copying and receipt insertion with the clock grant.
50. Compare linear receipt scans with a monotone stream check.
51. Retime increasing page starts on both scales and on shorter frames.

For a live controller, create a private directory, bind a control listener
and arrange viewer sockets there before issuing open commands. All absolute
socket paths must fit in 107 bytes. With `root` and `control` set to absolute
paths, the invocation is

```sh
nice -n 19 ionice -c 3 "$VALVALIA_COMPILER" run examples/programs/termhub/main.vva \
  --engine native --grant "root=$root" --grant "control=unix:$control" \
  --grant ready --grant clock --grant out
```

The File grant connects once to the controller. Directory access is used
only to connect to the fixed basenames `build`, `test`, `lint` and `docs`
(slots 0 through 3), and `peer4` through `peer7` (slots 4 through 7).
The script cannot supply a path. Provide a trusted
peer and drain stdout continuously. Standard output is synchronous and
a blocked consumer stalls the hub. There is no authentication or durable
storage in this entry. Use the stored entry below to resume across processes.

## Protocol

All wire integers are little endian. Viewer packets have a u32 kind,
a u32 size and at most 4088 payload bytes. Kinds 0 through 4 mean content,
attach, detach, resize and exit. Setup sends four zero attach bytes then
u16 rows and columns. Content bodies concatenate to a u32 PTY count, u64
snapshot byte length and that many UTF-8 bytes ending in LF dot LF.
A frame must end at a packet boundary. The [decoder](frame.vva) accepts
split prefixes and retains incomplete input away from published history.
The u32 exit code is echoed on the same stream. The PTY total counts only
complete snapshots delivered to this hub, excluding detached output.

Control records have a u32 byte length in 1..16384, a UTF-8 header of
at most 128 bytes, LF and optional raw data. Separate fields with one ASCII
space. For example the body `send\nX` has length six. Numbers are unsigned
decimal. Group labels use 1 to 24 ASCII letters, digits, underscores or
hyphens. Up to 16 groups persist for the lifetime of the hub.

| Header | Effect |
| --- | --- |
| `register NAME BASENAME`, `retire NAME` | Assign a unique group-style name to a vacant socket or release a closed session. The first four sockets start registered by basename. Retirement cancels deferred sends, clears the page and session history and restores previous focus if available. |
| `open NAME ROWS COLS`, `reconnect NAME ROWS COLS` | Start the first or next live incarnation. Wait for `closed` before reconnecting. Dimensions are 1..65535. |
| `replay NAME`, `simulate NAME ROWS COLS` | Start a scripted incarnation. Simulate also emits the setup packets. |
| `feed NAME` | Supply a raw fragment to a scripted stream. |
| `focus NAME`, `back` | Select a logical session or swap with the previous focus. |
| `join GROUP NAME`, `leave GROUP NAME`, `members GROUP` | Edit or list the group in insertion order. |
| `mill` | With slot zero focused, enqueue Build Mill's fixed join of left and right with separator 00ff. Use flush to dispatch. |
| `send`, `resize ROWS COLS` | Queue 1..4088 raw input bytes or a size for the current focus. |
| `cancel ID`, `flush`, `writes NAME` | Withdraw a deferred command, dispatch all pending commands, or inspect outstanding writes and the last 64 dispositions. |
| `detach NAME`, `close NAME` | Queue detach behind dispatched writes and wait for peer EOF, or drain currently readable input and abandon pending writes. |
| `budget MS`, `service NAME` | Set the interval for future progress deadlines (1–600000 ms), or report scheduler grants and ready turns skipped for a socket slot. |
| `poll`, `token N` | Give live sockets a nonblocking turn or check a readiness token. Token zero belongs to control. Viewer tokens are 8 times generation plus slot plus one. |
| `inspect NAME`, `history NAME`, `last NAME`, `show NAME SEQ` | Get counters, list retained frames and index status, or read a snapshot. |
| `subscribe GROUP MIN`, `unsubscribe GROUP` | Set or clear a recurring PTY byte threshold over current membership. |
| `watch GROUP any\|all frame\|text\|exit`, `pending`, `unwatch GROUP` | Arm a one-shot condition on future events, list missing members or disarm. Text takes a literal payload. Membership is fixed at arm time across reconnects. Pending reports retired targets. A matching event from the replacement reports retirement and ends an impossible watch. |
| `mark GROUP`, `changes GROUP`, `advance GROUP` | Capture membership and counters, read deltas, or read and advance the checkpoint. Gaps identify evictions. |
| `collect GROUP` | List up to 16 retained exits per current member and total versus retained counts. |
| `find GROUP [SKIP]`, `latest GROUP [SKIP]` | Search all retained frames or only each member's newest frame. Payload is literal UTF-8 of 1..256 bytes. |
| `hits`, `next`, `prev`, `excerpt ID` | Revisit the last search page, navigate live hits or get the original wire slice from first to last matched scalar. |
| `forward GROUP` | Queue the literal payload for a focused third session if the latest snapshots of both group members contain it. |

## Machine records and limits

Stdout uses LF-terminated records with space-separated fields. Five records
have a final byte count followed immediately after LF by that many bytes,
without an extra separator. Each command ends in `done`. Live records can
arrive between commands. The controller should synchronize on stream name,
generation and event, without assuming a global order between peers.

```text
frame NAME GEN SEQ PTY_BYTES LENGTH
tx NAME GEN LENGTH
excerpt ID NAME SEQ LENGTH
range NAME FIRST NEXT LENGTH
cast EVENTS LENGTH
open NAME GEN
closed NAME GEN
exit NAME GEN STATUS
state NAME GEN ACTIVE FRAME_COUNT PTY_TOTAL PACKET_PENDING FRAME_PENDING STATUS_OPTION
truncated NAME PACKET_PENDING FRAME_PENDING
queued NAME GEN ID KIND BODY_BYTES
committed NAME GEN ID WIRE_BYTES
cancel NAME GEN ID REASON
dropped NAME GEN ID SENT_BYTES WIRE_BYTES
notice GROUP NAME SEQ PTY_BYTES LENGTH
observed GROUP NAME GEN SEQ REMAINING
satisfied GROUP
delta NAME CONNECTIONS FRAMES PTY_BYTES EXITS ACTIVE
gap NAME frame|exit FIRST_MISSING LAST_MISSING
result NAME EXIT_SERIAL GEN STATUS SEQ PTY_TOTAL
matches GROUP TOTAL SKIP RETURNED UNINDEXED
hit ID NAME SEQ LOGICAL_LINE RAW_BYTES SPAN_COUNT ROW LO HI ...
expired ID NAME SEQ
```

`tx` exposes scripted writes, including setup and exit echo. A commit means
the whole packet was accepted by the stream. Check the peer's output for
application-level acknowledgement. IDs start at one for writes, zero for
internal packets. A deferred event keeps the accepting session and generation
through focus changes and detach. Flush cancels stale events. A maximum of
64 events can be deferred globally and 64 packets dispatched per viewer,
plus a final detach. At control EOF deferred events are cancelled and live
streams close. The [scheduler](scheduler.vva) processes one control record
per turn, grants at most two ready peers in rotating order with at most
4096 bytes read and 1024 bytes written per turn.
A continuously ready peer can wait behind at most seven other
grants. Each writable reader gets one turn per batch. The explicit poll
command probes all sockets. Idle waits refresh after 60 seconds. Unix connect
is nonblocking and fails immediately on backlog exhaustion. Incomplete reads
and outstanding writes have separate absolute progress deadlines, initially
30 seconds. An idle shell without a partial record can remain silent.

`syntax FAULT OFFSET` locates bad commands in the record body, while
`reject` denotes an unavailable operation. Invalid control lengths stop
the hub. Viewer failures are local. `fault NAME packet FAULT OFFSET`
counts from stream start, `fault NAME frame FAULT OFFSET` from the current
content prefix. `io NAME OP OFFSET ERRNO` uses direction-specific stream
offsets. A snapshot with valid framing but invalid cell syntax is retained
for inspection and emits `unindexed` during search.

Each session indexes four complete frames up to 131072 bytes each, including
the dot line. Sequence numbers start at one and span reattachments. Search
uses the active buffer including history, preserves spaces, joins soft wraps
and ignores pen changes. Wide characters contribute one scalar and two cells.
Overlapping matches are returned in group, sequence and reading order, up to
128 per page. Use SKIP to continue against the current history. IDs, logical
lines and physical rows are zero-based. Row zero is the oldest retained row.
Column spans are half-open. Page coordinates expire with the original frame.
Excerpts include intervening wire markers and styles.

[Session membership](membership.vva) uses a branded arena. Generations are
checked separately because reconnect reuses a logical handle. Connection
allocation refuses before a token would overflow. The write serial uses
checked addition. Other traffic counts assume they fit 64 bits. The program
uses the runtime's normal heap and stack limits. The script and peer are
trusted test inputs, with no performance or hostile-input guarantee.

## Sources

The [frame decoder](frame.vva) adapts Session Switch at `34c278cbd`.
[Cell parsing](cells.vva), [snapshot decoding](decode.vva), [the index](index.vva),
the prefix matching approach and [the six snapshots](fixtures/viewer.snap)
come from Scroll Find at `0a0e15ee3`. Both are valvalia examples under
the repository [license](../../../LICENSE) and [notice](../../../NOTICE).
The PTY check exports the original pinned examples with their own license
files intact. No upstream download, Rust oracle or new child host is needed.

## Independent readers

Use [channels.vva](channels.vva) with the same root, control, ready and clock
grants, replacing `--grant out` with `--grant "reply=unix:$reply" --grant
"observer=unix:$observer"`. Bind both private listeners first. Only control
accepts commands. Each output sends nonempty turns as u32 length followed by
the original machine records. A turn can include several records. Accumulate
through the command's done record. The [check](sink_check.py) decodes both.

Each nonblocking reader can queue 262144 unsent bytes including prefixes.
A write turn advances by at most 4096 bytes. Overflow or write failure closes
that reader. Treat EOF as a disconnect, discard a partial final turn and
assume unobserved dispositions are unknown. After control EOF the hub spends
at most two seconds draining queued replies.

## Opt-in journal

Use [stored.vva](stored.vva) with the independent reader grants plus
`--grant "store=$store"`, a private directory with one writer. [The
checkpoint](journal.vva) holds names, group membership, marks, per-slot
connection serials, frame and PTY totals, the last eight complete frames
and the exit ring. No command payloads or deferred packets are saved.
Shell output itself can contain sensitive text. Give the journal the same
protection as the terminal. Unregistered viewers and retired targets are
excluded when restoring marks. Focus, watches and recurring group thresholds are local
to one process.

A [segment](segment.vva) starts with HUBA and two u32 words for payload
length and its bitwise complement. A final u32 Adler-32 covers the payload.
All payload counts and integers use u64, strings use byte count and UTF-8.
All fields are little endian. Three segments of at most 9 MiB each cover the eight slots. A file sync,
rename and directory sync publish `sealed`, then the same operations
publish identical bytes as `standby`. Only then can a reply leave the hub. A torn pending file is disposable. A short
trailing record after a sealed checksum is ignored. Invalid complete records
stop startup with `store read 22`. No authentication, power-loss or uncooperative
writer claim. The synchronous checkpoint can delay the event loop.

`archive GROUP [SKIP]` takes the same literal as find. Four indexed frames
stay hot. Up to four older frames live in the sealed file between turns.
Search loads and indexes them on demand. Range exports and filtered
pulls access the same raw bytes. A request that encounters a damaged
checkpoint stops with `store page 22`. To replace a checkpoint the hub
reads the old segment when it still needs frames from it. Both the old
and new segments can be held transiently during this synchronous work. Gaps precede the
match count. The returned spans cover all eight. Later hit navigation
resolves only hot frames.

The stored entry seals a new process epoch before reading commands and
reserves live connection serials before Unix connect. Unused reservations
can leave gaps. Transport tokens never transfer between logical sessions.
`epoch` reports process epoch and highest previous command ID. Use `ack ID`
after receiving a final disposition. After replacement `prior ID` reports
acknowledged, lost (no positive acknowledgement), abandoned (queued or
in flight) or expired beyond 64 serials. None of those imply child
execution. Reconnect explicitly and check the child marker. Acknowledged
and unacknowledged input are equally ineligible for replay.

## Filtered readers

`follow READER NAME MIN AFTER` creates one of 16 distinct readers, with
group-style labels. Start after the given sequence (zero for the beginning).
`pull READER` reports any lost range, skips frames below MIN consumed bytes
and emits at most one qualifying snapshot. The cursor record gives the sequence offered,
or the last scanned sequence if there is nothing to deliver. A gap alone
offers its end. Use `confirm READER EPOCH SEQ` to acknowledge a pending frame
and any preceding gap. Repeating the last positive acknowledgement is
harmless. Other sequences are rejected. `position READER` returns the
label, reader epoch, last confirmed (initially AFTER), scanned through nonmatches,
and pending sequence (zero for none). The journal saves all three before
publishing replies. Retry a lost reply with the same command. Pull repeats
an outstanding frame while retained. Eviction turns it into a gap.
`unfollow READER` or retiring the member removes the reader.
The private journal has no migration from earlier formats.

## Frame ranges

`range NAME FIRST LAST` requests an inclusive interval, starting at one
and ending at or before the latest complete sequence. Each reply gives
FIRST and NEXT followed by the byte count and the binary payload. Repeat
with FIRST set to NEXT and the same LAST until NEXT is zero. New evictions
between calls can produce new gaps. A page contains at most four snapshots
and 147456 payload bytes.

The payload starts with ASCII THR1. Read records until the end of the
payload, using little endian integers. A u8 tag of zero precedes an
inclusive pair of u64 missing sequence numbers. A tag of one precedes
u64 sequence, u64 connection generation, u32 consumed PTY bytes, u32
length and the exact UTF-8 snapshot bytes. Embedded zeros are data.

Read the epoch from `position` on follow. Its positive counter increments
for each successful registration, even after removing every reader. Stored
readers keep the counter and outstanding epochs through restart. A live
reader epoch is scoped to its original control connection. Exhaustion
refuses registration. Receipts are trusted control records, not secrets.

`preview READER FIRST` [selects](preview.vva) frames matching the current
predicate without offering or confirming them. Read the THR1 range reply
and repeat at NEXT (the first qualifying frame that did not fit). FIRST
must be in 1..latest. Missing ranges include all unknown sequences, even
those that would have failed the filter. A gap can grow as frames expire.

`filter READER MIN` replaces the threshold and an optional literal UTF-8
payload of up to 256 bytes. The literal matches raw snapshot text including
line markers. Empty payload clears the literal. The predicate takes effect
on previews and new offers. It cannot withdraw a pending delivery or
recover skipped frames. Journal access also exposes saved filter text.

The stored entry accepts `--grant threads=1` (default) or a larger width.
After each session's serialized frames come two u64 words containing
Adler-32 over the older records and over the newest four, respectively.
[Paired calls](segment.vva) compute both on write, restore and cold fetch.
No host calls, dynamic predicates or inter-worker queues run inside these
arms. Width two permits concurrent scheduling. The check compares bytes
against serial execution without measuring overlap.

All writers must cooperate on one stable, private Linux filesystem.
The stored hub opens `writer` for append and takes a nonblocking exclusive
advisory lock before recovery. Contention returns `store lock 11` and
ends that invocation. Retry after the owner exits. Never remove or replace
the lock file. The lock does not protect viewer sockets, child processes
or storage accessed by other software.

On startup an absent primary permits loading `standby` with full checks.
An invalid primary stops recovery to avoid silent rollback. Never restore
from `pending`, a guessed filename or an unrelated journal. With neither
committed name present the store starts empty. Protect the directory from
external changes. A failed sync stops publication and leaves the result
uncertain. Reopen and inspect the reader position before retrying.

The [interruption check](recovery_check.py) blocks a scratch publisher
after its pending header, file sync, rename and directory sync, then kills
that process. The separate loss model assumes atomic same-directory rename,
file sync preserving bytes and directory sync preserving names on a local
filesystem. It drops pending bytes and unsynced names. After rename and
before directory sync either old or new primary can survive. A committed
standby covers a missing primary. These are model and process tests.
Physical power loss, failed storage and noncooperating writers are outside
the guarantees.

`budget MS` also sets the future progress allowance for partial control
records (including confirmations) and each queued sink. Receiving bytes
renews the control deadline. Only a positive write renews a sink deadline.
A stalled partial command ends the connection before dispatch. A stalled
output closes independently. On the paired entries `flows` reports
`flow TOKEN ACTIVE TURNS SENT QUEUED REFUSED` for reply 1 and observer 2.
TURNS counts writable batches with work. QUEUED includes framing and
freezes immediately before closure. REFUSED gives the size of the first
whole turn excluded by overflow, zero otherwise. The 16 logical filters
share these two physical output streams.

## Synthetic recordings

The cast command takes ROWS then COLS in 1..65535. Its payload repeats
u32 elapsed milliseconds, u32 length and that many synthetic terminal
output bytes within the control limit. Time must be nondecreasing.
A cast reply contains asciicast v2 JSON lines with a dimensions header
and output events in seconds. Each event must be valid UTF-8. Invalid
input yields “invalid utf8 OFFSET” relative to the payload and no partial
file. Incomplete records or decreasing time yield reject. Terminal escapes
may span events. This does not recover original child bytes from snapshots.

For the same fixed request as `mill`, `buildonce TICKET` accepts a strictly
increasing positive number scoped to this hub or journal. The stored entry
reserves it before a later flush. Reusing an old ticket after detach,
cancellation or replacement is rejected. A lost command may never execute.
Check the artifact before issuing a new ticket. This guards only ticketed
requests. Ordinary send and mill commands have no deduplication.

`chunk NAME FIRST LAST BYTES` bounds a range payload including its THR1
header to 21..147456 bytes. A page never splits a record. If the first
snapshot cannot fit, `needed NAME FIRST BYTES` gives the exact minimum.
Otherwise use NEXT with the original LAST. This continuation is a sequence
in one logical session and survives resealing and process restart. Do not
reuse it after retiring the name. Recheck gaps on each page.

`wait NAME` returns the name, total eligible batches, grants, current
consecutive skips and maximum consecutive skips for that socket slot.
A grant or absence from a batch ends the streak. Only scheduler batches
count, excluding manual poll. These counters span connection changes and
reset on hub restart. They measure eligibility, not elapsed time.

## Member byte cursors

Run checkpoint 27 for a restart and same-name replacement demo.
`member NAME` returns `memberid NAME ID COUNT TOTAL` where TOTAL counts
snapshot text bytes including markers since registration. Keep the ID
and your own next offset. `bytes NAME ID OFFSET LIMIT` returns
`bytes NAME ID NEXT LENGTH` and LENGTH bytes. Start at zero, allow
1..131072 bytes per call and expect an empty reply at the end. An
offset above TOTAL or a missing name gives reject. A replaced member
gives `expired NAME ID`. A trimmed prefix gives `bytegap NAME OFFSET BASE`
with BASE the first available byte. This is raw data, so a split UTF-8
sequence or NUL can occur inside a reply.

HUBA adds a high-water mark and unique live member IDs to the name
table and byte totals to the histories. Start a fresh private store.
IDs are scoped to a single journal timeline (one process without store).
Registration refuses counter exhaustion. Byte access stops at a saturated
total. IDs grant no authority. The original range and chunk formats
remain available for clients that already track membership.

`frames NAME FIRST WIDTH` pages the THR1 sequence starting at FIRST
with width 1..4 and the existing payload cap. Request one past the last
frame for the empty end page (NEXT zero). Checkpoint 29 exports Build
Mill at `dc77774c968d35aba175f7cec28a14cb5dccde5a` with LICENSE and NOTICE.
[Its adapter](mill_pages.vva) pages real build events through an identical
copy of [the library](window.vva). Run `--stage 29` to reproduce both.

A reader registered by `follow` may persist a separate confirmed byte
(initially zero). `atbyte READER` returns the reader label, member ID,
reader epoch and confirmed byte. Send `ackbytes READER` with exactly
three little-endian u64 words for ID, epoch and next byte. Trusted
clients may advance up to TOTAL or repeat a receipt. A shorter or longer
record gives `badlength N`, a changed ID or epoch gives `expired receipt`,
and a missing reader, regression or excess gives reject. No such failure
advances the stored position. The byte watermark is independent of
sequence delivery and does not guarantee retention.

## Two-reader index

[scan.vva](scan.vva) scans frame lengths for two readers. Give it stdin
with two zero-based starts followed by 1..65536 snapshot lengths
(1..131072, zero for a gap), all u32 little endian. Each start may reach
the end. Stdout contains little-endian u64 words for each reader in
order, one cumulative sum for every sequence from the start to the end,
then the first missing one-based sequence or zero. Invalid input gives
empty output. Use `--grant input --grant out --grant threads=2`.
Checkpoint 33 runs grants 1 and 2 and samples only its own native
child's task directory on Linux. Thread width limits concurrency.

`hold READER` saves one reply at the confirmed byte, up to 131072 bytes,
or reports the current byte gap. `finish READER` takes the saved reply
exactly once, even if newer frames have since replaced that segment.
A second hold before finish or a finish without a pin gives reject.
Pins are private in-memory copies, at most one for each of 16 readers.
Retiring, unfollowing or restarting drops them. Neither operation confirms
delivery. Checkpoint 36 interleaves a hold and finish with actual eviction.

Use `retireif NAME ID` to retire an inactive member after an uncertain
reply. A missing or replaced name gives reject, so retrying cannot
remove a replacement. Inspect `member` before registering again.
Checkpoint 37 interrupts the publisher during retirement and again during
registration, each after header, file sync, rename and directory sync.
Restart accepts only the old or new complete primary. Process death
preserves a visible rename. The separate loss model discards pending data
and rolls back a rename until directory sync. A failed pending-file
creation leaves the old primary intact. These are local filesystem
assumptions, with no physical power-loss claim.

`resume READER EPOCH LIMIT` reads from the confirmed byte without
advancing it. It uses the same bound, gap and data replies as `bytes`.
Reusing a reader name with a new epoch invalidates an old request.
Checkpoint 38 reopens two readers mid-transfer. The workspace demo
acknowledges two bytes, resumes, then tries the prior ID on another label.

`memberspace` reports how many new IDs remain in this store's u64
counter. The number of vacant session slots separately limits registration.
Issuing the final ID is allowed. After that, retiring a member frees a
slot but registration still fails, including after restart.

## Fixed byte exports

Run the workspace demo with `python3 -B "$p/demo.py" native --workspace`.
Use `freeze READER EPOCH` after follow. The reply is
`frozen READER MEMBER_ID EPOCH CONFIRMED END`. A retry returns the same
exclusive end and current confirmed position. A stale epoch gives
`expired receipt`. A missing reader or saturated byte count gives reject.
Resume and hold stop at END, including an empty reply at completion.
Ackbytes cannot advance beyond END. Freeze does not retain frames.
Use unfollow and a new reader epoch for a new export. Unfrozen readers
continue following live data. HUBA stores member ID and end after each
byte position as little-endian u64 words. The maximum end denotes live
mode. Start with a fresh store. Checkpoint 40 uses the stored grants above.

Checkpoint 41 kills the publisher after primary rename during a byte
acknowledgement. Process restart sees the new position. A separate loss
model restores the old name before directory sync. Failed pending creation
leaves the old position. Both positions use the same end. The live-length
mutation must leak only the new sentinel to the older reader. Eviction
before completion gives the normal byte gap with the actual retained floor.

## Receipt checks

Checkpoint 45 uses Cache Log at `b3ee8cd78201b627bdcc2246d4b6aebe2f804587`.
[The checker](specimen_check.py) extracts the peer tree, LICENSE and NOTICE
with Git and tar into private scratch and compares receipt_set.vva with
the pinned blob. The [adapter](fixtures/page.vva) scopes each set to one
member and end. Equal positions require identical bytes. Run with
`--stage 45` from the repository root with this Git object available.

## Timing the offline checks

Run the two engines sequentially with `--stage 48`. The private
[workload](fixtures/work.vva) uses input and out. It reads a width byte,
a reserved zero and at most 320 equal-width frames (2..255 bytes,
whole input below 8192). The checker uses 32 and 320 frames of width 16
with seed 17. Every frame begins with NUL. Pages start one byte in and
cross into the next frame. The last is short. It compares every position
and byte. Empty, partial and over-count inputs give empty output.
Times are nanoseconds and peak RSS is KiB from Linux wait4. Run zero
warms the filesystem, followed by three independent processes. Emit
and build are separate. Execution includes startup, I/O and output
encoding. The interpreter also loads and checks IR.

Checkpoint 49 adds clock to the two stream grants. The first four u64
words are elapsed nanoseconds for locating starts, clipping ends, copying
pages and inserting receipts. Widths 16 and 4 use 320 frames. The
[reduction](fixtures/linear.vva) at 50 takes a two-byte little-endian
count from 1 to 320 and writes elapsed nanoseconds and every u64 position.
The checker compares a scan with a last-position check for strictly
increasing inputs only. These are offline fixtures. Keep the full peer
lookup for duplicate and changed bytes at arbitrary positions.

Checkpoint 51 repeats the phase clocks at both scales and with 320
short frames. Its local [ordered variant](fixtures/ordered.vva) accepts
only increasing page starts. It is valid for this traversal. It cannot
classify replayed requests. No change to the peer or live hub is needed.
